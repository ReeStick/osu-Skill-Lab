import { api, request } from "./api-client.js";
import { createMapPlayer } from "./map-player.js";

const $ = id => document.getElementById(id);
const player = createMapPlayer();
const names = {jump:"Jumps", linear_jump:"Linear Jumps", slider_jump:"Slider Jumps",
  stream:"Streams", spaced_stream:"Spaced Streams", cutstream:"Cutstreams",
  burst:"Bursts", spaced_burst:"Spaced Bursts"};
const families = {jump:["linear_jump","slider_jump"], stream:["spaced_stream","cutstream"], burst:["spaced_burst"]};
const percent = n => (n * 100).toFixed(2).replace(/\.?0+$/, "") + "%";
const skillScore = s => s?.difficulty_share ?? s?.coverage ?? 0;
const number = n => n == null ? "—" : Number(n.toFixed(2)).toString();
const timecode = ms => Math.floor(ms / 60000) + ":" + String(Math.floor(ms / 1000) % 60).padStart(2, "0") + "." + String(Math.floor(ms % 1000)).padStart(3,"0");
let cursor = null, catalogueToken = 0, selectionToken = 0, selected = null, previewFile = null;
let attached = false, importBusy = false;

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function tags(list) {
  const box = el("div", null, "tag-list");
  for (const tag of list.filter(s => s.skill in families)) {
    box.append(el("span", names[tag.skill] + " " + percent(skillScore(tag)) + (tag.difficulty_share != null ? " сложности" : ""), "tag"));
  }
  return box;
}

async function loadCatalogue(append = false) {
  const token = ++catalogueToken;
  const query = new URLSearchParams();
  for (const [k,v] of new FormData($("filters"))) if (v.trim()) query.set(k,v);
  const skill = $("subtype").value || $("family").value;
  if (skill) query.set("skill", skill);
  if (append && cursor) query.set("cursor",cursor);
  $("catalogue-status").textContent = "Загружаем каталог…";
  $("more").disabled = true;
  try {
    const page = await api("/catalogue?" + query);
    if (token !== catalogueToken) return;
    if (!append) $("map-list").replaceChildren();
    for (const row of page.rows) {
      const button = el("button", null, "map-row");
      button.dataset.id = row.analysis_id;
      button.setAttribute("aria-current", String(selected?.analysis.id === row.analysis_id));
      const title = el("div", null, "row-title");
      title.append(el("span", row.artist + " — " + row.title), el("span", number(row.sr) + " ★"));
      button.append(title, el("div", row.difficulty_name + " · " + row.creator + " · AR " + number(row.ar) + " · OD " + number(row.od), "muted"));
      button.append(row.current ? tags(row.tags) : el("span","Требуется пересчёт","muted"));
      if (row.current && !row.tags.length) button.append(el("span","Основных тегов нет","muted"));
      button.onclick = () => selectMap(row.analysis_id);
      $("map-list").append(button);
    }
    cursor = page.next_cursor;
    $("more").hidden = !cursor;
    $("catalogue-status").textContent = "Актуальный анализ " + page.covered_maps + " / " + page.catalogue_maps +
      " · " + (page.rows.length || append ? "Основные теги" : "По выбранным параметрам карт нет");
  } catch (error) {
    if (token === catalogueToken) $("catalogue-status").textContent = error.message;
  } finally {
    if (token === catalogueToken) $("more").disabled = false;
  }
}
$("filters").onsubmit = e => { e.preventDefault(); loadCatalogue(); };
$("more").onclick = () => loadCatalogue(true);
$("family").onchange = () => {
  $("subtype").replaceChildren(new Option("Любой",""));
  for (const kind of families[$("family").value] || []) $("subtype").add(new Option(names[kind],kind));
  $("subtype").disabled = !$("family").value;
  loadCatalogue();
};
$("subtype").onchange = () => loadCatalogue();

