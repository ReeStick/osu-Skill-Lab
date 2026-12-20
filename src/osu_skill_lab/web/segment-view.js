import { api } from "./api-client.js";

const $ = (id) => document.getElementById(id);
const names = {
  jump: "Jump",
  linear_jump: "Linear jump",
  stream: "Stream",
  spaced_stream: "Spaced stream",
  burst: "Burst",
  spaced_burst: "Spaced burst",
  cutstream: "Cutstream",
  slider_jump: "Slider jump",
};
export function timeLabel(ms) {
  const absolute = Math.abs(Math.round(ms));
  const minutes = Math.floor(absolute / 60000);
  const seconds = ((absolute % 60000) / 1000).toFixed(3).padStart(6, "0");
  return `${ms < 0 ? "−" : ""}${minutes}:${seconds}`;
}
export function evidenceLabel(span) {
  return `${names[span.candidate] || "Окно"} · ${timeLabel(span.start_ms)}–${timeLabel(span.end_ms)}`;
}

export function createSegmentView(player) {
  let generation = 0,
    snapshot = null,
    selected = null,
    page = 0,
    pending = null;
  const chart = $("segment-chart");
  const pageSize = 12;
  const rows = () => snapshot?.[$("timeline-kind").value] || [];
  function draw() {
    if (!snapshot?.windows.length || $("segment-content").hidden) return;
    const width = Math.max(1, chart.clientWidth),
      height = 68;
    const scale = Math.min(2, devicePixelRatio || 1);
    chart.width = Math.round(width * scale);
    chart.height = Math.round(height * scale);
    const ctx = chart.getContext("2d");
    ctx.scale(scale, scale);
    const style = getComputedStyle(chart);
    const windows = snapshot.windows;
    const start = windows[0].start_ms,
      end = windows.at(-1).end_ms;
    const x = (ms) => ((ms - start) / Math.max(1, end - start)) * width;
    const max = Math.max(1, ...windows.map((w) => w.target_onsets_per_second));
    ctx.fillStyle = style.borderTopColor;
    for (let i = 0; i < windows.length; i++) {
      const w = windows[i],
        next = windows[i + 1]?.start_ms ?? end;
      const h = (w.target_onsets_per_second / max) * (height - 8);
      ctx.fillRect(
        x(w.start_ms),
        height - h,
        Math.max(1, x(next) - x(w.start_ms)),
        h,
      );
    }
    if ($("timeline-kind").value === "candidates") {
      ctx.fillStyle = style.color;
      for (const span of snapshot.candidates)
        ctx.fillRect(
          x(span.start_ms),
          0,
          Math.max(1, x(span.end_ms) - x(span.start_ms)),
          4,
        );
    }
    if (selected) {
      ctx.strokeStyle = style.color;
      ctx.lineWidth = 2;
      ctx.strokeRect(
        x(selected.start_ms),
        1,
        Math.max(2, x(selected.end_ms) - x(selected.start_ms)),
        height - 2,
      );
    }
  }
  function render() {
    const items = rows();
    const pages = Math.max(1, Math.ceil(items.length / pageSize));
    page = Math.min(page, pages - 1);
    $("segment-prev").disabled = page === 0;
    $("segment-next").disabled = page + 1 >= pages;
    $("segment-page").textContent = items.length
      ? `${page + 1} / ${pages} · ${items.length}`
      : "Нет участков этого типа";
    $("segment-list").replaceChildren(
      ...items.slice(page * pageSize, (page + 1) * pageSize).map((span) => {
        const button = document.createElement("button");
        button.className = "segment-row";
        button.textContent = evidenceLabel(span);
        button.setAttribute("aria-pressed", String(span === selected));
        button.onclick = () => choose(span);
        return button;
      }),
    );
    draw();
  }
  function choose(span) {
    selected = span;
    const rate = span.transitions_per_second ?? span.target_onsets_per_second;
    const spacing = span.median_tail_spacing_radii;
    $("segment-detail").textContent =
      `${evidenceLabel(span)} · ${span.note_count} целей · ${rate.toFixed(2)}/с · tail spacing ${spacing == null ? "—" : spacing.toFixed(2) + " r"}`;
    pending = span.start_ms;
    onAttached();
    const index = rows().indexOf(span);
    if (index >= 0) page = Math.floor(index / pageSize);
    render();
  }
  function onAttached() {
    if (pending !== null && player.seek(pending)) pending = null;
  }
  async function load(row) {
    const token = ++generation;
    snapshot = selected = pending = null;
    page = 0;
    $("segment-content").hidden = true;
    $("segment-detail").textContent = "";
    $("segment-status").textContent = row
      ? "Загружаем измерения…"
      : "Выбери карту";
    if (!row) return;
    try {
      const suffix = row.segmentIdentity
        ? `?identity_sha256=${row.segmentIdentity}`
        : "";
      const result = await api(
        `/analyses/${row.analysis_id}/segments${suffix}`,
      );
      if (token !== generation) return;
      snapshot = result;
      if (!result || result.status !== "complete") {
        $("segment-status").textContent = result
          ? `Расчёт недоступен (${result.error_code}). Повтори импорт карты.`
          : "Сегменты ещё не рассчитаны. Повтори импорт .osu с включённым провайдером.";
        return;
      }
      $("segment-status").textContent =
        `${result.windows.length} окон · ${result.candidates.length} исследовательских кандидатов · NM 1×`;
      $("segment-content").hidden = false;
      $("timeline-kind").value = row.segmentEvidence?.candidate
        ? "candidates"
        : "windows";
      const evidence = row.segmentEvidence;
      const match =
        evidence &&
        rows().find(
          (span) =>
            span.start_ms === evidence.start_ms &&
            span.end_ms === evidence.end_ms &&
            span.candidate === evidence.candidate,
        );
      if (match) choose(match);
      else render();
    } catch (error) {
      if (token === generation) $("segment-status").textContent = error.message;
    }
  }
  $("timeline-kind").onchange = () => {
    page = 0;
    render();
  };
  $("segment-prev").onclick = () => {
    page--;
    render();
  };
  $("segment-next").onclick = () => {
    page++;
    render();
  };
  chart.onclick = (event) => {
    if (!snapshot?.windows.length || !rows().length) return;
    const box = chart.getBoundingClientRect();
    const start = snapshot.windows[0].start_ms,
      end = snapshot.windows.at(-1).end_ms;
    const t = start + ((event.clientX - box.left) / box.width) * (end - start);
    const distance = (span) => Math.max(span.start_ms - t, t - span.end_ms, 0);
    const span = rows().reduce((a, b) => (distance(a) <= distance(b) ? a : b));
    choose(span);
  };
  new ResizeObserver(draw).observe(chart);
  new MutationObserver(draw).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  return { load, onAttached };
}
