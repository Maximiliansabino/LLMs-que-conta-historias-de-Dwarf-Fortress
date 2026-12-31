-- tedfa-history: história registrada pelo próprio jogo, com data (ano + tick do ano),
-- para a fortaleza carregada. Grava <DF>/tedfa_out/history.json.
--
--  * events  : eventos do histórico do mundo (world.history.events) que citam o sítio da
--              fortaleza ou um anão/criatura dela (vivo ou morto). Campos copiados de forma
--              genérica (todo campo inteiro/texto do evento; enums traduzidos quando possível),
--              para não depender da versão do DF.
--  * figures : figuras históricas citadas (nome, raça, sexo, nascimento, morte).
--  * artifacts, sites, entities, identities : nomes dos artefatos, lugares, civilizações e
--              identidades falsas (disfarces) citados.
--  * reports : avisos do jogo ainda guardados no save (o mesmo texto do gamelog, mas COM data).
--
-- Só lê. Não muda nada no jogo.
local json = require('json')

if not dfhack.isMapLoaded() or not dfhack.world.isFortressMode() then
  print(json.encode({ok = false, error = 'fortress_not_loaded'}))
  return
end

local function utf(s)
  local ok, r = pcall(dfhack.df2utf, s)
  return ok and r or s
end
local function tname(nameobj, english)
  local n = ''
  pcall(function() n = dfhack.translation.translateName(nameobj, english) end)
  if n == '' then pcall(function() n = dfhack.TranslateName(nameobj, english) end) end
  return utf(n or '')
end

local plot
pcall(function() plot = df.global.plotinfo end)
if plot == nil then plot = df.global.ui end
local site_id = plot.site_id
local civ_id = plot.civ_id
local group_id = plot.group_id

-- membros: toda unidade da nossa civilização que já esteve no mapa (inclui mortos)
local members, n_members = {}, 0
for _, u in ipairs(df.global.world.units.all) do
  local ok, own = pcall(dfhack.units.isOwnCiv, u)
  if ok and own and u.hist_figure_id and u.hist_figure_id >= 0 and not members[u.hist_figure_id] then
    members[u.hist_figure_id] = true
    n_members = n_members + 1
  end
end

-- nomes de campo que guardam id de figura histórica / artefato / sítio / entidade.
-- Cuidado: '*_race', '*_caste', '*_identity' guardam OUTROS tipos de id (um número de raça
-- pode coincidir com o id de um anão — erro visto na 1ª extração, ano 19 "morto por raça 871").
local HF_NAMES = {}
for _, k in ipairs({'hf', 'hfid', 'histfig', 'hf_target', 'victim_hf', 'slayer_hf', 'seeker_hf',
    'target_hf', 'giver_hf', 'receiver_hf', 'creator_hfid', 'maker', 'woundee', 'wounder',
    'trickster', 'corruptor_hf', 'competitor_hf', 'winner_hf', 'attacker_hf', 'histfig1',
    'histfig2', 'builder_hf', 'appointer_hfid', 'promise_to_hfid', 'actor_hfid', 'snatcher_hf',
    'doer_hf', 'student_hf', 'teacher_hf', 'attacker_general_hf', 'defender_general_hf'}) do
  HF_NAMES[k] = true
end
local BAD_SUFFIX = {'_race', '_caste', '_identity', '_role', '_entity', '_civ'}
local function ends(k, suf) return #k >= #suf and k:sub(-#suf) == suf end
local function is_hf_field(k)
  for _, s in ipairs(BAD_SUFFIX) do if ends(k, s) then return false end end
  return HF_NAMES[k] or ends(k, '_hf') or ends(k, '_hfid')
end
local function is_site_field(k) return k == 'site' end
local function is_artifact_field(k) return k == 'artifact' or k == 'artifact_id' end
local ENT_NAMES = {civ = true, entity = true, source = true, destination = true,
                   receiver_entity = true, giver_entity = true, maker_entity = true,
                   defender_civ = true, attacker_civ = true, site_civ = true}
local function is_entity_field(k) return ENT_NAMES[k] end
local function is_identity_field(k) return k == 'identity' or ends(k, '_identity') end

local function enum_name(ev, k, v)
  local name
  pcall(function()
    local t = ev:_field(k)._type
    if type(t) == 'table' then
      local s = t[v]
      if type(s) == 'string' then name = s end
    end
  end)
  return name
end

local ref_hf, ref_art, ref_site, ref_ent, ref_ident = {}, {}, {}, {}, {}
local events, scanned, first_site_year = {}, 0, nil

