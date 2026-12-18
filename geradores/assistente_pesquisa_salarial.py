# -*- coding: utf-8 -*-
"""Assistente conversacional de Pesquisa Salarial via Copilot Studio."""
from __future__ import annotations

import re

from geradores.copilot_ia import responder_copilot_pesquisa

SAUDACAO = (
    "Olá! Sou o assistente de **Pesquisa Salarial**.\n\n"
    "Você pode pesquisar **um ou vários perfis** na mesma consulta.\n\n"
    "Como usar:\n"
    "1. Monte a lista à esquerda/acima (cargo + senioridade) e clique em **Pesquisar perfis**, ou\n"
    "2. Digite livremente, listando vários cargos (ex.: Analista pleno; Arquiteto sênior; DevOps pleno).\n\n"
    "Recorte padrão: São Paulo / CLT. Eu devolvo uma tabela consolidada com faixa, média, fonte e observações.\n\n"
    "Dica: listas grandes (mais de 5 perfis) são processadas em lotes para evitar timeout do Copilot."
)

TAMANHO_LOTE = 5
TIMEOUT_LOTE = 150
TIMEOUT_SIMPLES = 120


def _texto(valor):
    return str(valor or "").strip()


def _extrair_perfis_numerados(mensagem):
    """Extrai linhas '1. Cargo...' da mensagem montada pela UI."""
    perfis = []
    for linha in str(mensagem or "").splitlines():
        match = re.match(r"^\s*\d+\.\s+(.+?)\s*$", linha)
        if not match:
            continue
        item = match.group(1).strip()
        if item:
            perfis.append(item)
    return perfis


def _contar_perfis_solicitados(mensagem):
    numerados = _extrair_perfis_numerados(mensagem)
    if numerados:
        return len(numerados), numerados
    # Heurística para texto livre: separadores comuns.
    bruto = _texto(mensagem)
    if not bruto:
        return 0, []
    partes = re.split(r"[;\n]+|(?:\s+e\s+)|(?:\s*,\s*)", bruto, flags=re.IGNORECASE)
    candidatos = [p.strip(" .-") for p in partes if len(p.strip(" .-")) >= 4]
    # Só trata como lista se houver vários candidatos curtos/médios.
    if len(candidatos) >= 6:
        return len(candidatos), candidatos
    return 1, []


def _montar_prompt(mensagem, historico, *, lote_info=""):
    partes = [
        "Você é o agente de Pesquisa Salarial do Athena/PRODESP.",
        "Responda em português do Brasil, de forma objetiva.",
        "Aceite e consolide VÁRIOS perfis/cargos na mesma resposta.",
        "Quando houver mais de um perfil, devolva UMA tabela Markdown com uma linha por perfil.",
        "Colunas preferenciais da tabela:",
        "Cargo | Senioridade | Faixa CLT (mín–máx) | Média | Fonte | Referência | Ano | Observação",
        "Use faixas em R$ (salário-base mensal bruto CLT), com recorte São Paulo quando possível.",
        "Fontes preferenciais: Robert Half, Michael Page, SINDPD-SP, LinkedIn, Glassdoor.",
        "Se não houver dado confiável para um perfil, escreva “Dado não localizado em fontes primárias.” na linha dele.",
        "Não invente valores. Não omita perfis pedidos pelo usuário.",
        "Responda só com a tabela Markdown (e no máximo 2 linhas de observação depois, se necessário).",
        "",
    ]
    if lote_info:
        partes.append(lote_info)
        partes.append("")
    if historico:
        partes.append("Histórico recente da conversa:")
        for item in historico[-4:]:
            if not isinstance(item, dict):
                continue
            papel = _texto(item.get("papel") or item.get("role")).lower()
            texto = _texto(item.get("texto") or item.get("content") or item.get("mensagem"))
            if not texto:
                continue
            # Evita inflar o prompt em pesquisas grandes.
            if len(texto) > 1200:
                texto = texto[:1200] + "…"
            rotulo = "Usuário" if papel in {"usuario", "user", "human"} else "Assistente"
            partes.append(f"{rotulo}: {texto}")
        partes.append("")
    partes.append(f"Usuário: {mensagem}")
    partes.append("Assistente:")
    return "\n".join(partes)


def _celulas_md(linha):
    texto = str(linha or "").strip()
    if not texto.startswith("|"):
        return None
    partes = [p.strip() for p in texto.strip("|").split("|")]
    if len(partes) < 2:
        return None
    return partes


def _eh_separador(celulas):
    return all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "") or "") for c in celulas)


