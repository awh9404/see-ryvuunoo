"use strict";

const TILES = {
  kr: ["kr_usdkrw", "kr_ktb10", "kr_fx_reserves", "kr_mortgage",
       "kr_mortgage_spread", "m1_yoy", "m2_yoy_old", "m1m2_long"],
  // 한국과 같은 순서: 10년 국채 → (미국만 있는 지표) → M1 → M2
  us: ["us_ust10", "us_core_pce_yoy", "us_cpi_yoy", "us_unrate", "us_icsa", "oil_wti",
       "us_m1_yoy", "us_m2_yoy"],
};
const SHORT = {
  m1_yoy: "M1 증가율(전년동월비)",
  m2_yoy_old: "구 M2 증가율(전년동월비)",
  us_m1_yoy: "M1 증가율(전년동월비)",
  us_m2_yoy: "M2 증가율(전년동월비)",
  us_core_pce_yoy: "근원PCE(전년동월비)",
  us_cpi_yoy: "CPI(전년동월비)",
  us_unrate: "실업률",
  us_icsa: "신규 실업수당청구(주간)",
  oil_wti: "WTI(월평균)",
  m1m2_long: "M1/구 M2 비율",   // 장기 계열(과거 통계+현재)의 최신 값 = 현재 M1/구 M2
  kr_mortgage: "주담대 금리(신규)",
};
// 장기 M1/M2 차트에 표시할 주요 사건 ["YYYY-MM", "이름"]. 자유롭게 추가·삭제하세요.
const EVENTS = [
  ["1988-09", "서울올림픽"],
  ["1997-11", "IMF 외환위기"],
  ["2001-09", "닷컴버블"],
  ["2003-03", "카드사태"],
  ["2008-09", "금융위기"],
  ["2011-08", "저축은행·유럽재정위기"],
  ["2020-03", "코로나19"],
  ["2022-07", "빅스텝 금리인상"],
];
const DELTA_LABEL = { D: "전일 대비", W: "전주 대비", M: "전월 대비", Q: "전분기 대비" };

const state = {
  data: null,
  bondYears: 0, fxYears: 0,   // 0 = 전체(2020~)
  basis: "new", m1Years: 0, m2Years: 0, usM1Years: 3, usM2Years: 3, usCpiYears: 15, usPceYears: 15, usOilYears: 15, usJobYears: 3, longBasis: "old", longHouse: true, group: "total", mortYears: 0,
};
const charts = {};
const $ = (s) => document.querySelector(s);

/* ── 서식 ───────────────────────────────────────────── */
function fmt(v, unit) {
  if (v == null || Number.isNaN(v)) return "–";
  const n = (d) => v.toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d });
  switch (unit) {
    case "%": return n(2) + "%";
    case "%p": return n(2) + "%p";
    case "원": return n(1) + "원";
    case "억달러": return n(0) + "억달러";
    case "호": return n(0) + "호";
    case "건": return n(0) + "건";
    case "지수": return n(0);
    default: return n(2) + (unit ? " " + unit : "");
  }
}
function fmtDelta(d, unit) {
  const u = unit === "%" || unit === "%p" ? "%p" : unit === "지수" ? "" : unit;
  const digits = u === "%p" ? 2 : unit === "억달러" || unit === "건" ? 0 : unit === "지수" ? 0 : 1;
  const s = Math.abs(d).toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return s + (u ? (u === "%p" ? "%p" : u) : "");
}
function fmtDate(d, freq) {
  const [y, m, day] = d.split("-");
  if (freq === "D" || freq === "W") return `${y}.${m}.${day}`;   // 주간 자료는 그 주가 끝나는 날
  if (freq === "Q") return `${y}년 ${Math.floor((+m - 1) / 3) + 1}분기`;
  return `${y}.${m}`;
}
function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
function alpha(color, a) {
  const c = color.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(c.slice(i, i + 2), 16));
  return `rgba(${r},${g},${b},${a})`;
}

/* ── 데이터 도우미 ─────────────────────────────────── */
const S = (id) => state.data.series[id];
function lastYears(points, years) {
  if (!points.length || !years) return points;
  const end = new Date(points[points.length - 1][0]);
  const cut = new Date(end); cut.setFullYear(end.getFullYear() - years);
  const c = cut.toISOString().slice(0, 10);
  return points.filter((p) => p[0] >= c);
}
const xy = (points) => points.map(([x, y]) => ({ x, y }));
function movingAvg(points, n) {
  const out = [];
  for (let i = n - 1; i < points.length; i++) {
    let s = 0;
    for (let j = i - n + 1; j <= i; j++) s += points[j][1];
    out.push([points[i][0], s / n]);
  }
  return out;
}

/* ── 차트 공통 ─────────────────────────────────────── */
/* 마우스 위치에서 '선마다 가장 가까운 점'을 고른다.
   일별·월별 선이 섞여 있어도 각 선의 그 시점 값을 한꺼번에 보여주기 위해. */
function setupHover() {
  Chart.Interaction.modes.nearestEach = (chart, e) => {
    const pos = Chart.helpers.getRelativePosition(e, chart);
    const items = [];
    chart.data.datasets.forEach((ds, di) => {
      const meta = chart.getDatasetMeta(di);
      if (!chart.isDatasetVisible(di) || ds.noHover || !meta.data.length) return;
      // x 좌표로 이진 탐색
      let lo = 0, hi = meta.data.length - 1;
      while (hi - lo > 1) { const mid = (lo + hi) >> 1; (meta.data[mid].x < pos.x ? (lo = mid) : (hi = mid)); }
      const idx = Math.abs(meta.data[lo].x - pos.x) <= Math.abs(meta.data[hi].x - pos.x) ? lo : hi;
      const el = meta.data[idx];
      if (ds.sameMonth) {
        // 이 선은 마우스가 가리키는 달에 값이 있을 때만 보여준다 (예: 아직 발표 안 된 분기에 지난 분기 값이 뜨지 않게)
        const d = new Date(chart.scales.x.getValueForPixel(pos.x) + 15 * 864e5);   // 가장 가까운 달 1일로 반올림
        const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
        if (ds.data[idx]?.x !== key) return;
      }
      if (Math.abs(el.x - pos.x) <= 30) items.push({ element: el, datasetIndex: di, index: idx });
    });
    return items;
  };
  // 마우스 기준선: 세로선(가리킨 시점) + 가로선(마우스 높이). 경제지표·부동산 탭의 모든 그래프에 적용
  Chart.register({
    id: "crosshair",
    afterEvent(chart, args) {
      const e = args.event, a = chart.chartArea;
      const inside = a && e.type !== "mouseout" && e.x >= a.left && e.x <= a.right && e.y >= a.top && e.y <= a.bottom;
      const y = inside ? e.y : null;
      if (y !== chart.$crossY) { chart.$crossY = y; args.changed = true; }   // 마우스를 움직이면 가로선도 따라가게 다시 그림
    },
    afterDatasetsDraw(chart) {
      const act = chart.tooltip?.getActiveElements?.() || [];
      const y = chart.$crossY;
      if (!act.length && y == null) return;
      const { ctx, chartArea: a } = chart;
      ctx.save();
      ctx.strokeStyle = alpha(css("--muted"), 0.55);
      ctx.lineWidth = 1;
      if (act.length) {
        const x = act[0].element.x;
        ctx.beginPath(); ctx.moveTo(x, a.top); ctx.lineTo(x, a.bottom); ctx.stroke();
      }
      if (y != null) {
        // 가로선은 격자선과 헷갈리지 않게 조금 진한 점선
        ctx.strokeStyle = alpha(css("--muted"), 0.85); ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.moveTo(a.left, y); ctx.lineTo(a.right, y); ctx.stroke();
      }
      ctx.restore();
    },
  });
}

