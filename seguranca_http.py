# Copyright (c) 2026 Vlad Tairovit. Todos os direitos reservados.
# QuantumOne: uso, cópia e distribuição só com autorização escrita do autor (ver LICENSE).
"""Proteções HTTP da API: origem das chamadas, tamanho do corpo e cabeçalhos de resposta.

A API não tem contas e escuta só em 127.0.0.1, mas um navegador aberto na mesma máquina alcança a porta.
Por isso chamadas que alteram estado vindas de outro site são recusadas: um formulário multipart não pede
autorização prévia (CORS) e um domínio que aponte para 127.0.0.1 (DNS rebinding) faria a página parecer
local. A CLI, os testes e o próprio frontend (mesma origem, pelo proxy do Next.js) não são afetados.
"""
import os
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers

from quantum.http import ROTAS_QISKIT

METODOS_SEGUROS = frozenset({"GET", "HEAD", "OPTIONS"})
ORIGENS_LOCAIS = frozenset({"localhost", "127.0.0.1", "::1"})
CABECALHOS_DE_RESPOSTA = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
)
# Teto do corpo bruto por rota, acima do maior pedido legítimo (os contratos limitam o conteúdo depois do parse).
# /analise: até 3 MB de arquivos, código de 512 KiB e mensagem de 30 mil caracteres, com folga para escapes JSON.
LIMITE_ANALISE = 32 * 1024 * 1024
LIMITE_DOCUMENTO = 1024 * 1024  # o arquivo aceito tem até 256 KiB; o handler responde 413 entre um e outro
LIMITE_PADRAO = 2 * 1024 * 1024


def origens_permitidas():
    """Hosts aceitos no cabeçalho Origin. QONE_ORIGENS_PERMITIDAS acrescenta outros (separados por vírgula)."""
    extras = {h.strip().strip("[]").lower() for h in os.getenv("QONE_ORIGENS_PERMITIDAS", "").split(",") if h.strip()}
    return ORIGENS_LOCAIS | extras


def origem_recusada(cabecalhos):
    if cabecalhos.get("sec-fetch-site", "").lower() == "cross-site":
        return True
    origem = cabecalhos.get("origin")
    if origem is None:
        return False  # clientes fora do navegador (CLI, scripts, testes) não enviam Origin
    try:
        host = urlsplit(origem).hostname
    except ValueError:
        return True
    return host is None or host.lower() not in origens_permitidas()


def limite_do_corpo(caminho):
    if caminho == "/analise":
        return LIMITE_ANALISE
    if caminho == "/documents":
        return LIMITE_DOCUMENTO
    return LIMITE_PADRAO


def resposta_de_erro(status, codigo, mensagem):
    identificador = str(uuid4())
    return JSONResponse(status_code=status, headers={"X-Request-ID": identificador},
                        content={"request_id": identificador, "code": codigo, "message": mensagem, "fields": []})


def corpo_grande_demais(caminho):
    if caminho == "/documents":  # mesma resposta que o handler dá a um arquivo acima de 256 KiB
        return resposta_de_erro(413, "HTTP_ERROR", "Arquivo maior que 256 KiB.")
    return resposta_de_erro(413, "REQUEST_TOO_LARGE", "Corpo da requisição acima do limite permitido.")


class ProtecaoHTTP:
    """Middleware ASGI externo: recusa outras origens, limita o corpo e acrescenta cabeçalhos de segurança."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def enviar(evento):
            if evento["type"] == "http.response.start":
                presentes = {nome.lower() for nome, _ in evento.get("headers", [])}
                evento["headers"] = list(evento.get("headers", [])) + [
                    par for par in CABECALHOS_DE_RESPOSTA if par[0] not in presentes]
            await send(evento)

        cabecalhos = Headers(scope=scope)
        if scope["method"] not in METODOS_SEGUROS and origem_recusada(cabecalhos):
            return await resposta_de_erro(403, "FORBIDDEN_ORIGIN", "Chamada de outra origem recusada.")(
                scope, receive, enviar)
        caminho = scope.get("path", "")
        if scope["method"] in METODOS_SEGUROS or caminho in ROTAS_QISKIT:  # /qiskit/* tem limite próprio
            return await self.app(scope, receive, enviar)

        limite = limite_do_corpo(caminho)
        try:
            declarado = int(cabecalhos.get("content-length", "0"))
        except ValueError:
            declarado = 0
        if declarado > limite:
            return await corpo_grande_demais(caminho)(scope, receive, enviar)
        partes, tamanho = [], 0
        while True:
            evento = await receive()
            if evento["type"] == "http.disconnect":
                return
            dados = evento.get("body", b"")
            tamanho += len(dados)
            if tamanho > limite:
                return await corpo_grande_demais(caminho)(scope, receive, enviar)
            partes.append(dados)
            if not evento.get("more_body", False):
                break
        corpo = b"".join(partes)
        entregue = False

        async def reproduzir():
            nonlocal entregue
            if not entregue:
                entregue = True
                return {"type": "http.request", "body": corpo, "more_body": False}
            return await receive()

        return await self.app(scope, reproduzir, enviar)
