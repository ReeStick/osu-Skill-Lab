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
const titleCase = name => name.replace(/\b[a-z]/g, c => c.toUpperCase());
let timer;
function refresh() {
  clearTimeout(timer);
  ++catalogueToken;
  cursor = null;
  $("more").hidden = true;
  timer = setTimeout(() => loadCatalogue(), 240);
}
function displayTags() {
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
    if (interactive) tag.onclick = () => addTag(name);
    box.append(tag);
  }
  return box;
}

// The query owns the bounds. Rewriting one thumb preserves other fields and quoted text.
function bounds(range) {
  const result = [[], []];
  const pattern = /"[^"]*"|(?:^|\s)(stars?|sr|ar|od)(>=|<=|==|=|<|>)(\d+(?:\.\d+)?)(?=\s|$)/gi;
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
    range.label.textContent = lo + " – " + (upper.length || range.max===10 ? hi : "∞");
    range.track.style.setProperty("--lo", Math.min(100,lo/range.max*100)+"%");
    range.track.style.setProperty("--hi", Math.min(100,hi/range.max*100)+"%");
    range.inputs[0].style.zIndex = lo >= range.max ? 2 : 1;
  }
}
for (const [name, keys, max] of [["★ SR",["stars","star","sr"],15],["AR",["ar"],10],["OD",["od"],10]]) {
  const group = el("div",null,"range");
  const label = el("span");
  const heading = el("div", name);
  heading.append(label);
  const track = el("div",null,"track");
  const range = {keys, max, track, label, inputs:[]};
  for (const side of [0,1]) {
    const slider = el("input");
    Object.assign(slider,{type:"range",min:0,max,step:0.1,value:side?max:0});
    slider.setAttribute("aria-label",(side ? "Максимальный " : "Минимальный ") + keys.at(-1).toUpperCase());
    slider.oninput = () => {
      const current = bounds(range);
      let value = +slider.value;
      const edits = current[side];
      const other = current[1-side].filter(t=>!edits.includes(t)).map(t=>t.value);
      if (other.length) value = side ? Math.max(value,...other) : Math.min(value,...other);
      let q = input.value;
      for (const t of edits.reverse()) q = q.slice(0,t.start) + q.slice(t.end);
      if (value !== (side ? max : 0)) q += " " + keys[0] + (side ? "<=" : ">=") + value;
      input.value = q.trim();
      sync(); refresh();
    };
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
  queueMicrotask(() => { sync(); refresh(); });
};
form.onsubmit = e => { e.preventDefault(); clearTimeout(timer); loadCatalogue(); };
$("more").onclick = () => loadCatalogue(true);

async function loadCatalogue(append = false) {
  const token = ++catalogueToken;
  const query = new URLSearchParams();
  for (const [k,v] of new FormData($("filters"))) if (v.trim()) query.set(k,v);
  for (const [name, exclude] of picked) query.append("tag", (exclude ? "-" : "") + name);
  if (append && cursor) query.set("cursor",cursor);
  $("catalogue-status").textContent = "Загружаем каталог…";
  $("more").disabled = true;
  try {
    const page = await api("/catalogue?" + query);
    if (token !== catalogueToken) return;
    if (picker.options.length === 1) {
      for (const name of page.available_tags) picker.add(new Option(titleCase(name),name));
    }
    if (!append) $("map-list").replaceChildren();
    for (const row of page.rows) {
      const button = el("button", null, "map-row");
      button.dataset.id = row.analysis_id;
      button.setAttribute("aria-current", String(selected?.analysis.id === row.analysis_id));
      const title = el("div", null, "row-title");
      title.append(el("span", row.artist + " — " + row.title), el("span", number(row.sr) + " ★"));
      button.append(title, el("div", row.difficulty_name + " · " + row.creator + " · AR " + number(row.ar) + " · OD " + number(row.od), "muted"));
      button.append(tags(row.predictions));
      button.onclick = () => selectMap(row.analysis_id);
      $("map-list").append(button);
    }
    cursor = page.next_cursor;
    $("more").hidden = !cursor;
    $("catalogue-status").textContent = page.catalogue_maps
      ? "Найдено карт · " + page.catalogue_maps + "     /     С прогнозом · " + page.classified_maps
      : "По выбранным параметрам карт нет";
  } catch (error) {
    if (token !== catalogueToken) return;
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
    $("skills").replaceChildren(tags(detail.predictions, true));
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
