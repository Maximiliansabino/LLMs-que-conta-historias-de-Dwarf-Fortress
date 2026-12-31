"""Story sifting retrospectivo sobre a extração do historia.bat.

Segue o pipeline curacionista de Ryan (crônica -> sifter -> narrativizador) e a
semântica de padrões do Winnow (Kreminski et al. 2021): cada padrão é uma
sequência ordenada de cláusulas de evento com variáveis compartilhadas
(?x, ?y), cláusulas `unless` que matam o casamento se certo evento ocorrer entre
duas cláusulas, e uma janela máxima de tempo. Os casamentos são ordenados pela
heurística Select the Unexpected (Kreminski et al. 2022): média da frequência
das propriedades do casamento entre todos os casamentos do mesmo padrão, menor
primeiro. Casamentos que dividem personagens são compostos em histórias
(Lyu et al. 2025), e cada história vira um dossiê de fatos atômicos com fonte.

Uso: python -m tedfa.sifting runs/historia-<stamp>.json [--out runs/sifting-<stamp>]
"""

from __future__ import annotations

import argparse
import collections
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from tedfa.history import DEATH_PT, MOOD_PT, TICKS_PER_DAY, TICKS_PER_MONTH, History, fmt_date

TICKS_PER_YEAR = 12 * TICKS_PER_MONTH
TAG = re.compile(r"\[[^\]]*\]")
MOOD_START = {"Fey", "Secretive", "Possessed", "Macabre", "Fell"}
REPORT_DEATH_PT = {"drowned": "afogado", "dehydrated": "desidratado", "starved to death": "de fome",
                   "struck down": "golpeado", "put to rest": "posto para descansar"}


# --- crônica ------------------------------------------------------------------
@dataclass
class Ev:
    """Um evento da crônica unificada (evento do save ou aviso)."""

    tick: int
    kind: str                     # tipo normalizado (MOOD, DEATH, GHOST, ...)
    who: int | None               # figura principal
    other: int | None = None      # segunda figura (alvo, parceiro)
    attrs: dict[str, Any] = field(default_factory=dict)
    source: str = ""              # "evento 91835" ou "aviso 1520"
    text: str = ""                # texto original do aviso, quando houver

    @property
    def year(self) -> int:
        return self.tick // TICKS_PER_YEAR

    @property
    def seconds(self) -> int:
        return self.tick % TICKS_PER_YEAR

    def date(self) -> str:
        return fmt_date(self.year, self.seconds).strip()


