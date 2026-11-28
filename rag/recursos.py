# Copyright (c) 2026 Vlad Tairovit. Todos os direitos reservados.
# QuantumOne: uso, cópia e distribuição só com autorização escrita do autor (ver LICENSE).
"""Configuração das camadas do RAG: cada camada liga com ``RAG_<NOME>=1``."""
import math
import os


def ativo(nome: str) -> bool:
    return os.environ.get(f"RAG_{nome.upper()}") == "1"


def fracao(variavel: str, padrao: float) -> float:
    """Valor entre 0 e 1 lido do ambiente; ausente, inválido ou não finito vale ``padrao``."""
    try:
        valor = float(os.getenv(variavel, str(padrao)))
    except ValueError:
        return padrao
    return min(1.0, max(0.0, valor)) if math.isfinite(valor) else padrao
