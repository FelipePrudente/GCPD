# -*- coding: utf-8 -*-
"""Assistente conversacional de Pesquisa Salarial via Copilot Studio."""
from __future__ import annotations

from geradores.copilot_ia import responder_copilot_pesquisa

SAUDACAO = (
    "Olá! Sou o assistente de **Pesquisa Salarial**.\n\n"
    "Você pode pesquisar **um ou vários perfis** na mesma consulta.\n\n"
    "Como usar:\n"
    "1. Monte a lista à esquerda/acima (cargo + senioridade) e clique em **Pesquisar perfis**, ou\n"
    "2. Digite livremente, listando vários cargos (ex.: Analista pleno; Arquiteto sênior; DevOps pleno).\n\n"
    "Recorte padrão: São Paulo / CLT. Eu devolvo uma tabela consolidada com faixa, média, fonte e observações."
)


def _texto(valor):
    return str(valor or "").strip()


def _montar_prompt(mensagem, historico):
    partes = [
        "Você é o agente de Pesquisa Salarial do GCPD/PRODESP.",
        "Responda em português do Brasil, de forma objetiva.",
        "Aceite e consolide VÁRIOS perfis/cargos na mesma resposta.",
        "Quando houver mais de um perfil, devolva UMA tabela Markdown com uma linha por perfil.",
        "Colunas preferenciais da tabela:",
        "Cargo | Senioridade | Faixa CLT (mín–máx) | Média | Fonte | Referência | Ano | Observação",
        "Use faixas em R$ (salário-base mensal bruto CLT), com recorte São Paulo quando possível.",
        "Fontes preferenciais: Robert Half, Michael Page, SINDPD-SP, LinkedIn, Glassdoor.",
        "Se não houver dado confiável para um perfil, escreva “Dado não localizado em fontes primárias.” na linha dele.",
        "Não invente valores. Não omita perfis pedidos pelo usuário.",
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
    resposta, fonte = responder_copilot_pesquisa(prompt, timeout=90)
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
