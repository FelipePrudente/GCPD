# -*- coding: utf-8 -*-
"""Assistente conversacional para abrir processo + documento no SEI."""
from __future__ import annotations

import re

import banco
from geradores.abertura_ia import (
    TIPO_CONTRATACAO,
    _escolher_assunto,
    _normalizar,
    _pontuar_catalogo,
    _texto,
    _tokens_pedido,
    montar_pacote_confirmado,
)

ETAPA_PROCESSO = "processo"
ETAPA_DOCUMENTO = "documento"
ETAPA_ASSUNTO = "assunto"
ETAPA_PRONTO = "pronto"

DOC_HABITO = {
    TIPO_CONTRATACAO: "334",
    "Decreto": "524",
}

SINONIMOS = {
    "licenca": {"aquisicao", "material", "permanente", "consumo", "software", "contratacao"},
    "licencas": {"aquisicao", "material", "permanente", "consumo", "software", "contratacao"},
    "software": {"aquisicao", "material", "permanente", "contratacao"},
    "gitlab": {"aquisicao", "software", "material", "permanente"},
    "contratacao": {"aquisicao", "servico"},
    "servico": {"contratacao", "especializado"},
    "servicos": {"contratacao", "especializado"},
    "decreto": {"decreto"},
    "oficio": {"oficio"},
    "contrato": {"contrato"},
    "ata": {"ata"},
    "relatorio": {"relatorio", "justificativa"},
    "justificativa": {"relatorio", "justificativa"},
}

AFIRMACOES = {
    "sim", "s", "ss", "isso", "isso mesmo", "pode", "pode ser", "ok", "okay",
    "certo", "correto", "confirmo", "confirma", "yes", "yep", "uhum",
    "exato", "perfeito", "fechado", "vamos", "beleza", "blz", "positivo",
}
NEGACOES = {
    "nao", "não", "n", "no", "nop", "outro", "outra", "outra coisa",
    "quero outro", "quero outra", "lista", "mostrar", "mostrar lista",
}


# Campos úteis do Doc. Modelo mais usado (Relatório de justificativa - Contrato).
# Usados só para orientar o usuário a complementar o pedido inicial.
CAMPOS_PEDIDO_CONTRATO = (
    {
        "id": "tecnologia",
        "rotulo": "tecnologia",
        "padroes": (
            r"\btecnolog", r"\bmiddleware\b", r"\bgitlab\b", r"\baws\b", r"\bazure\b",
            r"\bgcp\b", r"\boracle\b", r"\bsap\b", r"\bjava\b", r"\b\.net\b", r"\bdotnet\b",
            r"\bpython\b", r"\bkubernetes\b", r"\bk8s\b", r"\bdocker\b", r"\bpower\s*bi\b",
            r"\bsalesforce\b", r"\bcrm\b", r"\berp\b", r"\bapi\b", r"\bcloud\b",
        ),
    },
    {
        "id": "cliente_projeto",
        "rotulo": "cliente, projeto ou sistema",
        "padroes": (
            r"\bcliente\b", r"\bprojeto\b", r"\bsistema\b", r"\bsefaz\b", r"\bprodesp\b",
            r"\bgesp\b", r"\bdetran\b", r"\bsecretaria\b", r"\bunidade\b",
        ),
    },
    {
        "id": "perfis",
        "rotulo": "perfis / cargos e senioridade",
        "padroes": (
            r"\bperfil", r"\bcargo", r"\banalista", r"\barquitet", r"\bdesenvolvedor",
            r"\bdevops\b", r"\bs[eê]nior\b", r"\bpleno\b", r"\bj[uú]nior\b", r"\bengenheiro",
            r"\bprogramador", r"\bespecialista\b",
        ),
    },
    {
        "id": "prazo",
        "rotulo": "prazo ou tempo do projeto",
        "padroes": (
            r"\bprazo\b", r"\bm[eê]s(es)?\b", r"\bano(s)?\b", r"\bdia(s)?\b",
            r"\bvig[eê]ncia\b", r"\bdura[cç][aã]o\b",
        ),
    },
    {
        "id": "horas",
        "rotulo": "quantidade de horas ou esforço",
        "padroes": (
            r"\bhora(s)?\b", r"\bhst\b", r"\bpf\b", r"\bponto(s)?\s+de\s+fun[cç][aã]o\b",
            r"\besfor[cç]o\b",
        ),
    },
    {
        "id": "area_demandante",
        "rotulo": "área demandante",
        "padroes": (
            r"\b[aá]rea\s+demandante\b", r"\bdemandante\b", r"\bdiretoria\b",
            r"\bger[eê]ncia\b", r"\bsuperintend", r"\bdd[st]\b",
        ),
    },
    {
        "id": "justificativa",
        "rotulo": "justificativa / situação atual / motivo",
        "padroes": (
            r"\bjustific", r"\bmotivo\b", r"\bsitua[cç][aã]o\s+atual\b",
            r"\bnecessidade\b", r"\bporque\b", r"\bpor\s+que\b",
        ),
    },
    {
        "id": "tipo_finalidade",
        "rotulo": "tipo de processo e finalidade",
        "padroes": (
            r"\bcontrata[cç]", r"\blicita[cç]", r"\baquisi[cç]", r"\bservi[cç]o",
            r"\blicen[cç]", r"\bdecreto\b", r"\bof[ií]cio\b", r"\bfinalidade\b",
            r"\bobjeto\b",
        ),
    },
)


def _estado_base(estado=None):
    base = {
        "etapa": ETAPA_PROCESSO,
        "pedido": "",
        "tema": "",
        "pedido_confirmado": False,
        "tipo_processo": None,
        "documento": None,
        "documentos": [],
        "documento_sugerido": None,
        "documentos_sugeridos": [],
        "assunto": None,
        "assunto_sugerido": None,
        "aguardando_confirmacao": "",
        "multiselecao_documentos": False,
    }
    if isinstance(estado, dict):
        base.update({chave: estado.get(chave, valor) for chave, valor in base.items()})
    if not isinstance(base.get("documentos"), list):
        base["documentos"] = []
    if not isinstance(base.get("documentos_sugeridos"), list):
        base["documentos_sugeridos"] = []
    return base


