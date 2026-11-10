"""Módulo de IA: lê o texto das páginas e devolve motores e dispositivos de segurança.

Provedores (variável PROVEDOR_IA no .env):
  gemini     (padrão) API do Google Gemini, tem camada gratuita
  anthropic  API do Claude (paga)

Não existe resposta simulada: sem chave de API configurada, a função falha
com uma mensagem clara.
"""
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.request

MODELOS_PADRAO = {"gemini": "gemini-3.8-flash", "anthropic": "claude-sonnet-5-5"}
# Se o modelo principal estiver sobrecarregado (erro 503/429), tenta estes em seguida
MODELOS_RESERVA = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
TEMPO_LIMITE = 60  # segundos de espera por resposta antes de tentar o próximo modelo
LOTES_EM_PARALELO = 3
URL_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"

CAMPOS_MOTOR = [
    "tag", "descricao", "fabricante", "modelo", "potencia_kw", "tensao_v", "rpm", "corrente_a",
    "inversor_tag", "inversor_modelo", "inversor_codigo", "inversor_potencia_kw",
    "inversor_corrente_a", "protecao_tag", "protecao_modelo", "pagina",
]
CAMPOS_SEGURANCA = ["tag", "tipo", "descricao", "fabricante", "modelo", "pagina"]
CAMPOS_PROJETO = ["cliente", "projeto", "aplicacao", "tag_painel"]

# Páginas por chamada. Lotes maiores gastam menos pedidos por dia (no plano gratuito o limite diário é pequeno).
TAMANHO_LOTE = 15

PROMPT_SISTEMA = """Você lê o texto extraído de páginas de um projeto elétrico industrial (PDF de EPLAN ou similar).
O texto pode estar fora de ordem, então junte as informações pelas tags (-M1, -12INV1, -BE-01...).

Responda SOMENTE com um JSON válido, sem comentários e sem markdown, neste formato:
{
  "projeto": {"cliente": str|null, "projeto": str|null, "aplicacao": str|null, "tag_painel": str|null},
  "motores": [{
    "tag": str, "descricao": str|null, "fabricante": str|null, "modelo": str|null,
    "potencia_kw": number|null, "tensao_v": number|null, "rpm": number|null, "corrente_a": number|null,
    "inversor_tag": str|null, "inversor_modelo": str|null, "inversor_codigo": str|null,
    "inversor_potencia_kw": number|null, "inversor_corrente_a": number|null,
    "protecao_tag": str|null, "protecao_modelo": str|null, "pagina": int|null
  }],
  "seguranca": [{
    "tag": str, "tipo": str, "descricao": str|null, "fabricante": str|null, "modelo": str|null, "pagina": int|null
  }]
}

Regras:
- "motores": só motores elétricos (tag tipo -M1). O inversor/soft-starter/partida e o disjuntor-motor ligados ao motor vão nos campos inversor_* e protecao_*.
- "seguranca": botões de emergência, chaves de emergência (cordoalha/life line), relés de segurança, cortinas de luz, scanners, chaves de intertravamento.
- "modelo" é o código comercial (ex.: 3SK1111-1AB30); "inversor_codigo" é o código de pedido do inversor.
- Use null quando a informação não aparecer. Nunca invente valores.
- Se o mesmo dispositivo aparecer várias vezes, liste uma vez.
- Se não houver motores ou dispositivos de segurança nas páginas, devolva listas vazias."""


# Consumo da análise em andamento (pedidos, tokens). É zerado a cada análise e
# alimentado pelas threads dos lotes; a trava evita somas perdidas.
_consumo = None
_trava = threading.Lock()


def _novo_consumo(provedor, modelo):
    return {"provedor": provedor, "modelo_principal": modelo, "pedidos": 0, "falhas": 0,
            "tokens_entrada": 0, "tokens_saida": 0, "modelos_usados": {},
            "trocas_de_modelo": 0, "lotes": 0, "paginas": 0, "segundos": 0.0}


def _anotar(modelo, entrada=0, saida=0, ok=True):
    """Registra um pedido feito ao provedor de IA e os tokens que ele informou."""
    if _consumo is None:
        return
    with _trava:
        _consumo["pedidos"] += 1
        if not ok:
            _consumo["falhas"] += 1
        _consumo["tokens_entrada"] += entrada or 0
        _consumo["tokens_saida"] += saida or 0
        usados = _consumo["modelos_usados"]
        usados[modelo] = usados.get(modelo, 0) + 1


