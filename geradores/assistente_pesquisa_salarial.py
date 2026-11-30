# -*- coding: utf-8 -*-
"""Assistente conversacional de Pesquisa Salarial via Copilot Studio."""
from __future__ import annotations

from geradores.copilot_ia import responder_copilot_pesquisa

SAUDACAO = (
    "Olá! Sou o assistente de **Pesquisa Salarial**.\n\n"
    "Informe o cargo, a senioridade (se houver) e o recorte desejado "
    "(ex.: São Paulo / CLT). Eu consulto o agente especializado e devolvo "
    "faixas, fonte e observações."
)


def _texto(valor):
    return str(valor or "").strip()


def _montar_prompt(mensagem, historico):
    partes = [
        "Você é o agente de Pesquisa Salarial do GCPD/PRODESP.",
        "Responda em português do Brasil, de forma objetiva.",
        "Quando possível, informe faixa salarial CLT em R$, média, fonte e recorte geográfico.",
        "Se não houver dado confiável, diga explicitamente que o dado não foi localizado.",
        "",
    ]
    if historico:
        partes.append("Histórico recente da conversa:")
        for item in historico[-8:]:
            if not isinstance(item, dict):
                continue
            papel = _texto(item.get("papel") or item.get("role")).lower()
            texto = _texto(item.get("texto") or item.get("content") or item.get("mensagem"))
            if not texto:
                continue
            rotulo = "Usuário" if papel in {"usuario", "user", "human"} else "Assistente"
            partes.append(f"{rotulo}: {texto}")
        partes.append("")
    partes.append(f"Usuário: {mensagem}")
    partes.append("Assistente:")
    return "\n".join(partes)


def conversar(mensagem="", historico=None):
    """Processa um turno do chat de Pesquisa Salarial."""
    mensagem = _texto(mensagem)
    historico = historico if isinstance(historico, list) else []

    if not mensagem:
        return {
            "ok": True,
            "mensagem": SAUDACAO,
            "fonte": "GCPD",
            "historico": historico,
        }

    prompt = _montar_prompt(mensagem, historico)
    resposta, fonte = responder_copilot_pesquisa(prompt, timeout=60)
    novo_historico = list(historico)
    novo_historico.append({"papel": "usuario", "texto": mensagem})
    novo_historico.append({"papel": "assistente", "texto": resposta})
    return {
        "ok": True,
        "mensagem": resposta,
        "resposta": resposta,
        "fonte": fonte,
        "historico": novo_historico[-16:],
    }
