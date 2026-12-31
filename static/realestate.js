"use strict";
/* 부동산 탭: KB부동산 월간 시계열 — 왼쪽에서 기간·지역 선택, 위에서 데이터 선택, 큰 그래프 하나.
   app.js의 도우미(css, alpha, baseOptions, line, fmtDate, EVENTS, eventLines, endLabels)를 함께 쓴다. */

// 버튼 순서와 색. 데이터 키는 kb.py의 SERIES와 같다.
const RE_SERIES = [
  ["sale", "매매지수", "#2f6fd0"],
  ["jeonse", "전세지수", "#d63a3a"],
  ["ipju", "입주물량", "#4ccb8f"],          // K-apt 단지 합산(사용승인 기준) + 한국부동산원·R114 입주예정, 연도별 막대 (전세지수 옆, 사용자 요청)
  ["ratio", "전세가율", "#8a56c9"],
  ["buyer", "매수우위지수", "#e0458f"],
  ["supply", "전세수급지수", "#e8892b"],
  ["deal_trade", "매매거래량", "#1d5fb8"],     // 국토교통부 실거래가 (계약일 기준 건수)
  ["deal_jeonse", "전세거래량", "#c8423a"],
  ["deal_wolse", "월세거래량", "#6b7a8c"],
  ["unsold", "미분양", "#f2c230"],          // 국토교통부 (KOSIS, 없으면 ECOS). 초록 입주물량 막대 위에서도 보이게 노랑
  ["unsold_done", "준공후미분양", "#8a6d1f"],
  ["ktb10", "장기채금리", "#5b6bd1"],       // 국고채 10년 월평균 (전국 공통)
  ["hh_loan", "가계대출", "#d81fd8"],   // 한국은행 예금은행 가계대출 잔액의 전년 같은 달 대비 (시·도, 사용자 요청)
  ["khai", "주택구입부담지수", "#1f9a8a"],   // 한국주택금융공사 K-HAI (시·도, 분기)
  ["conv", "전월세전환율", "#2e9e44"],       // 한국부동산원 (아파트, 시·군·구)
  ["mort_rate", "주택담보대출", "#d63a3a"],   // 한국은행 예금은행 신규취급액 금리 (전국 공통)
  ["jeonse_rate", "전세자금대출", "#2f7fc1"],
  ["sale_outlook", "매매전망지수", "#2f6fd0"],   // KB부동산 매매·전세가격 전망지수 (공인중개사 설문, 시·도)
  ["jeonse_outlook", "전세전망지수", "#d63a3a"],
];
const RE_OUTLOOK = new Set(["sale_outlook", "jeonse_outlook"]);   // 같은 눈금(100 = 보합)에 함께 그림
const RE_RATES = new Set(["conv", "mort_rate", "jeonse_rate"]);   // 같은 % 눈금에 함께 그림
const RE_CONV_FROM = "2011-01-01";   // 전월세전환율 탭은 2011년 1월부터 (사용자 요청)
const RE_DEALS = { deal_trade: "trade", deal_jeonse: "jeonse", deal_wolse: "wolse" };
// 하위탭마다 보여줄 자료 (사용자 요청: 거래량·주택구입부담지수는 멀티차트에서 빼서 각자 탭으로)
const RE_SUBS = {
  multi: ["sale", "jeonse", "ipju", "ratio", "buyer", "supply", "unsold", "unsold_done", "ktb10", "hh_loan"],
  deals: ["deal_trade", "deal_jeonse", "deal_wolse"],
  khai: ["khai"],
  supplyvol: [],   // 공급물량: 차트·표 네 칸을 supply.js가 따로 그린다
  life: [],   // 생활권: 여러 지역을 체크해 입주물량을 합치는 차트를 life.js가 따로 그린다
  conv: ["conv", "mort_rate", "jeonse_rate"],   // 아래에 '전환율−전세금리 차이 · 월세거래비율' 차트가 하나 더 붙음
  outlook: ["sale_outlook", "jeonse_outlook"],
  grade: [],    // 급지: 동 단위 급지표를 grade.js가 따로 그린다
  school: [],   // 학군: 막대 4개 + 표 4개를 school.js가 따로 그린다
  migration: [],   // 인구이동: 표 + TOP 10 막대를 migration.js가 따로 그린다
  unsold: [],      // 미분양: 시·도청 공개 단지 목록을 unsold.js가 따로 그린다
};
const reInSub = (sid) => RE_SUBS[re.sub].includes(sid);
// 기준선: 이 값보다 위/아래로 시장 분위기를 읽는다 (사용자가 정한 값)
const RE_REF = { buyer: 40, supply: 150 };
// 위쪽(최상위) 지역 보여줄 순서
// 지역 목록에서 숨길 묶음 지역 (사용자 요청)
const RE_HIDE = new Set(["전국", "수도권", "6개광역시", "5개광역시", "기타지방"]);
const RE_TOP_ORDER = ["서울특별시", "경기도", "인천광역시", "세종특별자치시", "대전광역시", "부산광역시",
  "대구광역시", "울산광역시", "광주광역시", "강원특별자치도", "충청북도", "충청남도",
  "전북특별자치도", "전라남도", "경상북도", "경상남도", "제주특별자치도"];
// 지방 도는 가격과 상관없이 맨 뒤에 이 순서로 (사용자 요청)
const RE_PROV_ORDER = ["경상북도", "경상남도", "충청북도", "충청남도", "강원특별자치도", "전북특별자치도", "전라남도"];
// 화면에 보이는 이름만 예전 이름으로 (사용자 요청). 지역 키는 다른 자료와 맞추는 데 쓰므로 그대로 둔다
const RE_SHOW = { "강원특별자치도": "강원도", "전북특별자치도": "전라북도" };
const reShow = (s) => String(s).replace(/강원특별자치도|전북특별자치도/g, (m) => RE_SHOW[m]);
// KB가 '시'를 떼고 낸 지역도 화면에는 '시'를 붙여 보여준다 (사용자 요청). 키는 그대로
const RE_NAME = { "경상남도/양산": "양산시", "경상남도/거제": "거제시" };
const reParts = (key) => key.split("/").map((p, i, a) => RE_NAME[a.slice(0, i + 1).join("/")] ?? p);
const reName = (r) => reShow(RE_NAME[r.key] ?? r.name);   // 지역 목록에 보이는 이름
const reLast = (key) => reShow(reParts(key).pop());   // 키의 마지막 이름 (화면용)
// 기타지방(지방 도) 아래 시·군·구는 목록 이름 옆에 인구를 적는다 (사용자 요청)
const RE_POP_TOPS = new Set([...RE_PROV_ORDER, "제주특별자치도"]);
const rePopTag = (r) => {
  const v = r.level >= 1 && RE_POP_TOPS.has(r.key.split("/")[0]) ? re.pop?.[r.key] : null;
  return v ? `<span class="re-path" title="주민등록인구 ${re.popMonth ? re.popMonth.replace("-", ".") + " " : ""}${v.toLocaleString("ko-KR")}명">${(v / 10000).toFixed(1)}만</span>` : "";
};

const re = {
  data: null, loading: false,
  region: null,          // 처음엔 아무 지역도 고르지 않은 상태 (사용자 요청)
  sub: "multi",          // 지금 보고 있는 하위탭
  // 탭마다 켜 둔 자료 (탭을 바꿔도 각자 기억)
  onBy: { multi: new Set(["sale", "jeonse", "ipju"]), deals: new Set(["deal_trade", "deal_jeonse", "deal_wolse"]), khai: new Set(["khai"]), supplyvol: new Set(), life: new Set(), conv: new Set(["conv", "mort_rate", "jeonse_rate"]),
    outlook: new Set(["sale_outlook", "jeonse_outlook"]), school: new Set(), grade: new Set(), migration: new Set(), unsold: new Set() },
  get on() { return this.onBy[this.sub]; },
  y0: 2000, m0: 1, y1: null, m1: null,
  rebase: null,          // 매매·전세 기준점 'YYYY-MM-01' (null이면 KB 원래 기준)
  open: new Set(),
};

