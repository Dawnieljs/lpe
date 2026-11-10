"""Testes automáticos. Rodar com:  python -m unittest discover -s tests -v"""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import app as api  # noqa: E402
import extrator  # noqa: E402
import ia  # noqa: E402
import planilha  # noqa: E402
from openpyxl import load_workbook  # noqa: E402


class TestExtrator(unittest.TestCase):
    def test_tabela_de_entradas(self):
        tabela = [
            ["1\nDI a 0.0", "2\nDI a 0.1"],
            ["Botão de Desliga BP-01", "Entrada Digital - Reserva -\nCampo 01"],
            ["6ES7214-1AG40-0XB0 CPU 1214C, DC/DC/DC, 14DI/10DO/2AI Siemens", None],
        ]
        canais = extrator.parse_tabela_io(tabela)
        self.assertEqual(len(canais), 2)
        self.assertEqual(canais[0], {"endereco": "DI a 0.0", "terminal_cpu": "1",
                                     "descricao": "Botão de Desliga BP-01"})
        self.assertEqual(canais[1]["descricao"], "Entrada Digital - Reserva - Campo 01")

    def test_tabela_de_saidas_com_linha_da_cpu(self):
        tabela = [
            ["6ES7214-1AG40-0XB0 CPU 1214C, DC/DC/DC, 14DI/10DO/2AI Siemens", None],
            ["Torre - Audio\nVisual", "Reset - Disjuntor"],
            ["DQ a.0", "DQ a.1"],
            ["1", "2"],
        ]
        canais = extrator.parse_tabela_io(tabela)
        self.assertEqual([c["endereco"] for c in canais], ["DQ a.0", "DQ a.1"])
        self.assertEqual(canais[0]["descricao"], "Torre - Audio Visual")
        self.assertEqual(canais[1]["terminal_cpu"], "2")

    def test_tabela_que_nao_e_de_io(self):
        self.assertEqual(extrator.parse_tabela_io([["B", "texto qualquer"], ["C", None]]), [])