class Chronicle:
    def __init__(self, h: History) -> None:
        self.h = h
        self.by_name: dict[str, int] = {}
        dup: set[str] = set()
        for i, f in h.figures.items():
            n = f.get("name")
            if not n:
                continue
            if n in self.by_name:
                dup.add(n)
            self.by_name[n] = i
        for n in dup:                       # nome ambíguo não vira ligação
            self.by_name.pop(n, None)
        self.events: list[Ev] = []
        self._from_history()
        self._from_reports()
        self.events.sort(key=lambda e: (e.tick, e.source))

    def name(self, hf: int | None) -> str:
        return self.h.hf(hf)

    def _from_history(self) -> None:
        first = self.h.raw.get("first_site_year") or 0
        for e in self.h.events():
            y, s = e.get("year"), e.get("seconds")
            if y is None or y < first:
                continue
            tick = y * TICKS_PER_YEAR + max(s or 0, 0)
            src = f"evento {e.get('id')}"
            t = e["type"]
            if t == "CHANGE_HF_MOOD":
                m = e.get("mood_name")
                kind = "MOOD" if m in MOOD_START else ("MELANCHOLY" if m == "Melancholy" else "MOOD_OTHER")
                self.events.append(Ev(tick, kind, e.get("histfig"), attrs={"mood": m, "reason": e.get("reason_name")}, source=src))
            elif t == "HIST_FIGURE_DIED":
                cause = e.get("death_cause_name")
                kind = "REST" if cause == "MEMORIALIZE" else "DEATH"
                self.events.append(Ev(tick, kind, e.get("victim_hf"), e.get("slayer_hf") if (e.get("slayer_hf") or -1) >= 0 else None,
                                      attrs={"cause": cause}, source=src))
            elif t == "HIST_FIGURE_REVIVED":
                self.events.append(Ev(tick, "GHOST", e.get("histfig"), attrs={"ghost": e.get("ghost_type_name")}, source=src))
            elif t == "ARTIFACT_CREATED":
                self.events.append(Ev(tick, "ARTIFACT", e.get("creator_hfid"), attrs={"artifact": self.h.art(e.get("artifact_id"))}, source=src))
            elif t == "ADD_HF_HF_LINK" and e.get("type_name") in ("LOVER", "SPOUSE"):
                self.events.append(Ev(tick, "BOND", e.get("hf"), e.get("hf_target"), attrs={"bond": e.get("type_name")}, source=src))
            elif t == "CHANGE_HF_JOB":
                self.events.append(Ev(tick, "JOB", e.get("hfid"), attrs={"job": e.get("new_job_name"), "old": e.get("old_job_name")}, source=src))
            elif t in ("ITEM_STOLEN", "ASSUME_IDENTITY", "HFS_FORMED_INTRIGUE_RELATIONSHIP"):
                self.events.append(Ev(tick, t, None, attrs={"raw": e}, source=src))

    def _who(self, text: str) -> int | None:
        head = text.split(",")[0].split(" has ")[0].split(" is ")[0].strip()
        head = head.replace("Ghostly ", "")
        return self.by_name.get(head)

    def _from_reports(self) -> None:
        for r in self.h.raw.get("reports", []):
            y, s = r.get("year"), r.get("time")
            if y is None or s is None or r.get("continuation"):
                continue
            tick = y * TICKS_PER_YEAR + max(s, 0)
            text = TAG.sub("", r.get("text", "")).strip()
            src = f"aviso {r.get('id')}"
            t = r.get("type")
            who = self._who(text)
            kind: str | None = None
            attrs: dict[str, Any] = {}
            other: int | None = None
            if t == "CANCEL_JOB" and ": " in text:
                job, reason = text.split(" cancels ", 1)[-1].rsplit(": ", 1)
                kind, attrs = "CANCEL", {"job": job.strip(), "reason": reason.rstrip(".").strip()}
            elif t == "STRANGE_MOOD":
                kind = "MOOD_REPORT"
            elif t == "CITIZEN_LOST_TO_STRESS":
                kind = "STRESS_REPORT"
            elif t == "CITIZEN_DEATH":
                m = re.search(r"has been (?:found dead, |found, )?([a-z ]+)\.", text)
                how = m.group(1).strip() if m else ""
                kind, attrs = ("REST_REPORT" if "put to rest" in text else "DEATH_REPORT"), {"how": how}
            elif t == "CITIZEN_MISSING":
                kind = "MISSING"
            elif t == "GHOST_ATTACK":
                kind = "GHOST_REPORT"
                m = re.search(r"is following ([^,!]+)", text)
                other = self.by_name.get(m.group(1).strip()) if m else None
            elif t == "MADE_ARTIFACT":
                kind = "ARTIFACT_REPORT"
            elif t == "ARTWORK_DEFACED":
                m = re.search(r"masterwork of (.+?) has been lost", text)
                who = self.by_name.get(m.group(1).strip()) if m else None
                kind = "MASTERWORK_LOST"
            elif t == "MASTERPIECE_CRAFTED":
                kind = "MASTERPIECE"
            elif t == "PROFESSION_CHANGES":
                m = re.search(r"has become an? (.+?)\.", text)
                kind, attrs = "JOB_REPORT", {"job": m.group(1) if m else ""}
            if kind and who is not None:
                self.events.append(Ev(tick, kind, who, other, attrs, src, text))


# --- padrões (semântica Winnow, execução retrospectiva) ---------------------------
Pred = Callable[[Ev, dict[str, Any]], dict[str, Any] | None]


def ev(kinds: Iterable[str], who: str | None = None, other: str | None = None,
       where: Callable[[Ev], bool] | None = None) -> Pred:
    """Cláusula `event`: tipo, variáveis ligadas (?x) e restrição extra."""
    kinds = set(kinds)

    def pred(e: Ev, b: dict[str, Any]) -> dict[str, Any] | None:
        if e.kind not in kinds or (where and not where(e)):
            return None
        nb = dict(b)
        for var, val in ((who, e.who), (other, e.other)):
            if var is None:
                continue
            if val is None:
                return None
            if var in nb and nb[var] != val:
                return None
            nb[var] = val
        return nb
    return pred