def _extrair_tabela_markdown(texto):
    linhas = str(texto or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(linhas):
        cab = _celulas_md(linhas[i])
        sep = _celulas_md(linhas[i + 1]) if i + 1 < len(linhas) else None
        if cab and sep and _eh_separador(sep):
            corpo = []
            i += 2
            while i < len(linhas):
                row = _celulas_md(linhas[i])
                if not row:
                    break
                if _eh_separador(row):
                    i += 1
                    continue
                corpo.append(row)
                i += 1
            return cab, corpo
        i += 1
    return None, []


def _montar_tabela(cabecalho, linhas):
    if not cabecalho:
        cabecalho = [
            "Cargo",
            "Senioridade",
            "Faixa CLT (mín–máx)",
            "Média",
            "Fonte",
            "Referência",
            "Ano",
            "Observação",
        ]
    sep = ["---"] * len(cabecalho)
    out = [
        "| " + " | ".join(cabecalho) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for row in linhas:
        preenchida = [(row[idx] if idx < len(row) else "") for idx in range(len(cabecalho))]
        out.append("| " + " | ".join(preenchida) + " |")
    return "\n".join(out)


def _mesclar_respostas_lotes(respostas):
    cabecalho = None
    linhas = []
    extras = []
    for texto in respostas:
        cab, corpo = _extrair_tabela_markdown(texto)
        if cab and corpo:
            if cabecalho is None:
                cabecalho = cab
            for row in corpo:
                if len(row) < len(cabecalho):
                    row = row + [""] * (len(cabecalho) - len(row))
                linhas.append(row[: len(cabecalho)])
        else:
            limpo = _texto(texto)
            if limpo:
                extras.append(limpo)
    if not linhas:
        return "\n\n".join(extras) if extras else "Não foi possível consolidar a pesquisa salarial."
    tabela = _montar_tabela(cabecalho, linhas)
    if extras:
        return tabela + "\n\n" + "\n\n".join(extras[:2])
    return tabela


def _prompt_lote(perfis, indice_lote, total_lotes):
    linhas = [f"{i}. {perfil}" for i, perfil in enumerate(perfis, start=1)]
    return "\n".join(
        [
            "Faça a pesquisa salarial consolidada para TODOS os perfis abaixo.",
            "Recorte: São Paulo / CLT (salário-base mensal bruto).",
            "Responda com UMA tabela Markdown contendo as colunas:",
            "Cargo | Senioridade | Faixa CLT (mín–máx) | Média | Fonte | Referência | Ano | Observação",
            "Inclua uma linha por perfil. Se algum não tiver dado, escreva "
            "“Dado não localizado em fontes primárias.” na faixa.",
            f"Este é o lote {indice_lote} de {total_lotes}. Responda apenas este lote.",
            "",
            "Perfis:",
            *linhas,
        ]
    )


def conversar(mensagem="", historico=None):
    """Processa um turno do chat de Pesquisa Salarial."""
    mensagem = _texto(mensagem)
    historico = historico if isinstance(historico, list) else []

    if not mensagem:
        return {
            "ok": True,
            "mensagem": SAUDACAO,
            "fonte": "Athena",
            "historico": historico,
        }

    qtd, perfis = _contar_perfis_solicitados(mensagem)
    fonte = "Copilot Studio"

    if qtd >= TAMANHO_LOTE + 1 and perfis:
        lotes = [
            perfis[i : i + TAMANHO_LOTE]
            for i in range(0, len(perfis), TAMANHO_LOTE)
        ]
        respostas = []
        fontes = []
        erros = []
        for indice, lote in enumerate(lotes, start=1):
            prompt = _montar_prompt(
                _prompt_lote(lote, indice, len(lotes)),
                [],
                lote_info=(
                    f"Processe somente o lote {indice}/{len(lotes)} "
                    f"({len(lote)} perfis). Não peça confirmação."
                ),
            )
            try:
                texto, fonte_lote = responder_copilot_pesquisa(
                    prompt,
                    timeout=TIMEOUT_LOTE,
                )
                respostas.append(texto)
                fontes.append(fonte_lote)
            except Exception as erro:
                erros.append(f"Lote {indice}/{len(lotes)}: {erro}")
        if not respostas:
            raise RuntimeError(
                "O agente do Copilot Studio não respondeu a tempo nos lotes da pesquisa. "
                + (" | ".join(erros[:3]) if erros else "")
            )
        resposta = _mesclar_respostas_lotes(respostas)
        if erros:
            resposta += (
                "\n\n_Observação:_ alguns lotes falharam e foram omitidos: "
                + "; ".join(erros[:3])
            )
        fonte = fontes[0] if fontes else fonte
        if len(lotes) > 1:
            fonte = f"{fonte} · {len(respostas)}/{len(lotes)} lotes"
    else:
        prompt = _montar_prompt(mensagem, historico)
        timeout = TIMEOUT_LOTE if qtd >= 4 else TIMEOUT_SIMPLES
        resposta, fonte = responder_copilot_pesquisa(prompt, timeout=timeout)

    novo_historico = list(historico)
    novo_historico.append({"papel": "usuario", "texto": mensagem})
    novo_historico.append({"papel": "assistente", "texto": resposta})
    return {
        "ok": True,
        "mensagem": resposta,
        "resposta": resposta,
        "fonte": fonte,
        "historico": novo_historico[-16:],
        "lotes": qtd if qtd >= TAMANHO_LOTE + 1 else 1,
    }
