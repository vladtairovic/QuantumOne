"""A interpretação de entradas roda no caminho de /query e /analise: precisa ter custo linear."""
import random
import re
import time

import pytest

from quantum.diagnostico import _inicio_do_qasm
from rag import interpretacao

M = re.MULTILINE
# Padrões anteriores (com \s* atravessando linhas): servem de referência para o resultado esperado.
REFERENCIA = {
    "_QASM2": re.compile(r"^\s*OPENQASM\s+2(\.0)?\s*;", M),
    "_QASM3": re.compile(r"^\s*OPENQASM\s+3(\.\d+)?\s*;", M),
    "_PY": re.compile(r"^\s*(from\s+[\w.]+\s+import\b|import\s+\w|def\s+\w+\(|class\s+\w+|\w+\s*=\s*\w+\(|"
                      r"\w+\.(h|x|cx|measure|measure_all|append|compose|draw)\()", M),
    "_TRACEBACK": re.compile(r"Traceback \(most recent call last\):|^\s*File \".+\", line \d+|"
                             r"^[\w.]*(Error|Exception)(: .*)?$", M),
}
CORPO = re.compile(r"^\s*(qreg|creg|qubit\s*\[|bit\s*\[|include\s+\"|gate\s+\w+|measure\s+\w|"
                   r"(h|x|y|z|cx|ccx|rz|rx|ry|u3?|t|s|swap|cz)\s+[\w\[\],\s]+;)", M)
INICIO = re.compile(r"^\s*(OPENQASM|include|qreg|creg|qubit\s*\[|bit\s*\[)", M)
TOKENS = ["\n", "\n", " ", "\t", "\r", "\r\n", "\xa0", ";", ",", "[", "]", "(", ")", "=", ".", '"', "OPENQASM",
          " 2.0", " 3", "qreg", "creg", "qubit", "bit", "include", "gate", "measure", "h", "x", "cx", "u3", "u",
          "s", "swap", "sx", "q", "0", "a", "from", "import", "def", "class", "qc", "File", "line", "Error", ":"]


def _textos(quantidade=4000):
    sorteio = random.Random(20261128)
    for _ in range(quantidade):
        yield "".join(sorteio.choice(TOKENS) for _ in range(sorteio.randint(0, 30)))


def test_padroes_novos_dao_o_mesmo_resultado_que_os_anteriores():
    for texto in _textos():
        for nome, referencia in REFERENCIA.items():
            assert bool(getattr(interpretacao, nome).search(texto)) == bool(referencia.search(texto)), (nome, texto)
        assert interpretacao._tem_corpo_qasm(texto) == bool(CORPO.search(texto)), texto
        esperado = INICIO.search(texto)
        assert _inicio_do_qasm(texto) == (esperado.start() if esperado else None), texto


ADVERSARIAIS = {
    "quebras": "\n" * 30000,      # campo de texto no limite, só quebras de linha
    "espacos_e_quebras": " \n" * 15000,
    "crlf": "\r\n" * 15000,
    "portas_sem_ponto_e_virgula": "x a\n" * 7500,
}


@pytest.mark.parametrize("nome", ADVERSARIAIS)
def test_entradas_adversariais_sao_interpretadas_rapidamente(nome):
    texto = ADVERSARIAIS[nome]
    inicio = time.perf_counter()
    interpretacao.interpretar(texto)
    _inicio_do_qasm(texto)
    assert time.perf_counter() - inicio < 2  # antes da correção: dezenas de segundos


def test_qasm_com_linhas_em_branco_antes_do_cabecalho_mantem_o_recorte():
    texto = "Corrija:\n\n   \nOPENQASM 2.0;\nqreg q[1];"
    assert texto[_inicio_do_qasm(texto):] == "\n   \nOPENQASM 2.0;\nqreg q[1];"