@dataclass
class Pattern:
    name: str
    title: str
    steps: list[tuple[str, Pred]]                       # (rótulo, cláusula)
    unless: list[tuple[int, int, Pred]] = field(default_factory=list)  # entre passo i e j
    window: int = 2 * TICKS_PER_YEAR
    optional_tail: list[tuple[str, Pred]] = field(default_factory=list)
    props: Callable[[list[Ev], dict[str, Any], Chronicle], list[str]] = lambda m, b, c: []


@dataclass
class Match:
    pattern: Pattern
    events: list[tuple[str, Ev]]
    binding: dict[str, Any]
    props: list[str] = field(default_factory=list)
    score: float = 1.0

    @property
    def people(self) -> set[int]:
        return {v for k, v in self.binding.items() if k.startswith("?") and isinstance(v, int)}

    @property
    def end(self) -> int:
        return self.events[-1][1].tick


def run_pattern(p: Pattern, chron: Chronicle) -> list[Match]:
    evs = chron.events
    out: list[Match] = []

    def killed(chosen: list[Ev], b: dict[str, Any]) -> bool:
        for i, j, pred in p.unless:
            if j >= len(chosen):
                continue
            lo, hi = chosen[i].tick, chosen[j].tick
            if any(lo < e.tick < hi and pred(e, b) is not None for e in evs):
                return True
        return False

    def extend(k: int, start: int, chosen: list[Ev], b: dict[str, Any]) -> None:
        if k == len(p.steps):
            if killed(chosen, b):
                return
            seq = [(p.steps[i][0], chosen[i]) for i in range(len(chosen))]
            last = chosen[-1].tick
            for label, pred in p.optional_tail:       # cauda opcional: primeiro casamento
                for e in evs:
                    if e.tick >= last and e not in chosen:
                        nb = pred(e, b)
                        if nb is not None:
                            seq.append((label, e)); b = nb; last = e.tick
                            break
            out.append(Match(p, seq, b))
            return
        for idx in range(start, len(evs)):
            e = evs[idx]
            if chosen and e.tick - chosen[0].tick > p.window:
                break
            nb = p.steps[k][1](e, b)
            if nb is None:
                continue
            extend(k + 1, idx + 1, chosen + [e], nb)
            if k == 0:
                continue
            return                                   # passo seguinte: o primeiro que casa
    extend(0, 0, [], {})
    # um casamento por combinação de personagens (o mais cedo)
    seen: set[tuple] = set()
    uniq = []
    for m in out:
        key = tuple(sorted(m.binding.items()))
        if key not in seen:
            seen.add(key); uniq.append(m)
    for m in uniq:
        m.props = [f"padrão={p.name}"] + p.props([e for _, e in m.events], m.binding, chron)
    return uniq


def died(e: Ev) -> bool:
    return e.kind in ("DEATH", "DEATH_REPORT")


DEATH = ("DEATH", "DEATH_REPORT")
GHOST = ("GHOST", "GHOST_REPORT")
REST = ("REST", "REST_REPORT")


def _cause(evs: list[Ev]) -> str:
    for e in evs:
        if e.kind == "DEATH" and e.attrs.get("cause"):
            return e.attrs["cause"]
    for e in evs:
        if e.kind == "DEATH_REPORT":
            return e.attrs.get("how", "")
    return "?"


def _is_child(evs: list[Ev]) -> bool:
    return any("Dwarven Child" in e.text for e in evs)