def _opcao_assunto(item, score=0, exato=False):
    return {
        "tipo": "assunto",
        "id": str(item.get("id_sei") or item.get("id") or ""),
        "valor": str(item.get("id_sei") or item.get("nome") or ""),
        "rotulo": item.get("nome") or item.get("descricao") or item.get("id_sei"),
        "nome": item.get("nome"),
        "score": score,
        "exato": exato,
    }


def _analisar_pedido_contrato(pedido):
    """Lê o pedido e aponta o que já ajuda a preencher o Relatório de Justificativa - Contrato."""
    texto = _texto(pedido)
    if not texto:
        return [], [c["rotulo"] for c in CAMPOS_PEDIDO_CONTRATO]
    encontrados = []
    faltantes = []
    for campo in CAMPOS_PEDIDO_CONTRATO:
        achou = any(re.search(padrao, texto, flags=re.IGNORECASE) for padrao in campo["padroes"])
        (encontrados if achou else faltantes).append(campo["rotulo"])
    return encontrados, faltantes


def _montar_revisao_pedido(pedido):
    encontrados, faltantes = _analisar_pedido_contrato(pedido)
    resumo = _texto(pedido)
    if len(resumo) > 420:
        resumo = resumo[:417].rstrip() + "…"
    linhas = [
        "Li o que você escreveu:",
        f"“{resumo}”",
        "",
    ]
    if encontrados:
        linhas.append(
            "Já identifiquei informações úteis para o Doc. Modelo "
            f"**Relatório de justificativa - Contrato**: {', '.join(encontrados)}."
        )
    else:
        linhas.append(
            "Ainda não consegui identificar detalhes típicos do Doc. Modelo "
            "**Relatório de justificativa - Contrato**."
        )
    if faltantes:
        # Mostra os mais importantes primeiro; evita lista enorme.
        amostra = faltantes[:5]
        linhas.append("")
        linhas.append(
            "Se você souber, ainda ajuda informar: **"
            + "**, **".join(amostra)
            + "**"
            + ("…" if len(faltantes) > len(amostra) else "")
            + "."
        )
    linhas.extend([
        "",
        "É **somente isso** mesmo que você sabe sobre o projeto por enquanto? "
        "Se tiver mais detalhes, pode complementar agora — quanto mais informação, "
        "menos campos precisaremos preencher depois.",
    ])
    return "\n".join(linhas)


def _opcoes_revisao_pedido():
    return [
        {
            "tipo": "acao",
            "id": "pedido_ok",
            "valor": "pedido_ok",
            "rotulo": "Sim, é só isso — pode seguir",
        },
        {
            "tipo": "acao",
            "id": "pedido_complementar",
            "valor": "pedido_complementar",
            "rotulo": "Quero complementar",
        },
    ]


def _iniciar_revisao_pedido(estado, mensagem):
    pedido = _texto(mensagem)
    estado["pedido"] = pedido
    estado["tema"] = _tema_amigavel(pedido)
    estado["pedido_confirmado"] = False
    estado["aguardando_confirmacao"] = "pedido_detalhe"
    estado["etapa"] = ETAPA_PROCESSO
    return _resposta(
        _montar_revisao_pedido(pedido),
        estado,
        _opcoes_revisao_pedido(),
    )


def _tratar_revisao_pedido(mensagem, escolha, estado):
    valor = _normalizar((escolha or {}).get("valor") if escolha else "")
    valor_bruto = _texto((escolha or {}).get("valor") if escolha else "").casefold().replace(" ", "_")
    texto = _texto(mensagem)

    if valor_bruto in {"pedido_ok", "seguir", "pode_seguir"} or (
        not escolha and _eh_afirmacao(texto) and not _parece_complemento(texto)
    ):
        estado["pedido_confirmado"] = True
        estado["aguardando_confirmacao"] = ""
        return _tratar_processo(estado.get("pedido") or texto, None, estado)

    if valor_bruto in {"pedido_complementar", "complementar"} or (
        not escolha and _eh_negacao(texto)
    ):
        estado["aguardando_confirmacao"] = "pedido_detalhe"
        return _resposta(
            "Perfeito. Digite abaixo o que mais você souber — por exemplo tecnologia, "
            "cliente/projeto, perfis, prazo, horas, área demandante ou a justificativa. "
            "Eu junto com o que você já informou.",
            estado,
            _opcoes_revisao_pedido(),
        )

    if texto:
        atual = _texto(estado.get("pedido"))
        # Evita duplicar se o usuário reenviar o mesmo texto.
        if _normalizar(texto) != _normalizar(atual):
            estado["pedido"] = f"{atual} {texto}".strip() if atual else texto
        else:
            estado["pedido"] = atual or texto
        estado["tema"] = _tema_amigavel(estado["pedido"])
        estado["aguardando_confirmacao"] = "pedido_detalhe"
        return _resposta(
            "Atualizei o pedido com o complemento.\n\n" + _montar_revisao_pedido(estado["pedido"]),
            estado,
            _opcoes_revisao_pedido(),
        )

    return _resposta(
        "Pode confirmar se é só isso, ou digitar mais detalhes sobre o projeto.",
        estado,
        _opcoes_revisao_pedido(),
    )


def _parece_complemento(texto):
    """Evita tratar frases longas de complemento como um simples “sim”."""
    t = _texto(texto)
    if len(t) >= 40:
        return True
    encontrados, _faltantes = _analisar_pedido_contrato(t)
    return bool(encontrados)


def _tema_amigavel(pedido):
    texto = _texto(pedido)
    if not texto:
        return "o que você pediu"
    match = re.search(
        r"(?:para|sobre|de)\s+(.+)$",
        texto,
        flags=re.IGNORECASE,
    )
    trecho = match.group(1) if match else texto
    trecho = re.sub(r"\b\d+\b", " ", trecho)
    trecho = re.sub(r"\s+", " ", trecho).strip(" .,;:-")
    if len(trecho) < 3:
        trecho = texto
    if len(trecho) > 72:
        trecho = trecho[:69].rstrip() + "..."
    return trecho[0].upper() + trecho[1:] if trecho else "o que você pediu"


