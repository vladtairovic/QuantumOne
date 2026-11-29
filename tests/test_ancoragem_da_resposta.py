"""Precisão da resposta da análise: código intacto, circuito real no prompt, fatos calculados e contexto limpo."""
import pytest

from quantum.fatos import distribuicao_ideal, fatos_do_codigo
from rag import pesquisa_web
from rag.texto import remover_marcadores_de_fonte, texto_ao_vivo
from tests.test_analise_unificada import _documento, llm_simulada  # noqa: F401  (fixture)
from tests.test_integracao import contexto  # noqa: F401  (fixture)

TRES_QUBITS = "from qiskit import QuantumCircuit\n\nqc = QuantumCircuit(3)\nqc.x(0)\nqc.h(1)\nqc.cx(1, 2)\n\nqc.measure_all()\n"


@pytest.mark.parametrize("texto", [
    "```python\nqc.measure_all()\nprint(qc.size(), qc.depth(), qc.count_ops().get('cx', 0))\n```",
    "Use `sys.version.split()[0]` para ver a versão.",
    "Chame qc.measure_all() no final e confira qc.depth().",
])
def test_limpeza_de_marcadores_nao_apaga_parenteses_do_codigo(texto):
    assert remover_marcadores_de_fonte(texto) == texto


def test_limpeza_de_marcadores_continua_tirando_os_numeros_dos_trechos():
    assert remover_marcadores_de_fonte("O nível 3 ([Fonte 2]) faz mais [Web 1].") == "O nível 3 faz mais."
    assert remover_marcadores_de_fonte("```python\nqc.h(0)  # [Fonte 1]\n```") == "```python\nqc.h(0)  #\n```"
    assert texto_ao_vivo("Escrevendo a resposta [Fon") == "Escrevendo a resposta"


def test_distribuicao_ideal_na_ordem_de_bits_do_qiskit():
    assert fatos_do_codigo(TRES_QUBITS, "python")["distribuicao_ideal"]["resultados"] == {"001": 0.5, "111": 0.5}
    meio = "OPENQASM 2.0;\ninclude \"qelib1.inc\";\nqreg q[1];\ncreg c[1];\nmeasure q[0] -> c[0];\nh q[0];\n"
    assert fatos_do_codigo(meio, "qasm")["distribuicao_ideal"] is None  # medição no meio: não calcula
    assert fatos_do_codigo("isto não é um circuito", "python") == {}


def test_estados_passo_a_passo_na_ordem_do_qiskit():
    bell = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(2)\nqc.h(0)\nqc.cx(0, 1)\nqc.measure_all()\n"
    assert fatos_do_codigo(bell, "python")["estados"] == ["após h(0): 0.7071|00⟩ + 0.7071|01⟩",
                                                          "após cx(0, 1): 0.7071|00⟩ + 0.7071|11⟩"]
    grande = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(5)\nqc.h(0)\n"
    assert fatos_do_codigo(grande, "python")["estados"] is None


def test_distribuicao_ideal_recusa_circuito_grande():
    from qiskit import QuantumCircuit
    assert distribuicao_ideal(QuantumCircuit(13)) is None


def test_resposta_recebe_o_codigo_enviado_e_os_fatos_do_qiskit(contexto, llm_simulada):
    client, _ = contexto
    _documento(client)
    r = client.post("/analise", json={"mensagem": "Explique o circuito do editor.", "codigo": TRES_QUBITS,
                                      "formato": "python", "pesquisa_web": False})
    assert r.status_code == 200, r.text
    final = llm_simulada[-1]["prompt"]
    assert "Código enviado pelo usuário" in final and "qc.cx(1, 2)" in final
    assert "Probabilidades ideais calculadas pelo Qiskit" in final and "001: 0.5, 111: 0.5" in final
    assert "Operações por tipo (count_ops()" in final
    assert r.json()["circuitos"][0]["otimizacao"]["fatos"]["distribuicao_ideal"]["resultados"] == {"001": 0.5, "111": 0.5}


