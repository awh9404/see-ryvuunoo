"use strict";
/* 부동산 탭 > 공급물량: 국토교통부 아파트 인허가·착공, 공동주택 분양 (시·도 단위, 월별 자료)
   ① 연도별 인허가 막대 + 착공·분양 선  ② 연도별 차이 표  ③ 월별 표  ④ 월별 착공·분양 막대
   realestate.js(re, reSource, reTitle, reMonth, esc)와 app.js(css, alpha, charts)를 함께 쓴다. */

const SUP = {
  on1: new Set(["start", "sale"]),   // ① 연도별 차트에서 켜 둔 선
  on2: new Set(),                    // ④ 월별 차트에 겹쳐 볼 것 (인허가 당월, 미분양)
  y0: null, y1: null,                // ③④ 월별 기간 (연도)
  ty0: null, ty1: null,              // ② 차이 표 기간 (연도, 표 위에서 따로 고름)
  gu: {}, guInfo: null,              // 세움터 구 단위 인허가 {KB 지역 키: [시작 연도, [세대 수...]]}, 진행 상황
};
const SUP_COLOR = { permit: "#3d86c6", start: "#5a2bb0", sale: "#e8157a", gap: "#f08c00", unsold: "#2e9e57" };
const SUP_NAME = { permit: "인허가", start: "착공", sale: "분양", gap: "인허가−착공", unsold: "미분양" };
// 인허가(2007~)·착공(2011~)·분양(2013~)은 시작이 달라서, 셋 다 있는 2013년 1월부터로 통일 (사용자 요청)
const SUP_FROM_YEAR = 2013;
const SUP_FROM = (SUP_FROM_YEAR - 1986) * 12;   // 월번호

// 지역 key의 월별 값 {월번호: 값}과 실제로 쓴 지역(src). 시·도 자료라 구를 고르면 시·도 값
function supGet(sid, key) {
  const full = sid === "unsold" ? "unsold" : `supply_${sid}`;
  const src = re.data.series[full] ? reSource(full, key) : null;
  const m = new Map();
  if (src) {
    const [st, vals] = re.data.series[full].data[src];
    // 미분양은 원래 기간 그대로, 공급 자료는 2013년부터
    vals.forEach((v, i) => { if (v != null && (sid === "unsold" || st + i >= SUP_FROM)) m.set(st + i, v); });
  }
  return { src, m, last: m.size ? Math.max(...m.keys()) : null };
}
const supYM = (n) => { const d = reMonth(n); return `${d.slice(2, 4)}.${d.slice(5, 7)}`; };
const supK = (v) => (Math.abs(v) >= 1000 ? `${Math.round(v / 1000)}k` : `${Math.round(v)}`);
const supN = (v) => (v == null ? "–" : Math.round(v).toLocaleString("ko-KR"));

// 막대·점 위에 값을 적는 플러그인 (ds.vals: 값 → 글자)
const supVals = {
  id: "supVals",
  afterDatasetsDraw(chart) {
    const { ctx } = chart;
    ctx.save();
    ctx.font = "600 11px Pretendard Variable, sans-serif";
    ctx.textAlign = "center";
    chart.data.datasets.forEach((ds, i) => {
      const meta = chart.getDatasetMeta(i);
      if (!ds.vals || meta.hidden) return;
      ctx.fillStyle = ds.valColor || ds.borderColor;
      meta.data.forEach((el, j) => {
        const v = ds.data[j];
        if (v == null) return;
        ctx.textBaseline = "bottom";
        ctx.fillText(ds.vals(v), el.x, el.y - 4);
      });
    });
    ctx.restore();
  },
};