def _expandir_tokens(pedido):
    tokens = _tokens_pedido(pedido)
    expandido = set(tokens)
    for token in tokens:
        expandido |= SINONIMOS.get(token, set())
    return tokens, expandido


def _score_similar(pedido, nome):
    tokens, expandido = _expandir_tokens(pedido)
    if not tokens:
        return 0
    norm = _normalizar(nome)
    palavras = [p for p in norm.split() if len(p) > 2]
    if not palavras:
        return 0
    hits = 0
    tokens_originais = set(tokens)
    for palavra in palavras:
        if palavra in tokens_originais:
            hits += 3
            continue
        if palavra in expandido:
            hits += 1
            continue
        # Só aceita prefixo do token do usuário no nome do catálogo (evita "contra" ⊂ "contratacao").
        if any(len(t) >= 5 and palavra.startswith(t) for t in tokens_originais):
            hits += 2
    if hits < 2:
        return 0
    cobertura = hits / max(len(palavras), 1)
    return hits * 35 + int(cobertura * 80)


def _ranquear(pedido, opcoes, chave="nome", limite=8, minimo_exato=220, minimo_similar=40):
    exatos = []
    similares = []
    for item in opcoes or []:
        nome = _texto(item.get(chave) if isinstance(item, dict) else item)
        score_exato = _pontuar_catalogo(pedido, nome)
        score_sim = _score_similar(pedido, nome)
        if score_exato >= minimo_exato:
            exatos.append((score_exato, item, True))
        elif score_sim >= minimo_similar:
            similares.append((score_sim, item, False))
    exatos.sort(key=lambda par: par[0], reverse=True)
    similares.sort(key=lambda par: par[0], reverse=True)
    escolhidos = []
    vistos = set()
    for score, item, exato in exatos + similares:
        marca = str(item.get("id") or item.get(chave) or "")
        if not marca or marca in vistos:
            continue
        vistos.add(marca)
        escolhidos.append({"item": item, "score": score, "exato": exato})
        if len(escolhidos) >= limite:
            break
    return escolhidos


def _opcao_processo(item, score=0, exato=False):
    return {
        "tipo": "processo",
        "id": str(item.get("id") or item.get("nome")),
        "valor": item.get("nome"),
        "rotulo": item.get("nome"),
        "score": score,
        "exato": exato,
    }


def _guardar_tipo_processo(estado, tipo):
    """Guarda o processo e já traz o assunto vinculado do cadastro Processo/Assunto."""
    if not tipo:
        estado["tipo_processo"] = None
        return estado
    id_sei = _texto(tipo.get("id_sei"))
    assunto_id = _texto(tipo.get("assunto_id_sei"))
    assunto_nome = _texto(tipo.get("assunto_nome"))
    if id_sei and not assunto_id:
        vinculado = banco.obter_assunto_do_tipo_processo(
            tipo_processo_id_sei=id_sei,
            tipo_processo_nome=tipo.get("nome") or "",
        )
        if vinculado:
            assunto_id = _texto(vinculado.get("id_sei"))
            assunto_nome = _texto(vinculado.get("nome"))
    estado["tipo_processo"] = {
        "nome": tipo.get("nome"),
        "id_sei": id_sei,
        "assunto_id_sei": assunto_id,
        "assunto_nome": assunto_nome,
    }
    return estado


def _opcao_documento(item, score=0, exato=False, usos=None):
    rotulo = f"{item.get('id')} — {item.get('nome')}"
    if usos:
        rotulo = f"{rotulo} (usado {usos}x)"
    return {
        "tipo": "documento",
        "id": str(item.get("id")),
        "valor": str(item.get("id")),
        "rotulo": rotulo,
        "nome": item.get("nome"),
        "score": score,
        "exato": exato,
        "usos": usos or 0,
    }


def _eh_afirmacao(texto):
    return _normalizar(texto) in AFIRMACOES


def _eh_negacao(texto):
    bruto = _normalizar(texto)
    return bruto in NEGACOES or bruto.startswith("nao ") or bruto.startswith("quero outro")


def _buscar_tipo(nome, tipos):
    alvo = _normalizar(nome)
    for item in tipos:
        if _normalizar(item.get("nome")) == alvo:
            return item
    return None


def _buscar_doc(identificador, tipos_doc):
    alvo = str(identificador or "").strip()
    for item in tipos_doc:
        if str(item.get("id")) == alvo or _normalizar(item.get("nome")) == _normalizar(alvo):
            return item
    ranked = _ranquear(alvo, tipos_doc, limite=1, minimo_exato=200, minimo_similar=80)
    return ranked[0]["item"] if ranked else None


def _sugerir_documentos(tipo_processo, pedido, tipos_doc, limite=3):
    """Retorna até `limite` documentos sugeridos + origem da sugestão."""
    limite = max(1, min(int(limite or 3), 3))
    nome_tipo = _texto((tipo_processo or {}).get("nome"))
    historico = banco.documentos_mais_usados_por_tipo_processo(nome_tipo, limite=limite)
    if historico:
        return historico[:limite], "historico"
    padrao_id = DOC_HABITO.get(nome_tipo)
    if padrao_id:
        achado = next((d for d in tipos_doc if str(d.get("id")) == padrao_id), None)
        if achado:
            return [achado], "habito"
    ranked = _ranquear(pedido, tipos_doc, limite=limite, minimo_exato=200, minimo_similar=50)
    if ranked:
        return [r["item"] for r in ranked[:limite]], "pedido"
    return [], "nenhum"


def _resposta(mensagem, estado, opcoes=None, pacote=None, multiselecao=False, selecionados=None):
    return {
        "ok": True,
        "mensagem": mensagem,
        "opcoes": opcoes or [],
        "estado": estado,
        "etapa": estado.get("etapa"),
        "pacote": pacote,
        "multiselecao": bool(multiselecao),
        "selecionados": list(selecionados or []),
    }