def test_circuito_novo_nao_leva_o_historico_de_circuitos_anteriores(contexto, llm_simulada):
    client, _ = contexto
    _documento(client)
    primeira = client.post("/analise", json={"mensagem": "Explique o circuito de Bell com CNOT.", "pesquisa_web": False}).json()
    corpo = {"mensagem": "E este circuito?", "codigo": TRES_QUBITS, "formato": "python", "pesquisa_web": False,
             "conversation_id": primeira["conversation_id"]}
    assert client.post("/analise", json=corpo).status_code == 200
    assert "<historico_recente>" not in llm_simulada[-1]["prompt"]
    llm_simulada.clear()
    sem_codigo = {"mensagem": "E como medir os qubits?", "pesquisa_web": False, "conversation_id": primeira["conversation_id"]}
    assert client.post("/analise", json=sem_codigo).status_code == 200
    assert "<historico_recente>" in llm_simulada[-1]["prompt"]  # sem circuito novo, o histórico continua


def test_planejamento_usa_a_fila_principal(contexto, llm_simulada, monkeypatch):
    from rag import cliente_llm
    filas = []
    original = cliente_llm.conversar

    def espiar(mensagens, modelos=None, tarefa="Resposta", *args, **kwargs):
        filas.append((tarefa, modelos))
        return original(mensagens, modelos, tarefa, *args, **kwargs)
    monkeypatch.setattr(cliente_llm, "conversar", espiar)
    client, _ = contexto
    _documento(client)
    assert client.post("/analise", json={"mensagem": "Como medir qubits com CNOT no Qiskit?", "pesquisa_web": False}).status_code == 200
    assert ("Planejando a busca", None) in filas  # None = fila principal de 7 modelos (1/7)


def test_pergunta_sobre_versoes_recebe_o_ambiente_da_api(contexto, llm_simulada):
    client, _ = contexto
    _documento(client)
    assert client.post("/analise", json={"mensagem": "Qual a versão do qiskit-aer instalada e do Python?",
                                         "pesquisa_web": False}).status_code == 200
    final = llm_simulada[-1]["prompt"]
    assert "<ambiente_quantumone>" in final and "qiskit-aer" in final and "Python 3." in final


def test_trecho_com_api_removida_leva_aviso_de_versao_e_lembrete_no_fim():
    import orquestrador
    interpretacao = {"intencao": "conceito", "tipo_entrada": "linguagem_natural", "bibliotecas": ["qiskit"]}
    prompt = orquestrador.montar_prompt("Como funciona o roteamento?", interpretacao, [], [], [],
                                        "[Fonte 1] Use StochasticSwap ou SabreSwap.", "", "", {"objetivo": "x"})
    assert "<aviso_de_versao>" in prompt and "StochasticSwap" in prompt.split("<aviso_de_versao>")[1]
    assert prompt.endswith(orquestrador.LEMBRETE_FINAL)
    limpo = orquestrador.montar_prompt("Como funciona o roteamento?", interpretacao, [], [], [],
                                       "[Fonte 1] Use SabreSwap.", "", "", {"objetivo": "x"})
    assert "<aviso_de_versao>" not in limpo


def test_internet_descarta_resultados_gerais_fora_do_dominio():
    fora = {"fonte": "arxiv", "titulo": "Coreference resolution with transformers", "url": "u", "trecho": "NLP benchmark"}
    dentro = {"fonte": "arxiv", "titulo": "Benchmarking quantum compilers", "url": "v", "trecho": "qubit routing"}
    forum = {"fonte": "stackexchange", "titulo": "Routing", "url": "w", "trecho": "SWAP"}
    assert not pesquisa_web._pertinente(fora)
    assert pesquisa_web._pertinente(dentro) and pesquisa_web._pertinente(forum)
