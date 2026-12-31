"""Partes comuns de narrar.py e julgar.py: chamada aos modelos e contador de custos.

Provedores:
  gemini-cli  Gemini CLI pela conta Google: GEMINI_SYSTEM_MD troca o prompt de sistema, ferramentas e MCP
              desligados por um .gemini/settings.json na pasta vazia.
  codex-cli   Codex CLI pela conta ChatGPT: model_instructions_file troca as instruções base, busca na web
              desligada, sandbox só leitura, sessão não salva. Avisa se o modelo tentar usar alguma ferramenta.
  claude-cli  Claude Code (claude -p) pela assinatura, isolado: pasta vazia, sem ferramentas, sem MCP,
              instrução como prompt de sistema, sessão não salva. Não aceita temperatura.
  openai      qualquer API compatível com a da OpenAI: OpenAI, Gemini (endpoint de compatibilidade),
              Groq, Ollama local (base_url http://localhost:11434/v1, chave qualquer).
Todos usam a temperatura padrão do provedor, para ficarem comparáveis ao Claude Code.
"""
import csv, datetime, json, os, pathlib, shutil, subprocess, tempfile, time

AQUI = pathlib.Path(__file__).parent
CUSTOS = AQUI / "custos.csv"
CABECALHO = ["data_utc", "etapa", "ferramenta", "modelo", "condicao", "amostra", "tokens_entrada",
             "tokens_cache_criacao", "tokens_cache_leitura", "tokens_saida", "custo_usd_estimado",
             "duracao_s", "arquivo"]


def avisar_contexto_usuario() -> None:
    """As CLIs carregam arquivos de contexto do usuário em toda chamada; avisa se existirem."""
    casa = pathlib.Path.home()
    for f in (casa / ".claude" / "CLAUDE.md", casa / ".gemini" / "GEMINI.md", casa / ".codex" / "AGENTS.md"):
        if f.exists():
            print(f"aviso: {f} existe e é carregado pela CLI; confira se não fala de Dwarf Fortress")


def carregar_modelos() -> dict:
    m = json.loads((AQUI / "modelos.json").read_text(encoding="utf-8"))
    return {k: v for k, v in m.items() if not k.startswith("_")}


def registrar_custo(etapa, ferramenta, modelo, condicao, amostra, uso, custo, duracao, arquivo) -> None:
    novo = not CUSTOS.exists()
    with CUSTOS.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if novo:
            w.writerow(CABECALHO)
        w.writerow([datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), etapa,
                    ferramenta, modelo, condicao, amostra, uso.get("entrada", 0), uso.get("cache_criacao", 0),
                    uso.get("cache_leitura", 0), uso.get("saida", 0),
                    "" if custo is None else f"{custo:.6f}", f"{duracao:.1f}", arquivo])


def chamar(cfg: dict, sistema: str, mensagem: str, json_schema: dict | None = None) -> dict:
    """Devolve {'texto', 'modelo', 'uso': {...}, 'custo', 'duracao', 'bruto'}."""
    t0 = time.time()
    if cfg["via"] == "claude-cli":
        r = _claude_cli(cfg, sistema, mensagem, json_schema)
    elif cfg["via"] == "gemini-cli":
        r = _gemini_cli(cfg, sistema, mensagem)
    elif cfg["via"] == "codex-cli":
        r = _codex_cli(cfg, sistema, mensagem)
    elif cfg["via"] == "gemini-api":
        r = _gemini_api(cfg, sistema, mensagem, json_schema is not None)
    else:
        r = _openai(cfg, sistema, mensagem, json_schema is not None)
    r["duracao"] = time.time() - t0
    if r.get("custo") is None and cfg.get("preco_entrada_usd_mtok") is not None:
        u = r["uso"]
        p_in = cfg["preco_entrada_usd_mtok"]
        p_cache = cfg.get("preco_cache_usd_mtok")
        p_cache = p_in if p_cache is None else p_cache
        r["custo"] = ((u.get("entrada", 0) + u.get("cache_criacao", 0)) * p_in + u.get("cache_leitura", 0) * p_cache
                      + u.get("saida", 0) * cfg["preco_saida_usd_mtok"]) / 1e6
    return r