def _botao_ver_documentos():
    return {
        "tipo": "acao",
        "id": "ver_documentos",
        "valor": "ver_documentos",
        "rotulo": "Ver todos os tipos de documento",
    }


def _botao_demais_processos():
    return {
        "tipo": "acao",
        "id": "demais_processos",
        "valor": "demais_processos",
        "rotulo": "Demais Processos",
    }


def _listar_todos_processos(estado, tipos, mensagem=""):
    estado["etapa"] = ETAPA_PROCESSO
    estado["aguardando_confirmacao"] = ""
    opcoes = [_opcao_processo(item) for item in (tipos or [])]
    return _resposta(
        mensagem
        or "Aqui está a lista completa de tipos de processo. Escolha o que deseja usar:",
        estado,
        opcoes,
    )


def _com_demais_processos(opcoes):
    lista = list(opcoes or [])
    if not any(
        _texto(o.get("valor")).casefold().replace(" ", "_") == "demais_processos"
        for o in lista
        if isinstance(o, dict)
    ):
        lista.append(_botao_demais_processos())
    return lista


def _guardar_documentos_estado(estado, docs):
    lista = []
    vistos = set()
    for item in docs or []:
        if not isinstance(item, dict):
            continue
        doc_id = str(item.get("id") or "").strip()
        if not doc_id or doc_id in vistos:
            continue
        vistos.add(doc_id)
        lista.append({"id": doc_id, "nome": item.get("nome") or doc_id})
    estado["documentos"] = lista
    estado["documento"] = lista[0] if lista else None
    return lista


def _listar_todos_documentos(estado, tipos_doc, mensagem="", preselecionados=None):
    estado["etapa"] = ETAPA_DOCUMENTO
    estado["aguardando_confirmacao"] = "documentos_multi"
    estado["multiselecao_documentos"] = True
    ids_sel = [str(x) for x in (preselecionados or []) if str(x).strip()]
    opcoes = [_opcao_documento(item) for item in (tipos_doc or [])]
    opcoes.append({
        "tipo": "acao",
        "id": "confirmar_documentos",
        "valor": "confirmar_documentos",
        "rotulo": "Confirmar documentos selecionados",
    })
    return _resposta(
        mensagem
        or "Marque um ou mais tipos de documento e clique em **Confirmar documentos selecionados**:",
        estado,
        opcoes,
        multiselecao=True,
        selecionados=ids_sel,
    )


def _iniciar_documento(estado, tipos_doc):
    tipo = estado.get("tipo_processo") or {}
    sugeridos, origem = _sugerir_documentos(tipo, estado.get("pedido") or "", tipos_doc, limite=3)
    estado["etapa"] = ETAPA_DOCUMENTO
    estado["multiselecao_documentos"] = False
    estado["documentos_sugeridos"] = [
        {"id": str(item.get("id")), "nome": item.get("nome"), "usos": item.get("usos") or 0}
        for item in sugeridos
        if item and item.get("id")
    ]
    estado["documento_sugerido"] = (
        dict(estado["documentos_sugeridos"][0]) if estado["documentos_sugeridos"] else None
    )
    estado["aguardando_confirmacao"] = "documento" if estado["documentos_sugeridos"] else ""

    if estado["documentos_sugeridos"] and origem in {"historico", "habito", "pedido"}:
        linhas = []
        for item in estado["documentos_sugeridos"]:
            usos = item.get("usos")
            extra = f" ({usos}x)" if usos else ""
            linhas.append(f"- **{item.get('nome')}**{extra}")
        lista_txt = "\n".join(linhas)
        qtd = len(estado["documentos_sugeridos"])
        if origem == "historico":
            intro = (
                f"Beleza — processo **{tipo.get('nome')}** anotado.\n\n"
                f"Verifiquei os documentos mais usados nesse tipo de processo"
                f"{' (até 3)' if qtd > 1 else ''}:\n{lista_txt}\n\n"
                f"{'Posso criar esses documentos no processo?' if qtd > 1 else 'É isso mesmo?'}"
            )
        elif origem == "habito":
            intro = (
                f"Fechado: **{tipo.get('nome')}**.\n\n"
                f"Nesse tipo de processo costuma acompanhar:\n{lista_txt}\n\n"
                "Posso seguir com isso?"
            )
        else:
            intro = (
                f"Processo **{tipo.get('nome')}** escolhido.\n\n"
                f"Pelo seu pedido, estes documentos combinam melhor:\n{lista_txt}\n\n"
                "Posso criar esses documentos?"
            )
        opcoes = [
            {"tipo": "acao", "id": "sim", "valor": "sim", "rotulo": "Sim, pode ser"},
            {"tipo": "acao", "id": "nao", "valor": "nao", "rotulo": "Não, quero outro"},
            _botao_ver_documentos(),
        ]
        return _resposta(intro, estado, opcoes)

    # Sem sugestão: lista completa com multi-seleção (nada pré-marcado).
    texto = (
        f"Processo **{tipo.get('nome')}** ok.\n\n"
        "Não achei documentos habituais para ele. "
        "Marque um ou mais tipos de documento abaixo e confirme a seleção:"
    )
    return _listar_todos_documentos(
        estado,
        tipos_doc,
        texto,
        preselecionados=[],
    )


def _rotulo_assunto_curto(assunto):
    if not assunto:
        return ""
    descricao = _texto(assunto.get("descricao"))
    if descricao:
        return descricao
    nome = _texto(assunto.get("nome"))
    if " - " in nome:
        return nome.split(" - ", 1)[1].strip() or nome
    return nome


def _assunto_pos_processo(estado):
    """Depois do processo confirmado: documento ou revisão, conforme o que já existe."""
    tipos_doc = banco.listar_tipos_documento_sei()
    docs = estado.get("documentos") or []
    if (docs and docs[0].get("id")) or (estado.get("documento") and estado["documento"].get("id")):
        return _fechar_pacote(estado)
    return _iniciar_documento(estado, tipos_doc)