function criteria(kind, config) {
  const b = config.pattern_rule?.base || {};
  const r = config.skill_rule || {};
  const p = config.pattern_rule || {};
  const j = config.jump_rule;
  const revision = patternRevision(config);
  return ({
    jump: "Широкие переходы ≥ " + (j?.min_spacing_radii ?? b.long_step_radii) + " радиусов, не менее " + percent(j?.min_wide_fraction ?? b.jump_min_long_fraction) + " в окне; темп ≥ " + (j?.min_rate ?? b.jump_min_rate) + "/с, медианный поворот ≥ " + (j?.min_median_turn_deg ?? b.jump_min_median_turn_deg) + "°. " + (j ? "Скорость широкого перехода ≥ " + j.min_velocity_radii_per_second + " радиусов/с. " : "") + "Также подходят Linear и Slider Jumps.",
    linear_jump: (revision >= 8 ? "Не менее " + percent(j.min_wide_fraction) + " переходов в каждом пятинотном окне ≥ " : "Регулярные переходы ≥ ") + (j?.min_spacing_radii ?? r.linear_min_spacing) + " радиусов со скоростью ≥ " + (j?.min_velocity_radii_per_second ?? r.linear_min_velocity) + " радиусов/с. Отклонение от " + (revision >= 8 ? "общей оси " : "оси ") + "≤ " + r.axis_tolerance_deg + "°." + (j ? " Темп ≥ " + j.min_rate + "/с." : ""),
    slider_jump: "Смежная цепочка переходов со слайдером. Расстояние от хвоста ≥ " + b.long_step_radii + " радиусов, интервал после хвоста ≤ " + (1000/b.jump_min_rate) + " мс.",
    stream: "Регулярное течение ≥ " + b.min_stream_notes + " нот, темп ≥ " + b.stream_min_rate + "/с, доля длинных переходов ≤ " + percent(b.stream_max_long_fraction) + ". Учитываются повороты и плавные дуги, а также подтипы.",
    spaced_stream: (revision >= 7 ? "Участок от 5 нот внутри стрима от " + b.min_stream_notes + " нот, с ≥ " : "Стрим с ≥ ") + percent(b.spaced_min_separated_fraction) + " переходов от " + b.separated_radii + " радиусов.",
    cutstream: "Резкое увеличение расстояния в регулярной серии. Отношение расстояний ≥ " + r.cut_min_jump_ratio + " при увеличении на ≥ " + r.cut_min_rise_radii + " радиуса; либо одиночный пик ≥ " + p.cut_spacing_ratio + " соседних расстояний " + (revision >= 6 ? "при увеличении на ≥ " + r.cut_min_rise_radii + " радиуса." : "."),
    burst: "Регулярная группа 5–9 нот, темп ≥ " + b.stream_min_rate + "/с, доля длинных переходов ≤ " + percent(b.stream_max_long_fraction) + ".",
    spaced_burst: "Бёрст с ≥ " + percent(b.spaced_min_separated_fraction) + " переходов от " + b.separated_radii + " радиусов."
  })[kind];
}

async function renderEvidence(container, skill, version, token) {
  if (container.dataset.loaded) return;
  container.dataset.loaded = "1";
  try {
    const report = await api("/analyses/" + selected.analysis.id + "/segments?identity_sha256=" + version.snapshot.identity_sha256);
    if (token !== selectionToken) return;
    const kinds = [skill, ...(families[skill] || [])];
    const patterns = report.candidates.filter(p => kinds.includes(p.candidate)).sort((a,b) =>
      (b.difficulty_share ?? 0) - (a.difficulty_share ?? 0) || b.note_count-a.note_count || a.start_ms-b.start_ms);
    const examples = [];
    for (const p of patterns) {
      if (examples.some(x => p.start_index <= x.end_index && p.end_index >= x.start_index)) continue;
      examples.push(p);
      if (examples.length === 3) break;
    }
    for (const p of examples) {
      const box = el("div", null, "evidence");
      const button = el("button","▶ " + timecode(p.start_ms) + " — " + timecode(p.end_ms));
      button.onclick = () => openPreview(p.start_ms);
      box.append(button, el("div", names[p.candidate] + " · " + p.note_count + " нот · " +
        number(p.transitions_per_second) + " переходов/с · " + number(p.median_interval_ms) + " мс"));
      if (p.difficulty_share != null) box.append(el("div", percent(p.difficulty_share) + " сложности карты"));
      box.append(el("div", "Медиана расстояния между головами " + number(p.median_head_spacing_radii) +
        " радиусов · от хвоста " + number(p.median_tail_spacing_radii) + " · поворот " + number(p.median_absolute_turn_deg) + "°"));
      if (p.cut_spacing_ratio != null) box.append(el("div", "Отношение spacing " + number(p.cut_spacing_ratio)));
      if (p.axis_deviation_deg != null) box.append(el("div", "Максимальное отклонение от общей оси " + number(p.axis_deviation_deg) + "°"));
      container.append(box);
    }
  } catch (error) {
    container.dataset.loaded = "";
    container.append(el("p",error.message,"muted"));
  }
}