// 적정 수요 = 주민등록인구(최신 달) × 0.8% (멀티차트의 적정 공급과 같은 값, ipjuProper). 차트 폭 전체에 가로 점선
function supProperSet(key, n) {
  const v = key && ipjuProper(key);
  if (!v) return [];
  const c = alpha(css("--ink"), 0.8);
  return [{ type: "line", label: "적정 수요", data: Array(n).fill(v), proper: v, borderColor: c, backgroundColor: c, showLine: false, pointRadius: 0, pointHoverRadius: 0, order: 9 }];
}
const supProperLine = {
  id: "supProperLine",
  afterDatasetsDraw(chart) {
    const ds = chart.data.datasets.find((d) => d.proper);
    if (!ds) return;
    const { ctx, chartArea: a } = chart, y = chart.scales.y.getPixelForValue(ds.proper);
    ctx.save();
    ctx.strokeStyle = ds.borderColor;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([6, 5]);
    ctx.beginPath();
    ctx.moveTo(a.left, y);
    ctx.lineTo(a.right, y);
    ctx.stroke();
    ctx.restore();
  },
};
function supProperNote(key) {
  const v = key && ipjuProper(key);
  return v ? ` 점선은 적정 수요(주민등록인구 ${re.popMonth ? re.popMonth.replace("-", ".") + " " : ""}` +
    `${re.pop[key].toLocaleString("ko-KR")}명 × ${PROPER_TEXT} = 연 ${v.toLocaleString("ko-KR")}세대)입니다.` : "";
}

function supOptions({ y1 = false } = {}) {
  const muted = css("--muted"), rule = css("--rule"), ink = css("--ink");
  const tick = (v) => (Math.abs(v) >= 1000 ? `${v / 1000}K` : v);
  return {
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "index", intersect: false },
    layout: { padding: { top: 18 } },
    plugins: {
      legend: { onClick: () => {}, labels: { color: ink, usePointStyle: true, boxWidth: 8, boxHeight: 8, padding: 14,
                                               font: { family: "Pretendard Variable, sans-serif", size: 12 } } },
      tooltip: { cornerRadius: 10, padding: 10, usePointStyle: true, boxPadding: 4,
        callbacks: { label: (it) => `${it.dataset.label}: ${supN(it.parsed.y)}호` } },
    },
    scales: {
      x: { ticks: { color: muted, maxRotation: 0, autoSkipPadding: 8 }, grid: { display: false } },
      y: { beginAtZero: true, ticks: { color: muted, callback: tick }, grid: { color: rule }, border: { display: false } },
      ...(y1 ? { y1: { position: "right", beginAtZero: true, ticks: { color: SUP_COLOR.unsold, callback: tick }, grid: { display: false } } } : {}),
    },
  };
}

function supChips(boxId, list, on) {
  document.getElementById(boxId).innerHTML = list.map(([k, name, disabled]) =>
    `<button type="button" class="re-chip" data-k="${k}" style="--c:${SUP_COLOR[k]}" aria-pressed="${!disabled && on.has(k)}"` +
    `${disabled ? ` disabled title="${esc(disabled)}"` : ""}>${esc(name)}</button>`).join("");
}

// 세움터 인허가(permits.json: '경기도/수원시/장안구' 경로)를 KB 지역 키에 맞춘다. '강남11개구' 같은 묶음은 없음(시·도 값)
function supPermits(p) {
  const out = {};
  for (const r of re.data.regions) {
    if (r.level === 0 || /개구$/.test(r.name)) continue;
    const parts = r.key.split("/").filter((x) => !/개구$/.test(x));
    const last = parts.pop(), base = parts.length ? parts.join("/") + "/" : "";
    const hit = [last, last + "시", last.replace(/시$/, "")].map((x) => base + x).find((c) => p.series[c]);
    if (hit) out[r.key] = p.series[hit];
  }
  SUP.gu = out;
  SUP.guInfo = p;
}

