# Proposta — Leitor de Projeto Elétrico com IA

**Disciplina:** Projetos de Inovação com IA — IFSC Chapecó
**Equipe:** _(preencher)_

## A dor real

Chapecó e a região concentram agroindústrias e empresas de automação e montagem de painéis. Em cada obra ou manutenção, alguém precisa abrir o projeto elétrico (dezenas de páginas em PDF) e **copiar à mão** a lista de motores, entradas e saídas da CPU e dispositivos de segurança para planilhas de orçamento, programação do CLP, comissionamento e inspeção de segurança. É um trabalho repetitivo, demorado e sujeito a erro de digitação.

> _Complete com um caso real: quem passa por isso (empresa, função), quanto tempo leva hoje e onde o erro já causou retrabalho._

## A solução (MVP)

Uma aplicação web onde o usuário envia o PDF do projeto e recebe, em segundos, um Excel organizado em abas: **Motores** (potência, corrente, inversor e modelo), **Entradas**, **Saídas** e **Segurança**. Antes de baixar, o usuário confere e corrige os dados na própria tela.

## Papel da IA

- **Entradas e saídas:** leitura por regra das tabelas da CPU (sem IA), para garantir endereços exatos.
- **Motores e segurança:** a IA (Claude) interpreta o texto das páginas, junta motor + inversor + proteção pelas tags e classifica os dispositivos de segurança. Devolve JSON estruturado e usa `null` quando a informação não existe (não inventa valores).
- Sem IA seria preciso um conjunto de regras para cada fabricante e cada estilo de projeto; com ela, a mesma ferramenta lê projetos diferentes.

## Arquitetura

PDF → API Flask (Python) → `pdfplumber` extrai texto e tabelas → regras (E/S) + IA (motores/segurança) → JSON → front-end HTML/JS (`fetch`) → conferência → `openpyxl` gera o Excel.

## Público-alvo e impacto

Projetistas, técnicos de automação, equipes de comissionamento e manutenção e empresas de painéis da região. Reduz horas de digitação por projeto e dá uma lista padronizada para conferência.

## Riscos e como tratamos

| Risco | Tratamento |
|---|---|
| PDF escaneado (sem texto) | MVP atende só PDFs com texto selecionável; informado na tela |
| IA errar um valor | tela de conferência editável antes do Excel; `null` em vez de chute |
| Confidencialidade do projeto | PDFs não são versionados; usar projetos autorizados na demonstração |

## Cronograma

Segue o cronograma sugerido: proposta (S1), wireframe e escolha da IA (S2), API (S3), front-end (S4), integração da IA e testes (S5), pitch (S6).