class TestIA(unittest.TestCase):
    def test_extrair_json_com_markdown(self):
        self.assertEqual(ia.extrair_json('```json\n{"a": 1}\n```'), {"a": 1})

    def test_extrair_json_invalido(self):
        with self.assertRaises(ia.ErroIA):
            ia.extrair_json("sem json aqui")

    def test_normalizar_descarta_itens_sem_tag(self):
        r = ia.normalizar_resposta({"motores": [{"tag": "-M1", "potencia_kw": 5.5, "lixo": 1}, {"modelo": "x"}]})
        self.assertEqual(len(r["motores"]), 1)
        self.assertNotIn("lixo", r["motores"][0])
        self.assertEqual(r["motores"][0]["potencia_kw"], 5.5)

    def test_juntar_lotes_completa_campos(self):
        a = ia.normalizar_resposta({"motores": [{"tag": "-M1", "modelo": "X"}]})
        b = ia.normalizar_resposta({"motores": [{"tag": "-M1", "corrente_a": 12.1}]})
        final = ia.juntar_lotes([a, b])
        self.assertEqual(len(final["motores"]), 1)
        self.assertEqual(final["motores"][0]["modelo"], "X")
        self.assertEqual(final["motores"][0]["corrente_a"], 12.1)

    def test_sem_chave_da_api(self):
        import os
        guardado = {k: os.environ.pop(k, None) for k in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "PROVEDOR_IA")}
        try:
            with self.assertRaises(ia.ErroIA) as ctx:
                ia.analisar_paginas([])
            self.assertIn("GEMINI_API_KEY", str(ctx.exception))
            os.environ["PROVEDOR_IA"] = "anthropic"
            with self.assertRaises(ia.ErroIA) as ctx:
                ia.analisar_paginas([])
            self.assertIn("ANTHROPIC_API_KEY", str(ctx.exception))
            os.environ["PROVEDOR_IA"] = "outro"
            with self.assertRaises(ia.ErroIA):
                ia.analisar_paginas([])
        finally:
            for k, v in guardado.items():
                os.environ.pop(k, None)
                if v:
                    os.environ[k] = v

    def test_texto_da_resposta_gemini(self):
        resposta = {"candidates": [{"content": {"parts": [
            {"text": "pensando...", "thought": True}, {"text": '{"motores": []}'}]}}]}
        self.assertEqual(ia.extrair_texto_gemini(resposta), '{"motores": []}')

    def test_resposta_gemini_bloqueada_ou_vazia(self):
        with self.assertRaises(ia.ErroIA):
            ia.extrair_texto_gemini({"promptFeedback": {"blockReason": "SAFETY"}})
        with self.assertRaises(ia.ErroIA):
            ia.extrair_texto_gemini({"candidates": [{"content": {"parts": []}}]})


    def test_modelo_reserva_quando_sobrecarregado(self):
        import os
        from unittest import mock
        usados = []

        def falso(chave, modelo, conteudo):
            usados.append(modelo)
            if len(usados) == 1:
                raise ia.ErroIndisponivel("503")
            return '{"motores": [{"tag": "-M1"}]}'

        guardado = {k: os.environ.pop(k, None) for k in ("PROVEDOR_IA", "MODELO_IA")}
        os.environ["GEMINI_API_KEY"] = "x"
        try:
            with mock.patch.object(ia, "_chamar_gemini", falso):
                r = ia.analisar_paginas([{"numero": 1, "indice": 1, "texto": "t"}])
        finally:
            for k, v in guardado.items():
                if v:
                    os.environ[k] = v
        self.assertEqual(usados, ["gemini-3.8-flash", "gemini-3.5-flash-lite"])
        self.assertEqual(r["motores"][0]["tag"], "-M1")


    def test_lotes_em_paralelo_mantem_a_ordem(self):
        import os
        from unittest import mock

        def falso(chave, modelo, conteudo):
            tag = "-M" + conteudo.split("PÁGINA ")[1].split(" ")[0]
            return '{"motores": [{"tag": "%s"}]}' % tag

        paginas = [{"numero": n, "indice": n, "texto": "t"} for n in range(1, 36)]
        os.environ["GEMINI_API_KEY"] = "x"
        guardado = {k: os.environ.pop(k, None) for k in ("PROVEDOR_IA", "MODELO_IA")}
        try:
            with mock.patch.object(ia, "_chamar_gemini", falso):
                r = ia.analisar_paginas(paginas)
        finally:
            for k, v in guardado.items():
                if v:
                    os.environ[k] = v
        # 35 páginas em lotes de 15 = 3 lotes; cada lote devolve a tag da sua primeira página
        self.assertEqual([m["tag"] for m in r["motores"]], ["-M1", "-M16", "-M31"])

    def test_consumo_vem_do_usage_metadata(self):
        import os
        from unittest import mock

        class Resp:
            def __init__(self, corpo): self.corpo = corpo
            def read(self): return self.corpo
            def __enter__(self): return self
            def __exit__(self, *a): return False

        corpo = json.dumps({
            "candidates": [{"content": {"parts": [{"text": '{"motores": [{"tag": "-M1"}]}'}]}}],
            "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 300},
        }).encode()
        guardado = {k: os.environ.pop(k, None) for k in ("PROVEDOR_IA", "MODELO_IA")}
        os.environ["GEMINI_API_KEY"] = "x"
        try:
            with mock.patch("urllib.request.urlopen", lambda *a, **k: Resp(corpo)):
                r = ia.analisar_paginas([{"numero": 1, "indice": 1, "texto": "t"}])
        finally:
            for k, v in guardado.items():
                if v:
                    os.environ[k] = v
        c = r["consumo"]
        self.assertEqual((c["pedidos"], c["falhas"]), (1, 0))
        self.assertEqual((c["tokens_entrada"], c["tokens_saida"]), (1200, 300))
        self.assertEqual(c["modelos_usados"], {"gemini-3.8-flash": 1})
        self.assertEqual((c["lotes"], c["paginas"]), (1, 1))

    def test_cota_diaria_troca_de_modelo_sem_esperar(self):
        import os
        from unittest import mock
        usados = []

        def falso(chave, modelo, conteudo):
            usados.append(modelo)
            if len(usados) == 1:
                raise ia.ErroCotaDiaria("PerDay")
            return '{"motores": [{"tag": "-M1"}]}'

        guardado = {k: os.environ.pop(k, None) for k in ("PROVEDOR_IA", "MODELO_IA")}
        os.environ["GEMINI_API_KEY"] = "x"
        try:
            with mock.patch.object(ia, "_chamar_gemini", falso):
                r = ia.analisar_paginas([{"numero": 1, "indice": 1, "texto": "t"}])
        finally:
            for k, v in guardado.items():
                if v:
                    os.environ[k] = v
        self.assertEqual(usados[0], "gemini-3.8-flash")
        self.assertEqual(r["motores"][0]["tag"], "-M1")

    def test_limite_de_paginas_para_a_ia(self):
        paginas = [{"indice": i, "numero": i, "tem_io": False, "texto": "motor 5 kW"} for i in range(1, 101)]
        self.assertEqual(len(extrator.paginas_para_ia(paginas)), 100)
        self.assertEqual(len(extrator.paginas_para_ia(paginas, limite=extrator.MAX_PAGINAS_IA)), 40)


