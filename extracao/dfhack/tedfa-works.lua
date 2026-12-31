-- tedfa-works: obras escritas e imagens da fortaleza, como o jogo as registra (só leitura).
-- Grava <DF>/tedfa_out/works.json.
--
--  * writings : obras escritas por membros da fortaleza ou guardadas em livros/pergaminhos no
--               mapa: título, tipo, autor, forma (poética/musical/dança), tons (estilos) com
--               intensidade e assuntos (referências a eventos, figuras, lugares, outras obras).
--               O jogo NÃO guarda o texto das obras — só essa descrição.
--  * images   : imagens em objetos (gravuras, entalhes, bordados) feitas por membros ou em
--               artefatos no mapa, e gravuras em paredes/pisos feitas por membros: o que aparece
--               (criaturas/figuras, plantas, formas, objetos), o que fazem (verbos) e o evento
--               histórico retratado, se houver.
--  * forms    : formas poéticas/musicais/de dança citadas (nome e atributos).
--  * events, figures : eventos e figuras históricas citados nas obras e imagens.
--  * fields   : nomes dos campos de cada estrutura lida (para ajustar o script a outras versões).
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
local function race_id(r)
  local id
  pcall(function() id = df.creature_raw.find(r).creature_id end)
  return id
end

-- percorre um vetor do DFHack (base 0) ou uma tabela Lua (base 1)
local function each(v)
  local n = 0
  pcall(function() n = #v end)
  local base = 1
  if n > 0 then
    local ok, x = pcall(function() return v[0] end)
    if ok and x ~= nil then base = 0 end
  end
  local i = base - 1
  return function()
    i = i + 1
    if i <= n - 1 + base then return v[i] end
  end
end

local plot
pcall(function() plot = df.global.plotinfo end)
if plot == nil then plot = df.global.ui end
local site_id = plot.site_id

local members = {}
for _, u in ipairs(df.global.world.units.all) do
  local ok, own = pcall(dfhack.units.isOwnCiv, u)
  if ok and own and u.hist_figure_id and u.hist_figure_id >= 0 then members[u.hist_figure_id] = true end
end

local ref_hf, ref_event, ref_form = {}, {}, {poetic = {}, musical = {}, dance = {}}
local fields = {}

local function enum_name(obj, k, v)
  local name
  pcall(function()
    local t = obj:_field(k)._type
    if type(t) == 'table' then
      local s = t[v]
      if type(s) == 'string' then name = s end
    end
  end)
  return name
end

-- copia campos simples (números, booleanos, textos, vetores pequenos de números) de uma estrutura
local function dump(obj, label)
  local rec, names = {}, {}
  pcall(function()
    for k, v in pairs(obj) do
      names[#names + 1] = k
      local tv = type(v)
      if tv == 'number' then
        rec[k] = v
        local en = enum_name(obj, k, v)
        if en then rec[k .. '_name'] = en end
      elseif tv == 'boolean' then
        rec[k] = v
      elseif tv == 'string' then
        rec[k] = utf(v)
      elseif tv == 'userdata' then
        pcall(function()
          if v._kind == 'container' and #v <= 64 and (#v == 0 or type(v[0]) == 'number') then
            local arr = {}
            for i = 0, #v - 1 do arr[#arr + 1] = v[i] end
            rec[k] = arr
          end
        end)
      end
    end
  end)
  if label and not fields[label] then fields[label] = names end
  return rec
end

local function typename_of(obj, enum)
  local n
  pcall(function() n = enum[obj:getType()] end)
  return n
end

-- referências gerais (assunto de uma obra): evento, figura, lugar, outra obra, conhecimento...
local function dump_ref(ref)
  local r = dump(ref, 'general_ref')
  r.ref_type = typename_of(ref, df.general_ref_type)
  if r.event_id and r.event_id >= 0 then ref_event[r.event_id] = true end
  if r.hist_figure_id and r.hist_figure_id >= 0 then ref_hf[r.hist_figure_id] = true end
  pcall(function() if r.site_id and r.site_id >= 0 then r.site_name = tname(df.world_site.find(r.site_id).name, false) end end)
  pcall(function()
    if r.written_content_id and r.written_content_id >= 0 then
      r.written_title = utf(df.written_content.find(r.written_content_id).title)
    end
  end)
  pcall(function() if r.entity_id and r.entity_id >= 0 then r.entity_name = tname(df.historical_entity.find(r.entity_id).name, false) end end)
  pcall(function() if r.artifact_id and r.artifact_id >= 0 then r.artifact_name = tname(df.artifact_record.find(r.artifact_id).name, false) end end)
  return r
end

-- ---------------------------------------------------------------- obras escritas
local writings, wc_seen = {}, {}
local function add_writing(wc, why, holder)
  if not wc then return end
  if wc_seen[wc.id] then
    if holder then wc_seen[wc.id].held_in = wc_seen[wc.id].held_in or holder end
    return
  end
  local w = dump(wc, 'written_content')
  w.why = why
  w.held_in = holder
  w.title = utf(wc.title)
  w.type_name = df.written_content_type[wc.type]
  pcall(function() if wc.author >= 0 then ref_hf[wc.author] = true end end)
  w.styles = {}
  pcall(function()
    for i = 0, #wc.styles - 1 do
      local s = wc.styles[i]
      local strength
      pcall(function() strength = wc.style_strength[i] end)
      w.styles[#w.styles + 1] = {style = df.written_content_style[s] or tostring(s), strength = strength}
    end
  end)
  w.refs = {}
  pcall(function() for ref in each(wc.refs) do w.refs[#w.refs + 1] = dump_ref(ref) end end)
  for _, k in ipairs({'poetic_form', 'musical_form', 'dance_form'}) do
    local v = w[k]
    if type(v) == 'number' and v >= 0 then ref_form[k:gsub('_form', '')][v] = true end
  end
  writings[#writings + 1] = w
  wc_seen[wc.id] = w
end

pcall(function()
  for _, wc in ipairs(df.global.world.written_contents.all) do
    if wc.author and members[wc.author] then add_writing(wc, 'member_author') end
  end
end)

-- ---------------------------------------------------------------- imagens
local images, img_seen, n_items_checked = {}, {}, 0
local function load_image(id, subid)
  local img
  pcall(function()
    local chunk = df.art_image_chunk.find(id)
    if chunk then img = chunk.images[subid] end
  end)
  return img
end

local function add_image(id, subid, ctx)
  local key = tostring(id) .. ':' .. tostring(subid)
  if img_seen[key] then return end
  img_seen[key] = true
  local rec = {art_id = id, art_subid = subid}
  for k, v in pairs(ctx) do rec[k] = v end
  local img = load_image(id, subid)
  if not img then
    rec.loaded = false
    images[#images + 1] = rec
    return
  end
  rec.loaded = true
  local base = dump(img, 'art_image')
  for k, v in pairs(base) do if rec[k] == nil then rec[k] = v end end
  pcall(function() rec.name = tname(img.name, false); rec.name_en = tname(img.name, true) end)
  if type(rec.event) == 'number' and rec.event >= 0 then ref_event[rec.event] = true end
  if type(rec.artist) == 'number' and rec.artist >= 0 then ref_hf[rec.artist] = true end
  rec.elements = {}
  pcall(function()
    for el in each(img.elements) do
      local e = dump(el, 'art_image_element')
      e.element_type = typename_of(el, df.art_image_element_type)
      if e.race then e.race_id = race_id(e.race) end
      if e.histfig and e.histfig >= 0 then ref_hf[e.histfig] = true end
      pcall(function() if e.plant_id then e.plant = df.plant_raw.find(e.plant_id).id end end)
      pcall(function() if e.shape_id then e.shape = df.descriptor_shape.find(e.shape_id).id end end)
      pcall(function() if e.item_type then e.item_type_name = df.item_type[e.item_type] end end)
      rec.elements[#rec.elements + 1] = e
    end
  end)
  rec.properties = {}
  pcall(function()
    for p in each(img.properties) do
      local pr = dump(p, 'art_image_property')
      pr.property_type = typename_of(p, df.art_image_property_type)
      if pr.verb and not pr.verb_name then pr.verb_name = df.art_image_property_verb[pr.verb] end
      rec.properties[#rec.properties + 1] = pr
    end
  end)
  images[#images + 1] = rec
end

-- objetos no mundo com melhorias (imagens, livros)
pcall(function()
  for _, item in ipairs(df.global.world.items.all) do
    local okimp, imps = pcall(function() return item.improvements end)
    if okimp and imps and #imps > 0 then
      n_items_checked = n_items_checked + 1
      local is_art = false
      pcall(function() is_art = item.flags.artifact end)
      local desc
      for imp in each(imps) do
        local itype = typename_of(imp, df.improvement_type)
        local maker = -1
        pcall(function() maker = imp.maker end)
        local ours = members[maker] or is_art
        if ours and itype == 'ART_IMAGE' then
          if not desc then pcall(function() desc = utf(dfhack.items.getDescription(item, 0, true)) end) end
          local id, subid = imp.image.id, imp.image.subid
          add_image(id, subid, {source = 'item', item_id = item.id, item = desc, maker = maker,
                                quality = imp.quality, artifact = is_art or nil})
          if maker >= 0 then ref_hf[maker] = true end
        elseif itype == 'WRITING' or itype == 'PAGES' then
          pcall(function()
            for cid in each(imp.contents) do
              if not desc then pcall(function() desc = utf(dfhack.items.getDescription(item, 0, true)) end) end
              add_writing(df.written_content.find(cid), 'in_book_on_map', desc)
            end
          end)
        end
      end
    end
  end
end)

-- gravuras em paredes e pisos feitas por membros
local n_engr = 0
pcall(function()
  local list
  pcall(function() list = df.global.world.engravings end)
  if not list then pcall(function() list = df.global.world.event.engravings end) end
  for _, eng in ipairs(list or {}) do
    n_engr = n_engr + 1
    if members[eng.artist] then
      add_image(eng.art_id, eng.art_subid, {source = 'engraving', maker = eng.artist,
        quality = eng.quality, x = eng.pos.x, y = eng.pos.y, z = eng.pos.z})
      ref_hf[eng.artist] = true
    end
  end
end)

-- ---------------------------------------------------------------- formas, eventos, figuras
local forms = {}
local FORM_LISTS = {poetic = 'poetic_forms', musical = 'musical_forms', dance = 'dance_forms'}
for kind, ids in pairs(ref_form) do
  for id in pairs(ids) do
    pcall(function()
      local f
      for _, x in ipairs(df.global.world[FORM_LISTS[kind]].all) do if x.id == id then f = x break end end
      if f then
        local r = dump(f, kind .. '_form')
        r.kind = kind
        r.form_id = id
        r.name = tname(f.name, false)
        r.name_en = tname(f.name, true)
        forms[#forms + 1] = r
      end
    end)
  end
end

local events = {}
for id in pairs(ref_event) do
  pcall(function()
    local ev = df.history_event.find(id)
    if ev then
      local r = dump(ev, nil)
      r.type = df.history_event_type[ev:getType()]
      for k, v in pairs(r) do
        if type(v) == 'number' and v >= 0 and (k:sub(-3) == '_hf' or k:sub(-5) == '_hfid'
            or k == 'hfid' or k == 'histfig' or k == 'woundee' or k == 'wounder') then
          ref_hf[v] = true
        end
      end
      events[#events + 1] = r
    end
  end)
end

local figures = {}
for id in pairs(ref_hf) do
  local hf = df.historical_figure.find(id)
  if hf then
    figures[#figures + 1] = {hf_id = id, member = members[id] or false, name = tname(hf.name, false),
                             name_en = tname(hf.name, true), race = race_id(hf.race),
                             born_year = hf.born_year, died_year = hf.died_year}
  end
end

local out = {
  df_version = dfhack.getDFVersion(), site_id = site_id, cur_year = df.global.cur_year,
  writings = writings, images = images, forms = forms, events = events, figures = figures,
  fields = fields, items_with_improvements = n_items_checked, engravings_seen = n_engr,
}
local dir = dfhack.getDFPath() .. '/tedfa_out'
if not pcall(dfhack.filesystem.mkdir_recursive, dir) then pcall(dfhack.filesystem.mkdir, dir) end
local path = dir .. '/works.json'
local f = io.open(path, 'wb')
if not f then
  print(json.encode({ok = false, error = 'cannot_write', path = path}))
  return
end
f:write(json.encode(out))
f:close()
local loaded = 0
for _, im in ipairs(images) do if im.loaded then loaded = loaded + 1 end end
print(json.encode({ok = true, path = path, writings = #writings, images = #images, images_loaded = loaded,
                   forms = #forms, events = #events, engravings_seen = n_engr}))
