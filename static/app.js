// Front-end: envia o PDF para a API, mostra os dados para conferência e baixa o Excel.

const COLUNAS = {
  motores: [
    ["tag", "Tag"], ["descricao", "Descrição"], ["fabricante", "Fabricante"], ["modelo", "Modelo"],
    ["potencia_kw", "Potência (kW)"], ["tensao_v", "Tensão (V)"], ["rpm", "RPM"],
    ["corrente_a", "Corrente (A)"], ["inversor_tag", "Inversor (tag)"],
    ["inversor_modelo", "Inversor (modelo)"], ["inversor_codigo", "Inversor (código)"],
    ["inversor_potencia_kw", "Inversor (kW)"], ["inversor_corrente_a", "Inversor (A)"],
    ["protecao_tag", "Proteção (tag)"], ["protecao_modelo", "Proteção (modelo)"], ["pagina", "Página"],
  ],
  entradas: [
    ["endereco", "Endereço"], ["terminal_cpu", "Terminal CPU"], ["descricao", "Descrição"],
    ["reserva", "Reserva?"], ["cpu", "CPU"], ["pagina", "Página"],
  ],
  saidas: [
    ["endereco", "Endereço"], ["terminal_cpu", "Terminal CPU"], ["descricao", "Descrição"],
    ["reserva", "Reserva?"], ["cpu", "CPU"], ["pagina", "Página"],
  ],
  seguranca: [
    ["tag", "Tag"], ["tipo", "Tipo"], ["descricao", "Descrição"], ["fabricante", "Fabricante"],
    ["modelo", "Modelo"], ["pagina", "Página"],
  ],
};
const TITULOS = { motores: "Motores", entradas: "Entradas", saidas: "Saídas", seguranca: "Segurança" };
const NUMERICOS = new Set([
  "potencia_kw", "tensao_v", "rpm", "corrente_a", "inversor_potencia_kw", "inversor_corrente_a", "pagina",
]);

let dados = null;

// Navegação por abas: Analisar, Resultado, IA e Como funciona.
function irPara(vista) {
  document.querySelectorAll("#nav button").forEach((b) =>
    b.setAttribute("aria-selected", String(b.dataset.vista === vista)));
  document.querySelectorAll(".vista").forEach((s) => { s.hidden = s.id !== `v-${vista}`; });
  window.scrollTo(0, 0);
}
function liberarResultado(sim) {
  document.querySelector('#nav button[data-vista="resultado"]').disabled = !sim;
}
let abaAtiva = "motores";

const $ = (id) => document.getElementById(id);

function mostrarStatus(texto, erro = false) {
  const el = $("status");
  el.textContent = texto;
  el.className = erro ? "erro" : "";
}

function lerTabelaAtual() {
  // Copia o que está na tela (com as correções do usuário) de volta para `dados`.
  const linhas = [...document.querySelectorAll("#tabela-area tbody tr")];
  if (!dados || linhas.length === 0) return;
  dados[abaAtiva] = linhas.map((tr) => {
    const item = {};
    tr.querySelectorAll("td").forEach((td) => {
      const chave = td.dataset.chave;
      let valor = td.textContent.trim();
      if (NUMERICOS.has(chave)) {
        const n = Number(valor.replace(",", "."));
        valor = valor === "" || Number.isNaN(n) ? null : n;
      } else if (valor === "") {
        valor = null;
      }
      item[chave] = valor;
    });
    return item;
  });
}

function desenharResumo() {
  const p = dados.projeto || {};
  const itens = [
    [dados.motores.length, "motores"],
    [dados.entradas.length, "entradas"],
    [dados.saidas.length, "saídas"],
    [dados.seguranca.length, "equipamentos de segurança"],
  ];
  const info = [p.cliente, p.projeto, p.tag_painel].filter(Boolean).join(" · ");
  const aviso = dados.paginas_ignoradas
    ? `<div class="faixa-aviso">Para proteger a cota da IA, ${dados.paginas_ignoradas} página(s) relevante(s) ` +
      "não foram lidas. Motores ou equipamentos de segurança dessas páginas podem faltar.</div>"
    : "";
  $("resumo").innerHTML = aviso + `<div class="titulo">${escapar(info || dados.arquivo)}</div>` +
    itens.map(([n, r]) => `<div class="num"><strong>${n}</strong><span>${r}</span></div>`).join("");
}