DADOS = {
    "projeto": {"cliente": "Cliente Teste", "projeto": "P1", "aplicacao": "A", "tag_painel": "PNL-1"},
    "motores": [{"tag": "-M1", "potencia_kw": 5.5, "corrente_a": 12.1, "inversor_modelo": "G120C"}],
    "entradas": [{"endereco": "DI a 0.0", "terminal_cpu": "1", "descricao": "Liga", "reserva": "Não", "pagina": 23}],
    "saidas": [],
    "seguranca": [{"tag": "-BE-01", "tipo": "Botão de emergência", "modelo": "3SU1100-1HB20-1PG0"}],
}


class TestPlanilha(unittest.TestCase):
    def test_abas_e_conteudo(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "t.xlsx"
            planilha.gerar_excel(DADOS, caminho)
            wb = load_workbook(caminho)
        self.assertEqual(wb.sheetnames, ["Resumo", "Motores", "Entradas", "Saídas", "Segurança"])
        self.assertEqual(wb["Motores"]["A2"].value, "-M1")
        self.assertEqual(wb["Motores"]["E2"].value, 5.5)
        self.assertEqual(wb["Entradas"]["C2"].value, "Liga")
        self.assertEqual(wb["Segurança"]["D2"].value, None)


class TestAPI(unittest.TestCase):
    def setUp(self):
        self.client = api.app.test_client()

    def test_upload_sem_arquivo(self):
        self.assertEqual(self.client.post("/api/projetos").status_code, 400)

    def test_id_invalido(self):
        self.assertEqual(self.client.get("/api/projetos/../../etc/passwd").status_code, 404)
        self.assertEqual(self.client.get("/api/projetos/abc").status_code, 404)

    def test_ler_atualizar_e_baixar(self):
        id_projeto = "a" * 32
        arquivo = api.PASTA_DADOS / f"{id_projeto}.json"
        arquivo.write_text(json.dumps({"id": id_projeto, **DADOS}), encoding="utf-8")
        try:
            r = self.client.get(f"/api/projetos/{id_projeto}")
            self.assertEqual(r.get_json()["motores"][0]["tag"], "-M1")
            r = self.client.put(f"/api/projetos/{id_projeto}", json={"saidas": [{"endereco": "DQ a.0"}]})
            self.assertEqual(r.get_json()["saidas"][0]["endereco"], "DQ a.0")
            r = self.client.get(f"/api/projetos/{id_projeto}/excel")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.data.startswith(b"PK"))  # .xlsx é um zip
            r.close()
        finally:
            arquivo.unlink(missing_ok=True)


    def test_erro_inesperado_devolve_json(self):
        from unittest import mock
        vazio = {"paginas": [], "entradas": [], "saidas": []}
        with mock.patch.object(api.extrator, "extrair_projeto", return_value=vazio), \
                mock.patch.object(api.ia, "analisar_paginas", side_effect=TimeoutError("t")):
            r = self.client.post("/api/projetos", data={"arquivo": (io.BytesIO(b"x"), "p.pdf")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.content_type, "application/json")
        self.assertIn("erro", r.get_json())

    def test_rota_inexistente_devolve_json(self):
        r = self.client.get("/api/nao-existe")
        self.assertEqual(r.status_code, 404)
        self.assertIn("erro", r.get_json())

    def test_gemini_timeout_vira_erro_ia(self):
        from unittest import mock
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("t")):
            with self.assertRaises(ia.ErroIndisponivel):
                ia._chamar_gemini("k", "m", "texto")
        with mock.patch("urllib.request.urlopen", side_effect=ConnectionResetError("r")):
            with self.assertRaises(ia.ErroIA):
                ia._chamar_gemini("k", "m", "texto")


if __name__ == "__main__":
    unittest.main()
