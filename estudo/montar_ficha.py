"""Monta a ficha de fatos de Närastesh usada pelos juízes.

A ficha junta, num só arquivo:
  1. o calendário do jogo (para conferir datas e intervalos);
  2. a tabela das pessoas da fortaleza (sexo, nascimento, morte, profissões nos avisos);
  3. todos os avisos guardados no save, datados;
  4. o relatório completo da extração (entrada-B.md);
  5. as poucas linhas do gamelog que não aparecem nos avisos do save.

Uso: python montar_ficha.py   (na pasta estudo; grava ficha-de-fatos.md)
"""
import collections, json, pathlib, re

AQUI = pathlib.Path(__file__).parent
HIST = AQUI.parent / "dados" / "narastesh.json"
TAG = re.compile(r"\[[^\]]*\]")
MESES = ["Granito", "Ardósia", "Felsito", "Hematita", "Malaquita", "Galena",
         "Calcário", "Arenito", "Madeira", "Pedra-da-lua", "Opala", "Obsidiana"]
ESTACOES = ["primavera"] * 3 + ["verão"] * 3 + ["outono"] * 3 + ["inverno"] * 3
CAUSA = {"DROWN": "afogamento", "THIRST": "sede", "HUNGER": "fome", "OLD_AGE": "velhice",
         "MEMORIALIZE": "fantasma posto para descansar", "BLEED": "hemorragia", "STRUCK_DOWN": "golpeado"}


def limpa(t: str) -> str:
    return " ".join(TAG.sub("", t).split())


def main() -> None:
    d = json.loads(HIST.read_text(encoding="utf-8"))
    figs = {f["hf_id"]: f for f in d["figures"]}
    nomes = {f["name"]: f for f in d["figures"] if f.get("name")}

    # profissões citadas nos avisos ("Nome, Profissão ...")
    prof = collections.defaultdict(list)
    for r in d["reports"]:
        t = limpa(r.get("text", ""))
        m = re.match(r"^(.+?), ([^:,!]+?)(?: cancels | has | is | withdraws|:)", t)
        if m and m.group(1).replace("Ghostly ", "") in nomes:
            p = m.group(2).replace("Ghostly ", "").strip()
            lst = prof[m.group(1)]
            if p not in lst:
                lst.append(p)

    mortes = {}
    for e in d["events"]:
        if e.get("type") == "HIST_FIGURE_DIED" and e.get("death_cause_name") != "MEMORIALIZE":
            s = e.get("seconds", 0)
            mortes[e.get("victim_hf")] = (f"{s % 33600 // 1200 + 1} {MESES[s // 33600]} {e['year']}",
                                          CAUSA.get(e.get("death_cause_name"), e.get("death_cause_name")))

    out = ["# Ficha de fatos: Närastesh", "",
           "Referência para conferir as histórias. Tudo o que está aqui foi registrado pelo jogo; "
           "o que não está aqui não foi registrado.", "",
           "## 1. Calendário do jogo", "",
           "O ano tem 12 meses de 28 dias, nesta ordem (com a estação de cada um):", ""]
    out += [f"{i + 1}. {m} ({ESTACOES[i]})" for i, m in enumerate(MESES)]
    out += ["", "Exemplo: de 9 Granito a 9 Hematita são 3 meses.", "",
            "## 2. Pessoas da fortaleza", "",
            "| Nome | Sexo | Nascimento | Morte | Profissões citadas nos avisos |", "|---|---|---|---|---|"]
    pessoas = [f for f in d["figures"] if f.get("member") and f.get("race") == "DWARF"]
    for f in sorted(pessoas, key=lambda f: f["name"]):
        sexo = {0: "feminino", 1: "masculino"}.get(f.get("sex"), "não registrado")
        morte = mortes.get(f["hf_id"])
        morte_txt = f"{morte[0]}, {morte[1]}" if morte else ("ano " + str(f["died_year"]) if f.get("died_year", -1) >= 0 else "viva")
        if not morte and f.get("died_year", -1) < 0:
            morte_txt = "vivo" if f.get("sex") == 1 else "viva"
        out.append(f"| {f['name']} | {sexo} | ano {f.get('born_year')} | {morte_txt} | {'; '.join(prof.get(f['name'], [])) or '-'} |")

    out += ["", "## 3. Todos os avisos guardados no save, em ordem", "",
            "Os avisos são as mensagens que o jogo mostrou ao jogador, com a data em que apareceram. "
            "O relatório da seção 4 traz só parte deles; aqui estão todos. Avisos idênticos seguidos "
            "aparecem uma vez, com o número de repetições.", ""]
    prev, n, linhas_av = None, 0, []
    for r in sorted(d["reports"], key=lambda r: (r.get("year", 0), r.get("time", 0), r.get("id", 0))):
        t = limpa(r.get("text", ""))
        if not t:
            continue
        s_ = r.get("time", 0)
        data = f"{s_ % 33600 // 1200 + 1} {MESES[min(11, s_ // 33600)]} {r.get('year')}"
        chave = (data, t)
        if prev and prev[1] == t:
            n += 1
            continue
        if prev:
            linhas_av.append(f"- {prev[0]} · {prev[1]}" + (f" (repetido {n} vezes)" if n > 1 else ""))
        prev, n = chave, 1
    if prev:
        linhas_av.append(f"- {prev[0]} · {prev[1]}" + (f" (repetido {n} vezes)" if n > 1 else ""))
    out += linhas_av
    out += ["", "## 4. Relatório completo da extração do save", "",
            "O relatório abaixo é o mesmo entregue ao narrador na condição B. As linhas com `#número` vêm de eventos do save; as com `aviso #número`, dos avisos.", ""]
    rel = (AQUI / "entrada-B.md").read_text(encoding="utf-8").splitlines()
    out += [("#" + l if l.startswith("#") else l) for l in rel]  # rebaixa os títulos um nível

    av = {limpa(r.get("text", "")) for r in d["reports"]}
    so_gamelog = []
    for l in (AQUI / "entrada-A.txt").read_text(encoding="utf-8").splitlines():
        b = limpa(re.sub(r" \(repetida \d+ vezes\)$", "", l))
        if b and b not in av and not any(b in x for x in av):
            so_gamelog.append(l)
    out += ["", "## 5. Linhas do gamelog que não aparecem nos avisos do save", "",
            "Linhas técnicas do início do jogo e obras-primas registradas só no gamelog "
            "(no save, as mesmas obras-primas aparecem com outra grafia).", ""]
    out += [f"- {l}" for l in so_gamelog]
    (AQUI / "ficha-de-fatos.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("ficha-de-fatos.md:", len(pessoas), "pessoas,", len(out), "linhas")


if __name__ == "__main__":
    main()