def _resolver_assunto_estado(estado, tipos, assuntos):
    if estado.get("assunto") and estado["assunto"].get("id_sei"):
        direto = banco.obter_assunto_por_id_sei(estado["assunto"]["id_sei"])
        if direto:
            return direto, "escolhido"
    tipo_estado = estado.get("tipo_processo") or {}
    # 1) Assunto já veio no próprio tipo (join Processo/Assunto).
    if tipo_estado.get("assunto_id_sei"):
        direto = banco.obter_assunto_por_id_sei(tipo_estado.get("assunto_id_sei"))
        if direto:
            return direto, "vinculo"
    tipo = _buscar_tipo(tipo_estado.get("nome"), tipos) or {}
    if tipo.get("assunto_id_sei"):
        direto = banco.obter_assunto_por_id_sei(tipo.get("assunto_id_sei"))
        if direto:
            return direto, "vinculo"
    # 2) Consulta explícita na tabela de relação.
    vinculado = banco.obter_assunto_do_tipo_processo(
        tipo_processo_id_sei=tipo_estado.get("id_sei") or tipo.get("id_sei") or "",
        tipo_processo_nome=tipo_estado.get("nome") or tipo.get("nome") or "",
    )
    if vinculado:
        return vinculado, "vinculo"
    # 3) Só sugere por texto se NÃO houver vínculo cadastrado.
    sugerido = _escolher_assunto(
        estado.get("pedido") or "",
        tipo.get("nome") or tipo_estado.get("nome") or "",
        assuntos,
    )
    return sugerido, "sugestao"


def _iniciar_assunto(estado):
    tipos = banco.listar_tipos_processo_sei()
    assuntos = banco.listar_assuntos_sei()
    # Refresca o tipo com o vínculo atual do cadastro Processo/Assunto.
    tipo_estado = estado.get("tipo_processo") or {}
    tipo = _buscar_tipo(tipo_estado.get("nome"), tipos)
    if tipo:
        _guardar_tipo_processo(estado, tipo)
    assunto, origem = _resolver_assunto_estado(estado, tipos, assuntos)
    estado["etapa"] = ETAPA_ASSUNTO

    # Com vínculo Processo/Assunto: só confirma, sem lista de sugestões.
    if origem == "vinculo" and assunto:
        estado["assunto_sugerido"] = {
            "id_sei": assunto.get("id_sei"),
            "nome": assunto.get("nome"),
        }
        estado["aguardando_confirmacao"] = "assunto"
        rotulo = _rotulo_assunto_curto(assunto)
        nome_proc = (estado.get("tipo_processo") or {}).get("nome") or "este processo"
        return _resposta(
            f"Olhei no cadastro **Processo/Assunto**.\n\n"
            f"Para **{nome_proc}**, o assunto relacionado é **{rotulo}**. "
            "Seria este mesmo?",
            estado,
            [
                {"tipo": "acao", "id": "sim", "valor": "sim", "rotulo": "Sim"},
                {"tipo": "acao", "id": "nao", "valor": "nao", "rotulo": "Não"},
            ],
        )

    # Sem vínculo: sugere por palavras-chave e deixa escolher.
    if assunto:
        estado["assunto_sugerido"] = {
            "id_sei": assunto.get("id_sei"),
            "nome": assunto.get("nome"),
        }
        estado["aguardando_confirmacao"] = "assunto"
        ranked = _ranquear(estado.get("pedido") or "", assuntos, limite=6, minimo_exato=180, minimo_similar=40)
        opcoes = [
            {"tipo": "acao", "id": "sim", "valor": "sim", "rotulo": "Sim"},
            {"tipo": "acao", "id": "nao", "valor": "nao", "rotulo": "Não"},
        ]
        for item in ranked:
            opcoes.append(_opcao_assunto(item["item"], item["score"], item["exato"]))
        return _resposta(
            "Não encontrei assunto vinculado a esse processo no cadastro Processo/Assunto.\n\n"
            f"Pelo texto, o que mais combina é **{_rotulo_assunto_curto(assunto)}**. "
            "Seria este mesmo? (Assunto é obrigatório.)",
            estado,
            opcoes,
        )

    estado["aguardando_confirmacao"] = ""
    estado["assunto_sugerido"] = None
    return _resposta(
        "Não achei assunto vinculado nem uma sugestão clara. "
        "Escolha um assunto na lista — sem isso não dá para criar o processo:",
        estado,
        [_opcao_assunto(item) for item in assuntos[:12]],
    )


def _tratar_assunto(mensagem, escolha, estado):
    assuntos = banco.listar_assuntos_sei()
    if escolha and escolha.get("tipo") == "assunto" and escolha.get("valor"):
        assunto = banco.obter_assunto_por_id_sei(escolha.get("valor"))
        if not assunto:
            assunto = next(
                (a for a in assuntos if _normalizar(a.get("nome")) == _normalizar(escolha.get("valor"))),
                None,
            )
        if not assunto:
            return _resposta("Não localizei esse assunto. Escolhe um da lista?", estado, [_opcao_assunto(a) for a in assuntos[:12]])
        estado["assunto"] = {"id_sei": assunto.get("id_sei"), "nome": assunto.get("nome")}
        estado["aguardando_confirmacao"] = ""
        return _assunto_pos_processo(estado)

    texto = _texto(mensagem)
    if escolha and escolha.get("tipo") == "acao":
        valor = _normalizar(escolha.get("valor"))
        if valor in AFIRMACOES and estado.get("assunto_sugerido"):
            estado["assunto"] = dict(estado["assunto_sugerido"])
            estado["aguardando_confirmacao"] = ""
            return _assunto_pos_processo(estado)
        if valor in NEGACOES or valor == "nao":
            estado["aguardando_confirmacao"] = ""
            estado["assunto_sugerido"] = None
            opcoes = [_opcao_assunto(a) for a in assuntos]
            return _resposta(
                "Certo. Selecione o assunto na lista:",
                estado,
                opcoes,
            )

    if estado.get("aguardando_confirmacao") == "assunto":
        if _eh_afirmacao(texto) and estado.get("assunto_sugerido"):
            estado["assunto"] = dict(estado["assunto_sugerido"])
            estado["aguardando_confirmacao"] = ""
            return _assunto_pos_processo(estado)
        if _eh_negacao(texto):
            return _tratar_assunto("", {"tipo": "acao", "valor": "nao"}, estado)

    if texto:
        ranked = _ranquear(texto, assuntos, limite=8, minimo_exato=180, minimo_similar=40)
        if len(ranked) == 1 and ranked[0]["exato"]:
            assunto = ranked[0]["item"]
            estado["assunto"] = {"id_sei": assunto.get("id_sei"), "nome": assunto.get("nome")}
            return _assunto_pos_processo(estado)
        if ranked:
            return _resposta(
                "Encontrei estes assuntos. Qual deles usamos?",
                estado,
                [_opcao_assunto(r["item"], r["score"], r["exato"]) for r in ranked],
            )
    return _iniciar_assunto(estado)