PATTERNS: list[Pattern] = [
    Pattern(
        "tarefa_perigosa_fatal", "Tarefa interrompida por terreno perigoso e morte por afogamento",
        steps=[("cancelou por terreno perigoso", ev(["CANCEL"], "?x", where=lambda e: e.attrs.get("reason") == "Dangerous terrain")),
               ("morreu afogado", ev(DEATH, "?x", where=lambda e: e.attrs.get("cause") == "DROWN" or e.attrs.get("how") == "drowned"))],
        window=TICKS_PER_MONTH,
        optional_tail=[("dado como desaparecido", ev(["MISSING"], "?x")), ("voltou como fantasma", ev(GHOST, "?x")),
                       ("posto para descansar", ev(REST, "?x"))],
        props=lambda m, b, c: [f"tarefa={m[0].attrs.get('job')}", f"criança={_is_child(m)}"]),
    Pattern(
        "humor_fracassado", "Humor estranho que não produz artefato, melancolia e morte",
        steps=[("tomado por humor estranho", ev(["MOOD"], "?x")),
               ("caiu em melancolia", ev(["MELANCHOLY", "STRESS_REPORT"], "?x")),
               ("morreu", ev(DEATH, "?x"))],
        unless=[(0, 1, ev(["ARTIFACT", "ARTIFACT_REPORT"], "?x"))],
        optional_tail=[("voltou como fantasma", ev(GHOST, "?x")), ("posto para descansar", ev(REST, "?x"))],
        props=lambda m, b, c: [f"humor={m[0].attrs.get('mood')}", f"causa={_cause(m)}", f"criança={_is_child(m)}"]),
    Pattern(
        "humor_artefato", "Humor estranho que termina num artefato",
        steps=[("tomado por humor estranho", ev(["MOOD"], "?x")),
               ("criou um artefato", ev(["ARTIFACT"], "?x"))],
        unless=[(0, 1, ev(["MELANCHOLY", "STRESS_REPORT"], "?x"))],
        window=TICKS_PER_YEAR,
        props=lambda m, b, c: [f"humor={m[0].attrs.get('mood')}", f"criança={_is_child(m)}"]),
    Pattern(
        "retorno_fantasma", "Morte seguida de retorno como fantasma",
        steps=[("morreu", ev(DEATH, "?x")), ("voltou como fantasma", ev(GHOST, "?x"))],
        optional_tail=[("posto para descansar", ev(REST, "?x"))],
        props=lambda m, b, c: [f"causa={_cause(m)}", "fantasma=" + next((x.attrs.get("ghost", "") for x in m if x.kind == "GHOST"), "aviso")]),
    Pattern(
        "vinculo_rompido", "Amantes ou cônjuges separados pela morte",
        steps=[("formaram um vínculo", ev(["BOND"], "?x", "?y")), ("um deles morreu", ev(DEATH, "?x"))],
        unless=[(0, 1, ev(DEATH, "?y"))],
        window=3 * TICKS_PER_YEAR,
        optional_tail=[("o outro também morreu", ev(DEATH, "?y"))],
        props=lambda m, b, c: [f"vínculo={m[0].attrs.get('bond')}", f"causa={_cause(m)}"]),
    Pattern(
        "vinculo_rompido_inverso", "Amantes ou cônjuges separados pela morte",
        steps=[("formaram um vínculo", ev(["BOND"], "?y", "?x")), ("um deles morreu", ev(DEATH, "?x"))],
        unless=[(0, 1, ev(DEATH, "?y"))],
        window=3 * TICKS_PER_YEAR,
        optional_tail=[("o outro também morreu", ev(DEATH, "?y"))],
        props=lambda m, b, c: [f"vínculo={m[0].attrs.get('bond')}", f"causa={_cause(m)}"]),
    Pattern(
        "assombracao", "Fantasma que segue um vivo",
        steps=[("fantasma passou a segui-lo", ev(["GHOST_REPORT"], "?x", "?y"))],
        optional_tail=[("o seguido morreu", ev(DEATH, "?y"))],
        props=lambda m, b, c: [f"seguido_morreu={any(died(e) for e in m[1:])}"]),
    Pattern(
        "obra_perdida", "Obra-prima perdida",
        steps=[("fez obra-prima", ev(["MASTERPIECE"], "?x")), ("obra-prima perdida", ev(["MASTERWORK_LOST"], "?x"))],
        window=TICKS_PER_MONTH,
        props=lambda m, b, c: []),
]


def stu_rank(matches: list[Match]) -> None:
    """Select the Unexpected: média da frequência relativa das propriedades no padrão."""
    by_pat: dict[str, list[Match]] = collections.defaultdict(list)
    for m in matches:
        by_pat[m.pattern.name].append(m)
    for ms in by_pat.values():
        cnt = collections.Counter(p for m in ms for p in set(m.props))
        for m in ms:
            fr = [cnt[p] / len(ms) for p in m.props]
            m.score = sum(fr) / len(fr) if fr else 1.0


