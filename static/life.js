"use strict";
/* 부동산 > 생활권: 왼쪽 목록에서 여러 지역을 체크하면 입주물량(연도별 막대)을 지역별 색으로 쌓아 더하고,
   한계 공급(고른 지역 인구 합 × 0.8%)를 점선으로 그린다. 지역마다 KB 매매·전세지수 선을 따로 켜고 끈다 (처음엔 모두 꺼짐).
   realestate.js의 re, esc, reRegion, reTitle, reLast, rePoints, ipjuProper, ipjuBars, ipjuOldNote, PROPER_RATE, PROPER_TEXT, endRoom, endNames와 app.js의 charts, css, alpha, line, baseOptions를 함께 쓴다. */

const LIFE = {
  keys: [],             // 고른 지역 (고른 순서 = 막대 쌓는 순서 = 색 순서)
  lines: new Set(),     // 켜 둔 선: '지역키|sale' / '지역키|jeonse'
  msg: "",              // 겹쳐서 뺀 지역 안내
};
const LIFE_MAX = 8;
const LIFE_COLORS = ["#2f6fd0", "#d63a3a", "#2e9e44", "#e8892b", "#8a56c9", "#1f9a8a", "#e0458f", "#8a6d1f"];
const LIFE_IDX = { sale: "매매", jeonse: "전세" };
const lifeColor = (key) => LIFE_COLORS[LIFE.keys.indexOf(key) % LIFE_COLORS.length];
const lifeK = (v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : `${Math.round(v)}`);
const lifeN = (v) => Math.round(v).toLocaleString("ko-KR");
// 지역 이름 (같은 이름의 구가 여러 시·도에 있으니 시·도 줄임말을 붙인다: '대구 중구')
const lifeName = (key) => {
  const r = reRegion(key);
  if (!r || r.level === 0) return reTitle(key);
  const top = key.split("/")[0];
  return `${(typeof MIG_SHORT !== "undefined" && MIG_SHORT[top]) || reShow(top)} ${reLast(key)}`;
};
const lifeUp = (key) => { const out = []; for (let p = reRegion(key)?.parent; p; p = reRegion(p)?.parent) out.push(p); return out; };

// 체크 상자를 켜고 끌 때. 시·도와 그 안의 구처럼 겹치는 지역은 같이 두지 않는다 (같은 집을 두 번 더하지 않게)
function lifeToggle(key, on) {
  LIFE.msg = "";
  if (!on) {
    LIFE.keys = LIFE.keys.filter((k) => k !== key);
  } else if (!LIFE.keys.includes(key)) {
    if (LIFE.keys.length >= LIFE_MAX) { LIFE.msg = `생활권은 ${LIFE_MAX}곳까지 고를 수 있어요.`; return; }
    const up = lifeUp(key);
    const out = LIFE.keys.filter((k) => up.includes(k) || lifeUp(k).includes(key));
    if (out.length) LIFE.msg = `${lifeName(key)}와 겹쳐서 뺐어요: ${out.map(lifeName).join(", ")} (같은 집을 두 번 더하지 않게)`;
    LIFE.keys = LIFE.keys.filter((k) => !out.includes(k)).concat(key);
  }
  for (const l of [...LIFE.lines]) if (!LIFE.keys.includes(l.split("|")[0])) LIFE.lines.delete(l);
}

// 고른 지역 줄: 색 점 + 이름 + [매매] [전세] + 빼기
function lifePicks() {
  const box = document.getElementById("life-picks");
  if (!LIFE.keys.length) {
    box.innerHTML = `<p class="life-empty">왼쪽 지역 목록에서 생활권으로 묶을 지역을 체크해 주세요. 여러 곳을 고르면 입주물량이 합쳐집니다.</p>`;
    return;
  }
  box.innerHTML = LIFE.keys.map((k) => {
    const c = lifeColor(k);
    const btns = Object.entries(LIFE_IDX).map(([sid, n]) => {
      if (!re.data.series[sid]?.data?.[k]) return "";
      const id = `${k}|${sid}`;
      return `<button type="button" class="re-chip" data-life-line="${esc(id)}" aria-pressed="${LIFE.lines.has(id)}">${n}</button>`;
    }).join("");
    return `<div class="life-row" style="--c:${c}"><span class="life-dot" aria-hidden="true"></span><b>${esc(lifeName(k))}</b>` +
      `${btns || `<span class="life-none">KB 시세 없음</span>`}` +
      `<button type="button" class="life-x" data-life-del="${esc(k)}" aria-label="${esc(lifeName(k))} 빼기" title="빼기">×</button></div>`;
  }).join("") + (LIFE.msg ? `<p class="life-msg">${esc(LIFE.msg)}</p>` : "");
}