function baseOptions({ freq = "M", y1 = false, yUnit = "", y1Unit = "" } = {}) {
  const ink = css("--ink"), muted = css("--muted"), rule = css("--rule");
  const tickFmt = (unit) => (v) => unit === "%" || unit === "%p" ? v + (unit === "%p" ? "%p" : "%") : v.toLocaleString("ko-KR");
  const o = {
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "nearestEach", intersect: false },
    hover: { mode: "nearestEach", intersect: false },
    plugins: {
      legend: { labels: { color: ink, usePointStyle: true, pointStyle: "circle", boxWidth: 8, boxHeight: 8, padding: 16,
                          font: { family: "Pretendard Variable, sans-serif", size: 12 },
                          filter: (item, data) => !data.datasets[item.datasetIndex].hideLegend } },
      tooltip: { cornerRadius: 10, padding: 10, usePointStyle: true, boxPadding: 4,
        callbacks: {
          // 선마다 마지막 발표 달이 달라서, 맨 위 날짜는 가리킨 점들 중 가장 최근 날짜로 한다
          beforeTitle: (items) => { if (items.length) items[0].chart.$tipX = items.map((i) => i.raw.x).sort().at(-1); },
          title: (items) => items.length ? fmtDate(items[0].chart.$tipX, freq) : "",
          // labelNote: 값 뒤에 붙일 설명 (예: 분기 자료의 "(2026년 1분기)")
          // valueFmt: 선마다 값 표시 방식을 바꿀 때 (예: 월세거래비율은 소수점 없이)
          // labelNote가 없는 선은, 맨 위 날짜와 다른 시점의 값이면 그 날짜를 뒤에 붙인다 (예: 아직 이번 달 발표 전인 선)
          label: (it) => {
            const own = fmtDate(it.raw.x, freq);
            const note = it.dataset.labelNote ? it.dataset.labelNote(it.raw.x)
              : own !== fmtDate(it.chart.$tipX || it.raw.x, freq) ? ` (${own})` : "";
            return `${it.dataset.label}: ${it.dataset.valueFmt ? it.dataset.valueFmt(it.parsed.y) : fmt(it.parsed.y, it.dataset.unit)}${note}`;
          },
        },
      },
    },
    scales: {
      x: { type: "time", ticks: { color: muted, maxRotation: 0, autoSkipPadding: 18 }, grid: { display: false },
           time: { tooltipFormat: "yyyy-MM-dd", displayFormats: { year: "yyyy", month: "yy.MM", quarter: "yy.MM", day: "MM.dd" } } },
      y: { position: "left", ticks: { color: muted, callback: tickFmt(yUnit) }, grid: { color: rule }, border: { display: false } },
    },
  };
  if (y1) o.scales.y1 = { position: "right", ticks: { color: muted, callback: tickFmt(y1Unit) }, grid: { display: false } };
  return o;
}
function line(label, points, color, extra = {}) {
  return { type: "line", label, data: xy(points), borderColor: color, backgroundColor: color,
           borderWidth: 2, pointRadius: 0, pointHitRadius: 0,
           // 마우스를 올렸을 때 그 지점을 또렷한 동그라미로 (흰 테두리)
           pointHoverRadius: 5, pointHoverBorderWidth: 2, pointHoverBackgroundColor: color, pointHoverBorderColor: css("--surface"),
           // 둥근 선: 값이 꼭짓점을 넘어 튀지 않는 monotone 곡선 (계단형 선은 그대로 계단)
           cubicInterpolationMode: "monotone", borderCapStyle: "round", borderJoinStyle: "round", ...extra };
}
function draw(id, config) {
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id), { type: "line", ...config });
}

/* ── 히어로 ───────────────────────────────────────── */
function renderHero() {
  const kr = S("kr_base_rate"), up = S("us_fed_upper"), lo = S("us_fed_lower");
  const k = kr.points.at(-1)[1], u = up.points.at(-1)[1], l = lo.points.at(-1)[1];
  $("#hero-kr").textContent = fmt(k, "%");
  $("#hero-us").textContent = `${l.toFixed(2)}~${fmt(u, "%")}`;
  // 한미 금리차는 관례대로 미국 목표범위 상단과 비교
  $("#hero-gap").textContent = (k - u >= 0 ? "+" : "−") + fmtDelta(k - u, "%");
  const kc = css("--kr"), uc = css("--us");
  draw("chart-hero", {
    data: { datasets: [
      line("한국 기준금리", kr.points, kc,
           { unit: "%", stepped: true, fill: { target: 1, above: alpha(kc, 0.16), below: alpha(uc, 0.14) } }),
      line("미국 기준금리(상단)", up.points, uc, { unit: "%", stepped: true }),
    ] },
    options: withEvents(baseOptions({ freq: "D", yUnit: "%" })),
    plugins: [eventLines],
  });
}

/* ── 타일 ─────────────────────────────────────────── */
function spark(points, color) {
  const pts = lastYears(points, 1);
  if (pts.length < 2) return "";
  const ys = pts.map((p) => p[1]), lo = Math.min(...ys), hi = Math.max(...ys), span = hi - lo || 1;
  const d = pts.map((p, i) => `${(i / (pts.length - 1) * 72).toFixed(1)},${(28 - (p[1] - lo) / span * 26).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 72 30" aria-hidden="true"><polyline points="${d}" fill="none" stroke="${color}" stroke-width="1.5"/></svg>`;
}
function renderTiles() {
  for (const [country, ids] of Object.entries(TILES)) {
    const row = $(`#tiles-${country}`);
    row.innerHTML = "";
    const color = css(country === "kr" ? "--kr" : "--us");
    for (const id of ids) {
      const s = S(id);
      if (!s || !s.points.length) continue;
      const [d, v] = s.points.at(-1);
      const prev = s.points.at(-2);
      let delta = "";
      if (prev) {
        const diff = v - prev[1];
        const cls = diff > 0 ? "up" : diff < 0 ? "down" : "";
        const arrow = diff > 0 ? "▲" : diff < 0 ? "▼" : "";
        delta = `${DELTA_LABEL[s.freq]} <span class="${cls}">${arrow} ${diff === 0 ? "변동 없음" : fmtDelta(diff, s.unit)}</span>`;
      }
      const b = document.createElement("div");
      b.className = `tile ${country}`;
      const unitSplit = fmt(v, s.unit).match(/^([−\-\d,.]+)(.*)$/);
      b.innerHTML = `
        <span class="tile-name">${SHORT[id] || s.name}${s.sample && state.data.mode === "mixed" ? ' <span class="sample">(샘플)</span>' : ""}</span>
        <span class="tile-value">${unitSplit ? `${unitSplit[1]}<small>${unitSplit[2]}</small>` : fmt(v, s.unit)}</span>
        <span class="tile-delta">${fmtDate(d, s.freq)} ${delta}</span>
        ${spark(s.points, color)}`;
      row.appendChild(b);
    }
  }
}

/* ── 한·미 10년 국채 금리 ─────────────────────────── */
function renderBond() {
  const y = state.bondYears;
  const kr = lastYears(S("kr_ktb10").points, y), us = lastYears(S("us_ust10").points, y);
  // 금리차는 두 나라 모두 값이 있는 날만 (휴일이 서로 달라서)
  const usMap = new Map(us);
  const gap = kr.filter(([d]) => usMap.has(d)).map(([d, v]) => [d, +(v - usMap.get(d)).toFixed(3)]);
  const sets = [
    line("한국 국고채 10년", kr, css("--kr"), { unit: "%", borderWidth: 1.8, yAxisID: "y", short: "한국" }),
    line("미국채 10년", us, css("--us"), { unit: "%", borderWidth: 1.8, yAxisID: "y", short: "미국" }),
    { type: "bar", label: "금리차 한국−미국 (아래 막대)", data: xy(gap), unit: "%p", yAxisID: "y1", short: "금리차",
      backgroundColor: alpha(css("--pop"), 0.75), borderColor: css("--pop"),
      barPercentage: 1, categoryPercentage: 1, grouped: false },
  ];
  const opts = baseOptions({ freq: "D", y1: true, yUnit: "%", y1Unit: "%p" });
  // 위 칸: 10년물 선, 아래 칸: 금리차 막대 (같은 왼쪽에 칸을 나눠 쌓아서 서로 겹치지 않게)
  Object.assign(opts.scales.y, { stack: "bond", stackWeight: 3, offset: true });
  Object.assign(opts.scales.y1, { position: "left", stack: "bond", stackWeight: 1.4, offset: true,
    grid: { display: true, color: (c) => (c.tick.value === 0 ? css("--ink") : css("--rule")) } });
  // 쌓는 칸은 scales에 적힌 순서의 반대로 위에서부터 놓이므로, 막대(y1)를 먼저 적어 아래로 보낸다
  opts.scales = { x: opts.scales.x, y1: opts.scales.y1, y: opts.scales.y };
  opts.layout = { padding: { right: 96 } };
  withEvents(opts);

  if (charts["chart-bond"]) charts["chart-bond"].destroy();
  charts["chart-bond"] = new Chart(document.getElementById("chart-bond"),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [endLabels, eventLines] });
  const k = kr.at(-1), u = us.at(-1), g = gap.at(-1);
  $("#bond-note").textContent =
    `최신 한국 ${fmt(k[1], "%")}(${fmtDate(k[0], "D")}), 미국 ${fmt(u[1], "%")}(${fmtDate(u[0], "D")}). ` +
    `금리차(같은 날짜 기준, ${fmtDate(g[0], "D")}) ${g[1] >= 0 ? "+" : "−"}${fmtDelta(g[1], "%")}. ` +
    "아래 분홍 막대가 0보다 아래면 미국 금리가 더 높다는 뜻입니다.";
}