def _fechar_pacote(estado):
    tipos = banco.listar_tipos_processo_sei()
    tipos_doc = banco.listar_tipos_documento_sei()
    assuntos = banco.listar_assuntos_sei()
    tipo_estado = estado.get("tipo_processo") or {}
    tipo = _buscar_tipo(tipo_estado.get("nome"), tipos)
    if tipo:
        _guardar_tipo_processo(estado, tipo)
        tipo = estado.get("tipo_processo") or tipo
    docs_estado = estado.get("documentos") or []
    if not docs_estado and estado.get("documento"):
        docs_estado = [estado.get("documento")]
    docs = []
    for item in docs_estado:
        achado = _buscar_doc((item or {}).get("id"), tipos_doc)
        if achado:
            docs.append(achado)
    if not docs:
        return _iniciar_documento(estado, tipos_doc)
    _guardar_documentos_estado(estado, docs)
    # Só fecha o pacote com assunto já confirmado/escolhido pelo usuário.
    if not (estado.get("assunto") and estado["assunto"].get("id_sei")):
        return _iniciar_assunto(estado)
    assunto, _origem = _resolver_assunto_estado(estado, tipos, assuntos)
    if not assunto:
        return _iniciar_assunto(estado)
    tipo_pacote = _buscar_tipo((estado.get("tipo_processo") or {}).get("nome"), tipos) or tipo
    pacote = montar_pacote_confirmado(
        estado.get("pedido") or "",
        tipo_pacote,
        docs[0],
        assunto=assunto,
        fonte="Assistente conversacional",
        tipos_doc=docs,
    )
    estado["assunto"] = {"id_sei": assunto.get("id_sei"), "nome": assunto.get("nome")}
    estado["etapa"] = ETAPA_PRONTO
    estado["aguardando_confirmacao"] = ""
    estado["multiselecao_documentos"] = False
    qtd = len(docs)
    texto = (
        f"Pronto! Montei o resumo com o processo, "
        f"{'os documentos' if qtd > 1 else 'o documento'} e o assunto. "
        "Dá uma olhada e, se estiver tudo certo, confirme a criação no SEI."
    )
    return _resposta(texto, estado, pacote=pacote)


def _alternativas_processo(pedido, tipos, excluir_nome=""):
    ranked = _ranquear(pedido, tipos, limite=10)
    opcoes = []
    for item in ranked:
        nome = item["item"].get("nome")
        if excluir_nome and _normalizar(nome) == _normalizar(excluir_nome):
            continue
        opcoes.append(_opcao_processo(item["item"], item["score"], item["exato"]))
    if opcoes:
        return opcoes
    tokens, expandido = _expandir_tokens(pedido)
    fallback = []
    for item in tipos:
        nome = _normalizar(item.get("nome"))
        if any(chave in nome for chave in ("contratacao", "aquisicao", "decreto", "oficio")):
            if expandido & set(nome.split()) or any(t in nome for t in tokens if len(t) > 4):
                fallback.append(item)
    if not fallback:
        fallback = [t for t in tipos if "contratacao" in _normalizar(t.get("nome"))][:6]
        fallback += [t for t in tipos if "aquisicao" in _normalizar(t.get("nome"))][:4]
    vistos = set()
    for item in fallback:
        marca = item.get("nome")
        if not marca or marca in vistos:
            continue
        if excluir_nome and _normalizar(marca) == _normalizar(excluir_nome):
            continue
        vistos.add(marca)
        opcoes.append(_opcao_processo(item))
        if len(opcoes) >= 8:
            break
    return opcoes


