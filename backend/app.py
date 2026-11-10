"""API do Leitor de Projeto Elétrico.

Rotas:
  POST /api/projetos              recebe o PDF, extrai E/S, chama a IA e devolve JSON
  GET  /api/projetos/<id>         devolve os dados salvos
  PUT  /api/projetos/<id>         salva as correções feitas na tela de conferência
  GET  /api/projetos/<id>/excel   baixa o Excel
"""
import io
import json
import os
import re
import tempfile
import uuid
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

import extrator
import ia
import planilha

RAIZ = Path(__file__).resolve().parent.parent
PASTA_DADOS = RAIZ / "data"
PASTA_DADOS.mkdir(exist_ok=True)
load_dotenv(RAIZ / ".env")

app = Flask(__name__, static_folder=str(RAIZ / "static"), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024  # 60 MB

ID_VALIDO = re.compile(r"^[0-9a-f]{32}$")
LISTAS = ("motores", "entradas", "saidas", "seguranca")


def _arquivo(id_projeto):
    if not ID_VALIDO.match(id_projeto):
        return None
    caminho = PASTA_DADOS / f"{id_projeto}.json"
    return caminho if caminho.exists() else None


def _erro(mensagem, codigo):
    return jsonify({"erro": mensagem}), codigo


@app.errorhandler(Exception)
def erro_geral(e):
    """Toda falha vira JSON (nunca a página HTML de erro), para a tela mostrar a mensagem."""
    if isinstance(e, HTTPException):
        mensagens = {
            404: "Endereço não encontrado.",
            405: "Método não permitido neste endereço.",
            413: "O PDF é grande demais (limite de 60 MB).",
        }
        return _erro(mensagens.get(e.code, e.description), e.code)
    app.logger.exception("Erro inesperado")
    return _erro(f"Erro interno no servidor ({type(e).__name__}). "
                 "Veja o terminal onde o servidor está rodando.", 500)


@app.get("/")
def pagina_inicial():
    return send_from_directory(app.static_folder, "index.html")


@app.post("/api/projetos")
def criar_projeto():
    arquivo = request.files.get("arquivo")
    if arquivo is None or not arquivo.filename.lower().endswith(".pdf"):
        return _erro("Envie um arquivo PDF no campo 'arquivo'.", 400)

    with tempfile.TemporaryDirectory() as pasta:
        caminho_pdf = os.path.join(pasta, "projeto.pdf")
        arquivo.save(caminho_pdf)
        try:
            lido = extrator.extrair_projeto(caminho_pdf)
        except Exception as e:
            return _erro(f"Não consegui ler o PDF: {e}", 422)

    candidatas = extrator.paginas_para_ia(lido["paginas"])
    paginas_ia = candidatas[:extrator.MAX_PAGINAS_IA]
    ignoradas = len(candidatas) - len(paginas_ia)
    try:
        resultado_ia = ia.analisar_paginas(paginas_ia)
    except ia.ErroIA as e:
        return _erro(str(e), 502)

    dados = {
        "id": uuid.uuid4().hex,
        "arquivo": arquivo.filename,
        "projeto": resultado_ia["projeto"],
        "motores": resultado_ia["motores"],
        "seguranca": resultado_ia["seguranca"],
        "entradas": lido["entradas"],
        "saidas": lido["saidas"],
        "total_paginas": len(lido["paginas"]),
        "paginas_lidas_pela_ia": [p["numero"] for p in paginas_ia],
        "paginas_ignoradas": ignoradas,
        "consumo": resultado_ia["consumo"],
    }
    (PASTA_DADOS / f"{dados['id']}.json").write_text(
        json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify(dados), 201


@app.get("/api/projetos/<id_projeto>")
def ler_projeto(id_projeto):
    caminho = _arquivo(id_projeto)
    if caminho is None:
        return _erro("Projeto não encontrado.", 404)
    return jsonify(json.loads(caminho.read_text(encoding="utf-8")))


@app.put("/api/projetos/<id_projeto>")
def atualizar_projeto(id_projeto):
    caminho = _arquivo(id_projeto)
    if caminho is None:
        return _erro("Projeto não encontrado.", 404)
    novo = request.get_json(silent=True) or {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    for chave in LISTAS:
        if chave in novo and isinstance(novo[chave], list):
            dados[chave] = [l for l in novo[chave] if isinstance(l, dict)]
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify(dados)


@app.get("/api/projetos/<id_projeto>/excel")
def baixar_excel(id_projeto):
    caminho = _arquivo(id_projeto)
    if caminho is None:
        return _erro("Projeto não encontrado.", 404)
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    saida = io.BytesIO()  # gerado na memória: não deixa arquivo aberto nem sobras em disco
    planilha.gerar_excel(dados, saida)
    saida.seek(0)
    nome = (dados.get("projeto", {}).get("tag_painel") or "projeto") + ".xlsx"
    return send_file(saida, as_attachment=True, download_name=nome,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