function renderSkills(version, token) {
  const panel = $("skills");
  panel.replaceChildren();
  const threshold = version?.snapshot.configuration.tag_threshold;
  if (!version || version.snapshot.status !== "complete" || threshold == null) {
    panel.append(el("p","Актуальная классификация отсутствует. Повтори импорт исходной сложности.","muted"));
    return;
  }
  const total = selected.analysis.features.head_object_count;
  const byKind = new Map(version.skills.map(s => [s.skill,s]));
  const gap = version.snapshot.configuration.leader_gap;
  const difficultyMetric = version.snapshot.configuration.tag_metric === "difficulty_share";
  const rule = "от " + percent(threshold) + (gap == null ? "" : " и не далее " + number(gap * 100) + " п.п. от лидера");
  if (!version.skills.some(s => s.is_main)) panel.append(el("p","Основных тегов нет. Минимальная доля " + (difficultyMetric ? "сложности " : "нот ") + percent(threshold) + ".","muted"));
  function skillPanel(kind) {
    const s = byKind.get(kind) || {coverage:0, covered_notes:0, sections:0,longest_notes:0};
    const detail = el("details");
    const summary = el("summary",null,"skill-head");
    summary.append(el("span",names[kind]),el("span",percent(skillScore(s)) + (difficultyMetric ? " сложности" : "") + (s.is_main ? " · тег" : "")));
    const bar = el("progress");
    bar.max = 1; bar.value = skillScore(s);
    if (difficultyMetric) detail.append(summary,bar,el("p","Вклад в расчётную сложность: Aim " +
      percent(s.aim_share ?? 0) + ", Speed " + percent(s.speed_share ?? 0) + " · тег " + rule +
      ". Пики сложности секций 400 мс распределены по переходам, внутри навыка без повторного счёта."));
    else detail.append(summary,bar);
    detail.append(el("p",s.covered_notes + " из " + total + " нот (" + percent(s.coverage) + ")" + (difficultyMetric ? "" : " · тег " + rule) +
      " · " + s.sections + " участков · непрерывное покрытие до " + s.longest_notes + " нот"));
    detail.append(el("p",criteria(kind,version.snapshot.configuration),"muted"));
    const evidence = el("div");
    detail.append(evidence);
    detail.addEventListener("toggle", () => { if (detail.open && s.covered_notes) renderEvidence(evidence,kind,version,token); });
    return detail;
  }
  const rest = el("details");
  rest.append(el("summary","Остальные навыки"));
  for (const kind of Object.keys(families).sort((a,b)=>skillScore(byKind.get(b))-skillScore(byKind.get(a)))) {
    const detail = skillPanel(kind);
    for (const sub of families[kind]) if (byKind.has(sub)) detail.append(skillPanel(sub));
    (byKind.get(kind)?.is_main ? panel : rest).append(detail);
  }
  if (rest.children.length > 1) panel.append(rest);
}

