"""Proteções HTTP: outras origens, tamanho do corpo e cabeçalhos de resposta."""
import pytest
from fastapi.testclient import TestClient

import main
import seguranca_http
from tests.demo_original import ServicosDemo


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "servicos", ServicosDemo())
    monkeypatch.setattr(main, "ARQUIVO_AVALIACOES", tmp_path / "avaliacoes.jsonl")
    monkeypatch.delenv("QONE_ORIGENS_PERMITIDAS", raising=False)
    return TestClient(main.app, raise_server_exceptions=False)


def enviar_documento(client, **cabecalhos):
    return client.post("/documents", files={"file": ("guia.txt", b"Material Qiskit de teste.")}, headers=cabecalhos)


@pytest.mark.parametrize("cabecalhos", [
    {"Origin": "https://site-malicioso.example"},
    {"Origin": "null"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Origin": "http://localhost:3000", "Sec-Fetch-Site": "cross-site"},
], ids=["outra_origem", "origem_nula", "cross_site", "cross_site_com_origem_local"])
def test_upload_de_outro_site_e_recusado_sem_indexar(client, cabecalhos):
    r = enviar_documento(client, **cabecalhos)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN_ORIGIN"
    assert r.headers["X-Request-ID"] == r.json()["request_id"]
    assert client.get("/documents").json()["documents"] == []


@pytest.mark.parametrize("origem", ["http://localhost:3000", "http://127.0.0.1:3000", "http://[::1]:3000"])
def test_frontend_local_continua_aceito(client, origem):
    r = enviar_documento(client, Origin=origem, **{"Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 201


def test_clientes_sem_origin_continuam_aceitos(client):
    assert enviar_documento(client).status_code == 201
    assert client.post("/query", json={"input": "Qiskit"}).status_code == 200


def test_leitura_nao_depende_da_origem(client):
    assert client.get("/health", headers={"Origin": "https://site-malicioso.example"}).status_code == 200


def test_origem_extra_configuravel(client, monkeypatch):
    monkeypatch.setenv("QONE_ORIGENS_PERMITIDAS", "quantumone.lan, [fd00::1]")
    assert enviar_documento(client, Origin="http://quantumone.lan:3000").status_code == 201
    assert enviar_documento(client, Origin="http://[fd00::1]:3000").status_code == 201
    assert enviar_documento(client, Origin="http://outro.lan:3000").status_code == 403


def test_corpo_acima_do_limite_e_recusado_antes_da_rota(client):
    grande = b'{"input": "' + b"x" * (seguranca_http.LIMITE_PADRAO + 1) + b'"}'
    r = client.post("/query", content=grande, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "REQUEST_TOO_LARGE"


def test_corpo_sem_content_length_tambem_e_contado(client):
    def partes():
        for _ in range(3):
            yield b"x" * (seguranca_http.LIMITE_PADRAO // 2)
    r = client.post("/query", content=partes(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "REQUEST_TOO_LARGE"


def test_upload_acima_do_limite_bruto_mantem_a_mensagem_do_arquivo(client):
    r = client.post("/documents", files={"file": ("a.txt", b"x" * (seguranca_http.LIMITE_DOCUMENTO + 1))})
    assert r.status_code == 413
    assert r.json()["code"] == "HTTP_ERROR" and r.json()["message"] == "Arquivo maior que 256 KiB."
    assert client.get("/documents").json()["documents"] == []


def test_analise_aceita_pedido_no_limite_dos_contratos():
    arquivos = 3_000_000  # soma máxima aceita por EntradaAnalise, com escapes JSON de pior caso (6 bytes)
    assert arquivos * 6 + 524_288 * 6 + 30_000 * 6 < seguranca_http.LIMITE_ANALISE


def test_respostas_levam_cabecalhos_de_seguranca(client):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"