// 막대 칸마다 그 지역 값, 막대 위에는 합계
const lifeVals = {
  id: "lifeVals",
  afterDatasetsDraw(chart) {
    const { ctx } = chart;
    const tops = new Map();   // x 픽셀 → {y: 가장 위, sum}
    ctx.save();
    ctx.font = "600 11px Pretendard Variable, sans-serif";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    chart.data.datasets.forEach((ds, i) => {
      if (ds.type !== "bar" || !chart.isDatasetVisible(i)) return;
      chart.getDatasetMeta(i).data.forEach((el, j) => {
        const v = ds.data[j]?.y;
        if (!v) return;
        const t = tops.get(el.x) || { y: Infinity, sum: 0 };
        tops.set(el.x, { y: Math.min(t.y, el.y), sum: t.sum + v, w: el.width });
        // 지역이 2곳 이상이고, 칸이 글자보다 크면 칸 안에 그 지역 값 (막대가 좁으면 작은 글씨로)
        if (chart.data.datasets.filter((d) => d.type === "bar").length < 2 || Math.abs(el.base - el.y) < 14) return;
        ctx.font = "600 10px Pretendard Variable, sans-serif";
        if (ctx.measureText(lifeK(v)).width > el.width) return;
        ctx.fillStyle = ds.plan?.[j] ? css("--ink") : "#fff";
        ctx.fillText(lifeK(v), el.x, (el.y + el.base) / 2);
      });
    });
    ctx.font = "600 11px Pretendard Variable, sans-serif";
    ctx.fillStyle = css("--ink"); ctx.textBaseline = "bottom";
    // 합계: 막대가 너무 좁으면(휴대폰) 옆 막대 글자와 겹치므로 적지 않는다 (마우스·손가락으로 누르면 나옴)
    for (const [x, t] of tops) if (t.sum && ctx.measureText(lifeK(t.sum)).width <= t.w + 6) ctx.fillText(lifeK(t.sum), x, t.y - 3);
    ctx.restore();
  },
};

function lifeClear() {
  if (charts["chart-life"]) { charts["chart-life"].destroy(); delete charts["chart-life"]; }
}

