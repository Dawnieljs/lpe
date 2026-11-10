"""Extração de texto e de tabelas de E/S de um PDF de projeto elétrico.

As páginas de entradas/saídas digitais seguem um padrão de tabela
(endereço, terminal, descrição) e são lidas por regra, sem IA.
O restante das páginas é enviado para a IA (ver ia.py).
"""
import re

import pdfplumber

# Ex.: "DI a 0.0", "DQ a.0", "DQ b 0.1"
ENDERECO = re.compile(r"D[IQ]\s*[ab]\s*\.?\s*\d+(?:\.\d+)?")
PAGINA = re.compile(r"P[áa]gina\s+(\d+)")

# Palavras que indicam que a página tem motores ou segurança (vai para a IA)
PALAVRAS_IA = (
    "motor", "inversor", "emerg", "segurança", "seguranca", "kw", "soft starter",
    "contator", "life line", "cortina", "scanner",
)


def _limpar(texto):
    return " ".join((texto or "").split())


def parse_tabela_io(tabela):
    """Lê uma tabela do pdfplumber e devolve as linhas de E/S encontradas.

    Cada coluna da tabela representa um canal da CPU: tem uma célula com o
    endereço (DI a 0.0), uma com o terminal (1, 2...) e outra com a descrição.
    O endereço e o terminal às vezes vêm juntos na mesma célula ("1\\nDI a 0.0").
    """
    if not tabela:
        return []
    n_colunas = max(len(linha) for linha in tabela)
    canais = []
    for c in range(n_colunas):
        celulas = [linha[c] for linha in tabela if c < len(linha) and linha[c]]
        endereco = terminal = None
        resto = []
        for celula in celulas:
            texto = _limpar(celula)
            if not texto:
                continue
            # só células curtas podem ser o endereço (evita pegar blocos de texto)
            m = ENDERECO.search(texto) if len(texto) < 20 else None
            if m and endereco is None:
                endereco = _limpar(m.group(0))
                sobra = _limpar(texto.replace(m.group(0), ""))
                if sobra.isdigit():
                    terminal = sobra
            elif texto.isdigit():
                terminal = terminal or texto
            elif texto.startswith("6ES7") or "CPU" in texto:
                continue  # linha com o modelo da CPU, não é descrição de canal
            else:
                resto.append(texto)
        if endereco:
            descricao = resto[0] if resto else ""
            canais.append({
                "endereco": endereco,
                "terminal_cpu": terminal or "",
                "descricao": descricao,
            })
    return canais


def _cpu_da_tabela(tabela):
    for linha in tabela:
        for celula in linha:
            if celula and "CPU" in celula and "DI" in celula:
                return _limpar(celula)
    return ""


def extrair_projeto(caminho_pdf):
    """Lê o PDF e devolve um dicionário com as páginas e as E/S encontradas."""
    paginas = []
    entradas, saidas = [], []
    with pdfplumber.open(caminho_pdf) as pdf:
        for i, pagina in enumerate(pdf.pages):
            texto = pagina.extract_text(y_tolerance=1, x_tolerance=1.5) or ""
            tabelas = pagina.extract_tables()
            numero = i + 1
            for tabela in tabelas:
                for linha in tabela:
                    for celula in linha:
                        m = PAGINA.search(celula or "")
                        if m:
                            numero = int(m.group(1))
            canais_pagina = []
            cpu = ""
            for tabela in tabelas:
                canais = parse_tabela_io(tabela)
                if canais:
                    canais_pagina.extend(canais)
                    cpu = cpu or _cpu_da_tabela(tabela)
            for canal in canais_pagina:
                canal["pagina"] = numero
                canal["cpu"] = cpu
                canal["reserva"] = "Sim" if "reserva" in canal["descricao"].lower() else "Não"
                (entradas if canal["endereco"].startswith("DI") else saidas).append(canal)
            paginas.append({
                "indice": i + 1,
                "numero": numero,
                "texto": texto,
                "tem_io": bool(canais_pagina),
            })
    return {"paginas": paginas, "entradas": entradas, "saidas": saidas}


MAX_PAGINAS_IA = 40  # teto de páginas enviadas à IA por projeto, para proteger a cota


def paginas_para_ia(paginas, limite=None):
    """Escolhe as páginas que a IA deve ler: a capa e as que citam motores/segurança.

    Com `limite`, devolve no máximo essa quantidade (a capa sempre entra).
    """
    escolhidas = []
    for p in paginas:
        baixo = p["texto"].lower()
        if p["indice"] == 1 or (not p["tem_io"] and any(k in baixo for k in PALAVRAS_IA)):
            escolhidas.append(p)
    if limite is not None:
        escolhidas = escolhidas[:limite]
    return escolhidas
