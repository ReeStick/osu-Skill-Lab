import { api, request, locale, t } from "./api-client.js";
import { createMapPlayer } from "./map-player.js";

const $ = id => document.getElementById(id);
document.documentElement.lang=locale;
if (locale==="en") {
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node=walker.currentNode;
    const value=node.data.trim();
    if(value) node.data=node.data.replace(value,t(value));
  }
  for(const node of document.querySelectorAll("[aria-label],[title],[placeholder]")) {
    for(const key of ["aria-label","title","placeholder"]) {
      if(node.hasAttribute(key)) node.setAttribute(key,t(node.getAttribute(key)));
    }
  }
  $("language").textContent="RU";
}
$("language").onclick=()=>{
  localStorage.setItem("lab-language",locale==="en"?"ru":"en");
  location.reload();
};
const mobile = matchMedia("(max-width: 1000px)");
const popup = $("popup");
function layout() {
  if (mobile.matches) {
    popup.append($("card"));
    clearTimeout(previewTimer);
    clearTimeout(retryTimer);
    activePreview?.abort();
    activePreview=null;
    player.clear();
    attached=false;
  } else {
    popup.close();
    $("workspace").prepend($("card"));
    if (selected) openPreview();
    else if (list.firstElementChild) list.querySelector(".map-row")?.click();
  }
}
$("dismiss").onclick=()=>popup.close();
popup.onclick=e=>{if(e.target===popup) popup.close();};
mobile.addEventListener("change",layout);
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
let scope = ["primary","any","trial"].includes(mode) ? mode : "model";
function syncMode() {
  scopePicker.value = scope;
  $("weighted-help").hidden = scope === "model" || scope === "trial";
  $("trial-help").hidden = scope !== "trial";
  $("help").querySelector("code").textContent = scope === "model"
    ? 'stars>=7 ar<10 tag="spaced streams" -tag=tech' : "stars>=5 tag=jumps -tag=streams";
}
syncMode();
scopePicker.onchange = () => {
  clearSelection();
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
function weightedTags(items) {
  if (!items) return el("span",t("Нет расчёта v3"),"muted");
  const box=el("div",null,"tag-list");
  for (const item of items) {
    const label=scopeNames[item.role];
    const button=el("button",titleCase(item.tag)+" · "+percent(item.difficulty_share),"tag "+item.role);
    button.dataset.family=item.tag;
    if (scope==="trial") {
      const metric=t(item.tag==="consistency" ? "Ровные участки" : "Доля нагрузки");
      button.title=label+" · "+metric;
      button.setAttribute("aria-label",button.title+" · "+button.textContent);
    } else {
      button.title=label+t(" · Эпизодов ")+item.episodes+t(" · Нот ")+(item.note_coverage*100).toFixed(1)+"%";
      button.textContent=label+" · "+button.textContent;
    }
    button.onclick=()=>{
      if (scope==="model" || (item.role!=="primary" && scope==="primary")) {
        scopePicker.value=item.role==="primary" ? "primary" : "any";
        scopePicker.dispatchEvent(new Event("change"));
      }
      addTag(item.tag);
      setView(false);
    };
    box.append(button);
  }

  return box;
}
const titleCase = name => name.replace(/\b[a-z]/g, c => c.toUpperCase()).replace("Bpm","BPM");
let timer;
function refresh() {
  clearTimeout(timer);
  ++catalogueToken;
  clearTimeout(previewTimer);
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
    toggle.title = exclude ? t("Включить") : t("Исключить");
    toggle.onclick = () => { picked.set(name, !exclude); displayTags(); refresh(); };
    const remove = el("button", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", t("Убрать ") + name);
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
  if (list == null) return el("span",t("Нет прогноза"),"muted");
  if (!list.length) return el("span",t("Теги не определены"),"muted");
  for (const name of list) {
    const tag = el(interactive ? "button" : "span", titleCase(name), "tag");
    if (interactive) {
      tag.onclick = () => {
        addTag(name);
        setView(false);
      };
      tag.title = t("Добавить в фильтр");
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
    const defaultMin = range === ranges[0] && !lower.length && !upper.length &&
      !/(?:^|\s)(?:stars?|sr)!=/i.test(input.value);
    const lo = defaultMin ? 4 : Math.max(0, ...lower.map(t=>t.value));
    const hi = upper.length ? Math.min(...upper.map(t=>t.value)) : range.max;
    range.inputs[0].value = lo;
    range.inputs[1].value = hi;
    range.fields[0].value = lower.length || defaultMin ? lo : "";
    range.fields[1].value = upper.length ? hi : "";
    range.track.style.setProperty("--lo", Math.min(100,lo/range.max*100)+"%");
    range.track.style.setProperty("--hi", Math.min(100,hi/range.max*100)+"%");
    range.inputs[0].style.zIndex = lo >= range.max ? 2 : 1;
  }
}
for (const [name, keys, max] of [["★ SR",["stars","star","sr"],15],["AR",["ar"],10],["OD",["od"],10],["CS",["cs"],10],["HP",["hp"],10],["BPM",["bpm"],400],[t("Длина, с"),["length"],900]]) {
  const group = el("div",null,"range");
  const label = el("span");
  const heading = el("div", name);
  heading.append(label);
  const track = el("div",null,"track");
  const range = {keys, max, track, fields:[], inputs:[]};
  for (const side of [0,1]) {
    const slider = el("input");
    Object.assign(slider,{type:"range",min:0,max,step:max>15?1:0.1,value:side?max:0});
    slider.setAttribute("aria-label",(side ? t("Максимальный ") : t("Минимальный ")) + keys.at(-1).toUpperCase());
    const field = el("input");
    Object.assign(field,{type:"number",min:0,step:"any",placeholder:side?t("До"):t("От")});
    if (max === 10) field.max = 10;
    field.setAttribute("aria-label", name + (side?t(" до"):t(" от")));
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
      const keep = (side===0 && range===ranges[0]) ||
        (fromField ? field.value !== "" : value !== (side ? max : 0));
      const bound = keys[0] + (side ? "<=" : ">=") + value;
      let q = input.value;
      // Edit from right to left so the original offsets remain valid. Remove
      // the separator with redundant bounds, never normalise quoted text.
      for (const item of edits.slice().reverse()) {
        const before = q.slice(0,item.start), after = q.slice(item.end);
        q = keep && item === edits[0]
          ? before + bound + after
          : before.trimEnd() + after;
      }
      if (keep && !edits.length) q = q.trimEnd() + " " + bound;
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
$("filters").insertBefore(ranges[0].track.parentElement,$("help"));
sync();
input.oninput = () => { sync(); refresh(); };
form.onreset = () => {
  picked.clear(); displayTags();
  queueMicrotask(() => { syncMode(); sync(); $("group").onchange(); });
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
  const quick=scope==="trial" ? ["consistency","anti aim","alternate","finger control","jumps","streams","bursts","tech"] : quickTags;
  for (const [id, list] of [["quick",quick.filter(n=>names.includes(n))],["all-tags",names]]) {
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

const fmt = value => value.toLocaleString(locale);
const percent = value => value>0 && value<0.00005 ? "<0,01%" : (value*100).toLocaleString(locale,{maximumFractionDigits:2})+"%";
const scopeNames = {primary:t("Ведущий"), secondary:t("Дополнительный"), present:t("Встречается")};
const list = $("map-list");
let activeId = null, activePreview = null, previewTimer, retryTimer, manualSelection = false;
// A bounded, tab-local cache only for verified preview bytes. No persistent browser storage.
const previewCache = new Map();
let byStars=false, grouped = true, loadedExtra = false;

function cover(id, large = false) {
  const box = el("span", null, "artwork");
  if (id) {
    const image = el("img");
    image.alt = "";
    image.loading = large ? "eager" : "lazy";
    image.referrerPolicy = "no-referrer";
    const url = "https://assets.ppy.sh/beatmaps/"+id+"/covers/cover";
    image.onerror = () => {
      if (large && image.src.endsWith("@2x.jpg")) image.src=url+".jpg";
      else image.remove();
    };
    image.src = url+(large?"@2x":"")+".jpg";
    box.append(image);
  }
  return box;
}

function primary(name) {
  const tag=el("span",titleCase(name),"tag primary");
  tag.dataset.family=name;
  return tag;
}
function inlineTags(row) {
  const box=el("span",null,"tag-list");
  const measured=row.weighted_tags || [];
  const visible=new Set();
  for (const t of measured) {
    if (t.role==="present" && scope!=="any") continue;
    const label=t.role==="primary" ? primary(t.tag) : el("span",titleCase(t.tag),"tag "+t.role);
    label.title=scopeNames[t.role]+" · "+percent(t.difficulty_share);
    visible.add(t.tag);
    box.append(label);
  }
  if (scope==="model") {
    for (const name of row.predictions || []) {
      if (!visible.has(name)) box.append(el("span",titleCase(name),"tag forecast"));
    }
  }
  return box;
}
function mapCard(row) {
  const card = el("button",null,"map-row map-open");
  card.dataset.id = row.analysis_id;
  card.style.setProperty("--rank",colors[Math.min(9,Math.floor(row.sr??0))]);
  card.setAttribute("aria-current",String(activeId===row.analysis_id));
  if (!grouped) card.append(cover(row.beatmap_set_id));
  const text = el("span",null,"song");
  if (!grouped) text.append(el("strong",row.title),el("small",row.artist));
  const heading=el("span",null,"diff-name");
  heading.append(el("strong",row.difficulty_name),el("small"," — "+row.creator));
  text.append(heading,inlineTags(row));
  card.append(text,starBadge(row.sr, "★ "+(row.sr==null?"—":row.sr.toFixed(2))));
  card.onclick=()=>selectMap(row.analysis_id,null,true);
  return card;
}
function renderRows(page) {
  if (!grouped) {
    for (const row of page.rows) {
      if (byStars) {
        const level=row.sr==null?"?":Math.floor(row.sr);
        if (list.lastElementChild?.dataset.level!==String(level)) {
          const heading=el("h3",level+"★","star-heading");
          heading.style.setProperty("--rank",colors[Math.min(9,level)] || "#bbb");
          list.append(heading);
        }
        const card=mapCard(row);
        card.dataset.level=level;
        list.append(card);
      } else list.append(mapCard(row));
    }
    return;
  }
  const sets=new Map();
  for (const row of page.rows) {
    const id=row.beatmap_set_id ?? "map-"+row.analysis_id;
    if (!sets.has(id)) sets.set(id,[]);
    sets.get(id).push(row);
  }
  for (const [id,rows] of sets) {
    const first=rows[0];
    const group=el("details",null,"mapset");
    group.name="selection";
    const title=el("summary");
    const text=el("span",null,"song");
    const line=el("span");
    line.append(el("strong",first.title),el("small"," — "+first.artist));
    const leaders=el("span",null,"tag-list");
    for (const name of page.set_leaders?.[id] || []) leaders.append(primary(name));
    text.append(line,leaders);
    const dots=el("span",null,"ratings");
    for (const row of rows) dots.append(starBadge(row.sr,""));
    text.append(dots);
    title.append(cover(first.beatmap_set_id),text,el("span",rows.length,"count"));
    group.append(title);
    for(const row of rows) group.append(mapCard(row));
    title.onclick=e=>{
      e.preventDefault();
      group.open=!group.open;
      if (group.open) {
        if (!mobile.matches) selectMap(first.analysis_id,null,true);
        const area=$("list-scroll");
        const top=title.getBoundingClientRect().top-area.getBoundingClientRect().top;
        if(top<0 || top>area.clientHeight/2) area.scrollTop+=top;
      }
    };
    list.append(group);
  }
}
function markSelected() {
  for (const card of list.querySelectorAll(".map-row")) {
    const active=Number(card.dataset.id)===activeId;
    card.setAttribute("aria-current",String(active));
    const set=card.closest("details");
    if (active && set) set.open=true;
  }
}
function setView(browse) {
  if (browse) player.pause();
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
    ? (scope==="model" ? t("Сложностей с прогнозом и SR · ") : scope==="primary" ? t("Ведущие паттерны · ") : scope==="trial" ? t("Пробные навыки · ") : t("Все вхождения · ")) + rated_maps.toLocaleString(locale) + t(". Выбери ячейку, чтобы открыть карты.")
    : t("Пока нет карт с прогнозом и звёздами. Добавь карту или повтори импорт.");
  if (!rated_maps) return;
  const order = [...new Set([...quickTags,...Object.keys(counts)])].filter(name=>counts[name]?.some(Boolean));
  if (!order.length) {
    $("scope").textContent = t("На картах с известным SR теги пока не определены.");
    return;
  }
  const levels = Array.from({length:11},(_,i)=>i).filter(i=>i>=3 || order.some(n=>counts[n][i]));
  const header = table.createTHead().insertRow();
  header.append(el("th",t("Стиль")));
  for (const i of levels) header.append(el("th",i===10?"10★+":i+"★"));
  const body = table.createTBody();
  for (const name of order) {
    const row = body.insertRow();
    const label = el("th",titleCase(name));
    label.scope = "row";
    label.append(el("small",counts[name].reduce((a,b)=>a+b,0).toLocaleString(locale)));
    row.append(label);
    for (const i of levels) {
      const cell = row.insertCell();
      const count = counts[name][i];
      if (!count) continue;
      const button = el("button");
      button.append(starBadge(i,i===10?"10★+":i+"★"),el("strong",count.toLocaleString(locale)));
      button.setAttribute("aria-label", titleCase(name) + " · " + i + "★ · " + count);
      button.title = i===10 ? t("От 10★") : t("От ") + i + t("★ до ") + (i+1) + t("★, не включая верхнюю границу");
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
  $("scope").textContent = t("Загружаем сводку…");
  try {
    const data = await api(scope==="model" ? "/styles" : "/styles?scope="+scope);
    if (token === overviewToken) renderMatrix(data);
  } catch (error) {
    if (token === overviewToken) $("scope").textContent = t(error.message);
  }
}
$("browse-tab").onclick = $("browse-link").onclick = showBrowse;
$("maps-tab").onclick = () => setView(false);
$("group").onchange=()=>{
  const stars=$("group").value==="stars";
  for (const opt of $("sort").options) opt.disabled=stars && !opt.value.startsWith("stars_");
  if (stars && !$("sort").value.startsWith("stars_")) $("sort").value="stars_desc";
  refresh();
};
$("sort").onchange=refresh;
let catalogueRequest;
async function loadCatalogue(append = false, silent = false, preserve = false) {
  const token = ++catalogueToken;
  catalogueRequest?.abort();
  catalogueRequest=new AbortController();
  const query = new URLSearchParams({newest:"true",sort:$("sort").value,group:$("group").value==="set"?"set":"map",limit:"20"});
  if (!/(?:^|\s)(?:stars?|sr)(?:[<>]=?|!?=)/i.test(input.value)) query.set("min_sr","4");
  if (scope!=="model") query.set("scope",scope);
  for (const [k,v] of new FormData(form)) if (v.trim()) query.set(k,v);
  for (const [name, exclude] of picked) query.append("tag", (exclude ? "-" : "") + name);
  if (append && cursor) query.set("cursor",cursor);
  if (!silent) $("catalogue-status").textContent = t("Загружаем каталог…");
  $("more").disabled = true;
  try {
    const page = await request("/lab/api/catalogue?"+query,{signal:catalogueRequest.signal});
    if (token !== catalogueToken) return;
    if (picker.options.length === 1) populate(page.available_tags);
    if (silent && !canRefresh()) return;
    if (!append) {
      byStars=$("group").value==="stars";
      grouped=query.get("group")==="set";
      list.replaceChildren();
      $("list-scroll").scrollTop=0;
      $("sync-refresh").hidden = true;
    }
    loadedExtra=append;
    renderRows(page);
    cursor = page.next_cursor;
    $("more").hidden = !cursor;
    $("catalogue-status").textContent = page.catalogue_maps
      ? t("Карт · ")+fmt(page.catalogue_maps)+(scope==="model"?t("   /   С прогнозом · ")+fmt(page.classified_maps):" · v3")
      : t("По выбранным параметрам карт нет");
    $("list-summary").textContent = (grouped && page.catalogue_sets!=null?t("Мапсетов · ")+fmt(page.catalogue_sets):"");
    if (!append && !preserve) {
      if (page.rows.length) {
        const keep = manualSelection
          ? page.rows.some(row => row.analysis_id === activeId)
          : page.rows[0].analysis_id === activeId;
        if (mobile.matches && !popup.open) { clearSelection(); }
        else if (!keep || !selected) selectMap(page.rows[0].analysis_id);
        else {markSelected(); renderDetail(selected); if (!attached && !activePreview) openPreview();}
      } else {
        clearSelection();
        $("card-status").textContent=t("Попробуй изменить фильтры");
        $("preview-status").textContent=t("Нет выбранной карты");
      }
    }
  } catch (error) {
    if (token !== catalogueToken || silent || error.name==="AbortError") return;
    if (!append) {
      list.replaceChildren();
      $("list-summary").textContent=t("Нет результатов");
      $("more").hidden = true;
      if (!preserve) clearSelection();
    }
    $("catalogue-status").textContent = t(error.message);
  } finally {
    if (token === catalogueToken) $("more").disabled = false;
  }
}

function clearSelection() {
  ++selectionToken;
  clearTimeout(previewTimer);
  clearTimeout(retryTimer);
  activePreview?.abort();
  activePreview=null;
  activeId=null;
  manualSelection=false;
  selected=null;
  attached=false;
  previewFile=null;
  player.clear();
  $("preview-status").textContent=t("Выбери сложность");
  $("wallpaper").replaceChildren();
  $("backdrop").replaceChildren();
  $("sources").hidden=true;
  $("map-detail").hidden=true;
  $("card-status").textContent="";
}
function renderDetail(detail) {
  const map=detail.analysis, b=map.beatmap, metadata=b.osu || b;
  const setId=b.osu?.beatmap_set_id ?? b.sources[0]?.metadata_beatmap_set_id;
  const id=b.osu?.beatmap_id ?? b.sources[0]?.requested_beatmap_id;
  const sr=detail.sr;
  $("cover").replaceChildren(cover(setId,true));
  if (!mobile.matches) {
    $("wallpaper").replaceChildren(cover(setId,true));
    $("backdrop").replaceChildren(cover(setId,true));
  }
  $("map-title").textContent=metadata.title;
  $("artist").textContent=metadata.artist;
  $("map-meta").textContent=metadata.difficulty_name+" · "+(metadata.set_creator || b.creator);
  const d=map.difficulty, f=map.features;
  const seconds=Math.round(f.object_start_span_ms/1000);
  const duration=Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0");
  const bpm=number(f.red_bpm_min)+(f.red_bpm_max!==f.red_bpm_min?"–"+number(f.red_bpm_max):"");
  $("song-info").replaceChildren(starBadge(sr,"★ "+(sr==null?"—":sr.toFixed(2))),el("span","BPM "+bpm),el("span",duration));
  $("map-stats").replaceChildren(...[["AR",d.approach_rate],["OD",d.overall_difficulty],["CS",d.circle_size],["HP",d.hp_drain_rate]].map(([k,v])=>el("span",k+" "+number(v))));
  $("analysis-status").textContent=!id?t("Карта вне общего каталога"):sr!=null && sr<4?t("Ниже 4★ · только Slider Tech и Reading"):"";
  const skills=$("skills");
  skills.replaceChildren();
  if (detail.weighted_tags?.length) skills.append(weightedTags(detail.weighted_tags));
  if (scope==="model") {
    const measured=new Set(detail.weighted_tags?.map(t=>t.tag));
    const remaining=detail.predictions?.filter(name=>!measured.has(name));
    if (remaining?.length) {
      skills.append(el("div",t("Прогноз Scoutsu"),"sub-label"),tags(remaining,true));
    }
  }
  if (!skills.childElementCount && !(sr!=null && sr<4)) skills.append(el("span",t("Теги не определены"),"muted"));
  $("open-osu").hidden=!id;
  if (id) $("open-osu").href="https://osu.ppy.sh/beatmaps/"+id;
  $("map-detail").hidden=false;
  $("card").querySelector(".info").scrollTop=0;
  $("card-status").textContent="";
}
async function selectMap(id, file = null, manual=false) {
  $("import").open=false;
  if (mobile.matches && manual && !popup.open) popup.showModal();
  if (activeId===id && selected && !file) {
    manualSelection ||= manual;
    markSelected();
    return;
  }
  clearSelection();
  const token=selectionToken;
  activeId=id;
  manualSelection=manual;
  previewFile=file;
  markSelected();
  $("card").scrollTop=0;

  $("card-status").textContent=t("Загружаем карту…");
  $("preview-status").textContent=t("Готовим просмотр…");
  try {
    const detail=await api("/analyses/"+id+(scope==="trial" ? "?scope=trial" : ""));
    if (token!==selectionToken) return;
    selected=detail;
    renderDetail(detail);
    if (!mobile.matches) previewTimer=setTimeout(()=>openPreview(),file?0:450);
  } catch(error) {
    if (token!==selectionToken) return;
    $("card-status").textContent=t(error.message);
    $("preview-status").textContent=t("Выбери другую карту");
  }
}
async function openPreview() {
  if (!selected || mobile.matches) return;
  clearTimeout(previewTimer);
  clearTimeout(retryTimer);
  activePreview?.abort();
  activePreview=new AbortController();
  const requestId=activePreview;
  const detail=selected;
  $("sources").hidden=true;
  $("attach-map").hidden=false;
  $("preview-status").textContent=t("Загружаем объекты карты…");
  try {
    const digest=detail.analysis.beatmap.sha256;
    let file=previewFile || previewCache.get(digest);
    if (!file) {
      const response=await fetch("/lab/api/analyses/"+detail.analysis.id+"/preview",{signal:requestId.signal});
      if (!response.ok) {
        const error=await response.json();
        if (requestId.signal.aborted) return;
        const retry=Number(response.headers.get("Retry-After"));
        if (response.status===429 && retry>0 && retry<=604800) {
          const until=Date.now()+1000*retry;
          $("sources").hidden=false;
          $("attach-map").hidden=true;
          const wait=()=>{
            if (requestId.signal.aborted) return;
            const left=Math.ceil((until-Date.now())/1000);
            if (left<=0 && !document.hidden && !$("maps").hidden) { openPreview(); return; }
            $("preview-status").textContent=t("Ждём ответа зеркала · повтор через ")+Math.max(left,0)+t(" с");
            retryTimer=setTimeout(wait,1000);
          };
          wait();
          return;
        }
        throw Error(t(error.detail) || t("Источник недоступен"));
      }
      file=await response.arrayBuffer();
    }
    if (requestId.signal.aborted) return;
    const loaded=await player.attach(file,digest);
    if (requestId.signal.aborted) return;
    if (loaded && file instanceof ArrayBuffer) {
      previewCache.delete(digest);
      previewCache.set(digest,file);
      if (previewCache.size>6) previewCache.delete(previewCache.keys().next().value);
    }
    attached=loaded;
    $("sources").hidden=loaded;
  } catch (error) {
    if (requestId.signal.aborted) return;
    $("sources").hidden=false;
    $("preview-status").textContent=t(error.message);
  }
}
$("attach-map").onclick=()=>{previewFile=null;openPreview();};
$("replace-source").onclick=$("local-preview").onclick=()=>$("preview-file").click();
$("preview-file").onchange=e=>{
  previewFile=e.target.files[0]; e.target.value="";
  if (previewFile) openPreview();
};
$("preferences").onclick=()=>{
  $("extras").hidden=!$("extras").hidden;
  $("preferences").setAttribute("aria-expanded",String(!$("extras").hidden));
};
$("fullscreen").onclick=async()=>{
  if (document.fullscreenElement) await document.exitFullscreen();
  else await $("player").requestFullscreen();
};
$("fullscreen").hidden=!document.fullscreenEnabled;
async function importMap(url, file=null) {
  if (importBusy) return;
  importBusy=true;
  $("import-status").textContent=t("Анализируем карту…");
  try {
    const result=await request(url,file ? {method:"POST",headers:{"Content-Type":"application/octet-stream"},body:file} : {method:"POST"});
    let note=t("Готово");
    if (file && !result.beatmap.osu) {
      try { await request("/analyses/"+result.id+"/verify-osu",{method:"POST"}); }
      catch (error) { note=t("Анализ готов. Сверка: ")+t(error.message); }
    }
    $("import-status").textContent=note;
    setView(false);
    await selectMap(result.id,file,true);
    await loadCatalogue(false,false,true);
  } catch (error) { $("import-status").textContent=t(error.message); }
  finally { importBusy=false; $("upload-files").value=""; }
}
$("import-id").onsubmit=e=>{e.preventDefault();importMap("/imports/hinamizawa/"+new FormData(e.target).get("id"));};
$("upload-files").onchange=e=>{if(e.target.files[0]) importMap("/analyses",e.target.files[0]);};
// Keep the reading position, selected map, keyboard focus and extra pages intact.
let revision = null;
let pending = false;
function canRefresh() {
  return !document.hidden && !manualSelection && !player.isPlaying() && !$("import").open &&
    window.scrollY < 60 && !$("map-list").contains(document.activeElement) &&
    !loadedExtra && $("list-scroll").scrollTop < 50 && document.activeElement !== input;
}
async function checkSync() {
  if (pending || document.hidden) return;
  pending = true;
  try {
    const status = await api("/sync");
    const strip = $("sync-strip");
    if (status.archive) {
      strip.hidden = false;
      const total = status.imported.toLocaleString(locale);
      $("sync-state").textContent = status.completed_at
        ? (status.checked_at ? t("Новые карты проверены ") + new Date(status.checked_at).toLocaleString(locale) : t("Архив загружен · Проверяем новые карты"))
        : t("Импорт data.ppy.sh · добавлено ") + total + t(" · обработано ") +
          (status.imported + status.skipped).toLocaleString(locale);
      strip.toggleAttribute("data-error", Boolean(status.issue));
      const warning = status.issue ? t("Отказ в доступе (401/403) · ") +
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
      $("sync-state").textContent = t("Нет связи с каталогом · повторяем подключение");
    }
  } finally { pending = false; }
}
$("sync-refresh").onclick = () => {
  manualSelection=false;
  $("sync-refresh").hidden = true;
  if ($("browse").hidden) loadCatalogue();
  else showBrowse();
};
document.addEventListener("visibilitychange",checkSync);
layout();
setInterval(checkSync,10000);
checkSync();
loadCatalogue();