// KB 자료(외부)에서 온 글자와 검색어를 HTML에 넣기 전에 특수문자를 바꿔 둔다
const esc = (v) => String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const reMonth = (n) => { const b = 1986 * 12 + n; return `${Math.floor(b / 12)}-${String(b % 12 + 1).padStart(2, "0")}-01`; };
const rePoints = (sid, key) => {
  const s = re.data.series[sid]?.data?.[key];
  if (!s) return [];
  const [start, vals] = s;
  const out = [];
  vals.forEach((v, i) => { if (v != null) out.push([reMonth(start + i), v]); });
  return out;
};
const reRegion = (key) => re.data.regions.find((r) => r.key === key);
// 이 지역에 자료가 없으면 상위 지역(예: 수성구 → 대구광역시)에서 찾는다. 없으면 null
const reSource = (sid, key) => {
  for (let k = key; k; k = reRegion(k)?.parent) if (re.data.series[sid]?.data[k]) return k;
  return null;
};
const reTitle = (key) => reShow(reParts(key).filter((p, i, a) => i === a.length - 1 || !/개구$/.test(p)).join(" "));

/* ── 지역 목록 ──────────────────────────────────── */
// KB ㎡당 아파트 평균매매가(최신 달, 만원/㎡). 없으면 null
function rePrice(key) {
  const v = re.data.series.price?.data[key];
  if (!v) return null;
  for (let i = v[1].length - 1; i >= 0; i--) if (v[1][i] != null) return v[1][i];
  return null;
}

