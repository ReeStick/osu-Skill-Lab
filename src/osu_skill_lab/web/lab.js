import { api, request } from "./api-client.js";
import { createMapPlayer } from "./map-player.js";

const $ = id => document.getElementById(id);
const player = createMapPlayer();
const number = n => n == null ? "—" : Number(n.toFixed(2)).toString();
let cursor = null, catalogueToken = 0, selectionToken = 0, selected = null, previewFile = null;
let attached = false, importBusy = false;

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
const form = $("filters"), input = $("query"), picker = $("tag-picker");
const picked = new Map(), ranges = [];
const scopePicker = $("tag-scope");
const mode = new URLSearchParams(location.search).get("scope");
let scope = ["primary","any"].includes(mode) ? mode : "model";
function syncMode() {
  scopePicker.value = scope;
  $("weighted-help").hidden = scope === "model";
  $("help").querySelector("code").textContent = scope === "model"
    ? 'stars>=7 ar<10 tag="spaced streams" -tag=tech' : "stars>=5 tag=jumps -tag=streams";
}
syncMode();
scopePicker.onchange = () => {
  scope = scopePicker.value;
  const url = new URL(location.href);
  if (scope === "model") url.searchParams.delete("scope");
  else url.searchParams.set("scope",scope);
  history.replaceState(null,"",url);
  for (const key of picked.keys()) {
    if (!["jumps","bursts","streams"].includes(key)) picked.delete(key);
  }
  picker.options.length = 1;
  $("quick").replaceChildren();
  $("all-tags").replaceChildren();
  syncMode();
  displayTags();
  refresh();
};
function weightedTags(items, details=false) {
  if (!items) return el("span","Нет расчёта v3","muted");
  const box=el("div",null,"tag-list");
  for (const item of items) {
    if (!details && scope==="primary" && item.role==="present") continue;
    const label={primary:"Ведущий",secondary:"Дополнительный",present:"Встречается"}[item.role];
    const button=el("button",titleCase(item.tag)+" · "+(item.difficulty_share*100).toLocaleString("ru",{maximumFractionDigits:2})+"%","tag "+item.role);
    button.title=label+" · Эпизодов "+item.episodes+" · Нот "+(item.note_coverage*100).toFixed(1)+"%";
    if (details) button.textContent=label+" · "+button.textContent;
    button.onclick=()=>{
      if ($("card").open) $("card").close();
      if (item.role!=="primary" && scope==="primary") {
        scopePicker.value="any";
        scopePicker.dispatchEvent(new Event("change"));
      }
      addTag(item.tag);
      setView(false);
    };
    box.append(button);
  }
  if (!items.some(item=>item.role==="primary")) box.prepend(el("span","Без ведущего паттерна","muted"));
  return box;
}
const titleCase = name => name.replace(/\b[a-z]/g, c => c.toUpperCase()).replace("Bpm","BPM");
let timer;
function refresh() {
  clearTimeout(timer);
  ++catalogueToken;
  cursor = null;
  $("more").hidden = true;
  timer = setTimeout(() => loadCatalogue(), 240);
}
function displayTags() {
  for (const button of form.querySelectorAll("[data-tag]")) {
    const name = button.dataset.tag;
    button.setAttribute("aria-pressed",String(picked.has(name)));
    button.classList.toggle("excluded",picked.get(name) === true);
  }
  $("picked").replaceChildren();
  for (const [name, exclude] of picked) {
    const chip = el("span", null, exclude ? "chip excluded" : "chip");
    const toggle = el("button", (exclude ? "− " : "+ ") + titleCase(name));
    toggle.type = "button";
    toggle.title = exclude ? "Включить" : "Исключить";
    toggle.onclick = () => { picked.set(name, !exclude); displayTags(); refresh(); };
    const remove = el("button", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", "Убрать " + name);
    remove.onclick = () => { picked.delete(name); displayTags(); refresh(); };
    chip.append(toggle, remove);
    $("picked").append(chip);
  }
}
function addTag(name) {
  picked.set(name, false);
  displayTags();
  refresh();
}
picker.onchange = () => { if (picker.value) addTag(picker.value); picker.value = ""; };

function tags(list, interactive = false) {
  const box = el("div", null, "tag-list");
  if (list == null) return el("span","Нет прогноза","muted");
  if (!list.length) return el("span","Теги не определены","muted");
  for (const name of list) {
    const tag = el(interactive ? "button" : "span", titleCase(name), "tag");
    if (interactive) {
      tag.onclick = () => {
        if ($("card").open) $("card").close();
        addTag(name);
        setView(false);
      };
      tag.title = "Добавить в фильтр";
      if (picked.has(name)) tag.classList.add("matched");
    }
    box.append(tag);
  }
  return box;
}

// The query owns the bounds. Rewriting one thumb preserves other fields and quoted text.
function bounds(range) {
  const result = [[], []];
  const pattern = /"[^"]*"|(?:^|\s)(stars?|sr|ar|od|cs|hp|bpm|length)(>=|<=|==|=|<|>)(\d+(?:\.\d+)?)(?=\s|$)/gi;
  for (const m of input.value.matchAll(pattern)) {
    if (!m[1] || !range.keys.includes(m[1].toLowerCase())) continue;
    const item = {start:m.index + m[0].search(/\S/), end:m.index + m[0].length, value:+m[3]};
    if (!m[2].startsWith("<")) result[0].push(item);
    if (!m[2].startsWith(">")) result[1].push(item);
  }
  return result;
}
function sync() {
  for (const range of ranges) {
    const [lower, upper] = bounds(range);
    const lo = Math.max(0, ...lower.map(t=>t.value));
    const hi = upper.length ? Math.min(...upper.map(t=>t.value)) : range.max;
    range.inputs[0].value = lo;
    range.inputs[1].value = hi;
    range.fields[0].value = lower.length ? lo : "";
    range.fields[1].value = upper.length ? hi : "";
    range.track.style.setProperty("--lo", Math.min(100,lo/range.max*100)+"%");
    range.track.style.setProperty("--hi", Math.min(100,hi/range.max*100)+"%");
    range.inputs[0].style.zIndex = lo >= range.max ? 2 : 1;
  }
}
for (const [name, keys, max] of [["★ SR",["stars","star","sr"],15],["AR",["ar"],10],["OD",["od"],10],["CS",["cs"],10],["HP",["hp"],10],["BPM",["bpm"],400],["Длина, с",["length"],900]]) {
  const group = el("div",null,"range");
  const label = el("span");
  const heading = el("div", name);
  heading.append(label);
  const track = el("div",null,"track");
  const range = {keys, max, track, fields:[], inputs:[]};
  for (const side of [0,1]) {
    const slider = el("input");
    Object.assign(slider,{type:"range",min:0,max,step:max>15?1:0.1,value:side?max:0});
    slider.setAttribute("aria-label",(side ? "Максимальный " : "Минимальный ") + keys.at(-1).toUpperCase());
    const field = el("input");
    Object.assign(field,{type:"number",min:0,step:"any",placeholder:side?"До":"От"});
    if (max === 10) field.max = 10;
    field.setAttribute("aria-label", name + (side?" до":" от"));
    if (side) label.append(el("span","–"));
    label.append(field);
    range.fields.push(field);
    function change(fromField) {
      const current = bounds(range);
      if (fromField && !field.validity.valid) { sync(); return; }
      let value = fromField ? +field.value : +slider.value;
      const edits = current[side];
      const other = current[1-side].filter(t=>!edits.includes(t)).map(t=>t.value);
      if (other.length) value = side ? Math.max(value,...other) : Math.min(value,...other);
      let q = input.value;
      for (const t of edits.reverse()) q = q.slice(0,t.start) + q.slice(t.end);
      if (fromField ? field.value !== "" : value !== (side ? max : 0)) q += " " + keys[0] + (side ? "<=" : ">=") + value;
      input.value = q.trim();
      sync(); refresh();
    };
    field.onchange = () => change(true);
    field.onkeydown = e => { if (e.key==="Enter") { e.preventDefault(); field.blur(); } };
    slider.oninput = () => change(false);
    range.inputs.push(slider);
    track.append(slider);
  }
  group.append(heading,track);
  $("ranges").append(group);
  ranges.push(range);
}
sync();
input.oninput = () => { sync(); refresh(); };
form.onreset = () => {
  picked.clear(); displayTags();
  queueMicrotask(() => { syncMode(); sync(); refresh(); });
};
form.onsubmit = e => { e.preventDefault(); clearTimeout(timer); loadCatalogue(); };
$("more").onclick = () => loadCatalogue(true);

