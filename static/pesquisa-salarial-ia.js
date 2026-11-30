let csrfSei = "";
let historicoChat = [];
let enviandoChat = false;

function escHtml(texto) {
  return String(texto ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatarMarkdownLeve(texto) {
  return escHtml(texto)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br>");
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
    if (entrada) entrada.value = "";
  }

  enviandoChat = true;
  const botao = document.getElementById("ps-chat-enviar");
  if (botao) botao.disabled = true;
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
    adicionarBolha("assistente", formatarMarkdownLeve(corpo.mensagem || corpo.resposta || ""));
    const fonte = document.getElementById("ps-chat-fonte");
    if (fonte) fonte.textContent = corpo.fonte ? `Fonte: ${corpo.fonte}` : "";
  } catch (erro) {
    mostrarDigitando(false);
    mensagem(erro.message || "Falha na Pesquisa Salarial.");
  } finally {
    enviandoChat = false;
    if (botao) botao.disabled = false;
    document.getElementById("ps-chat-entrada")?.focus();
  }
}

async function iniciarChat() {
  historicoChat = [];
  const host = document.getElementById("ps-chat-mensagens");
  if (host) host.innerHTML = "";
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
document.getElementById("ps-chat-reiniciar")?.addEventListener("click", () => iniciarChat());
document.getElementById("sei-logout")?.addEventListener("click", async () => {
  try {
    await fetch("/api/sei/logout", { method: "POST", headers: { "X-CSRF-Token": csrfSei } });
  } finally {
    window.location.replace("/");
  }
});

carregarSessao().then((ok) => {
  if (ok) iniciarChat();
});
