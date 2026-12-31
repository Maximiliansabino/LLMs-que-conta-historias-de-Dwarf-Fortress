"""Organiza a história extraída por ``tedfa-history.lua`` (``runs/historia-*.json``).

Gera um Markdown com:

1. a linha do tempo da fortaleza, com data do jogo (eventos do histórico + avisos datados);
2. a vida dos membros antes da fundação (casamentos, aprendizados, humores, artefatos...);
3. o confronto gamelog × save: mortes que aparecem no gamelog mas foram desfeitas por
   recarga de save (o anão está vivo no mundo salvo);
4. o que não foi possível resolver.

Uso:  ``python -m tedfa.history runs/historia-<data>.json [--gamelog runs/historia-<data>.gamelog.txt]``

Regra: nada é inventado. Cada linha vem de um evento (``#id``) ou de um aviso (``aviso #id``)
e ids que o script não sabe nomear aparecem como ``#<id>``.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# json.loads tolerante ao Lua em locale pt-BR, que escreve 32,8 em vez de 32.8
# (mesma função de tedfa.adapters.dfhack_adapter, trazida para cá para o módulo rodar sozinho)
_LOCALE_DECIMAL = re.compile(r'(:\s*-?\d+),(\d+)(?=\s*[,}\]\r\n])')


def loads_locale_safe(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(_LOCALE_DECIMAL.sub(r"\1.\2", text))


TICKS_PER_DAY = 1200
TICKS_PER_MONTH = 33600
MONTHS = ["Granito", "Ardósia", "Felsito", "Hematita", "Malaquita", "Galena",
          "Calcário", "Arenito", "Madeira", "Pedra-da-lua", "Opala", "Obsidiana"]

# campos que guardam id de figura histórica (o resto — raça, casta, papel, identidade — não)
HF_FIELDS = {"hf", "hfid", "histfig", "hf_target", "victim_hf", "slayer_hf", "seeker_hf",
             "target_hf", "giver_hf", "receiver_hf", "creator_hfid", "maker", "woundee",
             "wounder", "trickster", "corruptor_hf", "competitor_hf", "winner_hf",
             "attacker_hf", "histfig1", "histfig2", "builder_hf", "appointer_hfid",
             "promise_to_hfid", "actor_hfid", "snatcher_hf", "doer_hf", "student_hf",
             "teacher_hf", "attacker_general_hf", "defender_general_hf"}
NOT_HF_SUFFIXES = ("_race", "_caste", "_identity", "_role", "_entity", "_civ", "_name")
ENTITY_FIELDS = {"civ", "entity", "source", "destination", "receiver_entity", "giver_entity",
                 "maker_entity", "defender_civ", "attacker_civ", "site_civ"}

DEATH_PT = {"OLD_AGE": "velhice", "HUNGER": "fome", "THIRST": "sede", "SHOT": "flechada",
            "BLEED": "hemorragia", "DROWN": "afogamento", "SUFFOCATE": "sufocamento",
            "STRUCK_DOWN": "golpeado até a morte", "SCUTTLE": "afundamento", "COLLISION": "colisão",
            "MAGMA": "magma", "MAGMA_MIST": "névoa de magma", "DRAGONFIRE": "fogo de dragão",
            "FIRE": "fogo", "SCALD": "escaldadura", "CAVEIN": "desabamento", "DRAWBRIDGE": "ponte levadiça",
            "FALLING_ROCKS": "queda de pedras", "CHASM": "abismo", "CAGE": "jaula", "MURDER": "assassinato",
            "TRAP": "armadilha", "VANISH": "desaparecimento", "QUIT": "desistência", "ABANDON": "abandono",
            "HEAT": "calor", "COLD": "frio", "SPIKE": "espeto", "ENCASE_LAVA": "lava", "ENCASE_MAGMA": "magma",
            "ENCASE_ICE": "gelo", "BEHEAD": "decapitação", "CRUCIFY": "crucificação", "BURY_ALIVE": "enterrado vivo",
            "DROWN_ALT": "afogamento", "BURN_ALIVE": "queimado vivo", "FEED_TO_BEASTS": "dado às feras",
            "HACK_TO_PIECES": "esquartejado", "LEAVE_OUT_IN_AIR": "deixado ao relento",
            "BOIL": "fervido", "MELT": "derretido", "CONDENSE": "condensado", "SOLIDIFY": "solidificado",
            "INFECTION": "infecção", "MEMORIALIZE": "posto para descansar (memorial)", "SCARE": "susto",
            "DARKNESS": "escuridão", "COLLAPSE": "colapso", "DRAIN_BLOOD": "sangue drenado",
            "SLAUGHTER": "abatido", "VEHICLE": "veículo", "FALLING_OBJECT": "objeto em queda"}
MOOD_PT = {"Fey": "humor feérico", "Secretive": "humor sigiloso", "Possessed": "possessão",
           "Macabre": "humor macabro", "Fell": "humor funesto", "Melancholy": "melancolia",
           "Raving": "loucura delirante", "Berserk": "fúria assassina", "Baby": "humor infantil",
           "Traumatized": "trauma"}
LINK_PT = {"SPOUSE": ("casou-se com", "teve removido o vínculo de cônjuge com"),
           "LOVER": ("tornou-se amante de", "deixou de ser amante de"),
           "MASTER": ("tornou-se aprendiz de", "deixou de ser aprendiz de"),
           "FORMER_MASTER": ("concluiu o aprendizado com", "—"),
           "APPRENTICE": ("tomou como aprendiz", "dispensou o aprendiz"),
           "FORMER_APPRENTICE": ("teve como aprendiz", "—"),
           "PET_OWNER": ("(animal) passou a pertencer a", "(animal) deixou de pertencer a"),
           "DEITY": ("passou a cultuar", "deixou de cultuar"),
           "PRISONER": ("foi aprisionado por", "foi solto por")}
ANIMAL_RACES_HINT = ("DOG", "CAT", "RABBIT", "BIRD_", "CAVY", "SHEEP", "COW", "YAK", "GOAT",
                     "PIG", "HORSE", "DONKEY", "LLAMA", "ALPACA", "MULE", "WATER_BUFFALO", "TURKEY")
# avisos que entram na linha do tempo (o resto — combate, cancelamentos, minérios — fica de fora)
REPORT_TYPES = {"EMBARK_MESSAGE", "CITIZEN_DEATH", "STRANGE_MOOD", "MOOD_BUILDING_CLAIMED",
                "ARTIFACT_BEGUN", "MADE_ARTIFACT", "D_MIGRANTS_ARRIVAL", "MIGRANT_ARRIVAL",
                "CARAVAN_ARRIVAL", "LIAISON_ARRIVAL", "DIPLOMAT_ARRIVAL", "CAVE_COLLAPSE",
                "CITIZEN_BECOMES_SOLDIER", "SOMEBODY_GROWS_UP", "GUEST_ARRIVAL", "PET_DEATH",
                "BIRTH_CITIZEN", "ELECTION_RESULTS", "NOBLE_APPOINTED", "GHOST_ATTACK",
                "GHOST_APPEARED", "MANDATE", "CONFLICT_CONVERSATION", "BERSERK_CITIZEN",
                "MARRIAGE", "PET_LOSES_DEAD_OWNER", "MIGRANTS_NONE", "MOOD_FAILED"}


def fmt_date(year: int | None, seconds: int | None) -> str:
    if year is None:
        return "data desconhecida"
    if seconds is None or seconds < 0:
        return f"ano {year}"
    m = min(11, seconds // TICKS_PER_MONTH)
    day = seconds % TICKS_PER_MONTH // TICKS_PER_DAY + 1
    return f"{day:>2} {MONTHS[m]} {year}"


def sort_key(year: int | None, seconds: int | None) -> tuple[int, int]:
    return (year if year is not None else -10**9, seconds if seconds is not None and seconds >= 0 else -1)


def is_hf_field(name: str) -> bool:
    if name.endswith(NOT_HF_SUFFIXES):
        return False
    return name in HF_FIELDS or name.endswith("_hf") or name.endswith("_hfid")


def hf_ids(event: dict[str, Any]) -> list[int]:
    out: list[int] = []
    for k, v in event.items():
        if not is_hf_field(k):
            continue
        if isinstance(v, bool):
            continue
        if isinstance(v, int) and v >= 0:
            out.append(v)
        elif isinstance(v, list):
            out.extend(x for x in v if isinstance(x, int) and x >= 0)
    return out


@dataclass
class History:
    raw: dict[str, Any]
    figures: dict[int, dict[str, Any]] = field(default_factory=dict)
    artifacts: dict[int, dict[str, Any]] = field(default_factory=dict)
    sites: dict[int, dict[str, Any]] = field(default_factory=dict)
    entities: dict[int, dict[str, Any]] = field(default_factory=dict)
    identities: dict[int, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> "History":
        raw = loads_locale_safe(Path(path).read_text(encoding="utf-8"))
        h = cls(raw)
        h.figures = {f["hf_id"]: f for f in raw.get("figures", [])}
        h.artifacts = {a["artifact_id"]: a for a in raw.get("artifacts", [])}
        h.sites = {s["site_id"]: s for s in raw.get("sites", [])}
        h.entities = {e["entity_id"]: e for e in raw.get("entities", [])}
        h.identities = {i["identity_id"]: i for i in raw.get("identities", [])}
        return h

    # --- quem é da fortaleza -------------------------------------------------
    @property
    def site_id(self) -> int:
        return self.raw["site_id"]

    @property
    def members(self) -> set[int]:
        return {i for i, f in self.figures.items() if f.get("member")}

    def is_animal(self, hf: int) -> bool:
        race = (self.figures.get(hf) or {}).get("race") or ""
        return race.startswith(ANIMAL_RACES_HINT)

    def relevant(self, e: dict[str, Any]) -> str | None:
        """Refaz o filtro do Lua sem os falsos positivos (raça = número de figura etc.)."""
        if e.get("site") == self.site_id:
            return "site"
        if any(h in self.members for h in hf_ids(e)):
            return "member"
        return None

    def events(self) -> list[dict[str, Any]]:
        out = []
        for e in self.raw.get("events", []):
            why = self.relevant(e)
            if why:
                out.append({**e, "matched": why})
        out.sort(key=lambda e: (sort_key(e.get("year"), e.get("seconds")), e.get("id", 0)))
        return out

    def founding(self) -> tuple[int | None, int | None]:
        for e in self.events():
            if e["type"] == "CREATED_SITE" and e.get("site") == self.site_id:
                return e.get("year"), e.get("seconds")
        for r in self.raw.get("reports", []):
            if r.get("type") == "EMBARK_MESSAGE":
                return r.get("year"), r.get("time")
        return None, None

    # --- nomes ------------------------------------------------------------------
    def hf(self, i: int | None) -> str:
        if i is None or i < 0:
            return "alguém"
        f = self.figures.get(i)
        if not f:
            return f"#{i}"
        name = f.get("name") or f.get("name_en") or f"#{i}"
        race = f.get("race") or ""
        tag = "" if race in ("DWARF", "") else f" ({race.lower().replace('_', ' ')})"
        return f"{name}{tag}"

    def art(self, i: int | None) -> str:
        a = self.artifacts.get(i) if i is not None else None
        if not a:
            return f"artefato #{i}"
        item = a.get("item") or ""
        return f"{a.get('name') or a.get('name_en')}" + (f" ({item})" if item and a.get("name") not in item else "")

    def site(self, i: int | None) -> str:
        s = self.sites.get(i) if i is not None else None
        return s.get("name") or s.get("name_en") if s else (f"lugar #{i}" if i is not None and i >= 0 else "")

    def ent(self, i: int | None) -> str:
        e = self.entities.get(i) if i is not None else None
        return (e.get("name") or e.get("name_en")) if e else f"entidade #{i}"

    def ident(self, i: int | None) -> str:
        x = self.identities.get(i) if i is not None else None
        return x.get("name") if x and x.get("name") else f"identidade #{i}"

    # --- frases -----------------------------------------------------------------
    def describe(self, e: dict[str, Any]) -> str:
        t = e["type"]
        g = e.get
        where = f" em {self.site(g('site'))}" if g("site", -1) >= 0 and g("site") != self.site_id else ""
        if t == "HIST_FIGURE_DIED":
            cause = g("death_cause_name") or str(g("death_cause"))
            if cause == "MEMORIALIZE":
                return f"{self.hf(g('victim_hf'))} foi posto para descansar (memorial){where}"
            killer = f", morto por {self.hf(g('slayer_hf'))}" if g("slayer_hf", -1) >= 0 else ""
            return f"{self.hf(g('victim_hf'))} morreu: {DEATH_PT.get(cause, cause.lower())}{killer}{where}"
        if t == "CHANGE_HF_MOOD":
            mood = g("mood_name") or str(g("mood"))
            why = " depois de não completar o humor estranho" if g("reason_name") == "failed_mood" else ""
            return f"{self.hf(g('histfig'))} entrou em {MOOD_PT.get(mood, mood)}{why}{where}"
        if t == "ARTIFACT_CREATED":
            return f"{self.hf(g('creator_hfid'))} criou o artefato {self.art(g('artifact_id'))}{where}"
        if t == "ARTIFACT_CLAIM_FORMED":
            claim = {"Heirloom": "herança de família", "Symbol": "símbolo", "Treasure": "tesouro pessoal"}.get(
                g("claim_type_name"), g("claim_type_name"))
            return f"{self.hf(g('histfig'))} reivindicou {self.art(g('artifact'))} como {claim}"
        if t == "ARTIFACT_GIVEN":
            to = self.hf(g("receiver_hf")) if g("receiver_hf", -1) >= 0 else self.ent(g("receiver_entity"))
            return f"{self.hf(g('giver_hf'))} entregou {self.art(g('artifact'))} a {to}"
        if t == "ARTIFACT_STORED":
            return f"{self.art(g('artifact'))} foi guardado{where or ' na fortaleza'}"
        if t == "HIST_FIGURE_REVIVED":
            return f"{self.hf(g('histfig'))} voltou como fantasma ({g('ghost_type_name')}){where}"
        if t in ("ADD_HF_HF_LINK", "REMOVE_HF_HF_LINK"):
            add, rem = LINK_PT.get(g("type_name"), (f"ligou-se ({g('type_name')}) a", f"desligou-se ({g('type_name')}) de"))
            return f"{self.hf(g('hf'))} {add if t.startswith('ADD') else rem} {self.hf(g('hf_target'))}"
        if t == "HF_RELATIONSHIP_DENIED":
            return (f"{self.hf(g('seeker_hf'))} pediu para ser {str(g('type_name')).lower()} de "
                    f"{self.hf(g('target_hf'))} e foi recusado{where}")
        if t == "HFS_FORMED_INTRIGUE_RELATIONSHIP":
            disguise = f" (disfarçado como {self.ident(g('corruptor_identity'))})" if g("corruptor_identity", -1) >= 0 else ""
            return (f"intriga: {self.hf(g('corruptor_hf'))}{disguise} aliciou {self.hf(g('target_hf'))} "
                    f"(papéis: {g('corruptor_role_name')} → {g('target_role_name')}){where}")
        if t == "HFS_FORMED_REPUTATION_RELATIONSHIP":
            return (f"{self.hf(g('histfig1'))} e {self.hf(g('histfig2'))} formaram laço de reputação "
                    f"({g('rep1_name')} / {g('rep2_name')}){where}")
        if t == "ASSUME_IDENTITY":
            return (f"{self.hf(g('trickster'))} assumiu uma identidade falsa ({self.ident(g('identity'))}) "
                    f"diante de {self.ent(g('target'))}")
        if t == "MERCHANT":
            return (f"caravana de {self.ent(g('source'))} negociou com {self.ent(g('destination'))} "
                    f"(valor {g('goods_value_initial')} → {g('goods_value_end')})")
        if t == "COMPETITION":
            win = ", ".join(self.hf(x) for x in g("winner_hf") or [])
            n = len(g("competitor_hf") or [])
            return f"competição de {self.ent(g('entity'))}{where}: {n} competidores, venceu {win or '?'}"
        if t == "WRITTEN_CONTENT_COMPOSED":
            if g("content_title"):
                form = f", {str(g('content_form')).lower()}" if g("content_form") else ""
                return f"{self.hf(g('histfig'))} compôs \"{g('content_title')}\"{form}{where}"
            return f"{self.hf(g('histfig'))} compôs uma obra escrita (#{g('content')}){where}"
        if t == "KNOWLEDGE_DISCOVERED":
            return f"{self.hf(g('hf'))} fez uma descoberta{where}"
        if t == "HIST_FIGURE_WOUNDED":
            lost = ", perdendo a parte do corpo" if g("part_lost") else ""
            return (f"{self.hf(g('woundee'))} foi ferido por {self.hf(g('wounder'))} "
                    f"({str(g('injury_type_name')).lower()}{lost}){where}")
        if t == "CHANGE_HF_STATE":
            reason = f", motivo: {g('reason_name')}" if g("reason_name") not in (None, "none") else ""
            return f"{self.hf(g('hfid'))} passou a ser {g('state_name')}{where or (f' em {self.site(self.site_id)}' if g('site') == self.site_id else '')}{reason}"
        if t == "CHANGE_HF_JOB":
            return f"{self.hf(g('hfid'))} trocou de ofício: {str(g('old_job_name')).lower()} → {str(g('new_job_name')).lower()}{where}"
        if t in ("ADD_HF_ENTITY_LINK", "REMOVE_HF_ENTITY_LINK"):
            verb = "entrou em" if t.startswith("ADD") else "saiu de"
            what = str(g("link_type_name")).lower()
            pos = (f" ({g('position_name')})" if g("position_name") else f" (cargo #{g('position_id')})") \
                if g("position_id", -1) >= 0 else ""
            return f"{self.hf(g('histfig'))} {verb} {self.ent(g('civ'))} como {what}{pos}"
        if t in ("ADD_HF_SITE_LINK", "REMOVE_HF_SITE_LINK"):
            verb = "passou a" if t.startswith("ADD") else "deixou de"
            return f"{self.hf(g('histfig'))} {verb} ter vínculo ({str(g('type_name')).lower()}) com {self.site(g('site'))}"
        if t == "ITEM_STOLEN":
            return f"{self.hf(g('histfig'))} roubou um item ({str(g('item_type_name')).lower()}){where}"
        if t == "MASTERPIECE_LOST":
            return f"uma obra-prima foi perdida ({str(g('method_name')).lower()}){where}"
        if t == "ENTITY_CREATED":
            return f"uma nova entidade ({self.ent(g('entity'))}) foi criada{where or ' na fortaleza'}"
        if t == "CREATED_SITE":
            return f"{self.ent(g('civ'))} fundou {self.site(g('site'))}"
        if t.startswith("MASTERPIECE_CREATED"):
            return f"{self.hf(g('maker'))} fez uma obra-prima ({str(g('item_type_name') or 'comida').lower()}, {g('skill_at_time_name')})"
        rest = {k: v for k, v in e.items() if k not in ("type", "id", "year", "seconds", "matched")
                and v not in (-1, None, [])}
        return f"{t}: {rest}"


# --- gamelog × save --------------------------------------------------------------
DEATH_LINE = re.compile(r"^(?P<who>[^,]+?)(?:, [^,]+?)? has been found(?: dead)?(?:, (?P<how>[^.]+))?\.")


def gamelog_deaths(lines: Iterable[str]) -> list[tuple[int, str, str]]:
    """(nº da linha, nome, texto) das mortes de pessoas no gamelog (animais '(Tame)' fora)."""
    out = []
    for n, ln in enumerate(lines, 1):
        if "has been found" not in ln or "(Tame)" in ln or ln.startswith("The "):
            continue
        m = DEATH_LINE.match(ln.strip())
        if m:
            out.append((n, m.group("who").strip(), ln.strip()))
    return out


def reconcile_deaths(h: History, gamelog_lines: list[str]) -> list[dict[str, Any]]:
    by_name: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for f in h.figures.values():
        if f.get("member"):
            by_name[f.get("name", "")].append(f)
    rows = []
    seen: dict[str, list[int]] = collections.defaultdict(list)
    for n, who, text in gamelog_deaths(gamelog_lines):
        seen[who].append(n)
    for who, lns in seen.items():
        cands = by_name.get(who, [])
        if not cands:
            status, detail = "não encontrado no save", ""
        elif len(cands) > 1:
            status, detail = "nome ambíguo", ", ".join(f"#{c['hf_id']}" for c in cands)
        else:
            f = cands[0]
            if f.get("died_year", -1) >= 0:
                status, detail = "morte confirmada no save", f"ano {f['died_year']}"
            else:
                status, detail = "desfeita por recarga: vivo no save", ""
        rows.append({"name": who, "gamelog_lines": lns, "status": status, "detail": detail})
    return rows


# --- obras e imagens (tedfa-works.lua) ------------------------------------------------
TYPE_PT = {"Poem": "poema", "MusicalComposition": "composição musical", "Choreography": "coreografia",
           "Essay": "ensaio", "Novel": "romance", "Guide": "guia", "ShortStory": "conto",
           "Play": "peça", "Biography": "biografia", "Autobiography": "autobiografia",
           "Chronicle": "crônica", "Letter": "carta", "Manual": "manual", "Dictionary": "dicionário",
           "Encyclopedia": "enciclopédia", "Treatise": "tratado", "ComparativeBiography": "biografia comparada",
           "CulturalHistory": "história cultural", "CulturalComparison": "comparação cultural",
           "AlternateHistory": "história alternativa", "TreatiseOnTechnologicalEvolution": "tratado técnico",
           "Dialog": "diálogo", "StarChart": "carta celeste", "StarCatalogue": "catálogo de estrelas",
           "Atlas": "atlas", "Genealogy": "genealogia", "Lexicon": "léxico", "BiographicalDictionary": "dicionário biográfico",
           "Unknown": "obra"}


def load_works(h: History, path: str | Path) -> dict[str, Any]:
    """Lê works.json e acrescenta ao History as figuras e eventos citados pelas obras/imagens."""

    w = loads_locale_safe(Path(path).read_text(encoding="utf-8"))
    for f in w.get("figures", []):
        h.figures.setdefault(f["hf_id"], f)
    w["_events"] = {e.get("id"): e for e in w.get("events", []) if e.get("id") is not None}
    w["_forms"] = {(f.get("kind"), f.get("form_id")): f for f in w.get("forms", [])}
    return w


def describe_ref(h: History, w: dict[str, Any], r: dict[str, Any]) -> str:
    t = r.get("ref_type") or "?"
    if r.get("event_id", -1) >= 0:
        ev = w["_events"].get(r["event_id"])
        if ev and ev.get("type"):
            return f"o evento de {fmt_date(ev.get('year'), ev.get('seconds')).strip()}: {h.describe(ev)} (#{r['event_id']})"
        return f"evento #{r['event_id']}"
    if r.get("hist_figure_id", -1) >= 0:
        return h.hf(r["hist_figure_id"])
    if r.get("site_id", -1) >= 0:
        return r.get("site_name") or h.site(r["site_id"])
    if r.get("written_content_id", -1) >= 0:
        return f"a obra \"{r.get('written_title') or '#' + str(r['written_content_id'])}\""
    if r.get("entity_id", -1) >= 0:
        return r.get("entity_name") or h.ent(r["entity_id"])
    if r.get("artifact_id", -1) >= 0:
        return f"o artefato {r.get('artifact_name') or r['artifact_id']}"
    rest = {k: v for k, v in r.items() if k not in ("ref_type",) and v not in (-1, None, [], 0)}
    return f"{t.lower()} {rest}" if rest else t.lower()


def describe_image(h: History, im: dict[str, Any]) -> str:
    if not im.get("loaded"):
        return f"imagem #{im.get('art_id')}:{im.get('art_subid')} (o jogo não carregou os dados)"
    els = []
    for e in im.get("elements", []):
        if e.get("histfig", -1) >= 0:
            who = h.hf(e["histfig"])
        elif e.get("race_id"):
            who = e["race_id"].lower().replace("_", " ")
        elif e.get("plant"):
            who = e["plant"].lower()
        elif e.get("shape"):
            who = e["shape"].lower()
        elif e.get("item_type_name"):
            who = e["item_type_name"].lower()
        else:
            who = (e.get("element_type") or "elemento").lower()
        n = e.get("count") or 1
        els.append(f"{n}× {who}" if n > 1 else who)
    acts = []
    for p in im.get("properties", []):
        verb = p.get("verb_name") or str(p.get("verb"))
        s_i, o_i = p.get("subject", -1), p.get("object", -1)
        subj = els[s_i] if isinstance(s_i, int) and 0 <= s_i < len(els) else "?"
        if isinstance(o_i, int) and 0 <= o_i < len(els):
            acts.append(f"{subj} — {verb} — {els[o_i]}")
        else:
            acts.append(f"{subj} — {verb}")
    parts = []
    if im.get("name"):
        parts.append(f"\"{im['name']}\"" + (f" (\"{im['name_en']}\")" if im.get("name_en") and im["name_en"] != im["name"] else ""))
    if els:
        parts.append("mostra " + ", ".join(els))
    if acts:
        parts.append("; ".join(acts))
    return " · ".join(parts) or "imagem sem elementos legíveis"


def works_markdown(h: History, w: dict[str, Any]) -> list[str]:
    L: list[str] = []
    composed = {e.get("content"): e for e in h.raw.get("events", []) if e.get("type") == "WRITTEN_CONTENT_COMPOSED"}
    L.append("## 5. Obras escritas e imagens")
    L.append("")
    L.append("O jogo não guarda o texto das obras: só título, tipo, forma, tons e assuntos. "
             "Os versos não existem no save.")
    L.append("")
    writings = w.get("writings", [])
    by_author: dict[int, list[dict[str, Any]]] = collections.defaultdict(list)
    for x in writings:
        by_author[x.get("author", -1)].append(x)
    L.append(f"### Obras escritas ({len(writings)})")
    L.append("")
    for author in sorted(by_author, key=lambda a: (not (h.figures.get(a) or {}).get("member"), h.hf(a))):
        L.append(f"**{h.hf(author)}**")
        for x in sorted(by_author[author], key=lambda x: (composed.get(x.get("id"), {}).get("year") or 0)):
            ev = composed.get(x.get("id"))
            when = f", {fmt_date(ev.get('year'), ev.get('seconds')).strip()}" if ev else ""
            where = f" em {h.site(ev.get('site'))}" if ev and ev.get("site", -1) >= 0 else ""
            tipo = TYPE_PT.get(x.get("type_name"), (x.get("type_name") or "obra").lower())
            bits = [f"\"{x.get('title')}\" — {tipo}{when}{where}"]
            for kind in ("poetic", "musical", "dance"):
                fid = x.get(f"{kind}_form")
                if isinstance(fid, int) and fid >= 0:
                    f = w["_forms"].get((kind, fid))
                    nm = f.get("name") if f else f"#{fid}"
                    bits.append(f"forma {nm}" + (f" (\"{f['name_en']}\")" if f and f.get("name_en") else ""))
            if x.get("styles"):
                bits.append("tom: " + ", ".join(f"{s['style']}" + (f" ({s['strength']})" if s.get("strength") is not None else "")
                                                  for s in x["styles"]))
            if x.get("refs"):
                bits.append("assunto: " + "; ".join(describe_ref(h, w, r) for r in x["refs"]))
            if x.get("held_in"):
                bits.append(f"exemplar na fortaleza: {x['held_in']}")
            if x.get("page_end") and x.get("page_start") is not None and x["page_end"] >= x["page_start"] > 0:
                bits.append(f"{x['page_end'] - x['page_start'] + 1} páginas")
            L.append(f"- {' · '.join(bits)}  `obra #{x.get('id')}`")
        L.append("")
    forms = w.get("forms", [])
    if forms:
        L.append(f"### Formas citadas ({len(forms)})")
        L.append("")
        for f in forms:
            attrs = {k: v for k, v in f.items() if k.endswith("_name") and v}
            L.append(f"- {f.get('kind')}: {f.get('name')} (\"{f.get('name_en')}\")"
                     + (f" — {attrs}" if attrs else "") + f"  `forma #{f.get('form_id')}`")
        L.append("")
    images = w.get("images", [])
    L.append(f"### Imagens ({len(images)}; {sum(1 for i in images if i.get('loaded'))} lidas)")
    L.append("")
    for im in images:
        maker = h.hf(im.get("maker")) if im.get("maker", -1) >= 0 else "?"
        where = im.get("item") or ("gravura na parede/piso" if im.get("source") == "engraving" else "objeto")
        ev = w["_events"].get(im.get("event")) if im.get("event", -1) >= 0 else None
        retrata = f" · retrata {fmt_date(ev.get('year'), ev.get('seconds')).strip()}: {h.describe(ev)} (#{im['event']})" if ev else ""
        L.append(f"- {where}, por {maker}: {describe_image(h, im)}{retrata}  `imagem {im.get('art_id')}:{im.get('art_subid')}`")
    L.append("")
    return L


# --- relatório ----------------------------------------------------------------------
def build_markdown(h: History, gamelog_lines: list[str] | None = None,
                   works: dict[str, Any] | None = None) -> str:
    evs = h.events()
    fy, fs = h.founding()
    site = h.sites.get(h.site_id, {})
    members = h.members
    people = {i for i in members if not h.is_animal(i)}
    L: list[str] = []
    L.append(f"# História de {site.get('name', 'fortaleza')} (\"{site.get('name_en', '')}\") — extraída do save")
    L.append("")
    L.append(f"- Versão do jogo: {h.raw.get('df_version')}; data atual no jogo: {fmt_date(h.raw.get('cur_year'), h.raw.get('cur_year_tick'))}")
    L.append(f"- Fundação: {fmt_date(fy, fs)}")
    L.append(f"- Membros com figura histórica: {len(members)} ({len(people)} pessoas, {len(members) - len(people)} animais)")
    L.append(f"- Eventos do mundo examinados: {h.raw.get('events_scanned')}; ligados à fortaleza ou a seus membros: {len(evs)}")
    L.append(f"- Avisos datados ainda guardados no save: {len(h.raw.get('reports', []))}")
    L.append("- Cada linha cita o evento (`#id`) ou o aviso (`aviso #id`) de onde veio.")
    L.append("")

    # 1. linha do tempo da fortaleza
    L.append("## 1. Linha do tempo da fortaleza")
    L.append("")
    period = [e for e in evs if fy is None or sort_key(e.get("year"), e.get("seconds")) >= sort_key(fy, -1)]
    masters = collections.Counter()
    pets = 0
    travels: collections.Counter = collections.Counter()
    stored_seen: set[int] = set()
    items: list[tuple[tuple[int, int], str]] = []
    for e in period:
        t = e["type"]
        if t.startswith("MASTERPIECE_CREATED"):
            masters[(e.get("maker"), e.get("skill_at_time_name"))] += 1
            continue
        if t in ("ADD_HF_HF_LINK", "REMOVE_HF_HF_LINK") and e.get("type_name") == "PET_OWNER":
            pets += 1
            continue
        if t == "ARTIFACT_STORED":
            if e.get("artifact") in stored_seen:
                continue
            stored_seen.add(e.get("artifact"))
        if t == "CHANGE_HF_STATE" and e.get("site") != h.site_id:
            travels[e.get("hfid")] += 1   # andanças de membros (ainda) fora da fortaleza
            continue
        if t in ("ADD_HF_ENTITY_LINK", "REMOVE_HF_ENTITY_LINK") and e.get("link_type_name") == "MEMBER":
            continue  # entrar no governo do sítio / sair da civilização de origem = chegada (já na linha 'settler')
        if t == "CHANGE_HF_JOB" and e.get("old_job_name") == "STANDARD":
            continue  # profissão inicial de quem chega
        items.append((sort_key(e.get("year"), e.get("seconds")), f"{fmt_date(e.get('year'), e.get('seconds'))} · {h.describe(e)}  `#{e['id']}`"))
    rep_index: dict[tuple[str, str], int] = {}
    for r in h.raw.get("reports", []):
        if r.get("type") in REPORT_TYPES and not r.get("continuation") and "example" not in r.get("text", ""):
            text = re.sub(r"\[[A-Z]:[^\]]*\]|\[B\]", " ", r.get("text", "")).strip()
            text = re.sub(r"\s+", " ", text)
            if r.get("type") == "EMBARK_MESSAGE":
                text = text[:220] + ("…" if len(text) > 220 else "")
            key = (fmt_date(r.get("year"), r.get("time")), text)
            if key in rep_index:  # mesmo aviso repetido no mesmo dia: uma linha só, com contagem
                i = rep_index[key]
                k, line = items[i]
                m = re.search(r" \(×(\d+)\)  `", line)
                n = int(m.group(1)) + 1 if m else 2
                line = re.sub(r"( \(×\d+\))?  `aviso #(\d+)`$", f" (×{n})  `aviso #\\2`", line)
                items[i] = (k, line)
                continue
            rep_index[key] = len(items)
            items.append((sort_key(r.get("year"), r.get("time")), f"{key[0]} · _aviso:_ {text}  `aviso #{r['id']}`"))
    items.sort(key=lambda x: x[0])
    L.extend(f"- {s}" for _, s in items)
    L.append("")
    if masters:
        L.append("**Obras-primas no período** (por artesão e nível de habilidade na época):")
        L.append("")
        for (maker, skill), n in masters.most_common():
            L.append(f"- {h.hf(maker)} — {n} ({skill})")
        L.append("")
    if pets:
        L.append(f"Animais que ganharam dono no período: {pets} vínculos.")
        L.append("")
    if travels:
        L.append("Andanças de membros fora da fortaleza no período (mudanças de estado em outros lugares, "
                 "omitidas acima): " + ", ".join(f"{h.hf(i)} ({n})" for i, n in travels.most_common()))
        L.append("")

    # 2. antes da fundação
    L.append("## 2. Antes da fundação: a vida dos membros")
    L.append("")
    before = [e for e in evs if fy is not None and sort_key(e.get("year"), e.get("seconds")) < sort_key(fy, -1)]
    per: dict[int, list[dict[str, Any]]] = collections.defaultdict(list)
    for e in before:
        for x in set(hf_ids(e)):
            if x in people:
                per[x].append(e)
    order = sorted(per, key=lambda i: (-len(per[i]), h.hf(i)))
    for i in order:
        f = h.figures[i]
        died = f" — morreu no ano {f['died_year']}" if f.get("died_year", -1) >= 0 else ""
        L.append(f"### {h.hf(i)} (nasc. ano {f.get('born_year')}{died})")
        last = None
        for e in per[i]:
            line = f"{fmt_date(e.get('year'), e.get('seconds'))} · {h.describe(e)}  `#{e['id']}`"
            if line != last:
                L.append(f"- {line}")
            last = line
        L.append("")
    quiet = sorted(people - set(per), key=h.hf)
    if quiet:
        L.append(f"Sem eventos antes da fundação ({len(quiet)}): " + ", ".join(h.hf(i) for i in quiet))
        L.append("")

    # 3. gamelog × save
    if gamelog_lines is not None:
        L.append("## 3. Gamelog × save: mortes")
        L.append("")
        L.append("O gamelog guarda tudo o que foi exibido, inclusive o que aconteceu antes de uma recarga de save. "
                 "O save só guarda a linha do tempo que valeu.")
        L.append("")
        L.append("| nome | linhas do gamelog | situação no save |")
        L.append("|---|---|---|")
        for row in reconcile_deaths(h, gamelog_lines):
            L.append(f"| {row['name']} | {', '.join(map(str, row['gamelog_lines']))} | {row['status']} {row['detail']} |")
        L.append("")

    if works is not None:
        L.extend(works_markdown(h, works))

    # 4. lacunas
    L.append("## 4. O que não foi resolvido" if works is None else "## 6. O que não foi resolvido")
    L.append("")
    L.append("- Eventos sem dia (`ano N`) são registrados pelo jogo só com o ano (comum em casamentos e mudanças de estado fora do mapa).")
    if not any(e.get("content_title") for e in evs):
        L.append("- Obras escritas aparecem só pelo número (`#content`): esta extração não leu os títulos.")
    if not any(e.get("position_name") for e in evs):
        L.append("- Cargos aparecem só pelo número (`cargo #N`): esta extração não leu os nomes dos cargos.")
    L.append("- 'Vínculo de cônjuge removido' é o registro do jogo; ele não diz o motivo.")
    L.append("- Os avisos datados são os que o save ainda guarda; avisos antigos são descartados pelo jogo.")
    if not h.identities:
        L.append("- Identidades falsas aparecem só pelo número (extração anterior à leitura de identidades).")
    L.append("")
    return "\n".join(L)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="tedfa-historia", description="organiza runs/historia-*.json")
    ap.add_argument("json")
    ap.add_argument("--gamelog", default=None, help="gamelog.txt (cp437) para o confronto de mortes")
    ap.add_argument("--works", default=None, help="works.json de tedfa-works.lua (obras e imagens)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    src = Path(args.json)
    h = History.load(src)
    gl = None
    glp = Path(args.gamelog) if args.gamelog else src.with_suffix(".gamelog.txt")
    if glp.exists():
        gl = glp.read_bytes().decode("cp437", errors="replace").splitlines()
    works = None
    wp = Path(args.works) if args.works else src.with_suffix(".works.json")
    if wp.exists():
        works = load_works(h, wp)
    out = Path(args.out) if args.out else src.with_suffix(".md")
    out.write_text(build_markdown(h, gl, works), encoding="utf-8")
    print(f"gravado: {out}")


if __name__ == "__main__":
    main()