# --- composição em histórias e dossiê ----------------------------------------------------
@dataclass
class Story:
    matches: list[Match]

    @property
    def people(self) -> set[int]:
        return set().union(*(m.people for m in self.matches))

    @property
    def score(self) -> float:
        return min(m.score for m in self.matches)

    @property
    def end(self) -> int:
        return max(m.end for m in self.matches)


SIGNIFICANT = {"tarefa_perigosa_fatal", "humor_fracassado", "humor_artefato", "retorno_fantasma",
               "vinculo_rompido", "vinculo_rompido_inverso", "assombracao", "obra_perdida"}


def compose(matches: list[Match]) -> list[Story]:
    """Junta casamentos que dividem personagens (padrões componíveis)."""
    stories: list[Story] = []
    for m in sorted(matches, key=lambda m: m.end):
        hit = [s for s in stories if s.people & m.people
               or any(o.pattern.name == m.pattern.name and abs(o.end - m.end) <= 7 * TICKS_PER_DAY for o in s.matches)]
        if not hit:
            stories.append(Story([m]))
            continue
        base = hit[0]
        base.matches.append(m)
        for s in hit[1:]:
            base.matches.extend(s.matches)
            stories.remove(s)
    return stories


def fact_line(c: Chronicle, label: str, e: Ev) -> str:
    who = c.name(e.who)
    a = e.attrs
    if e.kind == "CANCEL":
        s = f"{who} abandonou a tarefa \"{a.get('job')}\" por \"{a.get('reason')}\""
    elif e.kind == "MOOD":
        s = f"{who} foi tomado(a) por {MOOD_PT.get(a.get('mood'), a.get('mood'))}"
    elif e.kind in ("MELANCHOLY", "STRESS_REPORT"):
        s = f"{who} caiu em melancolia" + (" após o humor fracassar" if a.get("reason") == "failed_mood" else "")
    elif e.kind == "DEATH":
        s = f"{who} morreu por {DEATH_PT.get(a.get('cause'), a.get('cause'))}"
    elif e.kind == "DEATH_REPORT":
        s = f"{who} foi encontrado(a) morto(a), {REPORT_DEATH_PT.get(a.get('how'), a.get('how'))}"
    elif e.kind in ("REST", "REST_REPORT"):
        s = f"o fantasma de {who} foi posto para descansar"
    elif e.kind == "GHOST":
        s = f"{who} voltou como fantasma ({a.get('ghost')})"
    elif e.kind == "GHOST_REPORT":
        s = f"o fantasma de {who} passou a seguir {c.name(e.other)}" if e.other else f"o fantasma de {who} se ergueu e assombra a fortaleza"
    elif e.kind == "BOND":
        s = f"{who} e {c.name(e.other)} tornaram-se {'amantes' if a.get('bond') == 'LOVER' else 'cônjuges'}"
    elif e.kind in ("ARTIFACT", "ARTIFACT_REPORT"):
        s = f"{who} criou o artefato {a.get('artifact', '')}".rstrip()
    elif e.kind == "MISSING":
        s = f"{who} foi dado(a) como desaparecido(a) havia uma semana"
    elif e.kind == "MASTERPIECE":
        s = f"{who} fez uma obra-prima"
    elif e.kind == "MASTERWORK_LOST":
        s = f"uma obra-prima de {who} se perdeu"
    elif e.kind in ("JOB", "JOB_REPORT"):
        s = f"{who} passou a trabalhar como {a.get('job', '')}".rstrip()
    else:
        s = f"{who}: {e.kind}"
    return s


def context_events(c: Chronicle, people: set[int], lo: int, hi: int) -> list[Ev]:
    """Eventos dos mesmos personagens dentro do arco (passo 6: seguir a cadeia)."""
    keep = {"JOB", "JOB_REPORT", "CANCEL", "ARTIFACT_REPORT", "MOOD_REPORT", "MISSING", "MASTERPIECE",
            "DEATH_REPORT", "REST_REPORT", "GHOST_REPORT", "STRESS_REPORT"}
    out = []
    for e in c.events:
        if lo <= e.tick <= hi and e.kind in keep and (e.who in people or e.other in people):
            if e.kind == "CANCEL" and e.attrs.get("reason") not in ("Dangerous terrain", "Unconscious", "Went insane", "Taken by mood"):
                continue
            if e.kind == "MASTERPIECE":
                continue
            out.append(e)
    return out