function reTree() {
  const box = document.getElementById("re-tree");
  const q = document.getElementById("re-search").value.trim().replace(/\s/g, "");
  const kids = {};
  for (const r of re.data.regions) if (!RE_HIDE.has(r.key)) (kids[r.parent || ""] ||= []).push(r);
  // 시·도 아래 지역은 비싼 곳(KB ㎡당 아파트 평균매매가, 최신 달)부터.
  // KB가 가격을 안 내는 곳(지방 도의 시·군 등)은 그 뒤에 인구(주민등록인구, 최신 달) 많은 순
  const rank = (r) => [rePrice(r.key) ?? -1, re.pop?.[r.key] ?? -1];
  for (const [p, list] of Object.entries(kids)) {
    if (p) list.sort((a, b) => { const [pa, na] = rank(a), [pb, nb] = rank(b); return pb - pa || nb - na; });
  }
  // 시·도도 비싼 곳(KB ㎡당 아파트 평균매매가)부터. 가격이 없으면 RE_TOP_ORDER 순서로 뒤에.
  // 지방 도(RE_PROV_ORDER)는 가격과 상관없이 맨 뒤에 정해진 순서로
  const tops = (kids[""] || []).slice().sort((a, b) => {
    const va = RE_PROV_ORDER.indexOf(a.key), vb = RE_PROV_ORDER.indexOf(b.key);
    if (va >= 0 || vb >= 0) return (va < 0 ? -1 : va) - (vb < 0 ? -1 : vb);
    const pa = rePrice(a.key) ?? -1, pb = rePrice(b.key) ?? -1;
    const ia = RE_TOP_ORDER.indexOf(a.name), ib = RE_TOP_ORDER.indexOf(b.name);
    return pb - pa || (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
  // 생활권 탭에서는 여러 곳을 고르는 체크 상자, 다른 탭은 하나만 고르는 동그라미
  const pick = (r, id) => re.sub === "life"
    ? `<input type="checkbox" name="re-life" id="${id}" value="${esc(r.key)}"${LIFE.keys.includes(r.key) ? " checked" : ""}>`
    : `<input type="radio" name="re-region" id="${id}" value="${esc(r.key)}"${r.key === re.region ? " checked" : ""}>`;
  const node = (r, depth) => {
    const has = (kids[r.key] || []).length > 0, open = re.open.has(r.key);
    const id = "re-r-" + r.key.replace(/[^\w가-힣]/g, "_");
    let h = `<div class="re-node${r.agg ? " agg" : ""}">` +
      `<button type="button" class="tw${has ? "" : " leaf"}" data-tw="${esc(r.key)}" aria-label="${esc(r.name)} ${open ? "접기" : "펼치기"}" aria-expanded="${open}">${open ? "−" : "+"}</button>` +
      `<label for="${id}">${pick(r, id)}<span>${esc(reName(r))}</span>${rePopTag(r)}</label></div>`;
    if (has && open) h += `<div class="re-kids">${kids[r.key].map((k) => node(k, depth + 1)).join("")}</div>`;
    return h;
  };
  if (q) {
    // 검색: 이름에 검색어가 들어간 지역을 '상위 지역' 표시와 함께 평평하게
    const hits = re.data.regions.filter((r) => !RE_HIDE.has(r.key) &&
      (r.name + reName(r)).replace(/\s/g, "").includes(q)).slice(0, 80);   // 새 이름·예전 이름 둘 다로 찾기
    box.innerHTML = hits.length ? hits.map((r) => {
      const id = "re-r-" + r.key.replace(/[^\w가-힣]/g, "_");
      const path = r.parent ? reTitle(r.parent) : "";
      return `<div class="re-node"><button type="button" class="tw leaf" tabindex="-1" aria-hidden="true"></button>` +
        `<label for="${id}">${pick(r, id)}` +
        `<span>${esc(reName(r))}</span>${rePopTag(r)}<span class="re-path">${esc(path)}</span></label></div>`;
    }).join("") : `<p class="note">'${esc(q)}'에 맞는 지역이 없습니다.</p>`;
  } else {
    box.innerHTML = tops.map((r) => node(r, 0)).join("");
  }
}

/* ── 데이터 선택 버튼 ───────────────────────────── */
function reChips() {
  const box = document.getElementById("re-chips");
  if (!re.region || re.sub === "life") { box.hidden = true; box.innerHTML = ""; return; }   // 지역을 고르기 전엔 버튼도 없음
  box.hidden = RE_SUBS[re.sub].length < 2;   // 선이 하나뿐이거나(구입부담) 아직 자료가 없는 탭은 버튼을 숨긴다
  box.innerHTML = RE_SERIES.filter(([sid]) => re.data.series[sid] && reInSub(sid)).map(([sid, name, color]) => {
    const src = reSource(sid, re.region), has = !!src;
    const on = has && re.on.has(sid);
    return `<button type="button" class="re-chip" data-sid="${sid}" style="--c:${color}" aria-pressed="${on}"` +
      `${has ? (src !== re.region ? ` title="${esc(reTitle(src))} 값"` : "") : ` disabled title="${esc(reTitle(re.region))}은(는) 이 자료가 없습니다"`}>` +
      `${esc(name)}${has && src !== re.region ? `<small style="opacity:.7">(${esc(reLast(src))})</small>` : ""}</button>`;
  }).join("");
}

/* ── 기간 선택 ──────────────────────────────────── */
function rePeriod() {
  const last = Math.max(...Object.values(re.data.series.sale.data).map(([s, v]) => s + v.length - 1));
  const lastDate = reMonth(last);
  const ly = +lastDate.slice(0, 4), lm = +lastDate.slice(5, 7);
  if (re.y1 == null) { re.y1 = ly; re.m1 = lm; }
  const years = []; for (let y = 1986; y <= ly; y++) years.push(y);
  const fill = (id, arr, v) => {
    const el = document.getElementById(id);
    el.innerHTML = arr.map((x) => `<option value="${x}"${x === v ? " selected" : ""}>${typeof x === "number" && x < 13 && id.includes("m") ? String(x).padStart(2, "0") : x}</option>`).join("");
  };
  re.lastYm = ly * 12 + lm;   // 가장 최근 달 (입주물량 예정 막대를 이어 그릴지 정할 때 씀)
  const months = [...Array(12)].map((_, i) => i + 1);
  fill("re-y0", years, re.y0); fill("re-m0", months, re.m0);
  fill("re-y1", years, re.y1); fill("re-m1", months, re.m1);
}

/* ── 그래프 ─────────────────────────────────────── */
// 매매·전세 기준점 세로선
const reBaseLine = {
  id: "reBaseLine",
  afterDatasetsDraw(chart, _a, opts) {
    if (!opts.date) return;
    const { ctx, chartArea: a, scales: { x } } = chart;
    const px = x.getPixelForValue(new Date(opts.date).getTime());
    if (px < a.left || px > a.right) return;
    ctx.save();
    ctx.strokeStyle = alpha("#e0525e", 0.55); ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
    ctx.restore();
  },
};

function reRender() {
  const key = re.region;
  // 학군·급지·인구이동 탭은 기간과 상관없는 자료라 왼쪽 기간 선택을 숨긴다
  document.getElementById("re-y0").closest(".re-block").hidden = re.sub === "school" || re.sub === "grade" || re.sub === "migration" || re.sub === "unsold";
  const uns = re.sub === "unsold";   // 미분양 단지 목록 (unsold.js)
  if (!uns || !key) unsClear();
  const mig = re.sub === "migration";   // 인구이동 탭은 표 + TOP 10 막대 (migration.js)
  if (!mig || !key) { document.getElementById("re-mig").hidden = true; migClear(); }
  // 생활권 탭은 왼쪽에서 고른 한 지역이 아니라 체크한 여러 지역으로 그린다 (life.js)
  const life = re.sub === "life";
  document.getElementById("re-life").hidden = !life;
  if (!life) lifeClear();
  else {
    for (const id of ["chart-re", "chart-re2", "chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    schClear();
    for (const id of ["re-conv2", "re-supply", "re-school", "re-grade", "re-chart-box"]) document.getElementById(id).hidden = true;
    lifeRender();
    return;
  }
  if (!key) {
    // 아직 지역을 고르지 않음: 그래프 없이 안내만
    for (const id of ["chart-re", "chart-re2", "chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    schClear();
    for (const id of ["re-conv2", "re-supply", "re-school", "re-grade", "re-chart-box"]) document.getElementById(id).hidden = true;
    document.getElementById("re-title").textContent = "지역을 골라 주세요";
    document.getElementById("re-sub").textContent = "지역 목록에서 지역을 고르면 그래프가 나옵니다";
    document.getElementById("re-note").textContent = "";
    return;
  }
  const convBox = document.getElementById("re-conv2");
  convBox.hidden = re.sub !== "conv";
  if (convBox.hidden && charts["chart-re2"]) { charts["chart-re2"].destroy(); delete charts["chart-re2"]; }
  // 공급물량 탭은 큰 그래프 대신 차트 2개 + 표 2개 (supply.js)
  const sup = re.sub === "supplyvol";
  const sch = re.sub === "school";   // 학군 탭도 큰 그래프 대신 막대 4개 + 표 4개 (school.js)
  document.getElementById("re-supply").hidden = !sup;
  document.getElementById("re-school").hidden = !sch;
  const grd = re.sub === "grade";    // 급지 탭은 표 하나 (grade.js)
  if (!grd) document.getElementById("re-grade").hidden = true;
  document.getElementById("re-chart-box").hidden = sup || sch || grd || mig || uns;
  if (!sch) schClear();
  if (sup) {
    if (charts["chart-re"]) { charts["chart-re"].destroy(); delete charts["chart-re"]; }
    supRender(key);
    return;
  }
  if (sch) {
    for (const id of ["chart-re", "chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    schRender(key);
    return;
  }
  if (grd) {
    for (const id of ["chart-re", "chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    grdRender(key);
    return;
  }
  if (mig) {
    for (const id of ["chart-re", "chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    migRender(key);
    return;
  }
  if (uns) {
    for (const id of ["chart-re", "chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
    unsRender(key);
    return;
  }
  for (const id of ["chart-sup1", "chart-sup2", "chart-sup3"]) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
  if (!RE_SUBS[re.sub].length) {
    // 아직 자료를 연결하지 않은 탭 (공급물량, 전월세전환율): 안내만
    if (charts["chart-re"]) { charts["chart-re"].destroy(); delete charts["chart-re"]; }
    document.getElementById("re-title").textContent = reTitle(key);
    document.getElementById("re-sub").textContent =
      `${document.querySelector(`#re-subtabs [data-sub="${re.sub}"]`).textContent} · 준비 중입니다 (자료를 아직 연결하지 않았습니다)`;
    document.getElementById("re-note").textContent = "";
    return;
  }
  let from = `${re.y0}-${String(re.m0).padStart(2, "0")}-01`;
  if (re.sub === "conv" && from < RE_CONV_FROM) from = RE_CONV_FROM;
  const to = `${re.y1}-${String(re.m1).padStart(2, "0")}-01`;
  const inRange = (p) => p.filter(([d]) => d >= from && d <= to);
  const sets = [];
  const scales = {};
  for (const [sid, name, color] of RE_SERIES) {
    const src = reSource(sid, key);
    if (!reInSub(sid) || !re.on.has(sid) || !src) continue;
    if (sid === "ipju") {
      // 입주물량: 연도별 막대 (그해 7월 1일 자리에 1년 폭). 예정이 섞인 해는 옅게.
      // 보는 기간 끝이 가장 최근 달이면 앞으로 2년 예정 막대도 이어서 그린다
      const d = re.data.series.ipju.data[src];
      const toYm = re.y1 * 12 + re.m1, latest = toYm >= (re.lastYm || 0);
      const bars = ipjuBars(d).filter((b) => b.a + b.p + b.s && b.x >= from && (b.x <= to || (latest && b.y >= re.y1)));
      if (!bars.length) continue;
      const lab = src !== key ? `${name}(${reLast(src)})` : name;
      const half = re.data.series.ipju.plan_until;   // 예정 자료 마지막 달 'YYYY-MM' (그해는 그 달까지만)
      scales.y_ipju = { display: false, beginAtZero: true, grace: "4%" };
      const last = bars.at(-1);
      sets.push({
        type: "bar", label: lab, short: lab, data: bars.map((b) => ({ x: b.x, y: b.a + b.p + b.s })), yAxisID: "y_ipju",
        backgroundColor: bars.map((b) => (b.s ? reStripe(color) : alpha(color, b.p ? 0.4 : 0.85))), borderColor: color,
        borderWidth: bars.map((b) => (b.p || b.s ? 1 : 0)), borderSkipped: "bottom",
        barPercentage: 0.85, categoryPercentage: 0.9, order: 99,   // 선 뒤에 깔리게
        unit: "세대", valueFmt: (v) => `${Math.round(v).toLocaleString("ko-KR")}세대`,
        labelNote: (x) => {
          const b = bars.find((q) => q.x === x) || {};
          const cut = !b.s && half && +half.slice(0, 4) === b.y && +half.slice(5) < 12 ? `, ${+half.slice(5)}월까지` : "";
          return ipjuParts(b).replace(/\)$/, `${cut})`);
        },
        endText: `${lab} ${last.y}${last.s ? "(분양)" : last.p ? "(예정)" : ""} ${(last.a + last.p + last.s).toLocaleString("ko-KR")}세대`,
      });
      // 적정 공급 = 주민등록인구(최신 달) × 0.8% (사용자가 정한 기준). 막대와 같은 눈금 위에 가로 점선
      const ok = ipjuProper(src);
      if (ok) {
        const x0 = `${bars[0].y}-01-01` < from ? from : `${bars[0].y}-01-01`;
        sets.push(line("적정 공급", [[x0, ok], [`${last.y}-12-31`, ok]], alpha(css("--ink"), 0.8), {   // 초록 막대 위에서도 잘 보이게 밝은 색
          unit: "세대", yAxisID: "y_ipju", borderWidth: 1.5, borderDash: [6, 5], noHover: true,
          endText: `적정 공급 ${ok.toLocaleString("ko-KR")}세대`,
        }));
      }
      continue;
    }
    let pts = rePoints(sid, src);
    if (sid === "khai") {
      // 분기 값 하나를 그 분기 석 달에 똑같이 깔아 계단 모양으로 (6월 점의 2분기 값 → 4·5·6월)
      pts = pts.flatMap(([d, v]) => [2, 1, 0].map((k) => {
        const n = +d.slice(0, 4) * 12 + +d.slice(5, 7) - 1 - k;
        return [`${Math.floor(n / 12)}-${String(n % 12 + 1).padStart(2, "0")}-01`, v];
      }));
    }
    const price = sid === "sale" || sid === "jeonse";
    if (price && re.rebase) {
      // 기준점 = 100 으로 다시 계산 (매매·전세를 같은 출발점에서 비교)
      const b = pts.find(([d]) => d === re.rebase);
      if (b) pts = pts.map(([d, v]) => [d, +(v / b[1] * 100).toFixed(2)]);
    }
    pts = inRange(pts);
    if (!pts.length) continue;
    // 매매·전세는 같은 눈금, 미분양·준공후미분양도 같은 눈금(양을 비교), 나머지는 선마다 자기 눈금
    const deal = sid in RE_DEALS;
    const axis = price ? "y_price" : (sid === "unsold" || sid === "unsold_done") ? "y_unsold" : deal ? "y_deals" :
      RE_RATES.has(sid) ? "y_rate" : RE_OUTLOOK.has(sid) ? "y_outlook" : `y_${sid}`;
    scales[axis] = RE_RATES.has(sid)   // 전환율·금리는 모두 % 라서 한 눈금(왼쪽에 표시)
      ? { position: "left", grace: "4%", ticks: { color: css("--muted"), callback: (v) => v + "%" }, grid: { color: css("--rule") }, border: { display: false } }
      : RE_OUTLOOK.has(sid)   // 전망지수는 매매·전세가 같은 눈금 (0~200, 100 = 오른다·내린다 응답이 같음)
        ? { position: "left", grace: "4%", ticks: { color: css("--muted") }, grid: { color: css("--rule") }, border: { display: false } }
        : { display: false, grace: "4%" };
    const unit = re.data.series[sid].meta.unit === "%" ? "%" : "";
    const lab = src !== key ? `${name}(${reLast(src)})` : name;   // 상위 지역 값이면 이름 옆에 표시
    if (sid === "unsold" || sid === "unsold_done") {
      // 미분양은 선 그래프 (0부터 눈금), 끝 이름표는 '호' 단위 정수로.
      // 2000~2006년은 매년 12월 값만 있어서 그 구간은 점선으로 구분
      const annualTs = re.data.series[sid].annual_until ? new Date(re.data.series[sid].annual_until).getTime() : -Infinity;
      scales[axis] = { display: false, beginAtZero: true, grace: "4%" };
      sets.push(line(lab, pts, color, { unit: "호", yAxisID: axis, borderWidth: 2, short: lab,
        segment: { borderDash: (c) => (c.p0.parsed.x < annualTs ? [4, 4] : undefined) },
        endText: `${lab} ${pts.at(-1)[1].toLocaleString("ko-KR")}호` }));
      continue;
    }
    if (deal) {
      // 매매·전세·월세 거래량은 같은 눈금(0부터)으로 양을 비교. 지난달은 아직 신고 중이라 점선
      const provTs = new Date(`${re.molit.provisional_from}-01T00:00`).getTime();   // T00:00: 그래프 점과 같은 한국 시간 기준
      scales[axis] = { display: false, beginAtZero: true, grace: "4%" };
      sets.push(line(lab, pts, color, { unit: "건", yAxisID: axis, borderWidth: 2, short: lab,
        segment: { borderDash: (c) => (c.p1.parsed.x >= provTs ? [4, 4] : undefined) },
        endText: `${lab} ${pts.at(-1)[1].toLocaleString("ko-KR")}건` }));
      continue;
    }
    // 주택구입부담지수는 분기 자료: 계단 모양(석 달 같은 높이)으로 그리고, 마우스를 올리면 몇 분기 값인지 함께 표시
    const khai = sid === "khai";
    const qNote = khai ? (x) => ` (${x.slice(0, 4)}년 ${Math.ceil(+x.slice(5, 7) / 3)}분기)` : undefined;
    sets.push(line(lab, pts, color, { unit, yAxisID: axis, borderWidth: price ? 3 : 2, short: lab, labelNote: qNote,
      ...(khai ? { stepped: "before", sameMonth: true } : {}) }));   // before: 분기가 바뀌는 달(4월 등)에서 높이가 바뀜
    if (sid === "khai") {
      // 기준선 = 그 지역의 장기평균 (보는 기간과 상관없이 있는 자료 전체 평균, 사용자 요청)
      const all = rePoints(sid, src).map(([, v]) => v);
      const avg = all.reduce((a, b) => a + b, 0) / all.length;
      sets.push(line(`${name} 장기평균`, [[pts[0][0], avg], [pts.at(-1)[0], avg]], alpha(color, 0.75), {
        unit, yAxisID: axis, borderWidth: 1.5, borderDash: [6, 5], noHover: true, endText: `${name} 장기평균 ${avg.toFixed(1)}`,
      }));
    }
    if (RE_REF[sid] != null) {
      // 같은 눈금 위에 가로 점선 (기간 전체 폭)
      const ref = RE_REF[sid];
      sets.push(line(`${name} 기준`, [[pts[0][0], ref], [pts.at(-1)[0], ref]], alpha(color, 0.75), {
        unit, yAxisID: axis, borderWidth: 1.5, borderDash: [6, 5], noHover: true, endText: `${name} 기준 ${ref}`,
      }));
    }
  }
  if (re.sub === "outlook" && sets.length) {
    // 기준선 100: 위면 '오를 것'이라는 응답이 더 많음, 아래면 '내릴 것'이 더 많음
    const xs = sets.flatMap((d) => d.data.map((p) => p.x)).sort();
    sets.push(line("기준", [[xs[0], 100], [xs.at(-1), 100]], alpha(css("--muted"), 0.9), {
      yAxisID: "y_outlook", borderWidth: 1.5, borderDash: [6, 5], noHover: true, endText: "기준 100" }));
  }
  // 멀티차트·거래량: 눈금을 모두 숨기면 가로 눈금선이 없어 허전하므로, 대표 눈금(매매·전세 지수 / 거래량) 하나의
  // 가로선만 그린다 (숫자는 숨김). 이미 보이는 눈금(%)이 있으면 그 가로선이 있으니 그대로 둔다.
  if ((re.sub === "multi" || re.sub === "deals") && !Object.values(scales).some((s) => s.display !== false)) {
    const main = ["y_price", "y_deals"].find((k) => scales[k]) || Object.keys(scales)[0];
    if (main) Object.assign(scales[main], { display: true, ticks: { display: false }, border: { display: false },
      grid: { color: css("--rule"), drawTicks: false } });
  }
  const opts = baseOptions({ freq: "M" });
  delete opts.scales.y;
  Object.assign(opts.scales, scales);
  if (re.sub === "conv") opts.scales.x.min = new Date(`${from}T00:00`).getTime();   // 2011년 1월부터 (아래 차트와 같은 폭)
  opts.layout = { padding: { top: 34, right: endRoom(160) } };  // 선 끝 이름표 자리 (예: "전세수급(경상북도) 172.85")
  opts.plugins.legend.display = false;   // 선 끝에 이름이 붙으므로
  opts.plugins.eventLines = { events: EVENTS, rule: css("--muted"), muted: css("--muted"), ink: css("--ink") };
  const multi = re.sub === "multi";
  opts.plugins.reBaseLine = { date: multi ? re.rebase : null };
  if (multi) opts.onClick = (evt, _els, chart) => {
    // 클릭한 달을 매매·전세 기준점(=100)으로. 같은 달을 다시 누르면 해제
    const t = chart.scales.x.getValueForPixel(evt.x);
    const d = new Date(t); const m = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
    re.rebase = re.rebase === m ? null : m;
    setTimeout(reRender, 0);  // 클릭 처리 중인 그래프를 바로 지우면 Chart.js 오류가 나므로 한 박자 뒤에
  };
  if (charts["chart-re"]) charts["chart-re"].destroy();
  charts["chart-re"] = new Chart(document.getElementById("chart-re"),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [eventLines, endNames, reBaseLine] });

  document.getElementById("re-title").textContent = reTitle(key);
  const base = re.rebase ? `${fmtDate(re.rebase, "M")} = 100` : "2022.01 = 100 (KB 원래 기준)";
  document.getElementById("re-sub").textContent = {
    multi: rePriceStart(key, from) + `매매·전세 기준점 ${base} · 그래프를 클릭하면 그 달이 기준점이 됩니다` + (re.rebase ? " (같은 달을 다시 누르면 해제)" : ""),
    deals: "아파트 매매·전세·월세 거래량 (국토교통부 실거래가, 계약일 기준)",
    khai: "주택구입부담지수 (한국주택금융공사 K-HAI, 분기)",
    conv: "전월세전환율과 대출 금리 (2011.01~)",
    outlook: "KB부동산 매매·전세가격 전망지수 · 100보다 크면 '오를 것'이라는 응답이 더 많음",
  }[re.sub];
  if (re.sub === "conv") reConv2(key, from, to);
  const missing = RE_SERIES.filter(([sid]) => reInSub(sid) && re.data.series[sid] && !reSource(sid, key)).map(([, n]) => n);
  // 상위 지역 값으로 대신 보여주는 것들: {상위지역: [지표들]}
  const borrowed = {};
  for (const [sid, n] of RE_SERIES) {
    const src = re.data.series[sid] && reSource(sid, key);
    if (reInSub(sid) && src && src !== key && re.on.has(sid)) (borrowed[reTitle(src)] ||= []).push(n);
  }
  const common = Object.entries(borrowed).map(([p, ns]) => ` ${ns.join("·")}은(는) 이 지역 자료가 없어 ${p} 값을 보여줍니다.`).join("") +
    (missing.length ? ` 이 지역은 ${missing.join("·")} 자료가 없습니다.` : "");
  if (!multi) {
    const subNote = { deals: dealNote, khai: () => khaiNote(key), conv: () => convNote(key), outlook: outlookNote }[re.sub];
    document.getElementById("re-note").textContent = (subNote() + common).trim();
    return;
  }
  document.getElementById("re-note").textContent =
    `출처: KB부동산 월간 주택 시계열(${re.data.source_file}, 아파트 기준). 선마다 자기 눈금으로 그려서 모양을 비교하며, 정확한 값은 마우스를 올리면 나옵니다.` +
    common +
    (re.data.joined?.[key] ? ` ${Object.entries(re.data.joined[key].since).length ? Object.values(re.data.joined[key].since)[0] : ""}부터는 ` +
      `${re.data.joined[key].from}(광주+전남) 값으로 이어 붙였습니다(지역 범위가 넓어져 값이 튈 수 있음).` : "") +
    (re.data.error ? ` ⚠ 최신 KB 자료를 받지 못해 이전 자료를 보여줍니다 (${re.data.error}).` : "") +
    unsoldNote(key) + ipjuNote() +
    (re.on.has("ktb10") && re.data.series.ktb10 ? ` 장기채금리: ${re.data.series.ktb10.meta.source}, 지역과 상관없이 전국 공통 값.` : "") + loanNote();
}

// 가계대출 안내: 은행만 센 값이라는 것과 보는 법
function loanNote() {
  const src = re.data.series.hh_loan && re.on.has("hh_loan") && reSource("hh_loan", re.region);
  if (!src) return "";
  const last = rePoints("hh_loan", src).at(-1)[0];
  return ` 가계대출: 한국은행 예금은행 지역별 가계대출 잔액이 1년 전 같은 달보다 몇 % 늘었는지입니다(${fmtDate(last, "M")}까지, 0%보다 아래면 대출이 줄어든 것).` +
    " 은행만 센 값이라 새마을금고·상호금융·저축은행 등은 빠져 있습니다.";
}

// 선 끝 이름표: 넓은 화면은 그래프 오른쪽(endLabels), 휴대폰은 그래프가 눌리지 않게 그래프 아래 목록으로
// (사용자 요청 2026-12-23, 생활권 탭도 같이 씀)
const rePhone = matchMedia("(max-width: 600px)");
const endRoom = (right) => (rePhone.matches ? 6 : right);   // 그래프 오른쪽에 비워 둘 폭
const endNames = {
  id: "endNames",
  afterInit(chart) {
    if (!rePhone.matches) return;
    const box = document.createElement("div");
    box.className = "end-names";
    for (const ds of chart.data.datasets) {
      const text = ds.data.length ? endTextOf(ds) : "";
      if (!text) continue;
      const s = document.createElement("span");
      s.textContent = text; s.style.color = ds.borderColor;
      box.append(s);
    }
    chart.canvas.parentNode.after(box);
    chart.$endNames = box;
  },
  beforeDestroy(chart) { chart.$endNames?.remove(); },
  afterDatasetsDraw(chart) { if (!chart.$endNames) endLabels.afterDatasetsDraw(chart); },
};

// 청약홈 분양 공고로 센 해의 입주물량 막대: 옅은 바탕 + 빗금 (공식 입주예정과 구분, 생활권 탭도 같이 씀)
const reStripes = {};
function reStripe(color) {
  if (reStripes[color]) return reStripes[color];
  const c = document.createElement("canvas"); c.width = c.height = 8;
  const g = c.getContext("2d");
  g.fillStyle = alpha(color, 0.2); g.fillRect(0, 0, 8, 8);
  g.strokeStyle = alpha(color, 0.9); g.lineWidth = 1.6;
  g.beginPath(); g.moveTo(-2, 10); g.lineTo(10, -2); g.moveTo(-2, 2); g.lineTo(2, -2); g.moveTo(6, 10); g.lineTo(10, 6); g.stroke();
  return (reStripes[color] = g.createPattern(c, "repeat"));
}
// 입주물량 한 지역의 연도별 막대 값 (멀티차트·생활권 같이 씀). a 실적, p 예정, s 분양 공고, c 통계청 숫자인 해(1994년까지)
function ipjuBars(d) {
  const old = (d.old?.n || []).map((a, i) => ({ y: d.old.from + i, a, p: 0, s: 0, c: d.old.from + i <= (d.old.census_until || 0) }));
  return old.concat(d.actual.map((a, i) => ({ y: d.from + i, a, p: d.plan[i], s: d.sale?.[i] || 0, c: false })))
    .map((b) => ({ ...b, x: `${b.y}-07-01` }));
}
// 울산·세종은 그때 경남·충남 안에 있어서, 1994년까지는 지금 그 땅의 K-apt 단지 수를 떼어 나눴다 (kapt.load_old의 split)
const IPJU_OLD_IN = { "울산광역시": "경상남도", "세종특별자치시": "충청남도" };
function ipjuOldNote(keys) {
  const split = Object.entries(IPJU_OLD_IN).filter(([k, p]) => keys.includes(k) || keys.includes(p))
    .map(([k, p]) => ` ${reTitle(k)}의 1986~1994년은 지금 그 땅에 있는 K-apt 단지를 센 값이고, 통계청의 ${reTitle(p)} 숫자에서 그만큼 뺐습니다(그때는 ${reTitle(p)}에 속해 있었음).`);
  return " 1986~1994년은 통계청 주택총조사의 지은 해별 아파트 수이고 시·도만 있습니다. 1995~2004년은 K-apt 단지 합을 2026.12.31 값으로 고정한 것으로, 시·군·구는 1995년부터 나옵니다." +
    split.join("");
}
// 고른 시작보다 매매·전세지수가 늦게 시작하는 지역이면 알려 준다 (시작을 옮겨도 선이 그대로인 이유)
function rePriceStart(key, from) {
  const first = ["sale", "jeonse"].filter((sid) => re.on.has(sid) && reSource(sid, key)).map((sid) => rePoints(sid, reSource(sid, key))[0]?.[0]).filter(Boolean).sort()[0];
  return first && first > from ? `이 지역 매매·전세지수는 ${+first.slice(0, 4)}년 ${+first.slice(5, 7)}월부터 있습니다 · ` : "";
}
// 입주물량 막대 한 해의 설명: (2028년: 예정 8,116 + 분양 공고 3,864)
function ipjuParts(b) {
  if (b.c) return ` (${b.y}년: 통계청)`;
  const n = (v) => v.toLocaleString("ko-KR");
  const parts = [[b.a, "실적"], [b.p, "예정"], [b.s, "분양 공고"]].filter(([v]) => v).map(([v, t]) => `${t} ${n(v)}`);
  return parts.length > 1 || !b.a ? ` (${b.y}년: ${parts.join(" + ")})` : ` (${b.y}년)`;
}

// 적정 공급 비율: 인구의 0.8% (사용자가 정한 기준 = 인구 ÷ 한 집 2.5명 × 1년 2%). 멀티차트·생활권·공급물량 차트가 함께 쓴다
const PROPER_RATE = 0.008, PROPER_TEXT = "0.8%";
// 적정 공급(세대/년) = 주민등록인구(최신 달) × 0.8%. 인구 자료가 없으면 null
function ipjuProper(key) {
  const p = re.pop?.[key];
  return p ? Math.round(p * PROPER_RATE) : null;
}

// 입주물량 안내 (세는 규칙은 kapt.py 맨 위 설명과 같다)
function ipjuNote() {
  const s = re.data.series.ipju;
  if (!s || !re.on.has("ipju")) return "";
  const src = reSource("ipju", re.region);
  const ok = src && ipjuProper(src);
  const proper = ok ? ` 점선은 적정 공급(주민등록인구 ${re.popMonth ? re.popMonth.replace("-", ".") + " " : ""}` +
    `${re.pop[src].toLocaleString("ko-KR")}명 × ${PROPER_TEXT} = 연 ${ok.toLocaleString("ko-KR")}세대)이고, 지금 인구로 셈한 값이라 인구가 달랐던 옛날에는 맞지 않을 수 있습니다.` : "";
  const until = s.plan_until ? `${s.plan_until.replace("-", ".")}` : "";
  return " 입주물량: 공동주택관리정보시스템(K-apt) 단지의 사용승인일·세대수를 시·군·구별로 더한 값(연도별, 실제 입주보다 0~2달 이를 수 있음)." +
    " 아파트·주상복합만, 분양·임대 모두 포함, 도시형생활주택 제외. K-apt에 없는 작은 단지는 빠집니다." +
    (src ? ipjuOldNote([src]) : "") +
    (until ? ` 옅은 막대는 한국부동산원·부동산R114 입주예정물량(${until}까지)이 섞인 해입니다.` : "") +
    ipjuSaleNote(s) + proper +
    " K-apt 원본에 세대수가 두 번 더해진 단지는 호수로 바로잡았습니다.";
}

// 빗금 막대(청약홈 분양 공고) 안내: 멀티차트·생활권 같이 씀
function ipjuSaleNote(s) {
  if (!s?.sale_after) return "";
  const [y, m] = s.sale_after.split("-").map(Number);
  const next = m === 12 ? `${y + 1}.01` : `${y}.${String(m + 1).padStart(2, "0")}`;
  return ` 빗금 막대는 ${next}부터 청약홈 분양 공고(한국부동산원)의 입주예정월로 센 물량입니다. 청약으로 파는 세대만 세서 재건축 조합원 몫·임대가 빠져 실제보다 적을 수 있고, 아직 분양하지 않은 단지는 들어 있지 않습니다(분양이 나올수록 늘어남).`;
}

// 미래전망 탭 안내
function outlookNote() {
  return `출처: KB부동산 월간 주택 시계열(${re.data.source_file}) 매매·전세가격 전망지수. ` +
    "전국 공인중개사에게 3개월 뒤 아파트값이 오를지 내릴지 물어 0~200으로 나타낸 값으로, 100보다 크면 '오를 것'이라는 응답이 더 많다는 뜻입니다. " +
    "매매는 2013년 4월, 전세는 2016년 1월부터 있고, 시·도 단위(서울은 강북·강남 포함)입니다.";
}

// 전월세전환율 탭의 두 번째 차트: 전월세전환율 − 전세자금대출 금리(차이)와 월세거래비율
function reConv2(key, from, to) {
  const inRange = (p) => p.filter(([d]) => d >= from && d <= to);
  const cs = reSource("conv", key), js = reSource("jeonse_rate", key);
  const rate = new Map(js ? rePoints("jeonse_rate", js) : []);
  const gap = inRange((cs ? rePoints("conv", cs) : []).filter(([d]) => rate.has(d))
    .map(([d, v]) => [d, +(v - rate.get(d)).toFixed(3)]));
  // 월세거래비율 = 월세 ÷ (전세 + 월세) 거래 건수
  const dj = reSource("deal_jeonse", key), dw = reSource("deal_wolse", key);
  const jm = new Map(dj ? rePoints("deal_jeonse", dj) : []);
  const share = inRange((dw ? rePoints("deal_wolse", dw) : []).filter(([d, w]) => jm.has(d) && jm.get(d) + w > 0)
    .map(([d, w]) => [d, +(w / (jm.get(d) + w) * 100).toFixed(2)]));
  const sets = [];
  const gapLab = cs && cs !== key ? `전환율−전세금리(${reLast(cs)})` : "전환율−전세금리";
  const shareLab = dw && dw !== key ? `월세거래비율(${reLast(dw)})` : "월세거래비율";
  if (gap.length) {
    sets.push(line("기준(0)", [[gap[0][0], 0], [gap.at(-1)[0], 0]], alpha(css("--muted"), 0.9), {
      unit: "%p", yAxisID: "y", borderWidth: 1.5, borderDash: [6, 5], noHover: true, endText: "" }));
    sets.push(line(`${gapLab} (차이)`, gap, "#2b3fd6", { unit: "%p", yAxisID: "y", borderWidth: 2.5,
      endText: `${gapLab} ${gap.at(-1)[1].toFixed(2)}%p` }));
  }
  if (share.length) {
    const provTs = re.molit ? new Date(`${re.molit.provisional_from}-01T00:00`).getTime() : Infinity;
    sets.push(line(shareLab, share, "#d63a3a", { unit: "%", yAxisID: "y1", borderWidth: 2.5,
      segment: { borderDash: (c) => (c.p1.parsed.x >= provTs ? [4, 4] : undefined) },
      valueFmt: (v) => `${Math.round(v)}%`,   // 소수점 없이 (사용자 요청)
      endText: `${shareLab} ${Math.round(share.at(-1)[1])}%` }));
  }
  const opts = baseOptions({ freq: "M", y1: share.length > 0, yUnit: "%p", y1Unit: "%" });
  opts.scales.y.grace = "4%";
  if (opts.scales.y1) Object.assign(opts.scales.y1, { grace: "4%", ticks: { ...opts.scales.y1.ticks, precision: 0 } });   // 눈금도 정수만
  // 이 차트에 마우스를 올리면 위 차트에도 같은 달을 함께 표시 (사용자 요청)
  opts.onHover = (evt, _els, chart) => reHoverSync(chart, charts["chart-re"], evt);
  opts.scales.x.min = new Date(`${from}T00:00`).getTime();   // 자료가 늦게 시작해도 2011년 1월부터 그림
  opts.layout = { padding: { top: 34, right: endRoom(160) } };
  opts.plugins.legend.display = false;
  opts.plugins.eventLines = { events: EVENTS, rule: css("--muted"), muted: css("--muted"), ink: css("--ink") };
  if (charts["chart-re2"]) charts["chart-re2"].destroy();
  charts["chart-re2"] = new Chart(document.getElementById("chart-re2"),
    { type: "line", data: { datasets: sets }, options: opts, plugins: [eventLines, endNames] });
  // 마우스가 아래 차트 밖으로 나가면 위 차트의 표시도 지운다
  document.getElementById("chart-re2").onmouseleave = () => {
    const c = charts["chart-re2"]; if (c) reHoverSync(c, charts["chart-re"], { type: "mouseout", x: -1, y: -1 });
  };
  document.getElementById("re-title2").textContent = `${reTitle(key)} - 월세거래비율`;
}

// src 차트에서 마우스가 가리키는 달을 dst 차트에도 표시 (세로선 + 값 상자). 차트 밖으로 나가면 지움
function reHoverSync(src, dst, evt) {
  if (!dst) return;
  const a = src.chartArea;
  const out = evt.type === "mouseout" || evt.x < a.left || evt.x > a.right || evt.y < a.top || evt.y > a.bottom;
  const px = dst.scales.x.getPixelForValue(src.scales.x.getValueForPixel(evt.x));
  const pos = { native: true, x: px, y: dst.chartArea.top + 10 };
  const items = out || px < dst.chartArea.left || px > dst.chartArea.right ? [] : Chart.Interaction.modes.nearestEach(dst, pos);
  dst.setActiveElements(items);
  dst.tooltip.setActiveElements(items, pos);
  dst.update("none");
}

// 전월세전환율 탭 안내
function convNote(key) {
  const c = re.data.series.conv;
  let t = " 전월세전환율: 한국부동산원 아파트 전월세전환율(전세 보증금을 월세로 바꿀 때의 연 이율, 월별)." +
    " 주택담보대출·전세자금대출: 한국은행 예금은행 신규취급액 금리, 지역과 상관없이 전국 공통 값(전세자금대출은 2015년부터)." +
    " 아래 차트의 차이 = 전월세전환율 − 전세자금대출 금리: 0보다 크면 월세로 사는 비용이 전세대출 이자보다 비싸다는 뜻입니다." +
    " 월세거래비율 = 월세 ÷ (전세+월세) 거래 건수 (국토교통부 아파트 실거래가, 거래량 탭과 같은 기준). 지난달은 신고 중이라 점선.";
  if (!c) t += " ⚠ 전월세전환율 자료를 아직 받지 못했습니다.";
  const g = re.molit?.progress?.rent;
  if (g) t += ` 전월세 거래 과거 자료는 매일 채우는 중입니다(${g.oldest.slice(0, 4)}.${g.oldest.slice(4)}~, ${g.pct}%).`;
  return t;
}

// 주택구입부담지수 안내
function khaiNote(key) {
  const k = re.data.series.khai;
  if (!k || !re.on.has("khai")) return "";
  const src = reSource("khai", key);
  const first = src ? rePoints("khai", src)[0]?.[0] : null;
  return ` 주택구입부담지수: ${k.meta.source}, 분기 자료라 그 분기 석 달에 같은 높이(계단 모양)로 표시. 100이면 중간 소득 가구가 소득의 약 25%를 주택담보대출 상환에 쓰는 수준이며, 클수록 부담이 큽니다.` +
    (first ? ` 점선은 이 지역의 장기평균(${first.slice(0, 4)}년~)입니다.` : "");
}

// 거래량 안내 (출처, 신고 중인 달, 과거 자료 채우는 진행 상황)
function dealNote() {
  if (!re.molit || !Object.keys(RE_DEALS).some((s) => re.on.has(s) && re.data.series[s])) return "";
  const ym = (s) => `${s.slice(0, 4)}.${s.slice(4)}`;
  const g = re.molit.progress || {};
  const prog = [["trade", "매매"], ["rent", "전월세"]].filter(([k]) => g[k])
    .map(([k, n]) => `${n} ${ym(g[k].oldest)}~ (${ym(g[k].start)}부터 채우는 중 ${g[k].pct}%)`).join(", ");
  return ` 거래량: 국토교통부 아파트 실거래가, 계약일 기준 건수(매매는 해제된 거래 제외). 전세=월세 0원, 월세=월세 있는 계약이며,` +
    ` 같은 단지·같은 층·같은 날 계약은 한 건으로 치고 보증금 500만 원 미만 월세는 뺐습니다(다른 거래량 사이트와 비슷하게 맞춤).` +
    ` 이번 달은 빼고, 지난달은 신고 기한(계약 후 30일)이 남아 점선으로 그립니다.` +
    (prog ? ` 과거 자료는 매일 조금씩 받아 채웁니다: ${prog}.` : "");
}

// 국토부 지역 경로('경기도/수원시/장안구')를 KB 지역 키에 맞춘다. '강남11개구' 같은 묶음은 아래 구를 더한다
function reDeals(m) {
  const sumPacked = (list) => {
    const lo = Math.min(...list.map(([s]) => s)), hi = Math.max(...list.map(([s, v]) => s + v.length - 1));
    const vals = [];
    for (let i = lo; i <= hi; i++) {
      const xs = list.map(([s, v]) => v[i - s]).filter((x) => x != null);
      vals.push(xs.length ? xs.reduce((a, b) => a + b, 0) : null);
    }
    return [lo, vals];
  };
  // 이번 달(아직 끝나지 않음)은 뺀다
  const [py, pm] = m.provisional_from.split("-").map(Number);
  const cut = (py - 1986) * 12 + pm;   // 이번 달 번호
  for (const [sid, k] of Object.entries(RE_DEALS)) {
    const src = m.series?.[k];
    if (!src || !Object.keys(src).length) continue;
    const data = {};
    for (const r of re.data.regions) {
      if (/개구$/.test(r.name)) continue;
      const parts = r.key.split("/").filter((p) => !/개구$/.test(p));
      const last = parts.pop(), base = parts.length ? parts.join("/") + "/" : "";
      const hit = [last, last + "시", last.replace(/시$/, "")].map((x) => base + x).find((c) => src[c]);
      if (hit) data[r.key] = src[hit];
    }
    for (const r of re.data.regions) {
      if (!/개구$/.test(r.name)) continue;
      const kids = re.data.regions.filter((c) => c.parent === r.key && data[c.key]).map((c) => data[c.key]);
      if (kids.length) data[r.key] = sumPacked(kids);
    }
    for (const [rk, [s, v]] of Object.entries(data)) {
      const vv = v.slice(0, Math.max(0, cut - s));
      if (vv.length) data[rk] = [s, vv]; else delete data[rk];
    }
    re.data.series[sid] = { meta: { unit: "건", source: "국토교통부 실거래가" }, data };
  }
  re.molit = m;
}

// 미분양 안내 (출처, 광주 이어 붙임, 전남 중단)
function unsoldNote(key) {
  const u = re.data.series.unsold;
  if (!u || !(re.on.has("unsold") || re.on.has("unsold_done"))) return "";
  const src = reSource("unsold", key);
  let t = ` 미분양: ${u.meta.source}, 단위 호.`;
  if (u.annual_until) t += " 2000~2006년은 시·도별 매년 12월 값만 있어 점선으로, 시·군·구 값과 준공후미분양은 2007년부터 있습니다.";
  if (src && u.joined?.[src]) t += ` ${reTitle(src)} 미분양은 ${u.joined[src].since.replace("-", ".")}부터 ${u.joined[src].from} 값입니다.`;
  if (src && u.ended?.[src]) t += ` ${u.ended[src]}`;
  return t;
}

/* ── 처음 열 때 불러오기 + 이벤트 ───────────────── */
async function reInit() {
  if (re.data || re.loading) return;
  re.loading = true;
  try {
    const r = await fetch(window.STATIC_KB_URL || "/api/kb", { cache: "no-cache" });
    const d = await r.json();
    if (!d.regions) throw new Error(d.error || "KB 자료가 없습니다");
    re.data = d;
    try {
      const e = await window.getEconData();   // 경제지표 탭이 이미 받은 자료를 같이 쓴다 (같은 큰 파일을 두 번 받지 않게)
      // 미분양 지역 키('대구광역시/수성구')를 KB 지역 키('서울특별시/강남11개구/강남구' 등)에 맞춘다
      for (const sid of ["unsold", "unsold_done", "khai", "ktb10", "conv", "mort_rate", "jeonse_rate",
        "supply_permit", "supply_start", "supply_sale", "supply_size", "hh_loan"]) {
        const u = e.realestate?.[sid];
        if (!u || !Object.keys(u.data).length) continue;
        const data = {};
        if (u.meta?.national) {   // 장기채금리처럼 전국 공통 값은 모든 지역에 같은 선
          for (const r of re.data.regions) data[r.key] = u.data["전국"];
          re.data.series[sid] = { ...u, data };
          continue;
        }
        for (const r of re.data.regions) {
          const top = r.key.split("/")[0];
          // 부동산원 전월세전환율은 '대구광역시/수성'처럼 끝 글자(구·시·군)가 없어서 떼고도 찾아본다
          const cands = r.level === 0 ? [top] : [`${top}/${r.name}`, `${top}/${r.name}시`, `${top}/${r.name.replace(/시$/, "")}`,
            `${top}/${r.name.replace(/(구|시|군)$/, "")}`];
          const hit = cands.find((c) => u.data[c]);
          if (hit) data[r.key] = u.data[hit];
        }
        re.data.series[sid] = { ...u, data };
      }
      migLoad(e.realestate?.migration);   // 인구이동 (migration.js)
      // 주민등록인구('충청북도/청주시/상당구')를 KB 지역 키에 맞춘다 (KB는 '양산'처럼 '시'를 뗀 이름도 있음)
      const pop = e.realestate?.population?.data;
      if (pop) {
        re.pop = {};
        re.popMonth = e.realestate.population.month;
        for (const r of re.data.regions) {
          if (r.level === 0) { if (pop[r.key] != null) re.pop[r.key] = pop[r.key]; continue; }   // 시·도 (적정 공급 점선용)
          if (/개구$/.test(r.name)) continue;
          if (r.key.split("/").pop().includes("·")) {   // KB '제주·서귀포'처럼 묶인 지역은 각 시 인구를 더한다
            const top = r.key.split("/")[0];
            const vs = r.key.split("/").pop().split("·").map((n) => pop[`${top}/${n}`] ?? pop[`${top}/${n}시`]);
            if (vs.every((v) => v != null)) re.pop[r.key] = vs.reduce((a, b) => a + b, 0);
            continue;
          }
          const parts = r.key.split("/").filter((x) => !/개구$/.test(x));
          const last = parts.pop(), base = parts.length ? parts.join("/") + "/" : "";
          const hit = [last, last + "시", last.replace(/시$/, "")].map((x) => base + x).find((c) => pop[c] != null);
          if (hit) re.pop[r.key] = pop[hit];
        }
      }
    } catch { /* 미분양을 못 받아도 KB 그래프는 그대로 */ }
    try {
      const m = await fetch(window.STATIC_MOLIT_URL || "/api/molit", { cache: "no-cache" }).then((x) => x.json());
      if (m.provisional_from) reDeals(m);
    } catch { /* 거래량을 못 받아도 나머지는 그대로 */ }
    try {
      const p = await fetch(window.STATIC_PERMITS_URL || "/api/permits", { cache: "no-cache" }).then((x) => x.json());
      if (p.series) supPermits(p);
    } catch { /* 구 단위 인허가를 못 받아도 나머지는 그대로 (시·도 값) */ }
    try {
      // 입주물량 (K-apt 단지 합산): 다 받은 시·군·구만 온다. 지역 경로('부산광역시/해운대구')를 KB 지역 키에 맞춘다
      const q = await fetch(window.STATIC_IPJU_URL || "/api/ipju", { cache: "no-cache" }).then((x) => x.json());
      if (q.series && Object.keys(q.series).length) {
        const data = {};
        for (const r of re.data.regions) {
          if (/개구$/.test(r.name)) continue;
          if (r.level === 0) { if (q.series[r.key]) data[r.key] = q.series[r.key]; continue; }
          const parts = r.key.split("/").filter((x) => !/개구$/.test(x));
          const last = parts.pop(), base = parts.length ? parts.join("/") + "/" : "";
          const hit = [last, last + "시", last.replace(/시$/, "")].map((x) => base + x).find((c) => q.series[c]);
          if (hit) data[r.key] = q.series[hit];
        }
        // 서울 강북14개구·강남11개구: 아래 구를 모두 더한다 (적정 공급에 쓰는 인구도 같이)
        for (const g of re.data.regions.filter((r) => /개구$/.test(r.name))) {
          const gu = re.data.regions.filter((r) => r.parent === g.key), list = gu.map((r) => data[r.key]);
          if (!gu.length || list.some((d) => !d)) continue;
          const sum = (k) => list[0].actual.map((_, i) => list.reduce((a, d) => a + (d[k]?.[i] || 0), 0));
          data[g.key] = { from: list[0].from, actual: sum("actual"), plan: sum("plan"), sale: sum("sale") };
          if (list.every((d) => d.old && d.old.from === list[0].old.from)) {
            data[g.key].old = { from: list[0].old.from, n: list[0].old.n.map((_, i) => list.reduce((a, d) => a + d.old.n[i], 0)) };
          }
          if (re.pop && re.pop[g.key] == null && gu.every((r) => re.pop[r.key])) re.pop[g.key] = gu.reduce((a, r) => a + re.pop[r.key], 0);
        }
        re.data.series.ipju = { meta: { unit: "세대", source: "K-apt" }, data, plan_until: q.plan_until, plan_file: q.plan_file,
          sale_after: q.sale_after };   // sale_after: 이 달 뒤부터는 청약홈 분양 공고로 센 물량 (빗금 막대)
      }
    } catch { /* 입주물량을 못 받아도 나머지는 그대로 */ }
    // 급지 (grade.js): 다 오면 급지 탭을 다시 그린다
    fetch(window.STATIC_GRADE_URL || "/api/grade", { cache: "no-cache" })
      .then((x) => { if (!x.ok) throw new Error(`HTTP ${x.status}`); return x.json(); })
      .then(grdLoad)
      .catch(() => { GRD.failed = true; })
      .finally(() => { if (re.sub === "grade" && re.region) reRender(); });
    // 학군 (school.js): 학교 수천 곳이라 커서, 기다리지 않고 받아 두었다가 다 오면 학군 탭을 다시 그린다
    fetch(window.STATIC_SCHOOL_URL || "/api/school", { cache: "no-cache" })
      .then((x) => {
        if (x.status === 404) { SCH.missing = true; return null; }   // 사이트: school.yml 첫 실행 전이라 school.json이 아직 없음
        if (!x.ok) throw new Error(`HTTP ${x.status}`);
        return x.json();
      })
      .then((s) => { if (SCH.missing) return; if (Array.isArray(s?.schools)) schLoad(s); else SCH.failed = true; })
      .catch(() => { SCH.failed = true; })
      .finally(() => { if (re.sub === "school" && re.region) reRender(); });
  } catch (e) {
    document.getElementById("re-title").textContent = "KB부동산 자료를 불러오지 못했습니다";
    document.getElementById("re-note").textContent = String(e.message || e);
    re.loading = false;
    return;
  }
  rePeriod(); reTree(); reChips(); reRender();

  document.getElementById("re-tree").addEventListener("click", (e) => {
    const tw = e.target.closest("[data-tw]");
    if (tw && !tw.classList.contains("leaf")) {
      const k = tw.dataset.tw; re.open.has(k) ? re.open.delete(k) : re.open.add(k); reTree();
    }
  });
  document.getElementById("re-tree").addEventListener("change", (e) => {
    if (e.target.name === "re-life") { lifeToggle(e.target.value, e.target.checked); reTree(); reRender(); return; }
    if (e.target.name !== "re-region") return;
    re.region = e.target.value;
    // 선택한 지역의 상위들을 펼쳐 둠
    let p = reRegion(re.region)?.parent; while (p) { re.open.add(p); p = reRegion(p)?.parent; }
    reChips(); reRender();
  });
  document.getElementById("re-search").addEventListener("input", reTree);
  document.getElementById("re-subtabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-sub]"); if (!b || b.dataset.sub === re.sub) return;
    re.sub = b.dataset.sub;
    for (const x of document.querySelectorAll("#re-subtabs [data-sub]")) x.setAttribute("aria-selected", String(x === b));
    reTree(); reChips(); reRender();   // reTree: 생활권 탭을 드나들면 지역 목록이 체크 상자 ↔ 동그라미로 바뀜
  });
  document.getElementById("re-chips").addEventListener("click", (e) => {
    const b = e.target.closest(".re-chip"); if (!b || b.disabled) return;
    const sid = b.dataset.sid; re.on.has(sid) ? re.on.delete(sid) : re.on.add(sid);
    reChips(); reRender();
  });
  for (const id of ["re-y0", "re-m0", "re-y1", "re-m1"]) {
    document.getElementById(id).addEventListener("change", (e) => {
      const k = id.slice(3); re[k] = +e.target.value;
      // 시작이 끝보다 늦으면 맞바꾼다
      if (re.y0 * 12 + re.m0 > re.y1 * 12 + re.m1) { [re.y0, re.y1] = [re.y1, re.y0]; [re.m0, re.m1] = [re.m1, re.m0]; rePeriod(); }
      reRender();
    });
  }
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => re.data && reRender());
  rePhone.addEventListener("change", () => re.data && reRender());   // 휴대폰을 돌리거나 창 폭이 바뀌면 이름표 자리를 다시 정함
}
window.reInit = reInit;