const quickTags = ["jumps", "streams", "tech", "alternating", "bursts", "aim", "finger control", "consistency"];
const colors = ["#63dbec","#6fe7ae","#a6eb73","#ffdc61","#ff787d","#f056ab","#9169eb","#5247ce","#292576","#151327"];
function starBadge(sr, label) {
  const badge = el("span", label, "star");
  const level = Math.min(9, Math.max(0, Math.floor(sr ?? 0)));
  badge.style.background = colors[level];
  if (level >= 6) badge.style.color = level > 6 ? "#ffe277" : "#fff";
  return badge;
}

function populate(names) {
  for (const name of names) picker.add(new Option(titleCase(name),name));
  for (const [id, list] of [["quick",quickTags.filter(n=>names.includes(n))],["all-tags",names]]) {
    for (const name of list) {
      const button = el("button",titleCase(name));
      button.type = "button";
      button.dataset.tag = name;
      button.onclick = () => {
        if (picked.has(name)) picked.delete(name);
        else picked.set(name,false);
        displayTags();
        refresh();
      };
      $(id).append(button);
    }
  }
  displayTags();
}
for (const [control,panel] of [["expand","advanced"],["hint","help"]]) {
  $(control).onclick = () => {
    $(panel).hidden = !$(panel).hidden;
    $(control).setAttribute("aria-expanded",String(!$(panel).hidden));
  };
}