/* ── 원/달러 환율과 외환보유액 (1986~) ───────────── */
const FX_REF = 1300;  // 환율 기준선(원). 바꾸고 싶으면 이 숫자만 고치면 됨
function renderFx() {
  const y = state.fxYears;
  const fx = lastYears(S("kr_usdkrw_m_long").points, y), res = lastYears(S("kr_fx_reserves_long").points, y);
  const amber = css("--accent3");
  const sets = [
    line("원/달러 환율 (종가 월말, 왼쪽)", fx, css("--up"), { unit: "원", borderWidth: 2, yAxisID: "y" }),
    line("외환보유액 중 외환 (오른쪽)", res, amber, { unit: "억달러", borderWidth: 1.6, yAxisID: "y1",
      fill: { target: "origin" }, backgroundColor: alpha(amber, 0.18) }),
  ];
  // 1,300원 기준선 (그래프 전체 폭)
  const span = [fx[0][0], res[0][0]].sort()[0], end = [fx.at(-1)[0], res.at(-1)[0]].sort().at(-1);
  sets.push(line("기준 1,300원", [[span, FX_REF], [end, FX_REF]], css("--ink"),
                 { unit: "원", borderWidth: 1.2, borderDash: [6, 4], noHover: true, yAxisID: "y" }));
  const opts = baseOptions({ freq: "M", y1: true, yUnit: "원", y1Unit: "억달러" });
  opts.scales.y.ticks.callback = (v) => v.toLocaleString("ko-KR") + "원";
  opts.scales.y1.ticks.callback = (v) => v.toLocaleString("ko-KR") + "억$";
  opts.scales.y1.beginAtZero = true;
  withEvents(opts);
  if (charts["chart-fx"]) charts["chart-fx"].destroy();
  charts["chart-fx"] = new Chart(document.getElementById("chart-fx"),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [eventLines] });
  const f = fx.at(-1), r = res.at(-1);
  const peak = fx.reduce((m, p) => (p[1] > m[1] ? p : m));
  $("#fx-note").textContent =
    `최신 환율 ${fmt(f[1], "원")}(${fmtDate(f[0], "M")} 말 종가), 외환보유액 중 외환 ${fmt(r[1], "억달러")}(${fmtDate(r[0], "M")} 말). ` +
    `이 기간 환율 최고치 ${fmt(peak[1], "원")}(${fmtDate(peak[0], "M")} 말). ` +
    "환율은 원/달러 종가(15:30)의 월말 값으로 1990.03부터 있습니다. 외환보유액은 금·SDR·IMF포지션을 뺀 외환(유가증권·예치금) 항목입니다. 한국은행 ECOS.";
}

/* ── 통화량 ───────────────────────────────────────── */
const BASIS_LABEL = { new: "신", old: "구" };
function coverage(id) {
  const p = S(id).points;
  return p.length ? `${fmtDate(p[0][0], "M")} ~ ${fmtDate(p.at(-1)[0], "M")}` : "없음";
}
// M1·M2 증가율: M1, M2를 따로 그리고, 그래프마다 MoM(전월비, 왼쪽 눈금)과 YoY(전년동월비, 오른쪽 눈금)를 함께
const MOM_COLOR = "#e0525e", YOY_COLOR = "#3d7be0";
function renderMoney() {
  // id: 그래프, name: 선 이름 앞부분, momId·yoyId: 자료, y: 기간(년, 0 = 전체)
  // events: 사건 세로선 (한국만)
  const one = (id, name, momId, yoyId, y, events = false) => {
    const mom = lastYears(S(momId).points, y);
    const yoy = lastYears(S(yoyId).points, y);
    const sets = [
      line(`${name}(MoM)`, mom, MOM_COLOR, { unit: "%", yAxisID: "y", borderWidth: 1.8,
        cubicInterpolationMode: "default", tension: 0, endText: `${name}(MoM) ${mom.at(-1)?.[1].toFixed(1)}` }),
      line(`${name}(YoY) (오른쪽)`, yoy, YOY_COLOR, { unit: "%", yAxisID: "y1", borderWidth: 1.8,
        endText: `${name}(YoY) ${yoy.at(-1)?.[1].toFixed(1)}` }),
    ];
    const opts = baseOptions({ freq: "M", y1: true, yUnit: "%", y1Unit: "%" });
    const ink = css("--ink"), rule = css("--rule");
    opts.scales.y.ticks.color = MOM_COLOR;
    opts.scales.y.grid.color = (ctx) => (ctx.tick.value === 0 ? ink : rule);   // MoM 0 선은 진하게
    opts.scales.y1.ticks.color = YOY_COLOR;
    // 왼쪽(MoM)·오른쪽(YoY) 눈금의 0을 같은 높이에 (참고 그림처럼)
    const range = (axis) => {
      const v = sets.filter((d) => d.yAxisID === axis).flatMap((d) => d.data.map((q) => q.y)).filter((q) => q != null);
      let lo = Math.min(0, ...v), hi = Math.max(0, ...v);
      const pad = (hi - lo) * 0.05; return [lo - pad, hi + pad];
    };
    const r0 = range("y"), r1 = range("y1");
    const f = Math.max(...[r0, r1].map(([lo, hi]) => -lo / (hi - lo)));   // 0 아래가 차지하는 비율 (큰 쪽에 맞춤)
    if (f > 0 && f < 1) {
      for (const [ax, [, hi]] of [["y", r0], ["y1", r1]]) {
        Object.assign(opts.scales[ax], { min: -f / (1 - f) * hi, max: hi });
        opts.scales[ax].ticks.includeBounds = false;
      }
    }
    // 선 끝 이름표 자리 (이름표 길이에 맞춤)
    opts.layout = { padding: { right: Math.max(...sets.map((d) => d.endText.length)) * 7.5 + 14 } };
    if (events) withEvents(opts);
    if (charts[id]) charts[id].destroy();
    charts[id] = new Chart(document.getElementById(id), { type: "line", data: { datasets: sets }, options: opts,
      plugins: events ? [endLabels, eventLines] : [endLabels] });
  };
  const how = "빨간 선은 MoM(전월비, 계절조정계열, 왼쪽 눈금), 파란 선은 YoY(전년동월비, 원계열, 오른쪽 눈금)입니다.";
  one("chart-m1", "M1", "m1_mom", "m1_yoy", state.m1Years, true);   // M1은 개편 대상이 아니라 하나뿐
  $("#m1-note").textContent = `전체 자료: MoM ${coverage("m1_mom")}, YoY ${coverage("m1_yoy")}. ${how}`;
  const b = state.basis;
  one("chart-m2", `${BASIS_LABEL[b]} M2`, `m2_mom_${b}`, `m2_yoy_${b}`, state.m2Years, true);
  $("#m2-note").textContent = `전체 자료: MoM ${coverage(`m2_mom_${b}`)}, YoY ${coverage(`m2_yoy_${b}`)}. ${how}` +
    " 신 M2는 2026.1 개편으로 수익증권을 뺀 값, 구 M2는 수익증권을 포함한 기존 기준.";
  // 미국 (FRED): 한국과 같은 모양·같은 기준
  if (S("us_m1_mom") && S("us_m2_mom")) {
    one("chart-us-m1", "M1", "us_m1_mom", "us_m1_yoy", state.usM1Years);
    $("#us-m1-note").textContent = `출처: FRED(미국 연준) M1. 전체 자료: MoM ${coverage("us_m1_mom")}, YoY ${coverage("us_m1_yoy")}. ${how}` +
      " 2020년 5월 M1 정의가 바뀌어(저축성예금 포함) 금액이 3배 넘게 뛰었기 때문에, MoM 2020.05와 YoY 2020.05~2021.04가 크게 튀어 보입니다.";
    one("chart-us-m2", "M2", "us_m2_mom", "us_m2_yoy", state.usM2Years);
    $("#us-m2-note").textContent = `출처: FRED(미국 연준) M2. 전체 자료: MoM ${coverage("us_m2_mom")}, YoY ${coverage("us_m2_yoy")}. ${how}`;
  }
}