class ErroIA(Exception):
    """Erro ao chamar a IA (sem chave, falha de rede, resposta inválida)."""


class ErroIndisponivel(ErroIA):
    """O provedor está sobrecarregado (503) ou no limite (429): vale tentar outro modelo."""


class ErroCotaDiaria(ErroIndisponivel):
    """A cota diária deste modelo acabou: esperar não adianta, só trocar de modelo."""


def extrair_json(texto):
    """Pega o primeiro objeto JSON da resposta, mesmo se vier dentro de ```."""
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fim == -1:
        raise ErroIA("A IA não devolveu um JSON.")
    try:
        return json.loads(texto[inicio:fim + 1])
    except json.JSONDecodeError as e:
        raise ErroIA(f"JSON inválido na resposta da IA: {e}") from e


def _linhas(lista, campos):
    saida = []
    for item in lista or []:
        if isinstance(item, dict) and item.get("tag"):
            saida.append({c: item.get(c) for c in campos})
    return saida


def normalizar_resposta(dados):
    """Garante que a resposta tem só os campos esperados."""
    projeto = dados.get("projeto") or {}
    return {
        "projeto": {c: projeto.get(c) for c in CAMPOS_PROJETO},
        "motores": _linhas(dados.get("motores"), CAMPOS_MOTOR),
        "seguranca": _linhas(dados.get("seguranca"), CAMPOS_SEGURANCA),
    }


def juntar_lotes(resultados):
    """Une os resultados de vários lotes, sem repetir tags (completa campos vazios)."""
    final = {"projeto": {c: None for c in CAMPOS_PROJETO}, "motores": [], "seguranca": []}
    for r in resultados:
        for c in CAMPOS_PROJETO:
            final["projeto"][c] = final["projeto"][c] or r["projeto"].get(c)
        for chave in ("motores", "seguranca"):
            for item in r[chave]:
                existente = next((x for x in final[chave] if x["tag"] == item["tag"]), None)
                if existente is None:
                    final[chave].append(item)
                else:
                    for campo, valor in item.items():
                        if existente.get(campo) is None:
                            existente[campo] = valor
    return final


def _provedor():
    provedor = os.environ.get("PROVEDOR_IA", "gemini").strip().lower()
    if provedor not in MODELOS_PADRAO:
        raise ErroIA(f"PROVEDOR_IA inválido: '{provedor}'. Use 'gemini' ou 'anthropic'.")
    return provedor


def _chave(provedor):
    nome = "GEMINI_API_KEY" if provedor == "gemini" else "ANTHROPIC_API_KEY"
    chave = os.environ.get(nome)
    if not chave:
        raise ErroIA(f"Chave da API não configurada. Defina {nome} no arquivo .env.")
    return chave


def extrair_texto_gemini(resposta):
    """Pega o texto da resposta da API do Gemini (ignora partes de 'raciocínio')."""
    candidatos = resposta.get("candidates") or []
    if not candidatos:
        motivo = (resposta.get("promptFeedback") or {}).get("blockReason", "sem resposta")
        raise ErroIA(f"O Gemini não devolveu resposta ({motivo}).")
    partes = (candidatos[0].get("content") or {}).get("parts") or []
    texto = "".join(p.get("text", "") for p in partes if not p.get("thought"))
    if not texto:
        raise ErroIA("O Gemini devolveu uma resposta vazia.")
    return texto