function lifeRender() {
  lifePicks();
  const keys = LIFE.keys;
  document.getElementById("re-title").textContent = keys.length ? `생활권: ${keys.map(lifeName).join(" · ")}` : "생활권";
  const box = document.getElementById("life-chart-box");
  const ipju = re.data.series.ipju?.data;
  if (!keys.length || !ipju) {
    lifeClear(); box.hidden = true;
    document.getElementById("re-sub").textContent = ipju ? "여러 지역의 입주물량을 합쳐 봅니다" : "입주물량 자료를 아직 받지 못했습니다";
    document.getElementById("re-note").textContent = "";
    return;
  }
  box.hidden = false;
  const from = `${re.y0}-${String(re.m0).padStart(2, "0")}-01`;
  const to = `${re.y1}-${String(re.m1).padStart(2, "0")}-01`;
  const latest = re.y1 * 12 + re.m1 >= (re.lastYm || 0);   // 보는 기간 끝이 최근 달이면 앞으로의 예정 막대도 이어서
  const sets = [];
  const noIpju = [];
  let x0 = null, x1 = null;
  // 고른 곳 모두 자료가 있는 해부터 쌓는다 (시·군·구는 1995년부터라, 일부만 더한 합계가 나오지 않게).
  const first = Math.max(...keys.filter((k) => ipju[k]).map((k) => ipju[k].old?.from ?? ipju[k].from));
  for (const k of keys) {
    const d = ipju[k];   // 상위 지역 값으로 대신하지 않는다 (같은 집을 두 번 더하게 되므로)
    if (!d) { noIpju.push(lifeName(k)); continue; }
    const bars = ipjuBars(d).filter((b) => b.y >= first && b.x >= from && (b.x <= to || (latest && b.y >= re.y1)));
    if (!bars.length) continue;
    x0 = x0 == null || bars[0].y < x0 ? bars[0].y : x0;
    x1 = x1 == null || bars.at(-1).y > x1 ? bars.at(-1).y : x1;
    const c = lifeColor(k), name = lifeName(k);
    sets.push({
      type: "bar", label: name, data: bars.map((b) => ({ x: b.x, y: b.a + b.p + b.s })), yAxisID: "y_ipju", stack: "ipju",
      plan: bars.map((b) => b.p + b.s > 0),
      backgroundColor: bars.map((b) => (b.s ? reStripe(c) : alpha(c, b.p ? 0.38 : 0.85))), borderColor: c,
      borderWidth: bars.map((b) => (b.p || b.s ? 1 : 0)),
      barPercentage: 0.85, categoryPercentage: 0.9, order: 99, endText: "",
      unit: "세대", valueFmt: (v) => `${lifeN(v)}세대`,
      labelNote: (x) => ipjuParts(bars.find((q) => q.x === x) || {}).replace(/ \(\d+년(: )?/, " (").replace(" ()", ""),
    });
  }
  // 한계 공급 = 고른 지역 인구 합 × 0.8% (인구 자료가 없는 지역이 하나라도 있으면 그리지 않는다)
  const pops = keys.map((k) => re.pop?.[k]);
  const pop = pops.every((v) => v) ? pops.reduce((a, b) => a + b, 0) : null;
  const need = pop ? Math.round(pop * PROPER_RATE) : null;
  if (need && x0 != null) {
    sets.push(line("한계 공급", [[`${x0}-01-01`, need], [`${x1}-12-31`, need]], alpha(css("--ink"), 0.8), {
      unit: "세대", yAxisID: "y_ipju", stack: "need", borderWidth: 1.5, borderDash: [6, 5], noHover: true,
      endText: `한계 공급 ${lifeN(need)}세대`,
    }));
  }
  // KB 매매·전세지수 선 (켠 것만). 매매는 실선, 전세는 점선
  let anyLine = false;
  for (const k of keys) for (const sid of Object.keys(LIFE_IDX)) {
    if (!LIFE.lines.has(`${k}|${sid}`)) continue;
    const pts = rePoints(sid, k).filter(([dd]) => dd >= from && dd <= to);
    if (!pts.length) continue;
    anyLine = true;
    const lab = `${lifeName(k)} ${LIFE_IDX[sid]}`;
    sets.push(line(lab, pts, lifeColor(k), { yAxisID: "y_price", borderWidth: 2.5, short: lab,
      ...(sid === "jeonse" ? { borderDash: [7, 4] } : {}), endText: `${lab} ${pts.at(-1)[1].toFixed(1)}` }));
  }
  const opts = baseOptions({ freq: "M" });
  delete opts.scales.y;
  opts.scales.x.stacked = true;   // 같은 해 막대를 옆으로 늘어놓지 않고 위로 쌓는다
  opts.scales.y_ipju = { position: "left", stacked: true, beginAtZero: true, grace: "6%",
    ticks: { color: css("--muted"), callback: (v) => lifeK(v) }, grid: { color: css("--rule") }, border: { display: false } };
  if (anyLine) opts.scales.y_price = { position: "right", beginAtZero: false, grace: "4%", ticks: { color: css("--muted") }, grid: { display: false }, border: { display: false } };
  opts.layout = { padding: { top: 34, right: endRoom(150) } };
  opts.plugins.legend.display = false;
  // 마우스를 올리면 지역별 값 아래에 막대 합계
  opts.plugins.tooltip.callbacks.title = (items) => (items.length ? `${items[0].raw.x.slice(0, 4)}년` : "");
  opts.plugins.tooltip.callbacks.footer = (items) => {
    const bars = items.filter((it) => it.dataset.type === "bar");
    return bars.length > 1 ? `합계 ${lifeN(bars.reduce((a, it) => a + it.parsed.y, 0))}세대` : "";
  };
  lifeClear();
  charts["chart-life"] = new Chart(document.getElementById("chart-life"),
    { type: "bar", data: { datasets: sets }, options: opts, plugins: [lifeVals, endNames] });

  document.getElementById("re-sub").textContent = pop
    ? `${keys.length}곳 · 주민등록인구 합 ${(pop / 10000).toFixed(1)}만 명 · 막대는 입주물량(지역별로 쌓음), 선은 KB 지수`
    : `${keys.length}곳 · 막대는 입주물량(지역별로 쌓음), 선은 KB 지수`;
  const plan = re.data.series.ipju.plan_until;
  document.getElementById("re-note").textContent =
    "입주물량: 공동주택관리정보시스템(K-apt) 단지의 사용승인일·세대수를 지역별로 더한 값(멀티차트와 같은 자료)." +
    ipjuOldNote(keys) + (first > 1986 ? ` 고른 곳 모두 자료가 있는 ${first}년부터 쌓습니다.` : "") +
    (plan ? ` 옅은 막대는 한국부동산원·부동산R114 입주예정물량(${plan.replace("-", ".")}까지)이 섞인 해입니다.` : "") +
    ipjuSaleNote(re.data.series.ipju) +
    (need ? ` 점선은 한계 공급(고른 지역 주민등록인구 합 ${lifeN(pop)}명 × ${PROPER_TEXT} = 연 ${lifeN(need)}세대)이고, 지금 인구로 셈한 값이라 인구가 달랐던 옛날에는 맞지 않을 수 있습니다.`
      : " 인구 자료가 없는 지역이 있어 한계 공급 점선은 그리지 않았습니다.") +
    (noIpju.length ? ` ${noIpju.join(", ")}은(는) 입주물량 자료가 없어 막대에서 빠졌습니다.` : "") +
    ` 선: KB부동산 월간 아파트 매매·전세지수(${re.data.source_file}, 2022.01 = 100), 매매는 실선·전세는 점선. 지역 옆 [매매]·[전세]를 눌러 켜고 끕니다.`;
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("life-picks").addEventListener("click", (e) => {
    const t = e.target.closest("[data-life-line]");
    if (t) { const id = t.dataset.lifeLine; LIFE.lines.has(id) ? LIFE.lines.delete(id) : LIFE.lines.add(id); lifeRender(); return; }
    const d = e.target.closest("[data-life-del]");
    if (d) { lifeToggle(d.dataset.lifeDel, false); reTree(); lifeRender(); }
  });
});
