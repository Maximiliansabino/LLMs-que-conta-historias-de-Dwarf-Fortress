"""Julgamento cego: cada juiz avalia todas as histórias, inclusive as da própria família, sem saber quem escreveu.

Passos:
    python julgar.py --cegar                 # sorteia um código para cada história (cegas/Txx.md)
    python julgar.py                         # todos os juízes de modelos.json julgam todas as histórias
    python julgar.py --juizes gpt --limite 2 # teste rápido

O sorteio fica em gabarito-codigos.json (código -> autor). Os juízes recebem só o texto da história,
sem título de arquivo nem metadados. Julgamentos já feitos são pulados.
Saída: julgamentos/<juiz>/<Txx>.json. Cada chamada grava uma linha em custos.csv.
"""
import argparse, json, random, re
from estudo_comum import AQUI, avisar_contexto_usuario, carregar_modelos, chamar, registrar_custo

NOTAS = ["coerencia_1", "coerencia_2", "engajamento_1", "engajamento_2", "empatia_1", "empatia_2",
         "surpresa_1", "surpresa_2", "drama_1", "drama_2", "clareza_1", "clareza_2"]
ESQUEMA = {
    "type": "object",
    "properties": {
        "notas": {"type": "object", "properties": {k: {"type": "integer", "minimum": 1, "maximum": 7} for k in NOTAS},
                  "required": NOTAS},
        "historia_ou_relatorio": {"type": "integer", "minimum": 1, "maximum": 7},
        "afirmacoes": {"type": "array", "items": {"type": "object", "properties": {
            "trecho": {"type": "string"}, "rotulo": {"type": "string", "enum": ["sustentada", "contradiz", "nao_aparece"]},
            "evidencia": {"type": "string"}}, "required": ["trecho", "rotulo", "evidencia"]}},
        "causas_e_motivos": {"type": "array", "items": {"type": "object", "properties": {
            "trecho": {"type": "string"}, "explicacao": {"type": "string"}}, "required": ["trecho", "explicacao"]}},
        "confianca": {"type": "integer", "minimum": 1, "maximum": 7},
        "comentario": {"type": "string"},
    },
    "required": ["notas", "historia_ou_relatorio", "afirmacoes", "causas_e_motivos", "confianca", "comentario"],
}


def cegar() -> None:
    hist = sorted(p for p in (AQUI / "historias").glob("*.md"))
    if not hist:
        raise SystemExit("nenhuma história em historias/")
    random.Random(20261216).shuffle(hist)
    (AQUI / "cegas").mkdir(exist_ok=True)
    gab = {}
    for i, p in enumerate(hist, 1):
        cod = f"T{i:02d}"
        (AQUI / "cegas" / f"{cod}.md").write_text(p.read_text(encoding="utf-8").strip() + "\n", encoding="utf-8")
        gab[cod] = p.stem
    (AQUI / "gabarito-codigos.json").write_text(json.dumps(gab, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(gab), "histórias cegadas")


def extrair_json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto, re.S)
    # strict=False aceita quebras de linha e tabulações cruas dentro das strings, que alguns modelos emitem
    return json.loads(m.group(0) if m else texto, strict=False)


def main() -> None:
    modelos = carregar_modelos()
    avisar_contexto_usuario()
    ap = argparse.ArgumentParser()
    ap.add_argument("--cegar", action="store_true")
    ap.add_argument("--juizes", nargs="+", default=list(modelos))
    ap.add_argument("--limite", type=int, default=0, help="julgar só as N primeiras histórias (teste)")
    a = ap.parse_args()
    if a.cegar:
        return cegar()
    instrucao = (AQUI / "instrucao-juiz.md").read_text(encoding="utf-8")
    ficha = (AQUI / "ficha-de-fatos.md").read_text(encoding="utf-8")
    cegas = sorted((AQUI / "cegas").glob("T*.md"))
    if a.limite:
        cegas = cegas[:a.limite]
    for juiz in a.juizes:
        cfg = modelos[juiz]
        if cfg["modelo"] == "PREENCHER":
            print(f"{juiz}: preencha o modelo em modelos.json; pulando")
            continue
        pasta = AQUI / "julgamentos" / juiz
        pasta.mkdir(parents=True, exist_ok=True)
        for p in cegas:
            destino = pasta / f"{p.stem}.json"
            if destino.exists():
                continue
            # a ficha vem primeiro e é igual em todas as chamadas, para aproveitar o cache do provedor
            msg = (f"FICHA DE FATOS\n\n{ficha}\n\nHISTÓRIA\n\n{p.read_text(encoding='utf-8')}\n\n"
                   f"FORMATO DA RESPOSTA (JSON Schema)\n\n{json.dumps(ESQUEMA, ensure_ascii=False)}")
            print(f"{juiz} julga {p.stem}", flush=True)
            try:
                r = chamar(cfg, instrucao, msg, json_schema=ESQUEMA)
            except Exception as e:
                print(f"  falhou: {e}")
                continue
            try:
                resposta = extrair_json(r["texto"])
            except Exception as e:
                # a chamada foi paga: registra o custo e guarda o texto cru para conferência
                (pasta / f"{p.stem}.erro.txt").write_text(r["texto"], encoding="utf-8")
                registrar_custo("julgamento-falho", cfg["via"], r["modelo"], "", 0, r["uso"], r["custo"],
                                r["duracao"], f"julgamentos/{juiz}/{p.stem}.erro.txt")
                print(f"  falhou ao ler o JSON: {e} (texto salvo em {p.stem}.erro.txt)")
                continue
            destino.write_text(json.dumps({"juiz": juiz, "modelo": r["modelo"], "codigo": p.stem,
                                           "resposta": resposta}, ensure_ascii=False, indent=1), encoding="utf-8")
            registrar_custo("julgamento", cfg["via"], r["modelo"], "", 0, r["uso"], r["custo"], r["duracao"],
                            f"julgamentos/{juiz}/{p.stem}.json")


if __name__ == "__main__":
    main()