def _tratar_processo(mensagem, escolha, estado, forcar_lista=False):
    tipos = banco.listar_tipos_processo_sei()
    tipos_doc = banco.listar_tipos_documento_sei()
    if escolha and escolha.get("tipo") == "processo" and escolha.get("valor"):
        tipo = _buscar_tipo(escolha.get("valor"), tipos)
        if not tipo:
            return _resposta(
                "Não consegui localizar essa opção. Pode clicar em uma da lista ou descrever de outro jeito?",
                estado,
                [_opcao_processo(t) for t in tipos[:8]],
            )
        _guardar_tipo_processo(estado, tipo)
        estado["aguardando_confirmacao"] = ""
        if not estado.get("pedido"):
            estado["pedido"] = tipo.get("nome")
            estado["tema"] = tipo.get("nome")
        return _iniciar_assunto(estado)

    pedido = _texto(mensagem) or _texto(estado.get("pedido"))
    if len(pedido) < 3:
        return _resposta(
            "Me conta com o máximo de detalhes o que você precisa abrir. "
            "Quanto mais informações (tipo de processo, tecnologia, perfis, cliente, prazo), "
            "menos campos precisaremos preencher depois no Doc. Modelo.\n\n"
            "Ex.: “contratação de serviços de Middleware para a SEFAZ, "
            "com analistas plenos e arquiteto sênior, prazo de 12 meses”.",
            estado,
        )

    estado["pedido"] = pedido
    estado["tema"] = _tema_amigavel(pedido)
    if forcar_lista:
        excluir = _texto((estado.get("tipo_processo") or {}).get("nome"))
        opcoes = _com_demais_processos(_alternativas_processo(pedido, tipos, excluir_nome=excluir))
        return _resposta(
            f"Sem problema. Aqui vão opções próximas de **{estado['tema']}** — "
            "escolhe uma, use **Demais Processos** para ver a lista completa, ou descreva de outro jeito:",
            estado,
            opcoes,
        )

    ranked = _ranquear(pedido, tipos, limite=8)
    exatos = [r for r in ranked if r["exato"]]

    if len(exatos) == 1 and exatos[0]["score"] >= 800:
        tipo = exatos[0]["item"]
        _guardar_tipo_processo(estado, tipo)
        estado["aguardando_confirmacao"] = "processo"
        return _resposta(
            f"Achei na hora: **{tipo.get('nome')}**. É esse o processo?",
            estado,
            [
                {"tipo": "acao", "id": "sim", "valor": "sim", "rotulo": "Sim, esse mesmo"},
                {"tipo": "acao", "id": "nao", "valor": "nao", "rotulo": "Não, mostrar outras opções"},
                _botao_demais_processos(),
                _opcao_processo(tipo, score=exatos[0]["score"], exato=True),
            ],
        )

    if exatos:
        opcoes = _com_demais_processos(
            [_opcao_processo(r["item"], r["score"], True) for r in exatos[:8]]
        )
        return _resposta(
            f"Encontrei estes tipos de processo parecidos com **{estado['tema']}**. "
            "Qual deles combina melhor? Se preferir, abra **Demais Processos**.",
            estado,
            opcoes,
        )

    if ranked:
        opcoes = _com_demais_processos(
            [_opcao_processo(r["item"], r["score"], False) for r in ranked]
        )
        return _resposta(
            f"Não encontrei nada relacionado a **{estado['tema']}**.\n\n"
            "Mas veja as opções que mais se aproximam do que você pediu — "
            "é só clicar numa, usar **Demais Processos** para ver a lista completa, "
            "ou me contar de outro jeito:",
            estado,
            opcoes,
        )

    return _resposta(
        f"Não encontrei nada sobre **{estado['tema']}** nas tabelas internas.\n\n"
        "Separei algumas opções próximas, ou use **Demais Processos** para ver a lista completa:",
        estado,
        _com_demais_processos(_alternativas_processo(pedido, tipos)),
    )


def _tratar_documento(mensagem, escolha, estado):
    tipos = banco.listar_tipos_processo_sei()
    tipos_doc = banco.listar_tipos_documento_sei()

    if escolha and escolha.get("tipo") == "acao":
        valor_bruto = _texto(escolha.get("valor")).casefold().replace(" ", "_")
        valor = _normalizar(escolha.get("valor"))

        if valor_bruto in {"confirmar_documentos", "confirmar_documentos_selecionados"}:
            ids = escolha.get("ids") or escolha.get("documentos") or []
            if isinstance(ids, str):
                ids = [ids]
            docs = []
            for ident in ids:
                achado = _buscar_doc(ident, tipos_doc)
                if achado:
                    docs.append(achado)
            if not docs:
                return _listar_todos_documentos(
                    estado,
                    tipos_doc,
                    "Selecione ao menos um documento e confirme:",
                    preselecionados=[],
                )
            _guardar_documentos_estado(estado, docs)
            estado["multiselecao_documentos"] = False
            return _fechar_pacote(estado)

        if valor in AFIRMACOES and (estado.get("documentos_sugeridos") or estado.get("documento_sugerido")):
            sugeridos = estado.get("documentos_sugeridos") or [estado.get("documento_sugerido")]
            docs = []
            for item in sugeridos:
                if not item:
                    continue
                achado = _buscar_doc(item.get("id"), tipos_doc)
                if achado:
                    docs.append(achado)
            if docs:
                _guardar_documentos_estado(estado, docs)
                return _fechar_pacote(estado)

        if valor in NEGACOES or valor == "nao" or valor_bruto == "nao":
            estado["documento_sugerido"] = None
            estado["documentos_sugeridos"] = []
            return _listar_todos_documentos(
                estado,
                tipos_doc,
                "Sem problema. Marque os tipos de documento que deseja criar e confirme:",
                preselecionados=[],
            )

        if valor_bruto in {"ver_documentos", "ver_documentos"} or valor == "ver documentos":
            ids_pre = [
                str(item.get("id"))
                for item in (estado.get("documentos_sugeridos") or [])
                if item and item.get("id")
            ]
            return _listar_todos_documentos(
                estado,
                tipos_doc,
                (
                    "Aqui estão todos os tipos de documento. "
                    "Os sugeridos já vêm marcados — ajuste a seleção e confirme:"
                    if ids_pre
                    else "Aqui estão todos os tipos de documento. Marque os desejados e confirme:"
                ),
                preselecionados=ids_pre,
            )

    # Clique único em documento (fora do modo multi): trata como seleção única.
    if (
        escolha
        and escolha.get("tipo") == "documento"
        and escolha.get("valor")
        and not estado.get("multiselecao_documentos")
        and estado.get("aguardando_confirmacao") != "documentos_multi"
    ):
        doc = _buscar_doc(escolha.get("valor"), tipos_doc)
        if not doc:
            return _resposta("Não achei esse documento. Escolhe um da lista?", estado)
        _guardar_documentos_estado(estado, [doc])
        return _fechar_pacote(estado)

    texto = _texto(mensagem)
    if estado.get("aguardando_confirmacao") == "documento":
        if _eh_afirmacao(texto) and (estado.get("documentos_sugeridos") or estado.get("documento_sugerido")):
            return _tratar_documento("", {"tipo": "acao", "valor": "sim"}, estado)
        if _eh_negacao(texto):
            return _tratar_documento("", {"tipo": "acao", "valor": "nao"}, estado)

    if estado.get("aguardando_confirmacao") == "processo":
        tipo = _buscar_tipo((estado.get("tipo_processo") or {}).get("nome"), tipos)
        if (_eh_afirmacao(texto) or (escolha and _normalizar(escolha.get("valor")) in AFIRMACOES)) and tipo:
            _guardar_tipo_processo(estado, tipo)
            estado["aguardando_confirmacao"] = ""
            return _iniciar_assunto(estado)
        if _eh_negacao(texto) or (escolha and _normalizar(escolha.get("valor")) in NEGACOES):
            estado["aguardando_confirmacao"] = ""
            estado["etapa"] = ETAPA_PROCESSO
            resposta = _tratar_processo(estado.get("pedido") or texto, None, estado, forcar_lista=True)
            estado["tipo_processo"] = None
            return resposta

    if texto:
        ranked = _ranquear(texto, tipos_doc, limite=8, minimo_exato=200, minimo_similar=50)
        if ranked:
            return _listar_todos_documentos(
                estado,
                tipos_doc,
                "Encontrei estes documentos. Marque os que deseja e confirme:",
                preselecionados=[str(ranked[0]["item"].get("id"))] if ranked else [],
            )
        return _listar_todos_documentos(
            estado,
            tipos_doc,
            f"Não encontrei documento com **{_tema_amigavel(texto)}**. "
            "Marque na lista completa e confirme:",
            preselecionados=[],
        )

    return _iniciar_documento(estado, tipos_doc)


