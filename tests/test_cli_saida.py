"""Saída da CLI: texto externo sem sequências de controle e créditos de autoria."""
import subprocess
import sys
from pathlib import Path

from qone_core import diff, para_terminal

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def test_texto_comum_nao_muda():
    texto = "Olá, mundo!\n\tqc.h(0)  # comentário · ✓"
    assert para_terminal(texto) == texto


def test_sequencias_de_controle_ficam_visiveis():
    assert para_terminal("ok\x1b[2K\rfalso") == "ok\\x1b[2K\\x0dfalso"
    assert para_terminal("a‮b\x9bc\x00") == "a\\u202eb\\x9bc\\x00"


def test_diff_nao_esconde_linhas_com_escapes_ansi():
    saida = diff({"bell.qasm": (b"h q[0];\n", b"h q[0];\x1b[1A\x1b[2K\nx q[0];\n")})
    assert "\x1b" not in saida and "\\x1b[1A" in saida


def test_version_mostra_os_creditos_do_autor():
    r = subprocess.run([sys.executable, str(CLI), "--version"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    assert r.returncode == 0
    linhas = r.stdout.splitlines()
    assert linhas[0].startswith("QuantumOne CLI ")
    assert "Vlad Tairovit" in linhas[1] and "Todos os direitos reservados" in linhas[1]