/* ── 미국 CPI ─────────────────────────────────────── */
const FED_TARGET = 2;   // 미국 연준 물가목표 (%, 공식적으로는 PCE 기준)
const US_SHADES = [["2020-02", "2020-04", "코로나팬데믹"]];   // 회색 구간 [시작 달, 끝 달, 이름] (미국 경기침체 기간)
// 회색 구간: 그 기간을 옅게 칠하고 위에 이름
const shadeBands = {
  id: "shadeBands",
  beforeDatasetsDraw(chart, _a, opts) {
    const { ctx, chartArea: a, scales: { x } } = chart;
    ctx.save();
    for (const [s, e, name] of opts.bands || []) {
      const end = e ? new Date(e + "-01") : null;   // 끝 달이 없으면 아직 진행 중 → 그래프 오른쪽 끝까지
      if (end) end.setMonth(end.getMonth() + 1);   // 끝 달의 마지막까지
      const x0 = Math.max(a.left, x.getPixelForValue(new Date(s + "-01").getTime()));
      const x1 = end ? Math.min(a.right, x.getPixelForValue(end.getTime())) : a.right;
      if (x1 <= x0) continue;
      ctx.fillStyle = opts.fill; ctx.fillRect(x0, a.top, x1 - x0, a.bottom - a.top);
      if (opts.above && a.right - a.left < 700) continue;   // 좁은 화면에서는 이름이 겹치므로 칠하기만
      ctx.fillStyle = opts.text; ctx.font = "11px Pretendard Variable, sans-serif"; ctx.textAlign = "center";
      // 기본: 구간 안쪽 위 (위쪽 범례와 겹치지 않게), above: 그래프 바로 위
      const tw = ctx.measureText(name).width / 2;
      ctx.fillText(name, Math.min((x0 + x1) / 2, chart.width - tw - 2), opts.above ? a.top - 8 : a.top + 14);
    }
    ctx.restore();
  },
};
// 미국 물가 그래프 (CPI·PCE 공통): 전체·근원 두 선 + 회색 구간(+ 물가목표 점선)
function usPriceChart(id, name, sid, coreSid, years, target) {
  const all = lastYears(S(sid).points, years), core = lastYears(S(coreSid).points, years);
  const sets = [
    line(name, all, MOM_COLOR, { unit: "%", borderWidth: 2, endText: `${name} ${all.at(-1)[1].toFixed(1)}` }),
    line(`근원${name}`, core, YOY_COLOR, { unit: "%", borderWidth: 2, endText: `근원${name} ${core.at(-1)[1].toFixed(1)}` }),
  ];
  if (target != null) {
    const xs = [all[0][0], all.at(-1)[0]];
    sets.push(line("물가목표", xs.map((d) => [d, target]), css("--muted"), { unit: "%", borderWidth: 1.8, borderDash: [6, 5],
      noHover: true, endText: `물가목표 ${target.toFixed(1)}` }));
  }
  const opts = baseOptions({ freq: "M", yUnit: "%" });
  const ink = css("--ink"), rule = css("--rule");
  opts.scales.y.grid.color = (ctx) => (ctx.tick.value === 0 ? ink : rule);
  opts.layout = { padding: { right: 96 } };   // 오른쪽: 선 끝 이름표
  opts.plugins.shadeBands = { bands: US_SHADES, fill: alpha(css("--muted"), 0.18), text: css("--muted") };
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [shadeBands, endLabels] });
}
function renderUsCpi() {
  if (!S("us_cpi_yoy") || !S("us_core_cpi_yoy")) return;
  usPriceChart("chart-us-cpi", "CPI", "us_cpi_yoy", "us_core_cpi_yoy", state.usCpiYears, null);
  $("#us-cpi-note").textContent = `출처: FRED(미국 노동통계국) CPI·근원CPI(식료품·에너지 제외), 계절조정계열로 계산한 전년동월비. ` +
    `전체 자료: CPI ${coverage("us_cpi_yoy")}, 근원CPI ${coverage("us_core_cpi_yoy")}. ` +
    "회색 구간은 코로나 팬데믹 경기침체(2020.02~04)입니다.";
}
function renderUsPce() {
  if (!S("us_pce_yoy") || !S("us_core_pce_yoy")) return;
  usPriceChart("chart-us-pce", "PCE", "us_pce_yoy", "us_core_pce_yoy", state.usPceYears, FED_TARGET);
  $("#us-pce-note").textContent = `출처: FRED(미국 경제분석국) PCE·근원PCE(식료품·에너지 제외) 물가지수(계절조정)로 계산한 전년동월비. ` +
    `전체 자료: PCE ${coverage("us_pce_yoy")}, 근원PCE ${coverage("us_core_pce_yoy")}. ` +
    "점선은 미국 연준의 물가목표 2%(공식 목표는 PCE 기준), 회색 구간은 코로나 팬데믹 경기침체(2020.02~04)입니다.";
}

/* ── 국제유가 (WTI·브렌트유 월평균, 달러/배럴) ───────── */
function renderUsOil() {
  if (!S("oil_wti") || !S("oil_brent")) return;
  const y = state.usOilYears;
  const wti = lastYears(S("oil_wti").points, y);
  // 브렌트유도 WTI와 같은 기간으로 자른다 (끝 달이 같으므로)
  const brent = S("oil_brent").points.filter((p) => !wti.length || p[0] >= wti[0][0]);
  const sets = [
    line("WTI", wti, MOM_COLOR, { unit: "달러", borderWidth: 2, endText: `WTI ${wti.at(-1)[1].toFixed(1)}` }),
    line("브렌트유", brent, YOY_COLOR, { unit: "달러", borderWidth: 2, endText: `브렌트유 ${brent.at(-1)[1].toFixed(1)}` }),
  ];
  const opts = baseOptions({ freq: "M" });
  opts.layout = { padding: { right: 96 } };   // 오른쪽: 선 끝 이름표
  opts.plugins.shadeBands = { bands: US_SHADES, fill: alpha(css("--muted"), 0.18), text: css("--muted") };
  const id = "chart-us-oil";
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [shadeBands, endLabels] });
  $("#us-oil-note").textContent = "출처: 야후 파이낸스. WTI(뉴욕상업거래소)·브렌트유(ICE) 최근월물 선물의 하루 종가를 달마다 평균한 값(달러/배럴)이며, " +
    `이번 달은 오늘까지의 평균입니다. 전체 자료: WTI ${coverage("oil_wti")}, 브렌트유 ${coverage("oil_brent")}. ` +
    "회색 구간은 코로나 팬데믹 경기침체(2020.02~04)입니다.";
}

/* ── 구리 · 미국 경기선행지수 / 금 · 은 · 실질금리 (유가 아래, 사용자 참고 사진과 같은 자료) ───────── */
const monthName = (m) => `${m.slice(0, 4)}년 ${+m.slice(5, 7)}월`;
// items: [자료 키, 이름, 색, 단위, 축, 값 글자]. 첫 선은 왼쪽 눈금, y1·y2는 오른쪽 눈금(R)
function metalChart(prefix, id, items, y2) {
  const months = [...new Set(items.flatMap(([k]) => S(k).points.map((p) => p[0].slice(0, 7))))].filter((m) => m >= S(items[0][0]).points[0][0].slice(0, 7)).sort();
  const [a, b] = rangeSlider(prefix, months, "2014-10", monthName, "달");
  const lo = `${months[a]}-01`, hi = `${months[b]}-31`;
  const sets = items.map(([k, label, color, unit, axis, end]) => {
    const p = S(k).points.filter((q) => q[0] >= lo && q[0] <= hi);
    return line(axis === "y" ? label : `${label} (R)`, p, color, { unit, yAxisID: axis, borderWidth: 2, endText: p.length ? `${label} ${end(p.at(-1)[1])}` : label });
  });
  const opts = baseOptions({ freq: "M", y1: true });
  opts.scales.y.ticks.color = items[0][2];
  opts.scales.y1.ticks.color = items.find((x) => x[4] === "y1")[2];
  if (y2) opts.scales.y2 = { ...opts.scales.y1, ticks: { color: items.find((x) => x[4] === "y2")[2], callback: (v) => `${v}%` } };
  opts.layout = { padding: { right: 112 } };   // 오른쪽: 선 끝 이름표
  opts.plugins.shadeBands = { bands: US_SHADES, fill: alpha(css("--muted"), 0.18), text: css("--muted") };
  draw(id, { data: { datasets: sets }, options: opts, plugins: [shadeBands, endLabels] });
}
const comma = (v) => Math.round(v).toLocaleString("ko-KR");
function renderCopper() {
  if (!S("copper") || !S("us_cli")) return;
  metalChart("cu", "chart-copper", [["copper", "구리", MOM_COLOR, "달러", "y", comma], ["us_cli", "경기선행지수", YOY_COLOR, "", "y1", (v) => v.toFixed(1)]]);
  $("#cu-note").textContent = "(R)은 오른쪽 눈금입니다. 구리는 국제통화기금(IMF)의 월평균 시세(달러/톤), 미국 경기선행지수는 OECD가 매달 내는 값으로 " +
    "앞으로의 경기를 미리 보여 줍니다. 100이 평소 수준이고, 100보다 높으면서 오르면 경기가 좋아지는 쪽입니다. 뉴스에 나오는 컨퍼런스보드 지수와는 다릅니다. " +
    `전체 자료: 구리 ${coverage("copper")}, 경기선행지수 ${coverage("us_cli")}. 출처: FRED. 회색 구간은 코로나 팬데믹 경기침체(2020.02~04)입니다.`;
}
function renderGold() {
  if (!S("gold") || !S("silver") || !S("us_real10")) return;
  metalChart("au", "chart-gold", [["gold", "금", MOM_COLOR, "달러", "y", comma], ["silver", "은", YOY_COLOR, "달러", "y1", (v) => v.toFixed(1)],
    ["us_real10", "실질금리", "#8f6fd0", "%", "y2", (v) => `${v.toFixed(2)}%`]], true);
  $("#au-note").textContent = "(R)은 오른쪽 눈금입니다. 금·은은 뉴욕 선물의 하루 종가를 달마다 평균한 값(달러/온스)이고 이번 달은 오늘까지의 평균입니다. " +
    "실질금리는 미국 물가연동국채(TIPS) 10년 금리로, 물가 상승을 빼고 실제로 남는 이자입니다. 금은 이자가 없어서 보통 실질금리가 오르면 불리하고 내리면 유리하다고 보지만, 2024~2025년처럼 실질금리가 높아도 금이 오른 때도 있습니다. " +
    `전체 자료: 금 ${coverage("gold")}, 은 ${coverage("silver")}, 실질금리 ${coverage("us_real10")}. 출처: 야후 파이낸스, FRED. 회색 구간은 코로나 팬데믹 경기침체(2020.02~04)입니다.`;
}