function versionName(v) {
  const c = v.snapshot.configuration;
  return [c.pattern_version, c.classification_version || c.ranking_version].filter(Boolean).join(" · ");
}
function patternRevision(config) {
  return Number(config?.pattern_version?.split("/").at(-1) || 0);
}
function renderComparison(current) {
  const previous = selected.versions.find(v => v.snapshot.identity_sha256 === $("version").value);
  if (!previous) return;
  const node = $("version-result"); node.replaceChildren();
  const oldThreshold = previous.snapshot.configuration.tag_threshold;
  const newThreshold = current?.snapshot.configuration.tag_threshold;
  const old = new Map(previous.skills.map(s=>[s.skill,s]));
  const now = new Map((current?.skills||[]).map(s=>[s.skill,s]));
  if (oldThreshold == null) node.append(el("p","Прежняя версия не присваивала основные теги. Исторические проценты относятся к переходам.","muted"));
  const before = previous.snapshot.configuration;
  const after = current?.snapshot.configuration;
  const beforeMetric = before.tag_metric || "coverage";
  const afterMetric = after?.tag_metric || "coverage";
  const changedMetric = beforeMetric !== afterMetric;
  if (changedMetric && afterMetric === "difficulty_share")
    node.append(el("p","Основные теги теперь выбираются по доле расчётной сложности. Покрытие нот остаётся в деталях.","muted"));
  if (after && JSON.stringify(before.jump_rule) !== JSON.stringify(after.jump_rule) && after.jump_rule) {
    const b = before.jump_rule;
    const j = after.jump_rule;
    node.append(el("p","Изменены критерии Jumps: spacing " +
      number(b?.min_spacing_radii ?? before.pattern_rule?.base?.long_step_radii) + " → " +
      number(j.min_spacing_radii) + " радиуса; темп " +
      number(b?.min_rate ?? before.pattern_rule?.base?.jump_min_rate) + " → " +
      number(j.min_rate) + " переходов/с. Текущий минимум скорости " +
      number(j.min_velocity_radii_per_second) + " радиусов/с.","muted"));
  }
  if (oldThreshold != null && newThreshold != null && oldThreshold !== newThreshold)
    node.append(el("p","Порог тега " + percent(oldThreshold) + " → " + percent(newThreshold),"muted"));
  if (after?.leader_gap != null && before.leader_gap !== after.leader_gap)
    node.append(el("p","Главные навыки отстают от лидера своей группы максимум на " + number(after.leader_gap * 100) + " п.п.","muted"));
  if (patternRevision(after) >= 6 && patternRevision(before) < 6)
    node.append(el("p","Cutstreams: одиночный резкий скачок spacing теперь учитывается также при относительном увеличении на " +
      after.skill_rule.cut_min_rise_radii + " радиуса и достаточном контрасте с соседними переходами.","muted"));
  if (patternRevision(after) >= 7 && patternRevision(before) < 7)
    node.append(el("p","Spaced Streams: широкие участки от пяти нот учитываются внутри длинных стримов.","muted"));
  if (patternRevision(after) >= 8 && patternRevision(before) < 8)
    node.append(el("p","Linear Jumps: проверяется общая ось пятинотных окон, допускается один более короткий шаг.","muted"));
  const table = el("table");
  const head = el("tr");
  for (const title of ["Навык", "Было · " + (beforeMetric === "difficulty_share" ? "сложность" : "ноты"),
    "Сейчас · " + (afterMetric === "difficulty_share" ? "сложность" : "ноты"),"Изменение"]) head.append(el("th",title));
  table.append(head);
  for (const kind of Object.keys(names)) {
    const a=skillScore(old.get(kind)),b=skillScore(now.get(kind));
    const comparable = oldThreshold != null && previous.snapshot.status === "complete" && newThreshold != null && current.snapshot.status === "complete";
    const oldTag=Boolean(old.get(kind)?.is_main), newTag=Boolean(now.get(kind)?.is_main);
    const legacy = previous.legacy_coverage[kind];
    const tr=el("tr");
    for (const value of [names[kind],
      previous.snapshot.status !== "complete" ? "Ошибка" : oldThreshold == null ? (legacy == null ? "—" : percent(legacy)) : percent(a)+(oldTag?" · тег":""),
      current?.snapshot.status === "complete" ? percent(b)+(newTag?" · тег":"") : "—",
      comparable ? (oldTag===newTag ? (changedMetric ? "—" : number((b-a)*100)+" п.п.") : newTag?"Добавлен":"Убран") : "—"]) tr.append(el("td",value));
    table.append(tr);
  }
  node.append(table);
}

