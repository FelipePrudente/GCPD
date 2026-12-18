# -*- coding: utf-8 -*-
"""Exporta a resposta da Pesquisa Salarial (Markdown) para Word preservando tabelas."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from geradores.comum import (
    aplicar_arial,
    cabecalho_institucional,
    novo_documento,
    paragrafo,
    subtitulo,
    tabela,
    titulo,
)

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "saida"


def _texto(valor):
    return str(valor or "").strip()


def _celulas_markdown(linha):
    texto = _texto(linha)
    if not texto.startswith("|"):
        return None
    partes = [p.strip() for p in texto.split("|")[1:-1]]
    if len(partes) < 2:
        return None
    return partes


def _eh_separador(celulas):
    return all(re.fullmatch(r":?-{3,}:?", (c or "").replace(" ", "") or "") for c in celulas)


def _adicionar_runs_formatados(paragrafo_doc, texto):
    """Interpreta **negrito** simples em runs do python-docx."""
    bruto = str(texto or "")
    if not bruto:
        return
    partes = re.split(r"(\*\*.+?\*\*)", bruto)
    for parte in partes:
        if not parte:
            continue
        if parte.startswith("**") and parte.endswith("**") and len(parte) >= 4:
            run = paragrafo_doc.add_run(parte[2:-2])
            aplicar_arial(run, 10, negrito=True)
        else:
            run = paragrafo_doc.add_run(parte)
            aplicar_arial(run, 10, negrito=False)


def _paragrafo_markdown(doc, texto):
    texto = _texto(texto)
    if not texto:
        return None
    # Título curto em negrito total
    if texto.startswith("### "):
        return subtitulo(doc, texto[4:].strip())
    if texto.startswith("## ") or texto.startswith("# "):
        return titulo(doc, texto.lstrip("# ").strip())
    if re.fullmatch(r"\*\*[^*].+[^*]\*\*", texto):
        return subtitulo(doc, texto[2:-2].strip())

    bloco = doc.add_paragraph()
    bloco.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    bloco.paragraph_format.space_before = Pt(2)
    bloco.paragraph_format.space_after = Pt(6)
    bloco.paragraph_format.line_spacing = 1.08
    _adicionar_runs_formatados(bloco, texto)
    return bloco


def _markdown_para_doc(doc, markdown):
    linhas = str(markdown or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(linhas):
        celulas = _celulas_markdown(linhas[i])
        proximas = _celulas_markdown(linhas[i + 1]) if i + 1 < len(linhas) else None
        if celulas and proximas and _eh_separador(proximas):
            cabecalho = celulas
            i += 2
            corpo = []
            while i < len(linhas):
                linha_corpo = _celulas_markdown(linhas[i])
                if not linha_corpo:
                    break
                if _eh_separador(linha_corpo):
                    i += 1
                    continue
                # Alinha colunas ao cabeçalho
                ajustada = [(linha_corpo[j] if j < len(linha_corpo) else "") for j in range(len(cabecalho))]
                corpo.append(ajustada)
                i += 1
            if cabecalho:
                tabela(doc, cabecalho, corpo or [["—"] * len(cabecalho)])
            continue

        texto = linhas[i].rstrip()
        if not texto.strip():
            i += 1
            continue
        # Lista simples
        if re.match(r"^[-*•]\s+", texto):
            _paragrafo_markdown(doc, "• " + re.sub(r"^[-*•]\s+", "", texto))
        elif re.match(r"^\d+[.)]\s+", texto):
            _paragrafo_markdown(doc, texto)
        else:
            _paragrafo_markdown(doc, texto)
        i += 1


def _escolher_conteudo(markdown=None, historico=None):
    texto = _texto(markdown)
    if texto:
        return texto
    if isinstance(historico, list):
        # Prefere a última resposta do assistente que tenha tabela; senão a última resposta.
        candidatas = []
        for item in historico:
            if not isinstance(item, dict):
                continue
            papel = _texto(item.get("papel") or item.get("role")).lower()
            if papel not in {"assistente", "assistant", "bot"}:
                continue
            corpo = _texto(item.get("texto") or item.get("content") or item.get("mensagem"))
            if corpo:
                candidatas.append(corpo)
        for corpo in reversed(candidatas):
            if "|" in corpo and "\n" in corpo:
                return corpo
        if candidatas:
            return candidatas[-1]
    raise ValueError("Não há conteúdo de Pesquisa Salarial para exportar.")


def exportar_pesquisa_salarial_word(markdown=None, historico=None, pasta=None):
    """Gera um .docx a partir do Markdown da pesquisa e devolve o Path."""
    conteudo = _escolher_conteudo(markdown=markdown, historico=historico)
    destino = Path(pasta) if pasta else (SAIDA / "pesquisa_salarial_ia")
    destino.mkdir(parents=True, exist_ok=True)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    arquivo = destino / f"Pesquisa_Salarial_IA_{carimbo}.docx"

    dados = {
        "tecnologia": "Pesquisa Salarial",
        "assunto": "Pesquisa Salarial de Mercado - Subsídio para TR e ETP",
    }
    doc = novo_documento(dados, "pesquisa")
    cabecalho_institucional(doc, dados)
    titulo(doc, "Pesquisa Salarial de Mercado - Subsídio para TR e ETP")
    paragrafo(
        doc,
        "Documento gerado a partir da consulta ao agente de Pesquisa Salarial do Athena. "
        "As tabelas e textos abaixo reproduzem a resposta consolidada da pesquisa.",
    )
    subtitulo(doc, "Resultado da pesquisa")
    _markdown_para_doc(doc, conteudo)
    doc.save(arquivo)
    return arquivo