/* ── 미국 실업: 실업률(월, 왼쪽 눈금) + 신규 실업수당청구(주간, 오른쪽 눈금) ── */
function renderUsJob() {
  if (!S("us_unrate") || !S("us_icsa")) return;
  const y = state.usJobYears;
  const claims = lastYears(S("us_icsa").points, y);
  // 실업률(월)은 청구 건수(주)와 같은 기간으로 자른다. 전체 보기에서는 청구 자료가 시작하는 1967년부터.
  const from = claims.length ? claims[0][0].slice(0, 7) + "-01" : "";
  const rate = S("us_unrate").points.filter((p) => p[0] >= from);
  const sets = [
    line("실업률", rate, MOM_COLOR, { unit: "%", yAxisID: "y", borderWidth: 2,
      labelNote: (x) => ` (${fmtDate(x, "M")})`, endText: `실업률 ${rate.at(-1)[1].toFixed(1)}` }),
    line("실업수당청구 (오른쪽)", claims, YOY_COLOR, { unit: "건", yAxisID: "y1", borderWidth: 1.6,
      cubicInterpolationMode: "default", tension: 0,
      labelNote: (x) => ` (${fmtDate(x, "D")} 주)`, endText: `청구 ${(claims.at(-1)[1] / 1000).toFixed(0)}천` }),
  ];
  const opts = baseOptions({ freq: "D", y1: true, yUnit: "%" });
  opts.plugins.tooltip.callbacks.title = () => "";   // 날짜는 선마다 뒤에 따로 표시 (월·주 자료가 섞여 있어서)
  // 두 눈금 모두 0부터. 참고 그림처럼 실업률은 위쪽, 청구 건수는 아래쪽 절반에 오도록 위 끝을 정한다
  // (예: 실업률 최고 4.5% → 5, 청구 최고 26만 건 → 50만)
  opts.scales.y.min = 0; opts.scales.y1.min = 0;
  opts.scales.y.max = Math.ceil(Math.max(...rate.map((p) => p[1])) * 1.1);
  opts.scales.y1.max = Math.ceil(Math.max(...claims.map((p) => p[1])) * 1.9 / 100000) * 100000;
  opts.scales.y.ticks.color = MOM_COLOR;
  opts.scales.y1.ticks.color = YOY_COLOR;
  opts.layout = { padding: { right: Math.max(...sets.map((d) => d.endText.length)) * 7.5 + 14 } };
  opts.plugins.shadeBands = { bands: US_SHADES, fill: alpha(css("--muted"), 0.18), text: css("--muted") };
  const id = "chart-us-job";
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [shadeBands, endLabels] });
  $("#us-job-note").textContent = "출처: FRED(미국 노동통계국 실업률, 미국 노동부 신규 실업수당청구), 둘 다 계절조정. " +
    "빨간 선은 실업률(매달, 왼쪽 눈금), 파란 선은 신규 실업수당청구 건수(매주 토요일로 끝나는 한 주, 오른쪽 눈금)입니다. " +
    `전체 자료: 실업률 ${coverage("us_unrate")}, 실업수당청구 ${fmtDate(S("us_icsa").points[0][0], "D")} ~ ${fmtDate(S("us_icsa").points.at(-1)[0], "D")}. ` +
    "회색 구간은 코로나 팬데믹 경기침체(2020.02~04)입니다.";
}

/* ── 경제성장률 · 기준금리 · 물가 (2000~) ───────────── */
// 회색 구간 [시작 달, 끝 달(없으면 진행 중), 이름] — 사용자가 준 참고 그림에서 읽은 기간. 자유롭게 고치세요.
const GROWTH_SHADES = [
  ["2002-12", "2005-03", "내수위축"],
  ["2008-01", "2009-02", "글로벌금융위기"],
  ["2011-08", "2013-02", "유럽재정위기"],
  ["2019-11", "2020-05", "코로나팬데믹"],
  ["2022-03", "2022-12", "3고악재"],
  ["2026-02", null, "이란전쟁"],
];
// 대통령 취임일 ["YYYY-MM-DD", "이름"]
const PRESIDENTS = [
  ["2003-02-25", "노무현"], ["2008-02-25", "이명박"], ["2013-02-25", "박근혜"],
  ["2017-05-10", "문재인"], ["2022-05-10", "윤석열"], ["2025-06-04", "이재명"],
];
// 취임일 세로 점선 + 그래프 안쪽 위에 이름
const presidentLines = {
  id: "presidentLines",
  afterDatasetsDraw(chart, _a, opts) {
    const { ctx, chartArea: a, scales: { x } } = chart;
    ctx.save();
    ctx.font = "600 11px Pretendard Variable, sans-serif"; ctx.textAlign = "left";
    for (const [d, name] of opts.items || []) {
      const px = x.getPixelForValue(new Date(d).getTime());
      if (px < a.left || px > a.right) continue;
      ctx.strokeStyle = alpha(opts.rule, 0.55); ctx.setLineDash([3, 4]); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
      ctx.fillStyle = opts.text;
      ctx.fillText(name, Math.min(px + 4, a.right - ctx.measureText(name).width - 2), a.top + 14);
    }
    ctx.restore();
  },
};
function renderGrowth() {
  const gdp = S("kr_gdp_yoy"), base = S("kr_base_rate_m"), us = S("us_fed_m"), cpi = S("kr_cpi_yoy");
  if (!gdp || !base || !us || !cpi) return;
  const from = "2000-01-01";
  const pts = (s) => s.points.filter((p) => p[0] >= from);
  const quarter = (x) => { const m = +x.slice(5, 7); return ` (${x.slice(0, 4)}년 ${Math.floor((m - 1) / 3) + 1}분기)`; };
  const end = (name, p) => `${name} ${p.at(-1)[1].toFixed(2)}`;
  const g = pts(gdp), k = pts(base), u = pts(us), c = pts(cpi);
  const sets = [
    line("GDP 성장률", g, css("--up"), { unit: "%", borderWidth: 2, labelNote: quarter, endText: end("GDP", g) }),
    line("한국 기준금리", k, css("--kr"), { unit: "%", borderWidth: 2, stepped: true, endText: end("한국 기준금리", k) }),
    line("미국 기준금리", u, css("--us"), { unit: "%", borderWidth: 2, stepped: true, hidden: true, endText: end("미국 기준금리", u) }),
    line("소비자물가 상승률", c, css("--accent3"), { unit: "%", borderWidth: 2, endText: end("물가", c) }),
  ];
  const opts = baseOptions({ freq: "M", yUnit: "%" });
  const ink = css("--ink"), rule = css("--rule");
  opts.scales.y.grid.color = (ctx) => (ctx.tick.value === 0 ? ink : rule);
  opts.layout = { padding: { top: 22, right: 120 } };   // 위: 위기 구간 이름, 오른쪽: 선 끝 이름표
  opts.plugins.legend.position = "bottom";             // 위쪽은 위기 구간 이름 자리
  opts.plugins.shadeBands = { bands: GROWTH_SHADES, fill: alpha(css("--muted"), 0.14), text: css("--muted"), above: true };
  opts.plugins.presidentLines = { items: PRESIDENTS, rule: css("--muted"), text: css("--ink") };
  if (charts["chart-growth"]) charts["chart-growth"].destroy();
  charts["chart-growth"] = new Chart(document.getElementById("chart-growth"),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [shadeBands, presidentLines, endLabels] });
  $("#growth-note").textContent =
    `GDP 성장률은 실질 GDP(원계열)의 전년 같은 분기 대비(${fmtDate(g.at(-1)[0], "Q")}까지), ` +
    `소비자물가 상승률은 소비자물가지수의 전년 같은 달 대비(${fmtDate(c.at(-1)[0], "M")}까지), 출처 한국은행 ECOS. ` +
    "기준금리는 달마다 평균한 값이며, 미국은 2008.12 전까지 목표치, 그 뒤는 목표범위 상단(FRED)입니다. " +
    "미국 기준금리는 범례를 눌러 켜고 끌 수 있습니다. 회색 구간은 주요 경기 충격 시기(참고용), 점선은 대통령 취임일입니다.";
}

