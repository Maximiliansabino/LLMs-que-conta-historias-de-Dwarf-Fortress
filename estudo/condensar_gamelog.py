"""Gera a entrada da condição A a partir do gamelog bruto.

O gamelog de Närastesh repete milhares de vezes a mesma linha de cancelamento de tarefa.
Linhas idênticas consecutivas viram uma só, seguida de "(repetida N vezes)".
Uso: python condensar_gamelog.py ../dados/narastesh.gamelog.txt entrada-A.txt
"""
import sys
from pathlib import Path


def condensar(linhas):
    saida, anterior, n = [], None, 0
    for linha in linhas + [None]:
        if linha == anterior:
            n += 1
            continue
        if anterior is not None:
            saida.append(anterior if n == 1 else f"{anterior} (repetida {n} vezes)")
        anterior, n = linha, 1
    return saida


if __name__ == "__main__":
    origem, destino = Path(sys.argv[1]), Path(sys.argv[2])
    linhas = origem.read_bytes().decode("cp437", errors="replace").splitlines()
    Path(destino).write_text("\n".join(condensar(linhas)) + "\n", encoding="utf-8")
    print(f"{len(linhas)} linhas -> {len(condensar(linhas))} linhas em {destino}")