local function scan(ev)
  local rec, why = {}, nil
  for k, v in pairs(ev) do
    local tv = type(v)
    if tv == 'number' then
      rec[k] = v
      if v >= 0 then
        if is_hf_field(k) and members[v] then why = why or 'member' end
        if is_site_field(k) and v == site_id then why = 'site' end
      end
    elseif tv == 'boolean' then
      rec[k] = v
    elseif tv == 'string' then
      rec[k] = utf(v)
    elseif tv == 'userdata' or tv == 'table' then
      pcall(function()  -- vetores pequenos de ids (ex.: competidores de um torneio)
        if v._kind == 'container' and #v > 0 and #v <= 64 and type(v[0]) == 'number' then
          local arr = {}
          for i = 0, #v - 1 do
            local x = v[i]
            arr[#arr + 1] = x
            if is_hf_field(k) and members[x] then why = why or 'member' end
          end
          rec[k] = arr
        end
      end)
    end
  end
  return rec, why
end

local function collect_refs(rec)
  for k, v in pairs(rec) do
    local vals = type(v) == 'table' and v or {v}
    for _, x in ipairs(vals) do
      if type(x) == 'number' and x >= 0 then
        if is_hf_field(k) then ref_hf[x] = true
        elseif is_site_field(k) then ref_site[x] = true
        elseif is_artifact_field(k) then ref_art[x] = true
        elseif is_entity_field(k) then ref_ent[x] = true
        elseif is_identity_field(k) then ref_ident[x] = true
        end
      end
    end
  end
  if rec.type == 'ASSUME_IDENTITY' and type(rec.target) == 'number' then ref_ent[rec.target] = true end
end

local function position_name(civ, pos_id)
  local n
  pcall(function()
    local e = df.historical_entity.find(civ)
    for _, p in ipairs(e.positions.own) do
      if p.id == pos_id then
        n = utf(p.name[0] ~= '' and p.name[0] or p.code)
        break
      end
    end
  end)
  return n
end

for _, ev in ipairs(df.global.world.history.events) do
  scanned = scanned + 1
  local ok, rec, why = pcall(scan, ev)
  if ok and why then
    -- tradução de enums (causa da morte, tipo de mudança de estado...) só nos eventos guardados
    local names = {}
    for k, v in pairs(rec) do
      if type(v) == 'number' then
        local en = enum_name(ev, k, v)
        if en then names[k .. '_name'] = en end
      end
    end
    for k, v in pairs(names) do rec[k] = v end
    local t = ev:getType()
    rec.type = df.history_event_type[t] or tostring(t)
    rec.matched = why
    if rec.position_id and rec.position_id >= 0 and rec.civ then
      rec.position_name = position_name(rec.civ, rec.position_id)
    end
    if rec.type == 'WRITTEN_CONTENT_COMPOSED' and rec.content then
      pcall(function()
        local wc = df.written_content.find(rec.content)
        rec.content_title = utf(wc.title)
        rec.content_form = df.written_content_type[wc.type]
      end)
    end
    collect_refs(rec)
    events[#events + 1] = rec
    if why == 'site' and (first_site_year == nil or ev.year < first_site_year) then
      first_site_year = ev.year
    end
  end
end

-- figuras citadas
local figures = {}
for id in pairs(ref_hf) do
  local hf = df.historical_figure.find(id)
  if hf then
    local f = {hf_id = id, member = members[id] or false, name = tname(hf.name, false),
               name_en = tname(hf.name, true), sex = hf.sex, born_year = hf.born_year,
               died_year = hf.died_year, unit_id = hf.unit_id}
    pcall(function() f.race = df.creature_raw.find(hf.race).creature_id end)
    pcall(function() f.caste = df.creature_raw.find(hf.race).caste[hf.caste].caste_id end)
    figures[#figures + 1] = f
  end
end
local artifacts = {}
for id in pairs(ref_art) do
  local a = df.artifact_record.find(id)
  if a then
    local r = {artifact_id = id, name = tname(a.name, false), name_en = tname(a.name, true)}
    pcall(function() r.item = utf(dfhack.items.getDescription(a.item, 0, true)) end)
    artifacts[#artifacts + 1] = r
  end
end
local sites = {}
for id in pairs(ref_site) do
  local s = df.world_site.find(id)
  if s then
    sites[#sites + 1] = {site_id = id, name = tname(s.name, false), name_en = tname(s.name, true),
                         type = df.world_site_type[s.type], ours = (id == site_id)}
  end
end
local entities = {}
for id in pairs(ref_ent) do
  local e = df.historical_entity.find(id)
  if e then
    entities[#entities + 1] = {entity_id = id, name = tname(e.name, false), name_en = tname(e.name, true),
                               type = df.historical_entity_type[e.type],
                               ours = (id == civ_id or id == group_id)}
  end
end

-- identidades (disfarces) citadas
local identities = {}
for id in pairs(ref_ident) do
  pcall(function()
    local x = df.identity.find(id)
    if x then
      local r = {identity_id = id, name = tname(x.name, false), name_en = tname(x.name, true)}
      pcall(function() r.histfig = x.histfig_id end)
      pcall(function() r.type = df.identity_type[x.type] end)
      pcall(function() r.race = df.creature_raw.find(x.race).creature_id end)
      identities[#identities + 1] = r
    end
  end)
end

-- avisos ainda guardados (com data)
local reports = {}
pcall(function()
  for _, r in ipairs(df.global.world.status.reports) do
    reports[#reports + 1] = {id = r.id, year = r.year, time = r.time,
                             type = df.announcement_type[r.type] or tostring(r.type),
                             text = utf(r.text), continuation = r.flags.continuation and true or false}
  end
end)

local out = {
  df_version = dfhack.getDFVersion(), cur_year = df.global.cur_year,
  cur_year_tick = df.global.cur_year_tick, site_id = site_id, civ_id = civ_id, group_id = group_id,
  members = n_members, events_scanned = scanned, first_site_year = first_site_year,
  events = events, figures = figures, artifacts = artifacts, sites = sites, entities = entities, identities = identities,
  reports = reports,
}
local dir = dfhack.getDFPath() .. '/tedfa_out'
if not pcall(dfhack.filesystem.mkdir_recursive, dir) then pcall(dfhack.filesystem.mkdir, dir) end
local path = dir .. '/history.json'
local f = io.open(path, 'wb')
if not f then
  print(json.encode({ok = false, error = 'cannot_write', path = path}))
  return
end
f:write(json.encode(out))
f:close()
print(json.encode({ok = true, path = path, scanned = scanned, events = #events, figures = #figures,
                   artifacts = #artifacts, reports = #reports, members = n_members}))