def conversar(mensagem="", estado=None, escolha=None):
    estado = _estado_base(estado)
    mensagem = _texto(mensagem)
    escolha = escolha if isinstance(escolha, dict) else None

    if not estado.get("pedido") and not mensagem and not escolha:
        estado["etapa"] = ETAPA_PROCESSO
        return _resposta(
            "Oi! Sou o assistente de abertura do SEI.\n\n"
            "**Quanto mais informações você informar agora, menos campos precisaremos "
            "preencher depois no Doc. Modelo.**\n\n"
            "Coloque no campo abaixo tudo o que você souber, por exemplo:\n"
            "• tipo de processo (ex.: contratação)\n"
            "• tecnologia (ex.: Middleware, GitLab, AWS)\n"
            "• perfis / cargos e senioridade\n"
            "• cliente ou área do projeto\n"
            "• prazo ou tempo de projeto\n"
            "• quantidade de horas, valor ou objeto da contratação\n\n"
            "Exemplo: “Preciso abrir um processo de contratação de serviços de Middleware "
            "para o cliente SEFAZ, com 3 analistas plenos e 1 arquiteto sênior, "
            "prazo de 12 meses.”\n\n"
            "Eu procuro nas listas internas e a gente vai afinando juntos.",
            estado,
        )

    if escolha and escolha.get("tipo") == "processo":
        estado["etapa"] = ETAPA_PROCESSO
        estado["pedido_confirmado"] = True
        return _tratar_processo(mensagem, escolha, estado)
    if escolha and escolha.get("tipo") == "documento":
        estado["etapa"] = ETAPA_DOCUMENTO
        return _tratar_documento(mensagem, escolha, estado)
    if escolha and escolha.get("tipo") == "assunto":
        estado["etapa"] = ETAPA_ASSUNTO
        return _tratar_assunto(mensagem, escolha, estado)
    if escolha and escolha.get("tipo") == "acao":
        valor_bruto = _texto(escolha.get("valor")).casefold().replace(" ", "_")
        if valor_bruto in {"demais_processos", "ver_processos"}:
            estado["pedido_confirmado"] = True
            return _listar_todos_processos(
                estado,
                banco.listar_tipos_processo_sei(),
                "Aqui está a lista completa de tipos de processo. Escolha o que deseja usar:",
            )

    if estado.get("aguardando_confirmacao") == "pedido_detalhe" and (mensagem or escolha):
        return _tratar_revisao_pedido(mensagem, escolha, estado)

    if (
        not estado.get("pedido_confirmado")
        and mensagem
        and not escolha
        and estado.get("etapa") == ETAPA_PROCESSO
        and not estado.get("tipo_processo")
    ):
        return _iniciar_revisao_pedido(estado, mensagem)

    if estado.get("aguardando_confirmacao") == "processo" and (mensagem or escolha):
        tipos = banco.listar_tipos_processo_sei()
        tipo = _buscar_tipo((estado.get("tipo_processo") or {}).get("nome"), tipos)
        valor = _normalizar((escolha or {}).get("valor") if escolha else mensagem)
        valor_bruto = _texto((escolha or {}).get("valor") if escolha else "").casefold().replace(" ", "_")
        if valor_bruto in {"demais_processos", "ver_processos"}:
            estado["aguardando_confirmacao"] = ""
            estado["tipo_processo"] = None
            return _listar_todos_processos(
                estado,
                tipos,
                "Aqui está a lista completa de tipos de processo. Escolha o que deseja usar:",
            )
        if tipo and (_eh_afirmacao(mensagem) or valor in AFIRMACOES or (escolha and escolha.get("tipo") == "processo")):
            if escolha and escolha.get("tipo") == "processo":
                tipo = _buscar_tipo(escolha.get("valor"), tipos) or tipo
            _guardar_tipo_processo(estado, tipo)
            estado["aguardando_confirmacao"] = ""
            return _iniciar_assunto(estado)
        if _eh_negacao(mensagem) or valor in NEGACOES:
            estado["aguardando_confirmacao"] = ""
            estado["etapa"] = ETAPA_PROCESSO
            resposta = _tratar_processo(estado.get("pedido") or mensagem, None, estado, forcar_lista=True)
            estado["tipo_processo"] = None
            return resposta

    if escolha and escolha.get("tipo") == "acao":
        if estado.get("etapa") == ETAPA_ASSUNTO or estado.get("aguardando_confirmacao") == "assunto":
            return _tratar_assunto(mensagem, escolha, estado)
        if estado.get("etapa") == ETAPA_DOCUMENTO or estado.get("aguardando_confirmacao") in {
            "documento",
            "documentos_multi",
        }:
            return _tratar_documento(mensagem, escolha, estado)

    if estado.get("etapa") == ETAPA_ASSUNTO:
        return _tratar_assunto(mensagem, escolha, estado)
    if estado.get("etapa") == ETAPA_DOCUMENTO:
        return _tratar_documento(mensagem, escolha, estado)

    return _tratar_processo(mensagem, escolha, estado)