function desenharConsumo() {
  const c = dados && dados.consumo;
  if (!c) {
    $("consumo").innerHTML = '<p class="vazio-ia">Analise um projeto para ver aqui qual IA foi usada, quantos pedidos foram feitos, o tempo e os tokens gastos.</p>';
    return;
  }
  const nome = c.provedor === "gemini" ? "Google Gemini" : "Anthropic Claude";
  const n = (v) => Number(v || 0).toLocaleString("pt-BR");
  const itens = [
    [c.pedidos, "pedidos à IA"],
    [c.falhas, "pedidos que falharam"],
    [n(c.tokens_entrada), "tokens enviados"],
    [n(c.tokens_saida), "tokens recebidos"],
    [`${String(c.segundos).replace(".", ",")} s`, "tempo total"],
    [`${c.paginas} em ${c.lotes}`, "páginas / lotes"],
  ];
  const modelos = Object.entries(c.modelos_usados || {})
    .map(([m, q]) => `<code>${escapar(m)}</code> (${q})`).join(", ");
  const troca = c.trocas_de_modelo
    ? `O modelo principal ficou indisponível ${c.trocas_de_modelo} vez(es) e o programa usou um de reserva.` : "";
  $("consumo").innerHTML =
    `<p class="ia-nome">Conectado a <strong>${escapar(nome)}</strong></p>` +
    `<div class="ia-grade">` + itens.map(([v, r]) => `<div><strong>${v}</strong><span>${r}</span></div>`).join("") + `</div>` +
    `<div class="ia-modelos">Modelos usados: ${modelos || "nenhum"}` +
    `<p class="ia-nota">Os números vêm da resposta do próprio provedor, não são estimativas. ${troca}</p></div>`;
}

function desenharAbas() {
  $("abas").innerHTML = "";
  Object.keys(COLUNAS).forEach((chave) => {
    const b = document.createElement("button");
    b.type = "button";
    b.innerHTML = `<i style="background:var(--${chave})"></i>${TITULOS[chave]} <small>${dados[chave].length}</small>`;
    b.className = chave === abaAtiva ? "ativa" : "";
    b.addEventListener("click", () => {
      lerTabelaAtual();
      abaAtiva = chave;
      desenharAbas();
      desenharTabela();
    });
    $("abas").appendChild(b);
  });
}

function desenharTabela() {
  const colunas = COLUNAS[abaAtiva];
  const linhas = dados[abaAtiva];
  if (linhas.length === 0) {
    $("tabela-area").innerHTML = `<p class="vazio">Nada encontrado nesta categoria.</p>`;
    return;
  }
  const cabecalho = colunas.map(([, titulo]) => `<th>${titulo}</th>`).join("");
  const corpo = linhas.map((linha) =>
    "<tr>" + colunas.map(([chave]) =>
      `<td contenteditable="true" data-chave="${chave}">${escapar(linha[chave] ?? "")}</td>`).join("") + "</tr>"
  ).join("");
  $("tabela-area").innerHTML = `<table><thead><tr>${cabecalho}</tr></thead><tbody>${corpo}</tbody></table>`;
}

function escapar(valor) {
  return String(valor).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

async function lerJson(resposta) {
  // Lê a resposta da API. Se vier outra coisa (ex.: página HTML de erro), mostra um aviso útil.
  const texto = await resposta.text();
  let json = null;
  try {
    json = JSON.parse(texto);
  } catch (e) {
    throw new Error(
      `O servidor respondeu algo inesperado (HTTP ${resposta.status}). ` +
      "Confira se a página foi aberta em http://127.0.0.1:5000 e veja o erro no terminal do servidor."
    );
  }
  if (!resposta.ok) throw new Error(json.erro || `Erro ${resposta.status}.`);
  return json;
}

async function enviarPdf(evento) {
  evento.preventDefault();
  const arquivo = $("arquivo").files[0];
  if (!arquivo) return;
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);

  $("btn-analisar").disabled = true;
  liberarResultado(false);
  mostrarStatus("Lendo o projeto e consultando a IA… isso pode levar alguns segundos.");
  try {
    const resposta = await fetch("/api/projetos", { method: "POST", body: corpo });
    const json = await lerJson(resposta);
    dados = json;
    abaAtiva = "motores";
    desenharResumo();
    desenharConsumo();
    desenharAbas();
    desenharTabela();
    liberarResultado(true);
    irPara("resultado");
    mostrarStatus("");
  } catch (e) {
    mostrarStatus(e.message, true);
  } finally {
    $("btn-analisar").disabled = false;
  }
}

async function baixarExcel() {
  lerTabelaAtual();
  $("btn-excel").disabled = true;
  try {
    const salvar = await fetch(`/api/projetos/${dados.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(dados),
    });
    if (!salvar.ok) throw new Error("Não consegui salvar as correções.");
    window.location.href = `/api/projetos/${dados.id}/excel`;
  } catch (e) {
    mostrarStatus(e.message, true);
  } finally {
    $("btn-excel").disabled = false;
  }
}

document.querySelectorAll("#nav button").forEach((b) => b.addEventListener("click", () => irPara(b.dataset.vista)));
desenharConsumo();
$("arquivo").addEventListener("change", () => {
  const f = $("arquivo").files[0];
  $("nome-arquivo").textContent = f ? f.name : "Escolher PDF do projeto";
});
$("form-envio").addEventListener("submit", enviarPdf);
$("btn-excel").addEventListener("click", baixarExcel);
