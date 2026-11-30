let csrfSei = "";
let historicoChat = [];
let enviandoChat = false;
let exportandoWord = false;
let perfisPesquisa = [];
let ultimaRespostaMarkdown = "";

function escHtml(texto) {
  return String(texto ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function celulasMarkdown(linha) {
  const texto = String(linha || "").trim();
  if (!texto.startsWith("|")) return null;
  const partes = texto.split("|").slice(1, -1);
  if (partes.length < 2) return null;
  return partes.map((celula) => celula.trim());
}

function ehSeparadorTabela(celulas) {
  return celulas.every((celula) => /^:?-{3,}:?$/.test(celula.replace(/\s+/g, "")));
}

function formatarInline(texto) {
  return escHtml(texto)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
}

function formatarMarkdownLeve(texto) {
  const linhas = String(texto ?? "").replace(/\r\n/g, "\n").split("\n");
  const html = [];
  let i = 0;
  while (i < linhas.length) {
    const celulas = celulasMarkdown(linhas[i]);
    const proximas = i + 1 < linhas.length ? celulasMarkdown(linhas[i + 1]) : null;
    if (celulas && proximas && ehSeparadorTabela(proximas)) {
      const cabecalho = celulas;
      i += 2;
      const corpo = [];
      while (i < linhas.length) {
        const linhaCorpo = celulasMarkdown(linhas[i]);
        if (!linhaCorpo) break;
        if (ehSeparadorTabela(linhaCorpo)) {
          i += 1;
          continue;
        }
        corpo.push(linhaCorpo);
        i += 1;
      }
      html.push('<div class="chat-tabela-wrap"><table class="chat-tabela"><thead><tr>');
      cabecalho.forEach((celula) => {
        html.push(`<th>${formatarInline(celula)}</th>`);
      });
      html.push("</tr></thead><tbody>");
      corpo.forEach((linha) => {
        html.push("<tr>");
        cabecalho.forEach((_, idx) => {
          html.push(`<td>${formatarInline(linha[idx] || "")}</td>`);
        });
        html.push("</tr>");
      });
      html.push("</tbody></table></div>");
      continue;
    }
    if (!linhas[i].trim()) {
      html.push("<br>");
    } else {
      html.push(`${formatarInline(linhas[i])}<br>`);
    }
    i += 1;
  }
  return html.join("").replace(/(<br>)+$/g, "");
}

async function lerJson(resposta) {
  const tipo = resposta.headers.get("content-type") || "";
  if (!tipo.includes("application/json")) {
    throw new Error(`O servidor respondeu em formato inesperado (HTTP ${resposta.status}).`);
  }
  return resposta.json();
}

function mensagem(texto, tipo = "erro") {
  const el = document.getElementById("ps-chat-mensagem");
  if (!el) return;
  if (!texto) {
    el.textContent = "";
    el.className = "erro oculto";
    return;
  }
  el.textContent = texto;
  el.className = tipo === "ok" ? "ok" : (tipo === "aviso" ? "aviso" : "erro");
  el.classList.remove("oculto");
}

function scrollChat() {
  const host = document.getElementById("ps-chat-mensagens");
  if (host) host.scrollTop = host.scrollHeight;
}

function adicionarBolha(papel, html) {
  const host = document.getElementById("ps-chat-mensagens");
  if (!host) return;
  const bloco = document.createElement("div");
  bloco.className = `chat-bolha chat-papel-${papel === "usuario" ? "usuario" : "assistente"}`;
  bloco.innerHTML = html;
  host.appendChild(bloco);
  scrollChat();
}

function mostrarDigitando(ativo) {
  const existente = document.getElementById("ps-chat-digitando");
  if (existente) existente.remove();
  if (!ativo) return;
  const host = document.getElementById("ps-chat-mensagens");
  const el = document.createElement("div");
  el.id = "ps-chat-digitando";
  el.className = "chat-bolha chat-papel-assistente chat-digitando";
  el.textContent = "Consultando o agente de Pesquisa Salarial…";
  host.appendChild(el);
  scrollChat();
}

function atualizarBotaoExportar() {
  const botao = document.getElementById("ps-exportar-word");
  if (!botao) return;
  botao.disabled = exportandoWord || enviandoChat || !String(ultimaRespostaMarkdown || "").trim();
}

function desenharPerfis() {
  const lista = document.getElementById("ps-lista-perfis");
  const botao = document.getElementById("ps-pesquisar-perfis");
  if (!lista) return;
  if (!perfisPesquisa.length) {
    lista.innerHTML = '<p class="ajuda">Nenhum perfil na lista ainda. Adicione cargo e senioridade acima.</p>';
  } else {
    lista.innerHTML = perfisPesquisa.map((perfil, indice) => `
      <div class="ps-perfil-item">
        <span><strong>${escHtml(perfil.cargo)}</strong>${perfil.senioridade ? ` · ${escHtml(perfil.senioridade)}` : ""}</span>
        <button type="button" class="acao" data-remover-perfil="${indice}">Remover</button>
      </div>
    `).join("");
  }
  if (botao) botao.disabled = !perfisPesquisa.length || enviandoChat;
  atualizarBotaoExportar();
}

function montarMensagemPerfis() {
  const linhas = perfisPesquisa.map((perfil, indice) => {
    const senioridade = perfil.senioridade ? `, senioridade ${perfil.senioridade}` : "";
    return `${indice + 1}. ${perfil.cargo}${senioridade}`;
  });
  return [
    "Faça a pesquisa salarial consolidada para TODOS os perfis abaixo.",
    "Recorte: São Paulo / CLT (salário-base mensal bruto).",
    "Responda com UMA tabela Markdown contendo as colunas:",
    "Cargo | Senioridade | Faixa CLT (mín–máx) | Média | Fonte | Referência | Ano | Observação",
    "Inclua uma linha por perfil. Se algum não tiver dado, escreva “Dado não localizado em fontes primárias.” na faixa.",
    "",
    "Perfis:",
    ...linhas,
  ].join("\n");
}

function adicionarPerfil() {
  const cargoEl = document.getElementById("ps-perfil-cargo");
  const senioridadeEl = document.getElementById("ps-perfil-senioridade");
  const cargo = String(cargoEl?.value || "").trim();
  const senioridade = String(senioridadeEl?.value || "").trim();
  if (!cargo) {
    mensagem("Informe o cargo para incluir na lista.");
    cargoEl?.focus();
    return;
  }
  perfisPesquisa.push({ cargo, senioridade });
  if (cargoEl) cargoEl.value = "";
  if (senioridadeEl) senioridadeEl.value = "";
  mensagem("");
  desenharPerfis();
  cargoEl?.focus();
}

async function carregarSessao() {
  const resposta = await fetch("/api/sei/sessao");
  const corpo = await lerJson(resposta);
  if (!resposta.ok || !corpo.autenticado) {
    window.location.replace("/");
    return false;
  }
  csrfSei = corpo.csrf_token || "";
  const status = document.getElementById("sei-sessao-status");
  if (status) status.textContent = `Conectado ao SEI como ${corpo.usuario || "usuário"}`;
  return true;
}

async function enviarChat({ mensagemTexto = "", silencioso = false } = {}) {
  if (enviandoChat) return;
  const entrada = document.getElementById("ps-chat-entrada");
  const texto = String(mensagemTexto || entrada?.value || "").trim();
  if (!texto && !silencioso) return;

  if (texto) {
    adicionarBolha("usuario", formatarMarkdownLeve(texto));
    if (entrada && !mensagemTexto) entrada.value = "";
  }

  enviandoChat = true;
  const botao = document.getElementById("ps-chat-enviar");
  if (botao) botao.disabled = true;
  desenharPerfis();
  mostrarDigitando(true);
  mensagem("");
  try {
    const resposta = await fetch("/api/ia/pesquisa-salarial", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mensagem: silencioso ? "" : texto,
        historico: historicoChat,
      }),
    });
    const corpo = await lerJson(resposta);
    mostrarDigitando(false);
    if (!resposta.ok || !corpo.ok) {
      throw new Error(corpo.mensagem || "Não foi possível falar com o agente de Pesquisa Salarial.");
    }
    historicoChat = Array.isArray(corpo.historico) ? corpo.historico : historicoChat;
    const textoAssistente = String(corpo.mensagem || corpo.resposta || "");
    adicionarBolha("assistente", formatarMarkdownLeve(textoAssistente));
    if (!silencioso && textoAssistente.trim()) {
      ultimaRespostaMarkdown = textoAssistente;
    }
    const fonte = document.getElementById("ps-chat-fonte");
    if (fonte) fonte.textContent = corpo.fonte ? `Fonte: ${corpo.fonte}` : "";
  } catch (erro) {
    mostrarDigitando(false);
    mensagem(erro.message || "Falha na Pesquisa Salarial.");
  } finally {
    enviandoChat = false;
    if (botao) botao.disabled = false;
    desenharPerfis();
    document.getElementById("ps-chat-entrada")?.focus();
  }
}