FAMILY = {"MOOD_REPORT": "MOOD", "ARTIFACT_REPORT": "ARTIFACT", "JOB_REPORT": "JOB",
          "DEATH_REPORT": "DEATH", "STRESS_REPORT": "MELANCHOLY", "GHOST_REPORT": "GHOST", "REST_REPORT": "REST"}
PREFERRED = {"MOOD", "ARTIFACT", "JOB", "DEATH", "MELANCHOLY", "GHOST_REPORT"}


def dossier(c: Chronicle, s: Story) -> dict[str, Any]:
    core = {id(e): (lbl, e) for m in s.matches for lbl, e in m.events}
    lo = min(e.tick for _, e in core.values()) - TICKS_PER_MONTH
    hi = s.end
    for e in context_events(c, s.people, lo, hi):
        core.setdefault(id(e), ("contexto", e))
    items = sorted(core.values(), key=lambda le: (le[1].tick, le[1].source))
    facts: list[dict[str, Any]] = []
    index: dict[tuple, dict[str, Any]] = {}
    for lbl, e in items:
        fam = FAMILY.get(e.kind, e.kind)
        key = (e.date(), fam, e.who)
        line = fact_line(c, lbl, e)
        if key in index:                       # mesmo fato em duas fontes: junta as fontes
            f = index[key]
            f["fonte"] += f"; {e.source}"
            if e.text and not f["texto_original"]:
                f["texto_original"] = e.text
            if e.kind in PREFERRED:
                f["fato"] = line
            continue
        f = {"data": e.date(), "fato": line, "fonte": e.source, "texto_original": e.text or None, "papel": lbl}
        index[key] = f
        facts.append(f)
    people = []
    for hf in sorted(s.people):
        f = c.h.figures.get(hf, {})
        people.append({"hf": hf, "nome": f.get("name"), "nome_en": f.get("name_en"),
                       "sexo": {0: "F", 1: "M"}.get(f.get("sex")), "nascido": f.get("born_year"),
                       "morto": f.get("died_year")})
    return {"padroes": sorted({m.pattern.title for m in s.matches}),
            "propriedades": sorted({p for m in s.matches for p in m.props}),
            "pontuacao_stu": round(s.score, 3), "pessoas": people, "fatos": facts}


def sift(h: History) -> dict[str, Any]:
    c = Chronicle(h)
    matches = [m for p in PATTERNS for m in run_pattern(p, c)]
    stu_rank(matches)
    stories = [s for s in compose(matches) if any(m.pattern.name in SIGNIFICANT for m in s.matches)]
    stories.sort(key=lambda s: (s.score, -len(s.matches)))
    return {"forte": h.site(h.site_id), "eventos_na_cronica": len(c.events),
            "casamentos": collections.Counter(m.pattern.name for m in matches),
            "historias": [dossier(c, s) for s in stories]}


def to_markdown(r: dict[str, Any]) -> str:
    out = [f"# Story sifting: {r['forte']}", "",
           f"Crônica unificada com {r['eventos_na_cronica']} eventos (save e avisos). "
           f"Casamentos por padrão: " + ", ".join(f"{k} {v}" for k, v in sorted(r["casamentos"].items())) + ".", ""]
    for i, s in enumerate(r["historias"], 1):
        names = ", ".join(p["nome"] or "?" for p in s["pessoas"])
        out += [f"## História {i}: {names}", "",
                f"Padrões: {'; '.join(s['padroes'])}. Pontuação StU {s['pontuacao_stu']} (menor = mais inesperada).", ""]
        for j, f in enumerate(s["fatos"], 1):
            out.append(f"{j}. {f['data']}: {f['fato']} ({f['fonte']})")
        out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("history")
    ap.add_argument("--out", help="prefixo de saída (gera .json e .md)")
    a = ap.parse_args(argv)
    r = sift(History.load(a.history))
    prefix = Path(a.out) if a.out else Path(a.history).with_name(Path(a.history).stem.replace("historia", "sifting"))
    prefix.with_suffix(".json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    prefix.with_suffix(".md").write_text(to_markdown(r), encoding="utf-8")
    print(f"{r['forte']}: {len(r['historias'])} histórias -> {prefix}.md")


if __name__ == "__main__":
    main()