function supRender(key) {
  const S = { permit: supGet("permit", key), start: supGet("start", key), sale: supGet("sale", key) };
  const src = S.permit.src || S.start.src || S.sale.src;
  const isGu = (reRegion(key)?.level ?? 0) >= 1;
  const G = isGu ? SUP.gu[key] : null;   // 구·시·군을 골랐고 세움터 자료가 다 받아졌으면 연도별 차트는 이것으로
  document.getElementById("re-title").textContent = reTitle(key);
  document.getElementById("re-sub").textContent = G
    ? `아파트 인허가 (세움터, ${reTitle(key)})`
    : "아파트 인허가·착공·분양 (국토교통부, 시·도 단위)" + (src && src !== key ? ` · 시·도 자료라 ${reTitle(src)} 값` : "");
  const srcName = src && src !== key ? ` (${reTitle(src)})` : "";
  document.getElementById("sup-diff-title").textContent = `인허가·착공·분양 차이${srcName}`;
  document.getElementById("sup-mtab-title").textContent = `월별 인허가·착공·분양${srcName}`;
  if (!src) {
    for (const id of ["chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    document.getElementById("sup-year-table").innerHTML = document.getElementById("sup-month-table").innerHTML = "";
    document.getElementById("re-note").textContent = "공급물량 자료를 아직 받지 못했습니다 (새로고침을 눌러 보세요).";
    return;
  }
  // 구·시·군을 고르면 연도별 인허가 차트만 (월별 착공·분양 차트, 차이 표, 월별 표는 시·도 자료라 숨김 — 사용자 요청)
  document.getElementById("chart-sup2").closest(".sup-panel").hidden = isGu;
  document.querySelector("#re-supply .sup-grid").hidden = isGu;
  supYearly(S, G, key, isGu);
  const sizeNote = supSizeChart(key, isGu);
  if (isGu) { if (charts["chart-sup2"]) { charts["chart-sup2"].destroy(); delete charts["chart-sup2"]; } }
  else supMonthly(S, key);
  const lastN = Math.max(...Object.values(S).map((s) => s.last ?? -1));
  const lastD = reMonth(lastN);
  const ended = ["광주광역시", "전라남도"].includes(src);
  if (G) { document.getElementById("re-note").textContent = "출처:" + supGuNote(isGu, G) + supProperNote(key); return; }
  document.getElementById("re-note").textContent =
    "출처: 국토교통부 주택건설 인허가실적·착공실적(아파트), 공동주택 분양실적(분양+임대+조합 합계, KOSIS). " +
    "분양 자료가 2013년부터 있어서 인허가·착공·분양 모두 2013년부터 보여줍니다. 인허가는 월별 누계에서 당월 값을 계산했습니다. " +
    `${lastD.slice(0, 4)}년은 ${+lastD.slice(5, 7)}월까지 합친 값입니다. ` +
    "국토부가 나중에 고친 값까지 반영된 최신 통계라, 처음 발표된 숫자를 모아 둔 사이트와는 일부 연도·월이 다를 수 있습니다." +
    (ended ? " 2026년 7월부터 광주·전남은 '전남광주'로 합쳐져 발표돼, 이 지역 값은 2026년 6월까지입니다." : "") +
    supGuNote(isGu, G) + supProperNote(src) + sizeNote;
}

function supGuNote(isGu, G) {
  if (!isGu) return "";
  const g = SUP.guInfo?.progress;
  const prog = g ? ` (지금 ${g.sgg_done}/${g.sgg_total}개 시·군·구 받음)` : "";
  if (!G) return ` 구 단위 아파트 인허가는 세움터 자료를 매일 조금씩 받아 채우는 중이라, 이 지역은 아직 시·도 값을 보여줍니다${prog}.`;
  return " 세움터(건축HUB) 주택인허가·건축인허가에서 공동주택 30세대 이상만 세대 수로 센 값입니다" +
    " (같은 단지가 두 번 잡힌 것은 한 번만, 승인·허가일 기준 연도, 올해는 지금까지). 국토부 공식 통계와 기준이 달라 합계가 다를 수 있습니다.";
}

/* ── ① 연도별 차트 + ② 연도별 표 ─────────────────── */
function supYearly(S, G, key, isGu) {
  const sum = (s, y) => {
    let t = 0, n = 0;
    for (let mm = 0; mm < 12; mm++) { const v = s.m.get((y - 1986) * 12 + mm); if (v != null) { t += v; n++; } }
    return n ? t : null;
  };
  const lastY = Math.max(...Object.values(S).filter((s) => s.last != null).map((s) => Math.floor(s.last / 12) + 1986));
  const y0 = Math.max(re.y0, SUP_FROM_YEAR), y1 = Math.min(re.y1, lastY);
  const yearRows = (a, b) => {
    const out = [];
    for (let y = a; y <= b; y++) out.push({ y, p: sum(S.permit, y), s: sum(S.start, y), b: sum(S.sale, y) });
    return out;
  };
  const rows = yearRows(y0, y1);
  // ① 차트 (구를 골랐으면 세움터 막대만 — 착공·분양은 시·도 자료라 섞지 않음)
  if (G) supGuChart(G, key);
  else supStateChart(rows, y0, y1, S.permit.src || S.start.src || S.sale.src);
  if (!isGu) supDiffTable(S, yearRows, lastY);
}

function supGuChart([g0, gv], key) {
  document.getElementById("sup-tg1").innerHTML = "";
  const gy0 = Math.max(re.y0, SUP_FROM_YEAR, g0), gy1 = Math.min(re.y1, g0 + gv.length - 1);
  const years = []; for (let y = gy0; y <= gy1; y++) years.push(y);
  const sets = [{ type: "bar", label: "인허가(세움터)", data: years.map((y) => gv[y - g0] ?? null), backgroundColor: SUP_COLOR.permit,
    borderColor: SUP_COLOR.permit, vals: supK, valColor: css("--ink"), maxBarThickness: 42 }, ...supProperSet(key, years.length)];
  if (charts["chart-sup1"]) charts["chart-sup1"].destroy();
  charts["chart-sup1"] = new Chart(document.getElementById("chart-sup1"),
    { type: "bar", data: { labels: years.map(String), datasets: sets }, options: supOptions(), plugins: [supProperLine, supVals] });
  document.getElementById("sup-year-title").textContent = `[${reTitle(key)}] 인허가물량 (${gy0}~${gy1})`;
}

function supStateChart(rows, y0, y1, src) {
  supChips("sup-tg1", [["start", "착공"], ["sale", "분양"], ["gap", "인허가−착공"]], SUP.on1);
  const labels = rows.map((r) => String(r.y));
  const sets = [{ type: "bar", label: "아파트 인허가", data: rows.map((r) => r.p), backgroundColor: SUP_COLOR.permit,
    borderColor: SUP_COLOR.permit, order: 3, vals: supK, valColor: css("--ink"), maxBarThickness: 42 }];
  const lineSet = (k, label, data, dash) => ({ type: "line", label, data, borderColor: SUP_COLOR[k], backgroundColor: SUP_COLOR[k],
    borderWidth: 2.5, borderDash: dash, pointRadius: 3, pointHoverRadius: 5, tension: 0, spanGaps: false, order: 1, vals: supK });
  if (SUP.on1.has("start")) sets.push(lineSet("start", "착공", rows.map((r) => r.s), [6, 4]));
  if (SUP.on1.has("sale")) sets.push(lineSet("sale", "분양", rows.map((r) => r.b), [6, 4]));
  if (SUP.on1.has("gap")) sets.push(lineSet("gap", "인허가−착공", rows.map((r) => (r.p != null && r.s != null ? r.p - r.s : null)), undefined));
  sets.push(...supProperSet(src, rows.length));
  const opts = supOptions();
  if (SUP.on1.has("gap")) opts.scales.y.beginAtZero = false;   // 인허가−착공은 음수도 있음
  if (charts["chart-sup1"]) charts["chart-sup1"].destroy();
  charts["chart-sup1"] = new Chart(document.getElementById("chart-sup1"),
    { type: "bar", data: { labels, datasets: sets }, options: opts, plugins: [supProperLine, supVals] });
  document.getElementById("sup-year-title").textContent = `연도별 인허가 물량 (${y0}~${y1})`;
}

function supDiffTable(S, yearRows, lastY) {
  // ② 표: 기간은 표 위의 연도 선택으로 (처음엔 2013년~마지막 해)
  if (SUP.ty1 == null || SUP.ty1 > lastY) SUP.ty1 = lastY;
  if (SUP.ty0 == null) SUP.ty0 = SUP_FROM_YEAR;
  const tyears = []; for (let y = lastY; y >= SUP_FROM_YEAR; y--) tyears.push(y);
  for (const [id, v] of [["sup-ty0", SUP.ty0], ["sup-ty1", SUP.ty1]]) {
    document.getElementById(id).innerHTML = tyears.map((y) => `<option value="${y}"${y === v ? " selected" : ""}>${y}</option>`).join("");
  }
  // 차이(빨강 +, 파랑 −)와 비율(100% 넘으면 빨강, 낮을수록 초록)을 색으로
  const diffMax = { ps: 1, pb: 1, sb: 1 };
  const D = yearRows(SUP.ty0, SUP.ty1).map((r) => {
    const d = {
      ps: r.p != null && r.s != null ? r.p - r.s : null, sr: r.p && r.s != null ? r.s / r.p : null,
      pb: r.p != null && r.b != null ? r.p - r.b : null, br: r.p && r.b != null ? r.b / r.p : null,
      sb: r.s != null && r.b != null ? r.s - r.b : null,
    };
    for (const k of ["ps", "pb", "sb"]) if (d[k] != null) diffMax[k] = Math.max(diffMax[k], Math.abs(d[k]));
    return { ...r, ...d };
  });
  const diffCell = (v, k) => {
    if (v == null) return "<td>–</td>";
    const a = Math.min(1, Math.abs(v) / diffMax[k]) * 0.55 + 0.05;
    return `<td style="background:${alpha(v >= 0 ? "#e0525e" : "#3b7be0", a)}">${supN(v)}</td>`;
  };
  const ratioCell = (r) => {
    if (r == null) return "<td>–</td>";
    const a = r >= 1 ? Math.min(1, r - 1) * 0.6 + 0.1 : Math.min(1, (1 - r) / 0.7) * 0.5 + 0.05;
    return `<td style="background:${alpha(r >= 1 ? "#e0525e" : "#2e9e57", a)}">${Math.round(r * 100)}%</td>`;
  };
  // 합계: 차이·비율은 두 값이 모두 있는 해만 더한다
  const tot = (f) => D.reduce((t, r) => (f(r) == null ? t : t + f(r)), 0);
  const both = (a, b) => D.filter((r) => r[a] != null && r[b] != null);
  const ratioTot = (a, b) => { const xs = both(a, b); const den = xs.reduce((t, r) => t + r[a], 0); return den ? xs.reduce((t, r) => t + r[b], 0) / den : null; };
  document.getElementById("sup-year-table").innerHTML =
    `<table class="sup-t"><thead><tr><th>연도</th><th>인허가</th><th>착공</th><th>분양</th><th>인허가−착공</th><th>착공비율</th>` +
    `<th>인허가−분양</th><th>분양비율</th><th>착공−분양</th></tr></thead><tbody>` +
    D.map((r) => `<tr><td>${r.y}</td><td>${supN(r.p)}</td><td>${supN(r.s)}</td><td>${supN(r.b)}</td>` +
      `${diffCell(r.ps, "ps")}${ratioCell(r.sr)}${diffCell(r.pb, "pb")}${ratioCell(r.br)}${diffCell(r.sb, "sb")}</tr>`).join("") +
    `</tbody><tfoot><tr><td>합계</td><td>${supN(tot((r) => r.p))}</td><td>${supN(tot((r) => r.s))}</td><td>${supN(tot((r) => r.b))}</td>` +
    `<td>${supN(tot((r) => r.ps))}</td><td>${ratioTot("p", "s") == null ? "–" : Math.round(ratioTot("p", "s") * 100) + "%"}</td>` +
    `<td>${supN(tot((r) => r.pb))}</td><td>${ratioTot("p", "b") == null ? "–" : Math.round(ratioTot("p", "b") * 100) + "%"}</td>` +
    `<td>${supN(tot((r) => r.sb))}</td></tr></tfoot></table>`;
}

/* ── 평형별 인허가 (연도별 선 5개, 전체 주택 기준, 시·도까지만) ─────────── */
// 국토부 구분 40/60/85/135㎡ (사용자 결정). 색은 참조 사진: 대형 빨강, 중대형 파랑, 중소형 초록, 소형 주황
const SUP_SIZE = [["초소형", "40㎡ 이하", "#a05cc8"], ["소형", "40~60㎡", "#f08c00"], ["중소형", "60~85㎡", "#2e9e57"],
                  ["중대형", "85~135㎡", "#3d86c6"], ["대형", "135㎡ 초과", "#e0454f"]];
const SUP_SIZE_FROM = 2008;   // 참조 사진처럼 2008년부터

// 선 오른쪽 끝에 이름을 적는다. 겹치면 위아래로 조금씩 벌린다
const supEndNames = {
  id: "supEndNames",
  afterDatasetsDraw(chart) {
    const { ctx, chartArea: a } = chart, gap = 14;
    const L = chart.data.datasets.map((ds, i) => {
      const el = chart.getDatasetMeta(i).data.at(-1);
      return el && { t: ds.short, c: ds.borderColor, x: el.x + 8, y: el.y };
    }).filter(Boolean).sort((p, q) => p.y - q.y);
    for (let i = 1; i < L.length; i++) L[i].y = Math.max(L[i].y, L[i - 1].y + gap);
    const over = L.length ? L.at(-1).y - (a.bottom - 2) : 0;
    if (over > 0) for (let i = L.length - 1, lim = a.bottom - 2; i >= 0; i--, lim -= gap) L[i].y = Math.min(L[i].y, lim);
    ctx.save();
    ctx.font = "700 12px Pretendard Variable, sans-serif";
    ctx.textBaseline = "middle";
    for (const l of L) { ctx.fillStyle = l.c; ctx.fillText(l.t, l.x, l.y); }
    ctx.restore();
  },
};

function supSizeChart(key, isGu) {
  const S = re.data.series.supply_size, src = S && !isGu ? reSource("supply_size", key) : null;
  const D = src && S.data[src], years = [];
  if (D) for (let y = Math.max(re.y0, SUP_SIZE_FROM, D.from); y <= Math.min(re.y1, D.from + D.rows.length - 1); y++) years.push(y);
  document.getElementById("sup-size-panel").hidden = !years.length;
  if (charts["chart-sup3"]) { charts["chart-sup3"].destroy(); delete charts["chart-sup3"]; }
  if (!years.length) return "";
  const row = (y) => D.rows[y - D.from];
  const lastY = D.from + D.rows.length - 1, lastM = +D.last.slice(5);
  // 그해 아파트 인허가(위 차트 자료, 2007년부터)가 전체 주택에서 차지하는 비율. 올해는 평형별 자료와 같은 달까지만 더한다
  const apt = (y) => {
    const [st, vals] = re.data.series.supply_permit?.data[src] || [0, []];
    let t = 0, n = 0;
    for (let m = 0; m < (y === lastY ? lastM : 12); m++) { const v = vals[(y - 1986) * 12 + m - st]; if (v != null) { t += v; n++; } }
    return n && row(y)?.[0] ? Math.round(t / row(y)[0] * 100) : null;
  };
  const sets = SUP_SIZE.map(([name, range, c], i) => ({ type: "line", short: name, label: `${name} (${range})`, data: years.map((y) => row(y)?.[i + 1] ?? null),
    borderColor: c, backgroundColor: c, borderWidth: 2.5, pointRadius: 3.5, pointHoverRadius: 5.5, tension: 0 })).reverse();
  const opts = supOptions();
  opts.layout.padding.right = 52;
  opts.plugins.tooltip.callbacks.footer = (its) => {
    const y = years[its[0].dataIndex], p = apt(y);
    return [`전체 주택 ${supN(row(y)?.[0])}호` + (y === lastY && lastM < 12 ? ` (${lastM}월까지)` : ""), ...(p == null ? [] : [`이 해는 아파트가 ${Math.min(p, 100)}%`])];
  };
  charts["chart-sup3"] = new Chart(document.getElementById("chart-sup3"),
    { type: "line", data: { labels: years.map(String), datasets: sets }, options: opts, plugins: [supEndNames] });
  document.getElementById("sup-size-title").textContent = `평형별 인허가 물량 (${years[0]}~${years.at(-1)}, 전체 주택 기준)`;
  return " 평형별 인허가는 국토교통부 주택규모별 인허가실적이고, 전용면적 기준입니다. 아파트만 평형으로 나눈 공식 통계가 없어서" +
    " 빌라·단독주택까지 넣은 전체 주택입니다 (점에 마우스를 올리면 그해 아파트 비율이 나옵니다)." +
    (years.at(-1) === lastY && lastM < 12 ? ` ${lastY}년은 ${lastM}월까지입니다.` : "");
}

/* ── ③ 월별 표 + ④ 월별 착공·분양 막대 ───────────── */
function supMonthly(S, key) {
  const lastN = Math.max(...Object.values(S).map((s) => s.last ?? -1));
  const lastY = Math.floor(lastN / 12) + 1986;
  if (SUP.y1 == null || SUP.y1 > lastY) SUP.y1 = lastY;
  if (SUP.y0 == null) SUP.y0 = lastY - 2;
  const years = []; for (let y = lastY; y >= SUP_FROM_YEAR; y--) years.push(y);
  for (const [id, v] of [["sup-y0", SUP.y0], ["sup-y1", SUP.y1]]) {
    document.getElementById(id).innerHTML = years.map((y) => `<option value="${y}"${y === v ? " selected" : ""}>${y}</option>`).join("");
  }
  const months = [];
  for (let n = (SUP.y0 - 1986) * 12; n <= Math.min((SUP.y1 - 1986) * 12 + 11, lastN); n++) months.push(n);
  const src = S.start.src || S.permit.src || key;
  const U = supGet("unsold", src);   // 미분양도 공급 자료와 같은 시·도 값으로 (구를 골라도)
  // ③ 표 (값마다 막대를 칸 안에 깔아 크기를 비교)
  const cols = [["permit", "인허가(당월)"], ["start", "착공"], ["sale", "분양"]];
  const mx = Object.fromEntries(cols.map(([k]) => [k, Math.max(1, ...months.map((n) => S[k].m.get(n) ?? 0))]));
  const cell = (k, v) => {
    if (v == null) return "<td>–</td>";
    const w = Math.round(v / mx[k] * 100);
    return `<td style="background:linear-gradient(to right, ${alpha(SUP_COLOR[k], 0.28)} ${w}%, transparent ${w}%)">${supN(v)}</td>`;
  };
  const tsum = (k) => months.reduce((t, n) => t + (S[k].m.get(n) ?? 0), 0);
  document.getElementById("sup-month-table").innerHTML =
    `<table class="sup-t"><thead><tr><th>년월</th>${cols.map(([, n]) => `<th>${n}</th>`).join("")}</tr></thead><tbody>` +
    months.map((n) => `<tr><td>${supYM(n).replace(".", "")}</td>${cols.map(([k]) => cell(k, S[k].m.get(n))).join("")}</tr>`).join("") +
    `</tbody><tfoot><tr><td>합계</td>${cols.map(([k]) => `<td>${supN(tsum(k))}</td>`).join("")}</tr></tfoot></table>`;

  // ④ 차트
  supChips("sup-tg2", [["permit", "인허가(당월)"], ["unsold", "미분양", U.src ? "" : "이 지역은 미분양 자료가 없습니다"]], SUP.on2);
  const labels = months.map(supYM);
  const showVals = months.length <= 48;   // 너무 길면 숫자는 빼고 막대만
  const bar = (k, name) => ({ type: "bar", label: name, data: months.map((n) => S[k].m.get(n) ?? null), backgroundColor: SUP_COLOR[k],
    borderColor: SUP_COLOR[k], order: 2, vals: showVals ? supN : null, maxBarThickness: 18 });
  const sets = [bar("start", "착공"), bar("sale", "분양")];
  if (SUP.on2.has("permit")) sets.push(bar("permit", "인허가(당월)"));
  const withUnsold = SUP.on2.has("unsold") && U.src;
  if (withUnsold) {
    const lab = "미분양";
    sets.push({ type: "line", label: lab, data: months.map((n) => U.m.get(n) ?? null), yAxisID: "y1", order: 1,
      borderColor: SUP_COLOR.unsold, backgroundColor: SUP_COLOR.unsold, borderWidth: 2.5, pointRadius: 2, tension: 0 });
  }
  if (charts["chart-sup2"]) charts["chart-sup2"].destroy();
  charts["chart-sup2"] = new Chart(document.getElementById("chart-sup2"),
    { type: "bar", data: { labels, datasets: sets }, options: supOptions({ y1: withUnsold }), plugins: [supVals] });
  document.getElementById("sup-month-title").textContent = `[${reTitle(src)}] 월별 착공·분양 건수`;
}

/* ── 버튼·기간 선택 ───────────────────────────────── */
document.addEventListener("DOMContentLoaded", () => {
  const box = document.getElementById("re-supply");
  if (!box) return;
  box.addEventListener("click", (e) => {
    const b = e.target.closest(".re-chip"); if (!b || b.disabled) return;
    const set = b.closest("#sup-tg1") ? SUP.on1 : SUP.on2;
    set.has(b.dataset.k) ? set.delete(b.dataset.k) : set.add(b.dataset.k);
    supRender(re.region);
  });
  box.addEventListener("change", (e) => {
    if (!["sup-y0", "sup-y1", "sup-ty0", "sup-ty1"].includes(e.target.id)) return;
    SUP[e.target.id.slice(4)] = +e.target.value;
    if (SUP.y0 > SUP.y1) [SUP.y0, SUP.y1] = [SUP.y1, SUP.y0];
    if (SUP.ty0 > SUP.ty1) [SUP.ty0, SUP.ty1] = [SUP.ty1, SUP.ty0];
    supRender(re.region);
  });
});