/* 한국 차트 공통: 사건 세로선 켜기 (위쪽은 사건 이름 자리, 범례는 아래로) */
function withEvents(opts, extra = {}) {
  opts.layout = { ...(opts.layout || {}), padding: { ...((opts.layout || {}).padding || {}), top: 34 } };
  opts.plugins.legend.position = "bottom";
  opts.plugins.eventLines = { events: EVENTS, rule: css("--muted"), muted: css("--muted"), ink: css("--ink"), ...extra };
  return opts;
}

/* 사건 세로선 + 통계 기준 변경선을 그리는 Chart.js 플러그인 */
const eventLines = {
  id: "eventLines",
  afterDatasetsDraw(chart, _args, opts) {
    const { ctx, chartArea: a, scales: { x } } = chart;
    ctx.save();
    ctx.font = "11px Pretendard Variable, sans-serif";
    ctx.textAlign = "center";
    (opts.events || []).forEach(([d, name], i) => {
      const px = x.getPixelForValue(new Date(d + "-01").getTime());
      if (px < a.left || px > a.right) return;
      ctx.strokeStyle = alpha(opts.rule, 0.45); ctx.setLineDash([3, 4]); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
      const y = a.top - (i % 2 ? 4 : 20);  // 가까운 사건끼리 겹치지 않게 두 줄로 번갈아
      ctx.fillStyle = opts.muted;
      // 좁은 화면(휴대폰 등)에서는 글자가 겹치므로 연도만
      const text = a.right - a.left < 700 ? d.slice(0, 4) : `${d.slice(0, 4)} ${name}`;
      // 그래프 양 끝 가까운 사건은 이름이 캔버스 밖으로 잘리지 않게 안쪽으로 붙인다
      const half = ctx.measureText(text).width / 2;
      const tx = Math.min(Math.max(px, half + 2), chart.width - half - 2);
      ctx.fillText(text, tx, y);
    });
    if (opts.breakAt) {
      const px = x.getPixelForValue(new Date(opts.breakAt).getTime());
      if (px >= a.left && px <= a.right) {
        ctx.strokeStyle = opts.ink; ctx.setLineDash([]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
        ctx.fillStyle = opts.ink; ctx.textAlign = "left";
        ctx.fillText("◀ 과거 통계 | 현재 통계 ▶", px - 74, a.bottom - 8);
      }
    }
    ctx.restore();
  },
};

function renderLong() {
  const s = S(state.longBasis === "old" ? "m1m2_long" : "m1m2_long_new"), pts = s.points;
  const red = css("--up"), ink = css("--ink");
  const avg = pts.reduce((t, p) => t + p[1], 0) / pts.length;
  const label = state.longBasis === "old" ? "M1/구 M2" : "M1/신 M2";
  const sets = [
    line(label, pts, red, { unit: "%", borderWidth: 2, yAxisID: "y" }),
    line("M1/M2 전체 평균", [[pts[0][0], avg], [pts.at(-1)[0], avg]],
         alpha(red, 0.6), { unit: "%", borderWidth: 1.2, borderDash: [6, 4], noHover: true, yAxisID: "y" }),
  ];
  if (state.longHouse) {
    const h = S("kr_house_seoul_apt").points.filter((p) => p[0] >= pts[0][0]);
    sets.push(line("서울 아파트 매매지수 (오른쪽)", h, ink, { unit: "", borderWidth: 2, yAxisID: "y1" }));
  }
  const opts = baseOptions({ freq: "M", y1: state.longHouse, yUnit: "%", y1Unit: "" });
  withEvents(opts, { breakAt: s.break_at });
  if (charts["chart-long"]) charts["chart-long"].destroy();
  charts["chart-long"] = new Chart(document.getElementById("chart-long"),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [eventLines] });

  const last = pts.at(-1);
  $("#long-note").textContent =
    `${fmtDate(pts[0][0], "M")}~${fmtDate(last[0], "M")} 평균 ${fmt(avg, "%")}, 최신 ${fmtDate(last[0], "M")} ${fmt(last[1], "%")} ` +
    `(평균 대비 ${last[1] >= avg ? "+" : "−"}${fmtDelta(last[1] - avg, "%")}). 평잔 원계열 기준.` +
    (s.break_at ? ` ${fmtDate(s.break_at, "M")}부터는 현재 통계(${label}), 그 전은 과거 통계로 보정 없이 이었습니다. ` +
                  `과거 통계의 M1은 정의가 달라 기준 변경선에서 수준이 끊깁니다.` : "") +
    (state.longBasis === "new" ? " 신 M2는 2026년 개편 기준(수익증권 제외)으로 2003.10까지 소급 공표된 값입니다." : "") +
    (s.patched ? ` ${fmtDate(s.patched[0], "M")}~${fmtDate(s.patched[1], "M")}은 예전 기준 M1(MMF 일부 포함) 자료가 한국은행 ECOS에 없어 ` +
                 "참고 그래프에서 읽은 근사값(오차 약 ±0.3%p)입니다." : "") +
    (state.longHouse ? " 서울 아파트 매매지수는 KB국민은행(2026.01=100)." : "");
}

/* 차트 아래 기간 막대(손잡이 두 개) 공통: keys = 고를 수 있는 날짜들(오름차순), 처음 시작 = startKey 이상 첫 날짜.
   고른 [시작 번호, 끝 번호]를 돌려주고, 막대 색칠·아래 글자도 맞춘다 */
function rangeSlider(p, keys, startKey, name, unit) {
  const fromEl = $(`#${p}-from`), toEl = $(`#${p}-to`);
  if (fromEl.max !== String(keys.length - 1)) {
    for (const el of [fromEl, toEl]) { el.min = 0; el.max = keys.length - 1; el.step = 1; }
    fromEl.value = Math.max(0, keys.findIndex((k) => k >= startKey));
    toEl.value = keys.length - 1;
  }
  const a = Math.min(+fromEl.value, +toEl.value), b = Math.max(+fromEl.value, +toEl.value);
  $(`#${p}-from-l`).textContent = name(keys[a]);
  $(`#${p}-to-l`).textContent = `${name(keys[b])} (${b - a + 1}개 ${unit})`;
  const span = Math.max(1, keys.length - 1);
  $(`#${p}-sel`).style.left = `${(a / span) * 100}%`;
  $(`#${p}-sel`).style.width = `${((b - a) / span) * 100}%`;
  return [a, b];
}

