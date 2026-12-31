"""Reproduz as tabelas e os testes da análise dos julgamentos.

Lê julgamentos/<juiz>/Txx.json, gabarito-codigos.json e historias/*.md e grava em resultados/:
  julgamentos_por_historia.csv   uma linha por julgamento (juiz x história)
  resumo.md                      tabelas por narrador e condição, testes e concordância
O julgamento do Llama (que falhou como juiz) fica fora das tabelas.
Uso: python analisar.py
"""
import glob
import json
import pathlib

import pandas as pd
from scipy import stats

AQUI = pathlib.Path(__file__).parent
ITENS = [f"{d}_{i}" for d in ("coerencia", "engajamento", "empatia", "surpresa", "drama", "clareza") for i in (1, 2)]


def carregar() -> pd.DataFrame:
    gab = json.loads((AQUI / "gabarito-codigos.json").read_text(encoding="utf-8"))
    palavras = {p.stem: len(p.read_text(encoding="utf-8").split()) for p in (AQUI / "historias").glob("*.md")}
    linhas = []
    for f in sorted(glob.glob(str(AQUI / "julgamentos" / "*" / "T*.json"))):
        j = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        r, cod = j["resposta"], j["codigo"]
        nar, cond, am = gab[cod].split("-")
        rot = [a.get("rotulo") for a in r.get("afirmacoes", [])]
        lin = dict(juiz=j["juiz"], codigo=cod, narrador=nar, condicao=cond, amostra=int(am),
                   hist_rel=r.get("historia_ou_relatorio"), n_afirm=len(rot),
                   contradiz=rot.count("contradiz"), nao_aparece=rot.count("nao_aparece"),
                   n_causas=len(r.get("causas_e_motivos", [])), palavras=palavras[gab[cod]])
        lin.update({k: r["notas"][k] for k in ITENS})
        linhas.append(lin)
    d = pd.DataFrame(linhas)
    d["nota_media"] = d[ITENS].mean(axis=1)
    for dim in ("coerencia", "engajamento", "empatia", "surpresa", "drama", "clareza"):
        d[dim] = d[[f"{dim}_1", f"{dim}_2"]].mean(axis=1)
    d["sem_apoio_pct"] = 100 * (d.contradiz + d.nao_aparece) / d.n_afirm
    d["sem_apoio_100p"] = 100 * (d.contradiz + d.nao_aparece) / d.palavras
    d["contradiz_100p"] = 100 * d.contradiz / d.palavras
    d["causas_100p"] = 100 * d.n_causas / d.palavras
    return d


def tabela(t: pd.DataFrame) -> str:
    t = t.round(2)
    cab = "| " + " | ".join([t.index.name or ""] + [str(c) for c in t.columns]) + " |\n"
    return cab + "|" + "---|" * (len(t.columns) + 1) + "\n" + "".join(
        "| " + " | ".join([str(i)] + [f"{v:.2f}" for v in r]) + " |\n" for i, r in t.iterrows())


def main() -> None:
    tudo = carregar()
    (AQUI / "resultados").mkdir(exist_ok=True)
    tudo.to_csv(AQUI / "resultados" / "julgamentos_por_historia.csv", index=False)
    d = tudo[tudo.juiz.isin(["claude", "gpt"])]
    out = ["# Resultados (juízes Claude e GPT, 54 julgamentos)\n"]
    for titulo, col in [("Nota média dos 12 itens", "nota_media"), ("História ou relatório (1 a 7)", "hist_rel"),
                        ("Afirmações sem apoio por 100 palavras", "sem_apoio_100p"),
                        ("Contradições por 100 palavras", "contradiz_100p"),
                        ("Causas e motivos sem registro por 100 palavras", "causas_100p"),
                        ("Afirmações sem apoio (%)", "sem_apoio_pct")]:
        out.append(f"## {titulo}, narrador x condição\n\n" + tabela(d.pivot_table(index="narrador", columns="condicao", values=col)))
    t = d.groupby("condicao")[["coerencia", "engajamento", "empatia", "surpresa", "drama", "clareza", "hist_rel"]].mean().T
    t.index.name = "item"
    out.append("## Itens por condição\n\n" + tabela(t))
    s = d.groupby(["codigo", "narrador", "condicao"])[["nota_media", "hist_rel", "sem_apoio_100p", "sem_apoio_pct"]].mean().reset_index()
    out.append("## Kruskal-Wallis entre A, B e C (média dos dois juízes por história, n = 9 por condição)\n")
    for col in ["nota_media", "hist_rel", "sem_apoio_100p", "sem_apoio_pct"]:
        h, p = stats.kruskal(*[s[s.condicao == c][col] for c in "ABC"])
        out.append(f"- {col}: H = {h:.2f}, p = {p:.3f}")
    w = d.pivot_table(index="codigo", columns="juiz", values=["nota_media", "hist_rel", "sem_apoio_100p", "sem_apoio_pct"])
    out.append("\n## Concordância entre os juízes (Spearman, 27 histórias)\n")
    for col in ["nota_media", "hist_rel", "sem_apoio_100p", "sem_apoio_pct"]:
        rho, p = stats.spearmanr(w[col]["claude"], w[col]["gpt"])
        out.append(f"- {col}: rho = {rho:.2f}, p = {p:.2g}; média Claude {w[col]['claude'].mean():.2f}, GPT {w[col]['gpt'].mean():.2f}")
    out.append("\n## Cada juiz diante das próprias histórias\n\n" + tabela(d.pivot_table(index="juiz", columns="narrador", values="nota_media")))
    out.append(tabela(d.pivot_table(index="juiz", columns="narrador", values="sem_apoio_pct")))
    a = d[d.juiz == "claude"].set_index("codigo")
    b = d[d.juiz == "gpt"].set_index("codigo").loc[a.index]
    dif = pd.DataFrame({"narrador": a.narrador, "dif": a.nota_media - b.nota_media})
    h, p = stats.kruskal(*[dif[dif.narrador == n].dif for n in ("claude", "gpt", "llama")])
    out.append("Diferença de nota (Claude menos GPT) por narrador: "
               + ", ".join(f"{n} {v:.2f}" for n, v in dif.groupby("narrador").dif.mean().items())
               + f"; Kruskal-Wallis H = {h:.2f}, p = {p:.3f}\n")
    pal = d[d.juiz == "claude"].pivot_table(index="narrador", columns="condicao", values="palavras")
    out.append("## Tamanho médio das histórias (palavras)\n\n" + tabela(pal))
    (AQUI / "resultados" / "resumo.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("gravado: resultados/resumo.md e resultados/julgamentos_por_historia.csv")


if __name__ == "__main__":
    main()