def _claude_cli(cfg, sistema, mensagem, json_schema):
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("claude não encontrado no PATH")
    with tempfile.TemporaryDirectory(prefix="estudo-df-") as vazia:
        sp = pathlib.Path(vazia) / "sistema.md"
        sp.write_text(sistema, encoding="utf-8")
        # prompt em ASCII: em alguns Windows o claude é um .cmd e acentos na linha de comando se perdem
        cmd = [exe, "-p", "Siga as instrucoes do sistema com o material recebido.",
               "--system-prompt-file", str(sp), "--disallowedTools", "*", "--strict-mcp-config",
               "--model", cfg["modelo"], "--no-session-persistence", "--output-format", "json"]
        # o formato JSON do juiz vai pela instrução; --json-schema não é usado porque as ferramentas estão desligadas
        p = subprocess.run(cmd, input=mensagem.encode("utf-8"), capture_output=True, cwd=vazia)
    j = json.loads(p.stdout.decode("utf-8"))
    if j.get("is_error"):
        raise RuntimeError(j.get("result"))
    u = j.get("usage") or {}
    texto = j.get("result", "")
    return {"texto": texto, "modelo": "+".join((j.get("modelUsage") or {}).keys()) or cfg["modelo"],
            "uso": {"entrada": u.get("input_tokens", 0), "cache_criacao": u.get("cache_creation_input_tokens", 0),
                    "cache_leitura": u.get("cache_read_input_tokens", 0), "saida": u.get("output_tokens", 0)},
            "custo": j.get("total_cost_usd"), "bruto": j}


def _exe(nome):
    exe = shutil.which(nome)
    if not exe:
        raise RuntimeError(f"{nome} não encontrado no PATH")
    return exe


def _gemini_cli(cfg, sistema, mensagem):
    """Gemini CLI pela conta Google: prompt de sistema trocado (GEMINI_SYSTEM_MD), sem ferramentas, sem MCP."""
    exe = _exe("gemini")
    with tempfile.TemporaryDirectory(prefix="estudo-df-") as vazia:
        sp = pathlib.Path(vazia) / "sistema.md"
        sp.write_text(sistema, encoding="utf-8")
        cfgdir = pathlib.Path(vazia) / ".gemini"
        cfgdir.mkdir()
        (cfgdir / "settings.json").write_text(json.dumps({
            "tools": {"core": []}, "mcp": {"allowed": []}, "context": {"memoryBoundaryMarkers": []},
            "privacy": {"usageStatisticsEnabled": False}}), encoding="utf-8")
        env = dict(os.environ, GEMINI_SYSTEM_MD=str(sp))
        cmd = [exe, "-p", "Siga as instrucoes do sistema com o material recebido.",
               "-m", cfg["modelo"], "--output-format", "json"]
        p = subprocess.run(cmd, input=mensagem.encode("utf-8"), capture_output=True, cwd=vazia, env=env)
    saida = p.stdout.decode("utf-8", "replace")
    try:
        j = json.loads(saida[saida.index("{"):])
    except ValueError:
        raise RuntimeError(f"gemini não devolveu JSON: {saida[:300]} {p.stderr.decode('utf-8', 'replace')[:300]}")
    if j.get("error"):
        raise RuntimeError(j["error"])
    uso = {"entrada": 0, "cache_leitura": 0, "saida": 0}
    modelos = (j.get("stats") or {}).get("models") or {}
    for m in modelos.values():
        t = m.get("tokens") or {}
        cache = t.get("cached", 0) or 0
        uso["entrada"] += (t.get("prompt", 0) or 0) - cache
        uso["cache_leitura"] += cache
        uso["saida"] += (t.get("candidates", 0) or 0) + (t.get("thoughts", 0) or 0)
    chamadas = ((j.get("stats") or {}).get("tools") or {}).get("totalCalls", 0)
    if chamadas:
        print(f"  aviso: o Gemini usou {chamadas} ferramenta(s); a geração pode não estar isolada")
    return {"texto": j.get("response", ""), "modelo": "+".join(modelos) or cfg["modelo"],
            "uso": uso, "custo": None, "bruto": j}


def _codex_cli(cfg, sistema, mensagem):
    """Codex CLI pela conta ChatGPT: instruções base trocadas, sem busca na web, sandbox só leitura, sessão não salva."""
    exe = _exe("codex")
    with tempfile.TemporaryDirectory(prefix="estudo-df-") as vazia:
        sp = pathlib.Path(vazia) / "sistema.md"
        sp.write_text(sistema, encoding="utf-8")
        ultima = pathlib.Path(vazia) / "resposta.md"
        caminho = str(sp).replace("\\", "/")
        cmd = [exe, "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only", "--json",
               "-m", cfg["modelo"], "-c", f'model_instructions_file="{caminho}"', "-c", 'web_search="disabled"',
               "-o", str(ultima), "-"]
        p = subprocess.run(cmd, input=mensagem.encode("utf-8"), capture_output=True, cwd=vazia)
        texto = ultima.read_text(encoding="utf-8") if ultima.exists() else ""
    uso = {"entrada": 0, "cache_leitura": 0, "saida": 0}
    eventos, comandos = [], 0
    for linha in p.stdout.decode("utf-8", "replace").splitlines():
        try:
            ev = json.loads(linha)
        except ValueError:
            continue
        eventos.append(ev)
        tipo = ev.get("type", "")
        item = ev.get("item") or {}
        if item.get("type") in ("command_execution", "web_search", "mcp_tool_call", "file_change"):
            comandos += 1
        if tipo == "turn.completed":
            u = ev.get("usage") or {}
            cache = u.get("cached_input_tokens", 0) or 0
            uso["entrada"] += (u.get("input_tokens", 0) or 0) - cache
            uso["cache_leitura"] += cache
            uso["saida"] += u.get("output_tokens", 0) or 0
        if tipo in ("turn.failed", "error"):
            raise RuntimeError(json.dumps(ev, ensure_ascii=False)[:400])
    if comandos:
        print(f"  aviso: o Codex executou {comandos} ação(ões) com ferramentas; a geração pode não estar isolada")
    if not texto:
        raise RuntimeError(f"codex sem resposta: {p.stderr.decode('utf-8', 'replace')[:400]}")
    return {"texto": texto, "modelo": cfg["modelo"], "uso": uso, "custo": None, "bruto": eventos}