/* ── 은행채 & 주담대 금리 및 스프레드 (주담대 차트 아래) ───────────── */
function renderBankBond() {
  const bond = S("kr_bank_bond5"), fixed = S("kr_mortgage_fixed"), spread = S("kr_fixed_spread"), base = S("kr_base_rate_m");
  if (!fixed || !base) { $(".panel.bankbond").hidden = true; return; }
  // 은행채를 못 받았으면(스프레드도 없음) 나머지 선만 그린다
  // 기간 막대는 달 단위. 처음에는 2015년 1월부터 (고정형 주담대 통계가 2013년부터라 그 무렵부터 선이 다 보인다)
  const cofix = S("kr_cofix");
  const first = (bond || cofix || fixed).points[0][0].slice(0, 7);
  const months = [...new Set([bond, fixed, base, cofix].filter(Boolean).flatMap((s) => s.points.map((p) => p[0].slice(0, 7))))]
    .filter((m) => m >= first).sort();
  const mName = (m) => `${m.slice(0, 4)}년 ${+m.slice(5, 7)}월`;
  const [a, b] = rangeSlider("bb", months, "2015-01", mName, "달");
  const lo = `${months[a]}-01`, hi = `${months[b]}-31`;
  const cut = (s) => s.points.filter((p) => p[0] >= lo && p[0] <= hi);
  const monthNote = (x) => ` (${fmtDate(x, "M")})`;
  const end = (name, p) => (p.length ? `${name} ${p.at(-1)[1].toFixed(2)}` : name);
  const bp = bond ? cut(bond) : [], fp = cut(fixed), sp = spread ? cut(spread) : [], kp = cut(base);
  const cp = cofix ? cut(cofix) : [];
  const green = css("--kr");
  const sets = [];
  if (bond) sets.push(line("은행채 5년", bp, css("--down"), { unit: "%", borderWidth: 1.8, cubicInterpolationMode: "default", endText: end("은행채", bp) }));
  sets.push(line("주담대(고정형)", fp, css("--accent3"), { unit: "%", borderWidth: 2.2, stepped: true, labelNote: monthNote, endText: end("주담대", fp) }));
  if (spread) sets.push(line("금리 스프레드", sp, green, { unit: "%p", borderWidth: 0, stepped: true, labelNote: monthNote,
      fill: { target: "origin", above: alpha(green, 0.32), below: alpha(css("--up"), 0.32) }, endText: end("스프레드", sp) }));
  sets.push(line("기준금리", kp, css("--muted"), { unit: "%", borderWidth: 1.8, stepped: true, labelNote: monthNote, endText: end("기준금리", kp) }));
  if (cofix) sets.push(line("코픽스", cp, css("--pop"), { unit: "%", borderWidth: 2, stepped: true, labelNote: monthNote, endText: end("코픽스", cp) }));
  const opts = baseOptions({ freq: "D", yUnit: "%" });
  const ink = css("--ink"), rule = css("--rule");
  opts.scales.y.grid.color = (ctx) => (ctx.tick.value === 0 ? ink : rule);
  opts.layout = { padding: { right: 104 } };   // 오른쪽: 선 끝 이름표
  draw("chart-bankbond", { data: { datasets: sets }, options: opts, plugins: [endLabels] });
  $("#bankbond-note").textContent =
    (bond ? `은행채 5년은 금융투자협회 채권정보센터의 금융채(은행채) 무보증 AAA(산금채) 5년, 채권평가회사 평균(민평) 매일 값(${fmtDate(bond.points.at(-1)[0], "D")}까지). `
          : "은행채 5년(금융투자협회)은 이번에 받지 못해 빠졌습니다. ") +
    "주담대(고정형)는 예금은행 고정형 주택담보대출 금리(신규취급액, 2013.01~), 기준금리는 달마다 평균한 값으로 한국은행 ECOS. " +
    "코픽스는 은행연합회가 매달 15일쯤 공시하는 신규취급액 기준 값(2010.01~, 대상월에 표시). " +
    "금리 스프레드 = 고정형 주담대 금리 − 그 달 은행채 5년 평균. 은행채 5년은 고정형 주담대, 코픽스는 변동형 주담대 금리를 정하는 기준입니다. " +
    "2023.01.09부터 평가회사 4곳 평균, 그 전은 금융투자협회의 예전 평균입니다.";
}

/* ── 내수경기: 민간소비·건설투자·설비투자·내수(재고제외), 실질 전년동기비 ── */
function renderDomestic() {
  const items = [["kr_dd_consume", "민간소비", css("--down")], ["kr_dd_construct", "건설투자", css("--kr")],
                 ["kr_dd_equip", "설비투자", css("--up")], ["kr_dd_domestic", "내수(재고제외)", css("--us")]];
  if (items.some(([k]) => !S(k))) return;
  const quarter = (x) => { const m = +x.slice(5, 7); return ` (${x.slice(0, 4)}년 ${Math.floor((m - 1) / 3) + 1}분기)`; };
  // 아래 기간 막대: 받은 분기 전부(2000~) 중 고른 구간만 그린다. 처음에는 2005년 1분기부터 (사용자 요청 2026-12-24)
  const all = [...new Set(items.flatMap(([k]) => S(k).points.map((p) => p[0])))].sort();
  const qName = (d) => `${d.slice(0, 4)}년 ${Math.floor((+d.slice(5, 7) - 1) / 3) + 1}분기`;
  const [a, b] = rangeSlider("dd", all, "2005-01-01", qName, "분기");
  const lo = all[a], hi = all[b], n = b - a + 1;
  const sets = items.map(([k, label, color]) => {
    const p = S(k).points.filter((q) => q[0] >= lo && q[0] <= hi);
    return line(label, p, color, { unit: "%", borderWidth: 2, pointRadius: n <= 40 ? 2 : 0, labelNote: quarter,
      endText: p.length ? `${label} ${p.at(-1)[1].toFixed(1)}` : label });
  });
  const opts = baseOptions({ freq: "Q", yUnit: "%" });
  const ink = css("--ink"), rule = css("--rule");
  opts.scales.y.grid.color = (ctx) => (ctx.tick.value === 0 ? ink : rule);
  opts.layout = { padding: { right: 118 } };   // 오른쪽: 선 끝 이름표
  draw("chart-domestic", { data: { datasets: sets }, options: opts, plugins: [endLabels] });
  const last = S("kr_dd_domestic").points.at(-1)[0];
  $("#domestic-note").textContent =
    `실질 GDP 지출항목(원계열)의 전년 같은 분기 대비 증가율, ${fmtDate(last, "Q")}까지. 출처 한국은행 ECOS(국민계정). ` +
    "건설투자는 건물·주택·토목, 설비투자는 기계·장비·운송장비, 내수(재고제외)는 민간·정부 소비와 건설·설비·지식재산 투자를 합친 것입니다. " +
    "최근 분기는 속보치 → 잠정치로 고쳐질 수 있습니다.";
}

/* ── 대출행태서베이 ───────────────────────────────── */
function renderSurvey() {
  const g = state.group;
  const items = [["demand", "대출수요", css("--kr")], ["attitude", "대출태도", css("--us")], ["risk", "신용위험", css("--up")]];
  const sets = items.map(([k, label, color]) => {
    const s = S(`svy_${k}_${g}`);
    const fc = s.forecast_from ? new Date(s.forecast_from).getTime() : Infinity;
    return line(label, s.points, color, {
      unit: "지수", pointRadius: 1.5,
      segment: { borderDash: (ctx) => (ctx.p1.parsed.x >= fc ? [5, 4] : undefined) },
    });
  });
  const opts = baseOptions({ freq: "Q" });
  const ink = css("--ink"), rule = css("--rule");
  opts.scales.y.grid.color = (ctx) => (ctx.tick.value === 0 ? ink : rule);
  draw("chart-survey", { data: { datasets: sets }, options: withEvents(opts), plugins: [eventLines] });
}

/* ── BIS 신용갭: 민간신용/GDP 비율 − 장기 추세 (사용자 참고 사진과 같은 자료, 2026-12-24) ── */
const GAP_ALERT = 10;
function renderCreditGap() {
  const s = S("kr_credit_gap");
  $(".panel.creditgap").hidden = !s;
  if (!s) return;
  const qName = (d) => `${d.slice(0, 4)}년 ${Math.floor((+d.slice(5, 7) - 1) / 3) + 1}분기`;
  // 받은 분기 전부(1972~) 중 고른 구간만. 처음에는 참고 사진처럼 1986년 1분기부터
  const all = s.points.map((p) => p[0]);
  const [a, b] = rangeSlider("cg", all, "1986-01-01", qName, "분기");
  const p = s.points.slice(a, b + 1);
  const sets = [
    line("한국 신용갭", p, css("--kr"), { unit: "%p", borderWidth: 2, labelNote: (x) => ` (${qName(x)})`, endText: `한국 ${p.at(-1)[1].toFixed(1)}` }),
    line(`신용갭 경보 ${GAP_ALERT}`, [[p[0][0], GAP_ALERT], [p.at(-1)[0], GAP_ALERT]], css("--up"),
         { unit: "%p", borderWidth: 1.6, borderDash: [6, 4], noHover: true, endText: `경보 ${GAP_ALERT}` }),
  ];
  const opts = withEvents(baseOptions({ freq: "Q", yUnit: "%p" }));
  const ink = css("--ink"), rule = css("--rule");
  opts.scales.y.grid.color = (ctx) => (ctx.tick.value === 0 ? ink : rule);
  opts.layout.padding.right = 82;   // 오른쪽: 선 끝 이름표
  draw("chart-creditgap", { data: { datasets: sets }, options: opts, plugins: [eventLines, endLabels] });
  $("#cg-note").textContent =
    "가계와 기업이 빌린 돈(민간신용)을 GDP로 나눈 비율이 장기 추세보다 얼마나 높은지를 나타냅니다. 0보다 높으면 빚이 평소보다 빠르게 늘었다는 뜻이고, " +
    `${GAP_ALERT}을 넘으면 경보로 봅니다. 0보다 낮으면 빚이 추세보다 적다는 뜻입니다. ` +
    `전체 자료: ${fmtDate(all[0], "Q")} ~ ${fmtDate(all.at(-1), "Q")}, 두 분기 늦게 나오고 과거 값도 조금씩 고쳐질 수 있습니다. ` +
    "출처: 국제결제은행(BIS) Credit-to-GDP gaps. 우리말 이름과 설명은 BIS의 공식 번역이 아닙니다.";
}