async function selectMap(id, file = null) {
  const token = ++selectionToken;
  selected = null; attached = false; previewFile = file; player.clear();
  $("preview").open = false; $("comparison").open = false;
  $("map-detail").hidden = true; $("card-status").textContent = "Загружаем карту…";
  try {
    const detail = await api("/analyses/" + id);
    if (token !== selectionToken) return;
    selected = detail;
    const map = detail.analysis, b = map.beatmap, metadata = b.osu || b;
    const sr = map.difficulty_snapshots.find(s=>s.status==="complete" && s.configuration.provider==="rosu-pp-py")?.values?.star_rating;
    $("map-title").textContent = metadata.artist + " — " + metadata.title;
    $("map-meta").textContent = metadata.difficulty_name + " · " + (metadata.set_creator || b.creator);
    $("map-stats").textContent = number(sr) + " ★ · AR " + number(map.difficulty.approach_rate) + " · OD " + number(map.difficulty.overall_difficulty) +
      " · CS " + number(map.difficulty.circle_size) + " · BPM " + number(map.features.red_bpm_min) +
      (map.features.red_bpm_max !== map.features.red_bpm_min ? "–"+number(map.features.red_bpm_max) : "") +
      " · " + number((map.features.object_start_span_ms||0)/1000) + " с";
    const current = detail.versions.find(v=>v.snapshot.identity_sha256===detail.current_identity);
    $("analysis-status").textContent = (current ? versionName(current) + " · " + new Date(current.snapshot.computed_at).toLocaleString() : "Требуется пересчёт") +
      (b.osu || b.sources.length ? "" : " · карта вне общего каталога");
    renderSkills(current,token);
    const versions = detail.versions.filter(v=>v!==current);
    $("comparison").hidden = !versions.length;
    $("version").replaceChildren(...versions.map(v=>new Option(versionName(v)+" · "+new Date(v.snapshot.computed_at).toLocaleString(),v.snapshot.identity_sha256)));
    $("version").onchange = () => renderComparison(current);
    if (versions.length) renderComparison(current);
    $("map-detail").hidden = false; $("card-status").textContent = "";
    for (const button of $("map-list").children) button.setAttribute("aria-current",String(Number(button.dataset.id)===id));
    if (matchMedia("(max-width: 850px)").matches) $("card").scrollIntoView({block:"start"});
  } catch (error) {
    if (token === selectionToken) $("card-status").textContent = error.message;
  }
}

async function openPreview(ms = null) {
  if (!selected) return;
  $("preview").open = true;
  const token=selectionToken;
  try {
    if (!attached) {
      $("preview-status").textContent="Получаем исходник…";
      let file=previewFile;
      if (!file) {
        const response=await fetch("/lab/api/analyses/"+selected.analysis.id+"/preview");
        if (!response.ok) {
          const error=await response.json();
          const retry = response.headers.get("Retry-After");
          throw Error((error.detail || "Источник недоступен") + (retry ? " · повтор через " + retry + " с" : ""));
        }
        file=await response.blob();
      }
      if (token!==selectionToken) return;
      const loaded=await player.attach(file,selected.analysis.beatmap.sha256);
      if (token!==selectionToken) return;
      attached=loaded;
    }
    if (token===selectionToken && attached && ms!=null) {
      player.seek(ms);
      $("preview").scrollIntoView({block:"nearest"});
    }
  } catch (error) {
    if (token===selectionToken) $("preview-status").textContent=error.message;
  }
}
$("attach-map").onclick=()=>openPreview();
$("replace-source").onclick=$("local-preview").onclick=()=>$("preview-file").click();
$("preview-file").onchange=e=>{
  previewFile=e.target.files[0]; attached=false; if (previewFile) openPreview();
};

async function importMap(url, file=null) {
  if (importBusy) return;
  importBusy=true;
  $("import-status").textContent="Анализируем карту…";
  try {
    const result=await request(url,file ? {method:"POST",headers:{"Content-Type":"application/octet-stream"},body:file} : {method:"POST"});
    let note="Готово";
    if (file && !result.beatmap.osu) {
      try { await request("/analyses/"+result.id+"/verify-osu",{method:"POST"}); }
      catch (error) { note="Анализ готов. Сверка: "+error.message; }
    }
    $("import-status").textContent=note;
    await selectMap(result.id,file);
    await loadCatalogue();
  } catch (error) { $("import-status").textContent=error.message; }
  finally { importBusy=false; $("upload-files").value=""; }
}
$("import-id").onsubmit=e=>{e.preventDefault();importMap("/imports/hinamizawa/"+new FormData(e.target).get("id"));};
$("upload-files").onchange=e=>{if(e.target.files[0]) importMap("/analyses",e.target.files[0]);};
loadCatalogue();