def _gemini_api(cfg, sistema, mensagem, quer_json):
    """API nativa do Gemini. As chaves novas do AI Studio (prefixo AQ.) são recusadas no endpoint
    compatível com a OpenAI, mas aceitas no nativo pelo cabeçalho x-goog-api-key."""
    import urllib.error, urllib.request
    chave = os.environ.get(cfg.get("chave_env") or "GEMINI_API_KEY", "")
    if not chave:
        raise RuntimeError(f"defina a variável {cfg.get('chave_env') or 'GEMINI_API_KEY'} nesta janela")
    corpo = {"systemInstruction": {"parts": [{"text": sistema}]},
             "contents": [{"role": "user", "parts": [{"text": mensagem}]}]}
    if quer_json:
        corpo["generationConfig"] = {"responseMimeType": "application/json"}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{cfg['modelo']}:generateContent"
    req = urllib.request.Request(url, data=json.dumps(corpo).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": chave})
    for tentativa in range(5):
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                j = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            erro = e.read().decode("utf-8", "replace")
            if e.code == 429 and tentativa < 4:
                time.sleep(30 * (tentativa + 1))
                continue
            raise RuntimeError(f"HTTP {e.code}: {erro[:400]}")
    partes = ((j.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    texto = "".join(pt.get("text", "") for pt in partes if not pt.get("thought"))
    u = j.get("usageMetadata") or {}
    cache = u.get("cachedContentTokenCount", 0) or 0
    return {"texto": texto, "modelo": j.get("modelVersion") or cfg["modelo"],
            "uso": {"entrada": (u.get("promptTokenCount", 0) or 0) - cache, "cache_leitura": cache,
                    "saida": (u.get("candidatesTokenCount", 0) or 0) + (u.get("thoughtsTokenCount", 0) or 0)},
            "custo": None, "bruto": j}


def _openai(cfg, sistema, mensagem, quer_json):
    from openai import OpenAI
    chave = os.environ.get(cfg.get("chave_env") or "", "") or "ollama"
    local = "localhost" in (cfg.get("base_url") or "") or "127.0.0.1" in (cfg.get("base_url") or "")
    # servidor local: sem novas tentativas automáticas do SDK (cada uma pode levar uma hora)
    cli = OpenAI(api_key=chave, base_url=cfg.get("base_url"), timeout=cfg.get("timeout_s", 600),
                 max_retries=0 if local else 2)
    # o LM Studio não aceita response_format json_object; nesse caso o formato vem só da instrução
    extra = {"response_format": {"type": "json_object"}} if quer_json and cfg.get("modo_json", True) else {}
    for tentativa in range(5):
        try:
            r = cli.chat.completions.create(model=cfg["modelo"], messages=[
                {"role": "system", "content": sistema}, {"role": "user", "content": mensagem}], **extra,
                **({"max_tokens": cfg["max_tokens_saida"]} if cfg.get("max_tokens_saida") else {}))
            break
        except Exception as e:  # limite de uso (Groq gratuito etc.): espera e tenta de novo
            if tentativa == 4 or "rate" not in str(e).lower():
                raise
            time.sleep(30 * (tentativa + 1))
    u = r.usage
    # servidor local com contexto curto corta a entrada sem avisar: em português são ~4 caracteres por token
    if u.prompt_tokens < (len(sistema) + len(mensagem)) / 6:
        print(f"  AVISO: só {u.prompt_tokens} tokens de entrada para {len(sistema) + len(mensagem)} caracteres; "
              "a entrada pode ter sido cortada. Aumente o Context Length no LM Studio.")
    cache = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
    return {"texto": r.choices[0].message.content or "", "modelo": r.model,
            "uso": {"entrada": u.prompt_tokens - cache, "cache_leitura": cache, "saida": u.completion_tokens},
            "custo": None, "bruto": r.model_dump()}
