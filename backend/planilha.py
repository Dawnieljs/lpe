"""Geração do Excel com uma aba por categoria."""
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ABAS = {
    "Motores": [
        ("tag", "Tag"), ("descricao", "Descrição"), ("fabricante", "Fabricante"), ("modelo", "Modelo"),
        ("potencia_kw", "Potência (kW)"), ("tensao_v", "Tensão (V)"), ("rpm", "RPM"),
        ("corrente_a", "Corrente (A)"), ("inversor_tag", "Inversor (tag)"),
        ("inversor_modelo", "Inversor (modelo)"), ("inversor_codigo", "Inversor (código)"),
        ("inversor_potencia_kw", "Inversor (kW)"), ("inversor_corrente_a", "Inversor (A)"),
        ("protecao_tag", "Proteção (tag)"), ("protecao_modelo", "Proteção (modelo)"),
        ("pagina", "Página"),
    ],
    "Entradas": [
        ("endereco", "Endereço"), ("terminal_cpu", "Terminal CPU"), ("descricao", "Descrição"),
        ("reserva", "Reserva?"), ("cpu", "CPU"), ("pagina", "Página"),
    ],
    "Saídas": [
        ("endereco", "Endereço"), ("terminal_cpu", "Terminal CPU"), ("descricao", "Descrição"),
        ("reserva", "Reserva?"), ("cpu", "CPU"), ("pagina", "Página"),
    ],
    "Segurança": [
        ("tag", "Tag"), ("tipo", "Tipo"), ("descricao", "Descrição"), ("fabricante", "Fabricante"),
        ("modelo", "Modelo"), ("pagina", "Página"),
    ],
}
CHAVES = {"Motores": "motores", "Entradas": "entradas", "Saídas": "saidas", "Segurança": "seguranca"}

COR_CABECALHO = PatternFill("solid", fgColor="1F4E78")
COR_ZEBRA = PatternFill("solid", fgColor="EAF1F8")


def _aba(wb, nome, linhas):
    ws = wb.create_sheet(nome)
    colunas = ABAS[nome]
    ws.append([titulo for _, titulo in colunas])
    for celula in ws[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = COR_CABECALHO
        celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, linha in enumerate(linhas, start=2):
        ws.append([linha.get(chave) for chave, _ in colunas])
        if i % 2 == 1:
            for celula in ws[i]:
                celula.fill = COR_ZEBRA
    for j, (chave, titulo) in enumerate(colunas, start=1):
        maior = max([len(titulo)] + [len(str(l.get(chave) or "")) for l in linhas])
        ws.column_dimensions[get_column_letter(j)].width = min(maior + 3, 60)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 30


def gerar_excel(dados, caminho):
    """Cria o .xlsx com as abas Resumo, Motores, Entradas, Saídas e Segurança."""
    wb = Workbook()
    resumo = wb.active
    resumo.title = "Resumo"
    projeto = dados.get("projeto") or {}
    linhas_resumo = [
        ("Cliente", projeto.get("cliente")), ("Projeto", projeto.get("projeto")),
        ("Aplicação", projeto.get("aplicacao")), ("Tag do painel", projeto.get("tag_painel")),
        ("Motores", len(dados.get("motores", []))), ("Entradas", len(dados.get("entradas", []))),
        ("Saídas", len(dados.get("saidas", []))),
        ("Dispositivos de segurança", len(dados.get("seguranca", []))),
    ]
    for rotulo, valor in linhas_resumo:
        resumo.append([rotulo, valor])
        resumo.cell(row=resumo.max_row, column=1).font = Font(bold=True)
    resumo.column_dimensions["A"].width = 28
    resumo.column_dimensions["B"].width = 60
    for nome, chave in CHAVES.items():
        _aba(wb, nome, dados.get(chave, []))
    wb.save(caminho)
    return caminho
