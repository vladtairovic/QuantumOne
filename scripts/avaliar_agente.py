# Copyright (c) 2026 Vlad Tairovit. Todos os direitos reservados.
# QuantumOne: uso, cópia e distribuição só com autorização escrita do autor (ver LICENSE).
"""Roda os casos do benchmark do agente contra POST /analise e guarda as respostas.

Uso: python scripts/avaliar_agente.py --saida artifacts/avaliacao/rodada.json [--api http://127.0.0.1:8000]
Cada caso é uma conversa nova; o código vai no campo ``codigo`` (editor), como na interface. A execução é
retomável: casos já gravados no arquivo de saída são pulados. A nota é dada depois, por critério.
"""
import argparse
import json
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parents[1]


def analisar(api, caso, timeout):
    corpo = {"mensagem": caso["mensagem"], "progress_id": str(uuid.uuid4())}
    if caso.get("codigo"):
        corpo.update(codigo=caso["codigo"], formato="python")
    pedido = Request(api.rstrip("/") + "/analise", data=json.dumps(corpo).encode("utf-8"),
                     headers={"Content-Type": "application/json"})
    inicio = time.monotonic()
    with urlopen(pedido, timeout=timeout) as resposta:
        dados = json.load(resposta)
    return dados, round(time.monotonic() - inicio, 1)


def resumo(caso, dados, segundos):
    circuitos = [{"origem": c.get("origem"), "valido_original": c.get("valido_original"),
                  "correcao": (c.get("correcao") or {}).get("metodo"),
                  "otimizacao": {k: (c.get("otimizacao") or {}).get(k) for k in ("original", "proposta", "equivalente",
                                                                                 "estrategia_aplicada", "verificacao",
                                                                                 "tipos_operacoes", "fatos")}}
                 for c in dados.get("circuitos", [])]
    return {"id": caso["id"], "titulo": caso["titulo"], "segundos": segundos, "resposta": dados.get("resposta", ""),
            "answer_mode": dados.get("answer_mode"), "modelo": (dados.get("llm") or {}).get("modelo"),
            "planejamento": (dados.get("pesquisa_web") or {}).get("planejamento"),
            "consultas_web": (dados.get("pesquisa_web") or {}).get("consultas"),
            "fontes": [{"origem": f.get("origin"), "titulo": f.get("title"), "url": f.get("source")}
                       for f in dados.get("sources", [])],
            "circuitos": circuitos, "verificacao": dados.get("verificacao"), "avisos": dados.get("warnings", [])}


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--api", default="http://127.0.0.1:8000")
    p.add_argument("--casos", type=Path, default=RAIZ / "docs" / "benchmarks" / "agente-12-casos.json")
    p.add_argument("--saida", type=Path, required=True)
    p.add_argument("--ids", nargs="*", help="Só estes casos (ex.: 05 07).")
    p.add_argument("--timeout", type=float, default=1900)
    args = p.parse_args()
    casos = json.loads(args.casos.read_text(encoding="utf-8"))["casos"]
    if args.ids:
        casos = [c for c in casos if c["id"] in args.ids]
    feitos = json.loads(args.saida.read_text(encoding="utf-8")) if args.saida.exists() else {}
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    for caso in casos:
        if caso["id"] in feitos:
            continue
        try:
            dados, segundos = analisar(args.api, caso, args.timeout)
            feitos[caso["id"]] = resumo(caso, dados, segundos)
            print(f"{caso['id']} ok em {segundos} s ({feitos[caso['id']]['modelo']})", flush=True)
        except Exception as erro:  # registra e segue: a rodada pode ser retomada depois
            print(f"{caso['id']} falhou: {type(erro).__name__}: {erro}", flush=True)
            continue
        args.saida.write_text(json.dumps(feitos, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