function mapCard(row) {
  const card = el("article",null,"map-row");
  card.dataset.id = row.analysis_id;
  card.setAttribute("aria-current",String(selected?.analysis.id === row.analysis_id));
  const open = el("button",null,"map-open");
  const banner = el("span",null,"banner");
  banner.style.setProperty("--hue",String((row.analysis_id * 137 + 172) % 360));
  banner.style.setProperty("--shift",(row.analysis_id % 4 * 19 + 10) + "%");
  if (row.beatmap_set_id) {
    const image = el("img");
    image.alt = "";
    image.loading = "lazy";
    image.referrerPolicy = "no-referrer";
    image.onerror = () => image.remove();
    image.src = "https://assets.ppy.sh/beatmaps/" + row.beatmap_set_id + "/covers/cover.jpg";
    banner.append(image);
  }
  const badge = starBadge(row.sr, "★ " + (row.sr == null ? "—" : row.sr.toFixed(2)));
  banner.append(badge, el("span", "AR " + number(row.ar) + "   OD " + number(row.od), "stats-badge"));
  const text = el("span",null,"song");
  text.append(el("strong",row.title),el("span",row.artist),
    el("span",row.difficulty_name + "  ·  " + row.creator,"mapper"));
  open.append(banner,text);
  open.onclick = () => selectMap(row.analysis_id);
  const actions = el("div",null,"actions");
  const preview = el("button","▶   Предпросмотр");
  preview.onclick = async () => {
    await selectMap(row.analysis_id);
    if (selected?.analysis.id === row.analysis_id) openPreview();
  };
  actions.append(preview);
  if (row.beatmap_id) {
    const link = el("a","osu! ↗","button");
    link.href = "https://osu.ppy.sh/beatmaps/" + row.beatmap_id;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    actions.append(link);
  }
  card.append(open,scope==="model" ? tags(row.predictions,true) : weightedTags(row.weighted_tags),actions);
  return card;
}
function setView(browse) {
  $("maps").hidden = browse;
  $("import").open = false;
  $("browse").hidden = !browse;
  $("maps-tab").setAttribute("aria-pressed", String(!browse));
  $("browse-tab").setAttribute("aria-pressed", String(browse));
  window.scrollTo(0,0);
}
function chooseCell(name, level) {
  picked.clear();
  picked.set(name,false);
  displayTags();
  $("advanced").hidden = true;
  $("expand").setAttribute("aria-expanded","false");
  input.value = "stars>=" + level + (level < 10 ? " stars<" + (level+1) : "");
  sync();
  setView(false);
  clearTimeout(timer);
  loadCatalogue();
  input.focus();
}
function renderMatrix({counts,rated_maps}) {
  const table = $("matrix");
  table.replaceChildren();
  $("scope").textContent = rated_maps
    ? (scope==="model" ? "Сложностей с прогнозом и SR · " : scope==="primary" ? "Ведущие паттерны · " : "Все вхождения · ") + rated_maps.toLocaleString("ru") + ". Выбери ячейку, чтобы открыть карты."
    : "Пока нет карт с прогнозом и звёздами. Добавь карту или повтори импорт.";
  if (!rated_maps) return;
  const order = [...new Set([...quickTags,...Object.keys(counts)])].filter(name=>counts[name]?.some(Boolean));
  if (!order.length) {
    $("scope").textContent = "На картах с известным SR теги пока не определены.";
    return;
  }
  const levels = Array.from({length:11},(_,i)=>i).filter(i=>i>=3 || order.some(n=>counts[n][i]));
  const header = table.createTHead().insertRow();
  header.append(el("th","Стиль"));
  for (const i of levels) header.append(el("th",i===10?"10★+":i+"★"));
  const body = table.createTBody();
  for (const name of order) {
    const row = body.insertRow();
    const label = el("th",titleCase(name));
    label.scope = "row";
    label.append(el("small",counts[name].reduce((a,b)=>a+b,0).toLocaleString("ru")));
    row.append(label);
    for (const i of levels) {
      const cell = row.insertCell();
      const count = counts[name][i];
      if (!count) continue;
      const button = el("button");
      button.append(starBadge(i,i===10?"10★+":i+"★"),el("strong",count.toLocaleString("ru")));
      button.setAttribute("aria-label", titleCase(name) + " · " + i + "★ · " + count);
      button.title = i===10 ? "От 10★" : "От " + i + "★ до " + (i+1) + "★, не включая верхнюю границу";
      button.onclick = () => chooseCell(name,i);
      cell.append(button);
    }
  }
}
let overviewToken = 0;
async function showBrowse() {
  setView(true);
  const token = ++overviewToken;
  $("matrix").replaceChildren();
  $("scope").textContent = "Загружаем сводку…";
  try {
    const data = await api(scope==="model" ? "/styles" : "/styles?scope="+scope);
    if (token === overviewToken) renderMatrix(data);
  } catch (error) {
    if (token === overviewToken) $("scope").textContent = error.message;
  }
}
$("browse-tab").onclick = $("browse-link").onclick = showBrowse;
$("maps-tab").onclick = () => setView(false);
$("close").onclick = () => $("card").close();
$("card").onclose = () => { ++selectionToken; player.clear(); attached = false; };
$("card").onclick = event => {
  if (event.target !== $("card")) return;
  const box = $("card").getBoundingClientRect();
  if (event.clientX < box.left || event.clientX > box.right ||
      event.clientY < box.top || event.clientY > box.bottom) $("card").close();
};