def _chamar_gemini(chave, modelo, conteudo):
    corpo = json.dumps({
        "systemInstruction": {"parts": [{"text": PROMPT_SISTEMA}]},
        "contents": [{"role": "user", "parts": [{"text": conteudo}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }).encode("utf-8")
    pedido = urllib.request.Request(
        URL_GEMINI.format(modelo=modelo), data=corpo, method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": chave})
    esperas = (5, 10, 20)  # segundos entre as tentativas quando o Google está sobrecarregado
    for tentativa in range(len(esperas) + 1):
        try:
            with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as r:
                resposta = json.loads(r.read().decode("utf-8"))
            uso = resposta.get("usageMetadata") or {}
            _anotar(modelo, uso.get("promptTokenCount"), uso.get("candidatesTokenCount"))
            return extrair_texto_gemini(resposta)
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", errors="replace")[:300]
            if e.code == 429 and "PerDay" in detalhe:
                raise ErroCotaDiaria(
                    "A cota diária gratuita deste modelo do Gemini acabou. "
                    "Ela renova à meia-noite (horário do Pacífico). Veja o uso em aistudio.google.com.") from e
            if e.code in (429, 503):
                if tentativa < len(esperas):
                    time.sleep(esperas[tentativa])
                    continue
                raise ErroIndisponivel(
                    f"O Gemini está sobrecarregado ({e.code}). Tente de novo em alguns minutos. {detalhe}") from e
            raise ErroIA(f"Gemini respondeu {e.code}: {detalhe}") from e
        except urllib.error.URLError as e:
            if isinstance(e.reason, TimeoutError):
                raise ErroIndisponivel("O Gemini demorou demais para responder.") from e
            raise ErroIA(f"Não consegui conectar ao Gemini: {e.reason}") from e
        except TimeoutError as e:
            raise ErroIndisponivel("O Gemini demorou demais para responder. Tente de novo.") from e
        except (OSError, ValueError) as e:  # conexão cortada, resposta que não é JSON...
            raise ErroIA(f"Resposta inesperada do Gemini ({type(e).__name__}): {e}") from e


def _chamar_anthropic(chave, modelo, conteudo):
    try:
        import anthropic
    except ImportError as e:
        raise ErroIA("Biblioteca 'anthropic' não instalada. Rode: pip install anthropic") from e
    try:
        resposta = anthropic.Anthropic(api_key=chave).messages.create(
            model=modelo, max_tokens=4000, system=PROMPT_SISTEMA,
            messages=[{"role": "user", "content": conteudo}])
    except Exception as e:  # erros de rede, autenticação, limite...
        raise ErroIA(f"Falha ao chamar a IA: {e}") from e
    uso = getattr(resposta, "usage", None)
    _anotar(modelo, getattr(uso, "input_tokens", 0), getattr(uso, "output_tokens", 0))
    return "".join(b.text for b in resposta.content if getattr(b, "type", "") == "text")


def _chamar(provedor, chave, modelo, paginas):
    blocos = [f"### PÁGINA {p['numero']} (arquivo página {p['indice']})\n{p['texto']}" for p in paginas]
    conteudo = "\n\n".join(blocos)
    chamada = _chamar_gemini if provedor == "gemini" else _chamar_anthropic
    return normalizar_resposta(extrair_json(chamada(chave, modelo, conteudo)))


def analisar_paginas(paginas):
    """Envia as páginas relevantes para a IA e devolve projeto, motores e segurança."""
    provedor = _provedor()
    chave = _chave(provedor)
    modelo = os.environ.get("MODELO_IA") or MODELOS_PADRAO[provedor]
    modelos = [modelo]
    if provedor == "gemini":
        modelos += [m for m in MODELOS_RESERVA if m != modelo]

    def chamar_com_reserva(lote):
        ultimo = None
        for m in modelos:
            inicio = time.time()
            try:
                resultado = _chamar(provedor, chave, m, lote)
                print(f"[IA] {len(lote)} páginas com {m}: {time.time() - inicio:.1f} s", flush=True)
                return resultado
            except ErroIndisponivel as e:  # sobrecarregado ou lento: tenta o próximo modelo
                _anotar(m, ok=False)
                print(f"[IA] {m} indisponível ({time.time() - inicio:.1f} s): {e}", flush=True)
                ultimo = e
        raise ultimo

    global _consumo
    lotes = [paginas[i:i + TAMANHO_LOTE] for i in range(0, len(paginas), TAMANHO_LOTE)]
    print(f"[IA] enviando {len(paginas)} páginas em {len(lotes)} lote(s)", flush=True)
    inicio = time.time()
    _consumo = _novo_consumo(provedor, modelo)
    consumo = _consumo
    try:
        with ThreadPoolExecutor(max_workers=LOTES_EM_PARALELO) as pool:
            final = juntar_lotes(list(pool.map(chamar_com_reserva, lotes)))
    finally:
        _consumo = None
    consumo["lotes"] = len(lotes)
    consumo["paginas"] = len(paginas)
    consumo["segundos"] = round(time.time() - inicio, 1)
    consumo["trocas_de_modelo"] = sum(n for m, n in consumo["modelos_usados"].items() if m != modelo)
    final["consumo"] = consumo
    return final