async function exportarWord() {
  if (exportandoWord) return;
  if (!String(ultimaRespostaMarkdown || "").trim() && !historicoChat.length) {
    mensagem("Gere uma pesquisa antes de exportar para Word.");
    return;
  }
  exportandoWord = true;
  atualizarBotaoExportar();
  mensagem("Gerando Word…", "aviso");
  try {
    const resposta = await fetch("/api/ia/pesquisa-salarial/exportar-word", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        markdown: ultimaRespostaMarkdown,
        historico: historicoChat,
      }),
    });
    const tipo = resposta.headers.get("content-type") || "";
    if (!resposta.ok) {
      if (tipo.includes("application/json")) {
        const corpo = await resposta.json();
        throw new Error(corpo.mensagem || "Não foi possível exportar o Word.");
      }
      throw new Error(`Falha ao exportar Word (HTTP ${resposta.status}).`);
    }
    const blob = await resposta.blob();
    const disposition = resposta.headers.get("content-disposition") || "";
    const match = /filename\*?=(?:UTF-8''|")?([^\";]+)/i.exec(disposition);
    const nome = match ? decodeURIComponent(match[1].replace(/"/g, "")) : "Pesquisa_Salarial_IA.docx";
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = nome;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    mensagem("Word gerado com sucesso.", "ok");
  } catch (erro) {
    mensagem(erro.message || "Falha ao exportar Word.");
  } finally {
    exportandoWord = false;
    atualizarBotaoExportar();
  }
}

async function iniciarChat() {
  historicoChat = [];
  ultimaRespostaMarkdown = "";
  const host = document.getElementById("ps-chat-mensagens");
  if (host) host.innerHTML = "";
  atualizarBotaoExportar();
  await enviarChat({ silencioso: true });
}

document.getElementById("ps-chat-form")?.addEventListener("submit", (evento) => {
  evento.preventDefault();
  enviarChat();
});
document.getElementById("ps-chat-entrada")?.addEventListener("keydown", (evento) => {
  if (evento.key === "Enter" && !evento.shiftKey) {
    evento.preventDefault();
    enviarChat();
  }
});
document.getElementById("ps-chat-reiniciar")?.addEventListener("click", () => {
  perfisPesquisa = [];
  desenharPerfis();
  iniciarChat();
});
document.getElementById("ps-adicionar-perfil")?.addEventListener("click", adicionarPerfil);
document.getElementById("ps-perfil-cargo")?.addEventListener("keydown", (evento) => {
  if (evento.key === "Enter") {
    evento.preventDefault();
    adicionarPerfil();
  }
});
document.getElementById("ps-perfil-senioridade")?.addEventListener("keydown", (evento) => {
  if (evento.key === "Enter") {
    evento.preventDefault();
    adicionarPerfil();
  }
});
document.getElementById("ps-lista-perfis")?.addEventListener("click", (evento) => {
  const botao = evento.target.closest("[data-remover-perfil]");
  if (!botao) return;
  const indice = Number(botao.getAttribute("data-remover-perfil"));
  if (Number.isInteger(indice)) {
    perfisPesquisa.splice(indice, 1);
    desenharPerfis();
  }
});
document.getElementById("ps-pesquisar-perfis")?.addEventListener("click", () => {
  if (!perfisPesquisa.length) {
    mensagem("Inclua ao menos um perfil na lista.");
    return;
  }
  enviarChat({ mensagemTexto: montarMensagemPerfis() });
});
document.getElementById("ps-exportar-word")?.addEventListener("click", () => exportarWord());
document.getElementById("sei-logout")?.addEventListener("click", async () => {
  try {
    await fetch("/api/sei/logout", { method: "POST", headers: { "X-CSRF-Token": csrfSei } });
  } finally {
    window.location.replace("/");
  }
});

desenharPerfis();
carregarSessao().then((ok) => {
  if (ok) iniciarChat();
});