async function loadCatalogue(append = false, silent = false) {
  const token = ++catalogueToken;
  const query = new URLSearchParams({newest:"true"});
  if (scope!=="model") query.set("scope",scope);
  for (const [k,v] of new FormData($("filters"))) if (v.trim()) query.set(k,v);
  for (const [name, exclude] of picked) query.append("tag", (exclude ? "-" : "") + name);
  if (append && cursor) query.set("cursor",cursor);
  if (!silent) $("catalogue-status").textContent = "Загружаем каталог…";
  $("more").disabled = true;
  try {
    const page = await api("/catalogue?" + query);
    if (token !== catalogueToken) return;
    if (picker.options.length === 1) populate(page.available_tags);
    if (silent && !canRefresh()) return;
    if (!append) {
      $("map-list").replaceChildren();
      $("sync-refresh").hidden = true;
    }
    for (const row of page.rows) $("map-list").append(mapCard(row));
    cursor = page.next_cursor;
    $("more").hidden = !cursor;
    $("catalogue-status").textContent = page.catalogue_maps
      ? "Карт · " + page.catalogue_maps.toLocaleString("ru") + (scope==="model" ? "   /   С прогнозом · " + page.classified_maps.toLocaleString("ru") : " · v3")
      : "По выбранным параметрам карт нет";
  } catch (error) {
    if (token !== catalogueToken || silent) return;
    if (!append) {
      $("map-list").replaceChildren();
      $("more").hidden = true;
    }
    $("catalogue-status").textContent = error.message;
  } finally {
    if (token === catalogueToken) $("more").disabled = false;
  }
}
async function selectMap(id, file = null) {
  $("import").open = false;
  if (!$("card").open) $("card").showModal();
  $("card").scrollTop = 0;
  const token = ++selectionToken;
  selected = null; attached = false; previewFile = file; player.clear();
  $("preview").open = false;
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
    $("analysis-status").textContent = b.osu || b.sources.length ? "" : "Карта вне общего каталога";
    $("skills").replaceChildren(scope==="model" ? tags(detail.predictions, true) : weightedTags(detail.weighted_tags,true));
    $("map-detail").hidden = false; $("card-status").textContent = "";
    for (const button of $("map-list").children) button.setAttribute("aria-current",String(Number(button.dataset.id)===id));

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
// Keep the reading position, selected map, keyboard focus and extra pages intact.
let revision = null;
let pending = false;
function canRefresh() {
  return !document.hidden && !$("card").open && !$("import").open &&
    window.scrollY < 60 && !$("map-list").contains(document.activeElement) &&
    $("map-list").childElementCount <= 30 && document.activeElement !== input;
}
async function checkSync() {
  if (pending || document.hidden) return;
  pending = true;
  try {
    const status = await api("/sync");
    const strip = $("sync-strip");
    if (status.archive) {
      strip.hidden = false;
      const total = status.imported.toLocaleString("ru");
      $("sync-state").textContent = status.completed_at
        ? (status.checked_at ? "Новые карты проверены " + new Date(status.checked_at).toLocaleString("ru") : "Архив загружен · Проверяем новые карты")
        : "Импорт data.ppy.sh · добавлено " + total + " · обработано " +
          (status.imported + status.skipped).toLocaleString("ru");
      strip.toggleAttribute("data-error", Boolean(status.issue));
      const warning = status.issue ? "Отказ в доступе (401/403) · " +
        (status.issue === "mirror_forbidden" ? "Hinamizawa" : "data.ppy.sh") : "";
      if ($("sync-alert").textContent !== warning) $("sync-alert").textContent = warning;
    }
    const changed = revision !== null && revision !== status.revision;
    revision = status.revision;
    if (changed) $("sync-refresh").hidden = false;
    if ($("sync-refresh").hidden || !canRefresh() || $("more").disabled) return;
    if ($("browse").hidden) {
      await loadCatalogue(false,true);
    } else if ($("matrix").parentElement.scrollTop === 0 &&
               !$("matrix").contains(document.activeElement)) {
      const token = ++overviewToken;
      const data = await api(scope==="model" ? "/styles" : "/styles?scope="+scope);
      if (token === overviewToken && !$("browse").hidden && canRefresh() &&
          !$("matrix").contains(document.activeElement) && !$("matrix").parentElement.scrollTop) {
        renderMatrix(data);
        $("sync-refresh").hidden = true;
      }
    }
  } catch {
    // A disconnected tab retries without removing results or the active query.
    if (!$("sync-strip").hidden) {
      $("sync-strip").setAttribute("data-error","");
      $("sync-state").textContent = "Нет связи с каталогом · повторяем подключение";
    }
  } finally { pending = false; }
}
$("sync-refresh").onclick = () => {
  $("sync-refresh").hidden = true;
  if ($("browse").hidden) loadCatalogue();
  else showBrowse();
};
document.addEventListener("visibilitychange",checkSync);
setInterval(checkSync,10000);
checkSync();
loadCatalogue();
