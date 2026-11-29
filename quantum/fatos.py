# Copyright (c) 2026 Vlad Tairovit. Todos os direitos reservados.
# QuantumOne: uso, cópia e distribuição só com autorização escrita do autor (ver LICENSE).
"""Fatos calculados sobre o circuito enviado, para a resposta da análise não depender de dedução da LLM.

Roda dentro do worker isolado. A distribuição ideal é exata (vetor de estado, sem ruído e sem amostragem) e
só é calculada para circuitos pequenos, sem medições no meio, reset ou controle clássico.
"""
from qiskit.quantum_info import Statevector

MAX_QUBITS_DISTRIBUICAO = 12
MAX_RESULTADOS = 16
MAX_QUBITS_ESTADOS = 4
MAX_PASSOS_ESTADOS = 12
_IGNORAR = {"barrier", "measure"}


def _coeficiente(amplitude):
    real, imaginario = round(amplitude.real, 4), round(amplitude.imag, 4)
    if abs(imaginario) < 1e-4:
        return "" if abs(real - 1) < 1e-4 else ("-" if abs(real + 1) < 1e-4 else f"{real:g}")
    if abs(real) < 1e-4:
        return f"{imaginario:g}i"
    return f"({real:g}{imaginario:+g}i)"


def _ket(estado, num_qubits):
    termos = [f"{_coeficiente(a)}|{i:0{num_qubits}b}⟩" for i, a in enumerate(estado.data) if abs(a) > 1e-9]
    return " + ".join(termos).replace("+ -", "- ")


def estados_passo_a_passo(circuito):
    """Estado após cada porta (ordem do Qiskit, |q_{n-1}…q_0⟩) para circuitos pequenos; None nos demais."""
    portas = [i for i in circuito.data if i.operation.name not in _IGNORAR]
    if (circuito.num_qubits > MAX_QUBITS_ESTADOS or not portas or len(portas) > MAX_PASSOS_ESTADOS
            or circuito.num_parameters or _medicoes_terminais(circuito) is None):
        return None
    estado = Statevector.from_label("0" * circuito.num_qubits)
    passos = []
    for instrucao in portas:
        qubits = [circuito.find_bit(q).index for q in instrucao.qubits]
        estado = estado.evolve(instrucao.operation, qargs=qubits)
        passos.append(f"após {instrucao.operation.name}({', '.join(map(str, qubits))}): "
                      f"{_ket(estado, circuito.num_qubits)}")
    return passos


def _medicoes_terminais(circuito):
    """Mapa bit clássico -> qubit quando todas as medições estão no fim; None caso contrário."""
    medido, mapa = set(), {}
    for instrucao in circuito.data:
        nome = instrucao.operation.name
        qubits = [circuito.find_bit(q).index for q in instrucao.qubits]
        if nome == "barrier":
            continue
        if nome == "measure":
            clbit = circuito.find_bit(instrucao.clbits[0]).index
            if clbit in mapa:
                return None
            mapa[clbit] = qubits[0]
            medido.add(qubits[0])
        elif medido.intersection(qubits) or getattr(instrucao.operation, "blocks", ()) or nome in ("reset", "initialize"):
            return None
    return mapa


def distribuicao_ideal(circuito):
    """Probabilidades exatas dos resultados, no formato das contagens do Qiskit (bit 0 à direita), ou None."""
    if circuito.num_qubits > MAX_QUBITS_DISTRIBUICAO or circuito.num_parameters:
        return None
    mapa = _medicoes_terminais(circuito)
    if mapa is None:
        return None
    unitario = circuito.copy_empty_like()
    for instrucao in circuito.data:
        if instrucao.operation.name not in _IGNORAR:
            unitario.append(instrucao)
    unitario.remove_final_measurements()
    estado = Statevector(unitario)
    if not mapa:  # sem medições: probabilidades de cada estado da base computacional
        probabilidades = estado.probabilities_dict()
        rotulo = "estados da base (o circuito não tem medições)"
    else:
        if set(mapa) != set(range(circuito.num_clbits)):
            return None
        qargs = [mapa[clbit] for clbit in range(circuito.num_clbits)]
        brutas = estado.probabilities_dict(qargs=qargs)
        probabilidades = {_com_registradores(circuito, chave): p for chave, p in brutas.items()}
        rotulo = "resultados de medição"
    resultados = sorted(((str(k), round(float(p), 4)) for k, p in probabilidades.items() if p > 1e-6),
                        key=lambda kv: (-kv[1], kv[0]))
    return {"tipo": rotulo, "resultados": dict(resultados[:MAX_RESULTADOS]),
            "omitidos": max(0, len(resultados) - MAX_RESULTADOS)}


def _com_registradores(circuito, chave):
    """Separa a chave por registrador clássico, como nas contagens do Qiskit ('c1 c0')."""
    if len(circuito.cregs) <= 1:
        return chave
    total = circuito.num_clbits
    partes = []
    for registrador in reversed(circuito.cregs):
        indices = [circuito.find_bit(b).index for b in registrador]
        partes.append("".join(chave[total - 1 - i] for i in reversed(indices)))
    return " ".join(partes)


def fatos_do_codigo(codigo, formato):
    """Fatos do circuito enviado; vazio se não for possível calcular (nunca levanta)."""
    try:
        from .qiskit_service import _without_qasm_comments, carregar_circuito_qasm
        if formato == "auto":
            formato = "qasm" if _without_qasm_comments(codigo).lstrip().startswith("OPENQASM") else "python"
        if formato == "qasm":
            circuito = carregar_circuito_qasm(codigo)
        else:
            from .python_parser import carregar_circuito_python
            circuito = carregar_circuito_python(codigo)
        return {"qubits": circuito.num_qubits, "bits_classicos": circuito.num_clbits,
                "distribuicao_ideal": distribuicao_ideal(circuito), "estados": estados_passo_a_passo(circuito)}
    except Exception:  # fatos são complemento: sem eles a análise segue igual
        return {}
