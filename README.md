# Leitor de Projeto Elétrico

Aplicação web que lê o PDF de um projeto elétrico (exportado de EPLAN ou similar) e gera um Excel organizado, com uma aba para cada categoria:

| Aba | Conteúdo |
|---|---|
| Motores | tag, modelo, potência, tensão, RPM, corrente, inversor (tag, modelo, kW, A) e proteção |
| Entradas | endereço da CPU (ex.: DI a 0.0), terminal, descrição, se é reserva |
| Saídas | endereço (ex.: DQ a.0), terminal, descrição, se é reserva |
| Segurança | botões de emergência, chaves life line, relés de segurança etc. |

Projeto da disciplina **Projetos de Inovação com IA** (IFSC Chapecó).

## Como rodar (5 passos)

1. Clone o repositório e entre na pasta: `git clone <url-do-repositorio> && cd leitor-projeto-eletrico`
2. Crie o ambiente virtual: `python -m venv .venv` e ative (`source .venv/bin/activate` no Linux/macOS ou `.venv\Scripts\activate` no Windows)
3. Instale as dependências: `pip install -r requirements.txt`
4. Copie `.env.example` para `.env` e coloque sua chave gratuita do Gemini (aistudio.google.com) em `GEMINI_API_KEY`
5. Inicie: `python backend/app.py` e abra <http://127.0.0.1:5000>

Depois é só enviar o PDF, conferir as tabelas (as células são editáveis) e clicar em **Baixar Excel**.

## Como funciona

```
PDF ──► extrator.py ──► entradas e saídas (regra sobre as tabelas da CPU)
         │
         └─► páginas com motores/segurança ──► ia.py (Gemini/Claude) ──► JSON
                                                       │
Front-end (fetch) ◄── API Flask (JSON) ◄───────────────┘
        │
        └─► Baixar Excel ──► planilha.py (openpyxl)
```

- **Entradas e saídas** são lidas por regra, direto das tabelas do PDF. Não passam pela IA, então não há risco de a IA errar um endereço.
- **Motores e segurança** vêm da IA (Gemini, com opção de usar o Claude pela variável `PROVEDOR_IA`), que junta as informações espalhadas pelas páginas (motor, inversor, proteção) usando as tags dos equipamentos.
- A IA devolve `null` quando uma informação não aparece, e a tela de conferência permite corrigir qualquer valor antes de gerar o Excel.

## API

| Método | Rota | O que faz |
|---|---|---|
| POST | `/api/projetos` | recebe o PDF (campo `arquivo`) e devolve o JSON extraído |
| GET | `/api/projetos/<id>` | devolve os dados salvos |
| PUT | `/api/projetos/<id>` | salva as correções feitas na tela |
| GET | `/api/projetos/<id>/excel` | baixa o `.xlsx` |

## Testes

```
python -m unittest discover -s tests -v
```

## Limitações

- Na camada gratuita do Gemini, o Google pode usar os dados enviados para melhorar seus produtos: use projetos sem informação sensível ou autorizados.
- Funciona com PDFs que têm texto selecionável (não com desenhos escaneados).
- O padrão de tabelas de E/S foi validado com projetos Siemens S7-1200; outros CLPs podem exigir ajuste em `backend/extrator.py`.
- Os PDFs de clientes não são versionados (`.gitignore`): projetos elétricos são propriedade das empresas.

## Equipe

Preencha com os integrantes e o que cada um desenvolveu.