/* ── 주담대 ───────────────────────────────────────── */
function renderMortgage() {
  const y = state.mortYears;
  const sets = [
    line("주담대 금리(신규)", lastYears(S("kr_mortgage").points, y), css("--kr"), { unit: "%", yAxisID: "y" }),
    line("기준금리(월평균)", lastYears(S("kr_base_rate_m").points.filter((p) => p[0] >= "2001-01-01"), y), css("--muted"),
         { unit: "%", yAxisID: "y", stepped: true }),
    line("가산금리 (오른쪽)", lastYears(S("kr_mortgage_spread").points, y), css("--pop"),
         { unit: "%p", yAxisID: "y1", borderWidth: 2.4 }),
  ];
  const opts = baseOptions({ freq: "M", y1: true, yUnit: "%", y1Unit: "%p" });
  draw("chart-mortgage", { data: { datasets: sets }, options: withEvents(opts), plugins: [eventLines] });
}

/* ── 선 끝 꼬리표 ─────────────────────────────────── */
/* 각 선의 끝에 "이름 값" 꼬리표를 붙이는 플러그인 (겹치면 위아래로 밀어냄) */
const endTextOf = (ds) => ds.endText ?? `${ds.short || ds.label} ${ds.data.at(-1).y.toFixed(2)}`;
const endLabels = {
  id: "endLabels",
  afterDatasetsDraw(chart) {
    const { ctx, chartArea: a } = chart;
    const items = chart.data.datasets.map((ds, i) => {
      const meta = chart.getDatasetMeta(i);
      const pt = meta.data.at(-1);
      if (!pt || !chart.isDatasetVisible(i)) return null;
      return { y: pt.y, x: pt.x, color: ds.borderColor, text: endTextOf(ds) };
    }).filter(Boolean).sort((p, q) => p.y - q.y);
    for (let i = 1; i < items.length; i++) items[i].y = Math.max(items[i].y, items[i - 1].y + 15);
    ctx.save();
    ctx.font = "600 12px Pretendard Variable, sans-serif";
    ctx.textBaseline = "middle";
    // 모든 축 눈금 바깥에 붙인다
    const lx = Math.max(a.right, ...Object.values(chart.scales).map((sc) => sc.right)) + 8;
    for (const it of items) { ctx.fillStyle = it.color; ctx.fillText(it.text, lx, it.y); }
    ctx.restore();
  },
};

/* ── 상태 / 불러오기 ──────────────────────────────── */
function renderStatus() {
  const d = state.data;
  $("#updated").textContent = `마지막 갱신 ${d.updated_at}`;
  const badge = $("#badge");
  badge.hidden = d.mode === "live";
  badge.textContent = d.mode === "sample" ? "샘플 데이터" : "일부 샘플 데이터";
  badge.title = "API 키를 config.json에 넣으면 실제 데이터로 바뀝니다.";
  const box = $("#errors");
  const warn = $("#warn");   // 문제가 있을 때만 맨 위에 보이는 표시. 누르면 맨 아래 경고로
  warn.hidden = !d.errors.length;
  warn.textContent = `⚠ 확인 필요 ${d.errors.length}건`;
  if (d.errors.length) {
    box.hidden = false;
    box.innerHTML = "<strong>받아오지 못한 지표</strong> (이전 값 또는 샘플을 표시 중)<ul>" +
      d.errors.map((e) => `<li>${e.name}: ${e.message.replace(/</g, "&lt;")}</li>`).join("") + "</ul>";
  } else box.hidden = true;
}
function renderAll() {
  renderStatus(); renderHero(); renderTiles(); renderBond(); renderFx();
  renderGrowth(); renderLong(); renderMoney(); renderDomestic(); renderSurvey(); renderCreditGap(); renderMortgage(); renderBankBond(); renderUsCpi(); renderUsPce(); renderUsOil(); renderCopper(); renderGold(); renderUsJob();
}

// 받는 중이거나 받아 둔 경제지표 자료. 부동산 탭도 이것을 같이 써서 같은 큰 파일을 두 번 받지 않는다.
let dataReq = null;
function fetchData(force = false) {
  // 정적 사이트(GitHub Pages)에서는 매일 만들어 둔 data.json을, 내 PC 서버에서는 /api/data를 읽는다.
  // no-cache: 브라우저가 가진 것이 최신인지 사이트에 물어보고, 바뀌었을 때만 새로 받는다.
  const url = window.STATIC_DATA_URL || "/api/data" + (force ? "?refresh=1" : "");
  const req = fetch(url, { cache: "no-cache" }).then(async (r) => {
    const body = await r.json();
    if (!r.ok) throw new Error(body.error || r.statusText);
    return body;
  });
  req.catch(() => { if (dataReq === req) dataReq = null; });   // 실패하면 다음에 다시 받게
  dataReq = req;
  return req;
}
window.getEconData = () => dataReq || fetchData();

async function load(force = false) {
  const btn = $("#refresh");
  btn.disabled = true; btn.textContent = "받아오는 중…";
  try {
    state.data = await fetchData(force);
    renderAll();
    if (window.policyNews) window.policyNews();
  } catch (e) {
    $("#updated").textContent = `데이터를 불러오지 못했습니다: ${e.message}. 서버 창이 켜져 있는지 확인하세요.`;
  } finally {
    btn.disabled = false; btn.textContent = "지금 새로고침";
  }
}

function seg(sel, key, attr, render, parse = (v) => v) {
  $(sel).addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    $(sel).querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    state[key] = parse(b.dataset[attr]);
    if (state.data) render();
  });
}

/* ── 위쪽 탭 (주소 끝 #economy / #realestate / #policy 로 기억) ─ */
function showTab() {
  const tabs = ["economy", "realestate", "policy"];
  const name = tabs.find((t) => location.hash === `#${t}`) || "economy";
  // 예전 '공표일정' 탭 주소: 경제지표 화면 위 날짜 줄에서 지표일정을 펼쳐 준다
  if (location.hash === "#schedule" && window.recentOpen) window.recentOpen("sched");
  for (const t of tabs) {
    $(`#tab-${t}`).hidden = t !== name;
    $(`#tab-btn-${t}`).setAttribute("aria-selected", String(t === name));
  }
  if (name === "realestate" && window.reInit) window.reInit();  // 부동산 자료는 처음 열 때 불러옴
  if (name === "policy" && window.policyInit) window.policyInit();
}

document.addEventListener("DOMContentLoaded", () => {
  setupHover();
  showTab();
  window.addEventListener("hashchange", () => { showTab(); window.scrollTo(0, 0); });
  // 경제지표 탭 안에서 한국 / 미국 고르기
  $("#eco-subtabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-eco]"); if (!b) return;
    for (const x of document.querySelectorAll("#eco-subtabs [data-eco]")) {
      x.setAttribute("aria-selected", String(x === b));
      $(`#eco-${x.dataset.eco}`).hidden = x !== b;
    }
  });
  seg("#bond-range", "bondYears", "y", renderBond, Number);
  seg("#fx-range", "fxYears", "y", renderFx, Number);
  seg("#basis", "basis", "b", renderMoney);
  seg("#m1-range", "m1Years", "y", renderMoney, Number);
  seg("#m2-range", "m2Years", "y", renderMoney, Number);
  seg("#us-m1-range", "usM1Years", "y", renderMoney, Number);
  seg("#us-m2-range", "usM2Years", "y", renderMoney, Number);
  seg("#us-cpi-range", "usCpiYears", "y", renderUsCpi, Number);
  seg("#us-pce-range", "usPceYears", "y", renderUsPce, Number);
  seg("#us-oil-range", "usOilYears", "y", renderUsOil, Number);
  seg("#us-job-range", "usJobYears", "y", renderUsJob, Number);
  seg("#long-basis", "longBasis", "b", renderLong);
  $("#long-house").addEventListener("change", (e) => { state.longHouse = e.target.checked; if (state.data) renderLong(); });
  seg("#svy-group", "group", "g", renderSurvey);
  // 내수경기 기간 막대: 끄는 동안 그림을 바로 바꾼다 (한 화면에 한 번만)
  let ddFrame = 0;
  for (const [id, fn] of [["#dd-from", renderDomestic], ["#dd-to", renderDomestic],
                          ["#bb-from", renderBankBond], ["#bb-to", renderBankBond],
                          ["#cg-from", renderCreditGap], ["#cg-to", renderCreditGap],
                          ["#cu-from", renderCopper], ["#cu-to", renderCopper], ["#au-from", renderGold], ["#au-to", renderGold]]) {
    $(id).addEventListener("input", () => {
      cancelAnimationFrame(ddFrame);
      ddFrame = requestAnimationFrame(fn);
    });
  }
  seg("#mort-range", "mortYears", "y", renderMortgage, Number);
  if (window.STATIC_DATA_URL) $("#refresh").hidden = true;  // 정적 사이트는 매일 자동으로 새로 만들어짐
  $("#refresh").addEventListener("click", () => load(true));
  $("#warn").addEventListener("click", () => $("#errors").scrollIntoView({ block: "center" }));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => state.data && renderAll());
  load();
  setInterval(() => load(), 60 * 60 * 1000); // 1시간마다 (서버 캐시가 오래됐을 때만 실제로 새로 받음)
});
