# -*- coding: utf-8 -*-
"""
Carrega no Render SOMENTE o Doc. Modelo "Relatório de justificativa - Contrato",
preservando grupos, seções e tags — sem fazer deploy das outras alterações.

Uso (PowerShell), com você já logado no SEI no site do Render:

  1) Abra https://gcpd-7dm3.onrender.com/ e autentique no SEI.
  2) F12 → Application/Aplicativo → Cookies → copie o valor do cookie de sessão
     (em geral o nome é "session").
  3) Rode:

     python scripts/carregar_doc_modelo_render.py --cookie "COLE_AQUI"

Opções:
  --url https://gcpd-7dm3.onrender.com
  --json saida/carga_relatorio_justificativa_contrato.json
  --ativar          (torna o documento o ativo no catálogo; padrão: sim)
  --sem-ativar      (cria/atualiza sem forçar como ativo)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
JSON_PADRAO = RAIZ / "saida" / "carga_relatorio_justificativa_contrato.json"
URL_PADRAO = "https://gcpd-7dm3.onrender.com"


def _norm(texto: str) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip().casefold()


class ClienteRender:
    def __init__(self, base_url: str, cookie_session: str):
        self.base = base_url.rstrip("/")
        self.cookie = cookie_session.strip()
        if not self.cookie:
            raise ValueError("Informe o cookie de sessão (--cookie).")

    def _chamar(self, metodo: str, caminho: str, corpo=None):
        url = f"{self.base}{caminho}"
        dados = None
        # Aceita só o valor do cookie ou o header Cookie inteiro (session=...).
        cookie_header = self.cookie if "=" in self.cookie else f"session={self.cookie}"
        headers = {
            "Accept": "application/json",
            "Cookie": cookie_header,
            "User-Agent": "GCPD-carga-catalogo/1.0",
        }
        if corpo is not None:
            dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        pedido = urllib.request.Request(url, data=dados, headers=headers, method=metodo)
        try:
            with urllib.request.urlopen(pedido, timeout=120) as resp:
                bruto = resp.read().decode("utf-8", errors="replace")
                status = resp.status
        except urllib.error.HTTPError as erro:
            bruto = erro.read().decode("utf-8", errors="replace")
            try:
                detalhe = json.loads(bruto)
                msg = detalhe.get("mensagem") or bruto[:300]
            except Exception:
                msg = bruto[:300] or str(erro)
            if erro.code in {401, 403}:
                raise RuntimeError(
                    "Sessão inválida ou expirada. Faça login no Render, copie de novo "
                    f"o cookie 'session' e tente outra vez. Detalhe: {msg}"
                ) from erro
            raise RuntimeError(f"HTTP {erro.code} em {caminho}: {msg}") from erro
        except urllib.error.URLError as erro:
            raise RuntimeError(f"Falha de rede ao acessar {url}: {erro}") from erro

        if not bruto:
            return {"ok": True}, status
        try:
            return json.loads(bruto), status
        except json.JSONDecodeError as erro:
            raise RuntimeError(
                f"Resposta não-JSON de {caminho} (HTTP {status}): {bruto[:240]}"
            ) from erro

    def get(self, caminho: str):
        return self._chamar("GET", caminho)

    def post(self, caminho: str, corpo: dict):
        return self._chamar("POST", caminho, corpo)

    def put(self, caminho: str, corpo: dict):
        return self._chamar("PUT", caminho, corpo)


def exportar_pacote_local(destino: Path, doc_id: str = "relatorio_de_justificativa_contrato") -> Path:
    catalogo = json.loads((RAIZ / "modelos" / "config_catalogo.json").read_text(encoding="utf-8"))
    doc = next((d for d in catalogo.get("documentos") or [] if d.get("id") == doc_id), None)
    if not doc:
        # fallback por nome
        doc = next(
            (
                d for d in catalogo.get("documentos") or []
                if "contrato" in _norm(d.get("nome")) and "justificativa" in _norm(d.get("nome"))
            ),
            None,
        )
    if not doc:
        raise ValueError("Documento de Contrato não encontrado no config_catalogo.json local.")
    pacote = {
        "id_preferido": doc.get("id"),
        "nome": doc.get("nome"),
        "documento": doc.get("documento") or "",
        "tags": doc.get("tags") or [],
        "grupos": doc.get("grupos") or [],
        "secoes": doc.get("secoes") or [],
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(pacote, ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


def carregar_pacote(caminho: Path) -> dict:
    if not caminho.exists():
        raise FileNotFoundError(
            f"Arquivo não encontrado: {caminho}\n"
            "Gere antes com o export do catálogo local."
        )
    pacote = json.loads(caminho.read_text(encoding="utf-8"))
    for campo in ("nome", "tags", "grupos", "secoes"):
        if campo not in pacote:
            raise ValueError(f"Pacote inválido: falta '{campo}'.")
    if not pacote.get("documento") and not pacote.get("secoes"):
        raise ValueError("Pacote sem HTML (documento/secoes).")
    return pacote


def achar_documento(catalogo: dict, pacote: dict):
    docs = catalogo.get("documentos") or []
    id_pref = str(pacote.get("id_preferido") or "").strip()
    nome = str(pacote.get("nome") or "").strip()
    if id_pref:
        for doc in docs:
            if str(doc.get("id") or "") == id_pref:
                return doc
    for doc in docs:
        if _norm(doc.get("nome")) == _norm(nome):
            return doc
    # Correspondência parcial útil se o nome no Render estiver ligeiramente diferente.
    alvo = _norm(nome)
    for doc in docs:
        atual = _norm(doc.get("nome"))
        if alvo and (alvo in atual or atual in alvo):
            return doc
    return None


def garantir_documento(cliente: ClienteRender, pacote: dict) -> str:
    catalogo, _ = cliente.get("/api/config/catalogo")
    existente = achar_documento(catalogo, pacote)
    if existente:
        doc_id = str(existente.get("id") or "").strip()
        print(f"Documento já existe no Render: {existente.get('nome')} ({doc_id})")
        return doc_id

    print(f"Criando documento “{pacote['nome']}” no Render…")
    criado, _ = cliente.post(
        "/api/config/catalogo/documento",
        {"nome": pacote["nome"]},
    )
    docs = criado.get("documentos") or []
    # O recém-criado costuma ficar como ativo.
    ativo = str(criado.get("ativo") or "").strip()
    if ativo:
        return ativo
    achado = achar_documento(criado, pacote)
    if achado:
        return str(achado.get("id") or "")
    if docs:
        return str(docs[-1].get("id") or "")
    raise RuntimeError("Documento criado, mas a API não devolveu o id.")


def gravar_conteudo(cliente: ClienteRender, doc_id: str, pacote: dict, ativar: bool):
    corpo = {
        "ativo": doc_id,
        "nome": pacote["nome"],
        "tags": pacote.get("tags") or [],
        "grupos": pacote.get("grupos") or [],
        "secoes": pacote.get("secoes") or [],
    }
    # Com secoes+grupos a API remonta o HTML; ainda assim enviamos documento se existir.
    if pacote.get("documento"):
        corpo["documento"] = pacote["documento"]

    print(
        f"Gravando conteúdo completo "
        f"({len(corpo['grupos'])} grupos, {len(corpo['secoes'])} seções, {len(corpo['tags'])} tags)…"
    )
    resultado, _ = cliente.put("/api/config/catalogo", corpo)

    if ativar:
        cliente.post("/api/config/catalogo/ativo", {"id": doc_id})

    # Conferência
    confere, _ = cliente.get("/api/config/catalogo")
    doc = (confere.get("documento") or {}) if confere.get("ativo") == doc_id else {}
    if confere.get("ativo") != doc_id:
        # Busca resumo
        for item in confere.get("documentos") or []:
            if item.get("id") == doc_id:
                print(
                    f"OK. Documento atualizado: {item.get('nome')} | "
                    f"{item.get('qtd_grupos')} grupo(s) | {item.get('qtd_tags')} tag(s)"
                )
                break
        else:
            print("OK. Conteúdo enviado.")
        if ativar:
            print("Aviso: não ficou como ativo; verifique na tela de Configurações.")
        return resultado

    print(
        f"OK. Documento ativo no Render: {doc.get('nome') or pacote['nome']}\n"
        f"  grupos={len(doc.get('grupos') or [])}  "
        f"secoes={len(doc.get('secoes') or [])}  "
        f"tags={len(doc.get('tags') or [])}"
    )
    return resultado


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Carrega o Relatório de justificativa - Contrato no Render com grupos/tags."
    )
    parser.add_argument("--url", default=URL_PADRAO, help="URL base do Athena no Render")
    parser.add_argument("--json", default=str(JSON_PADRAO), help="Pacote JSON local")
    parser.add_argument(
        "--cookie",
        default="",
        help="Valor do cookie 'session' (sem o prefixo session=)",
    )
    parser.add_argument(
        "--ativar",
        dest="ativar",
        action="store_true",
        default=True,
        help="Define o documento como ativo (padrão)",
    )
    parser.add_argument(
        "--sem-ativar",
        dest="ativar",
        action="store_false",
        help="Não força o documento como ativo",
    )
    parser.add_argument(
        "--exportar",
        action="store_true",
        help="Só regenera o JSON local a partir do config_catalogo.json e encerra",
    )
    args = parser.parse_args(argv)

    if args.exportar:
        destino = Path(args.json)
        exportar_pacote_local(destino)
        pacote = carregar_pacote(destino)
        print(
            f"JSON gerado em {destino}\n"
            f"grupos={len(pacote['grupos'])} secoes={len(pacote['secoes'])} tags={len(pacote['tags'])}"
        )
        return 0

    cookie = args.cookie.strip()
    if not cookie:
        print(
            "Cole o valor do cookie de sessão do Render (Application → Cookies → session).\n"
            "Deixe em branco e pressione Enter para cancelar."
        )
        try:
            cookie = input("session= ").strip()
        except EOFError:
            cookie = ""
    if cookie.lower().startswith("session="):
        cookie = cookie.split("=", 1)[1].strip()
    if not cookie:
        print("Cancelado: cookie não informado.", file=sys.stderr)
        return 2

    pacote = carregar_pacote(Path(args.json))
    cliente = ClienteRender(args.url, cookie)

    print(f"Destino: {args.url}")
    print(f"Pacote:  {args.json}")
    print(f"Nome:    {pacote.get('nome')}")

    # Valida sessão cedo
    sessao, _ = cliente.get("/api/sei/sessao")
    if not sessao.get("autenticado"):
        raise RuntimeError(
            "A API respondeu, mas não há sessão SEI autenticada. "
            "Faça login no site do Render e copie o cookie novamente."
        )
    print(f"Sessão OK ({sessao.get('usuario') or 'usuário'}).")

    doc_id = garantir_documento(cliente, pacote)
    gravar_conteudo(cliente, doc_id, pacote, ativar=args.ativar)
    print("\nCarga concluída. As demais alterações locais NÃO foram enviadas.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as erro:
        print(f"\nERRO: {erro}", file=sys.stderr)
        raise SystemExit(1)
