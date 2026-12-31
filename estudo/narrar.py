"""Gera as histórias das condições A, B e C com cada narrador de modelos.json.

Uso:
    python narrar.py                          # todos os narradores, 3 amostras de A, B e C
    python narrar.py --narradores gpt gemini --amostras 1 --condicoes C

Saída: historias/<narrador>-<condição>-<n>.md (texto) e .json (resposta completa).
Histórias que já existem são puladas, então dá para retomar uma rodada interrompida.
Cada chamada grava uma linha em custos.csv.
"""
import argparse, json
from estudo_comum import AQUI, avisar_contexto_usuario, carregar_modelos, chamar, registrar_custo

ENTRADAS = {"A": "entrada-A.txt", "B": "entrada-B.md", "C": "entrada-C.md"}


def main() -> None:
    modelos = carregar_modelos()
    avisar_contexto_usuario()
    ap = argparse.ArgumentParser()
    ap.add_argument("--narradores", nargs="+", default=list(modelos))
    ap.add_argument("--condicoes", default="ABC")
    ap.add_argument("--amostras", type=int, default=3)
    a = ap.parse_args()
    instrucao = (AQUI / "instrucao-narracao.md").read_text(encoding="utf-8")
    saida = AQUI / "historias"
    saida.mkdir(exist_ok=True)
    for nar in a.narradores:
        cfg = modelos[nar]
        if cfg["modelo"] == "PREENCHER":
            print(f"{nar}: preencha o modelo em modelos.json; pulando")
            continue
        for c in a.condicoes:
            material = "MATERIAL\n\n" + (AQUI / ENTRADAS[c]).read_text(encoding="utf-8")
            for n in range(1, a.amostras + 1):
                nome = f"{nar}-{c}-{n}"
                if (saida / f"{nome}.md").exists():
                    continue
                print("gerando", nome, flush=True)
                try:
                    r = chamar(cfg, instrucao, material)
                except Exception as e:
                    print(f"  falhou: {e}")
                    continue
                (saida / f"{nome}.md").write_text(r["texto"], encoding="utf-8")
                (saida / f"{nome}.json").write_text(json.dumps(r["bruto"], ensure_ascii=False, indent=1, default=str), encoding="utf-8")
                registrar_custo("narracao", cfg["via"], r["modelo"], c, n, r["uso"], r["custo"], r["duracao"], f"historias/{nome}.md")
                if "N?rastesh" in r["texto"]:
                    print("  aviso: nomes com '?' (problema de codificação)")


if __name__ == "__main__":
    main()
