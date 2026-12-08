"use strict";
/* 부동산 탭 > 학군: 고른 지역 안에서 학군지로 꼽히는 동 찾기
   위: 막대 4개 (각 TOP 7) — 학원 많은 지역 / 학원 많은 동 / 특목·자사고 진학 많은 동 / 서울대·의대 많은 동
   아래: 표 4개 — [학교] 동별 학교 수 / [초] 학년별 학생 수 / [중] 특목·자사고 진학 + 학업성취 / [고] 서울대·의대 + 학업성취
   자료: /api/school (school.py output). 아직 다 못 받은 시군구(pending)는 차트·표에서 빼고 "받는 중"으로 알린다.
   realestate.js(re, reRegion, reTitle, esc)와 app.js(css, alpha, charts)를 함께 쓴다. */

const SCH = {
  data: null, failed: false,
  missing: false,    // 사이트에 school.json이 아직 없음 (school.yml 첫 실행 전, 404)
  known: new Set(),   // 자료에 있는 경로와 그 윗경로 ('대구광역시', '대구광역시/수성구' …) — KB 지역 키 맞추기용
  tables: {},         // 표마다 {cols, rows} — 정렬·검색 때 이것으로 다시 그린다
  sort: {},           // 표마다 사용자가 고른 정렬 {k, dir} (dir: -1 내림, 1 오름)
  q: {},              // 표마다 검색어
  wait: {},           // 표마다 검색 입력 뒤 다시 그리기 예약 (setTimeout 번호)
};
const SCH_TOP = 7;
const SCH_TYPE_MS = 150;   // 검색 칸: 글자를 칠 때마다 다시 그리지 않고, 멈춘 뒤 이만큼 지나서 한 번 (큰 표는 한 번에 0.1초 넘게 걸림)
const SCH_COLOR = { aca: "#3d86c6", tm: "#5a2bb0", sm: "#e8157a" };
const SCH_HEAT = "#3d86c6";                        // 표 숫자 칸: 클수록 진하게
const SCH_UP = "#e0525e", SCH_DOWN = "#3b7be0";    // 증감수: + 빨강, − 파랑
const SCH_CHARTS = ["chart-sch1", "chart-sch2", "chart-sch3", "chart-sch4"];
const schColl = new Intl.Collator("ko");

const schN = (v) => (v == null ? "-" : Number(v).toLocaleString("ko-KR"));
const schSigned = (v) => (v == null ? "-" : (v > 0 ? "+" : "") + Number(v).toLocaleString("ko-KR"));
const schDong = (d) => (d === "?" ? "동 모름" : d);
// 학교알리미 남녀공학 칸은 '남'·'녀'로 와서 화면에서는 남학교·여학교로 (남녀공학은 그대로)
const schCoedu = (v) => (v === "남" ? "남학교" : v === "녀" ? "여학교" : v ?? "-");
// 시·도를 뺀 시군구 이름 ('경기도/수원시/영통구' → '수원시 영통구'). 세종처럼 시·도뿐이면 시·도 이름
const schGu = (p) => { const s = p.split("/"); return s.slice(1).join(" ") || s[0]; };
// base 아래 경로를 띄어 쓴 이름 ('대구광역시/수성구', base '대구광역시' → '수성구'). 같으면 끝 이름
const schRel = (p, base) => (base ? p.slice(base.length + 1) : p).split("/").filter(Boolean).join(" ") || p.split("/").pop();

// 받아 온 자료를 넣고, 지역 키 맞추기용 경로 목록을 만든다
function schLoad(d) {
  const known = new Set();
  const add = (p) => { const s = String(p).split("/"); for (let i = 1; i <= s.length; i++) known.add(s.slice(0, i).join("/")); };
  for (const s of d.schools || []) add(s.path);
  for (const p of Object.keys(d.academy || {})) add(p);
  for (const p of d.pending || []) add(p);
  SCH.known = known;
  SCH.data = d;
  SCH.failed = false;
  SCH.missing = false;
}

// KB 지역 키 → 학군 자료 경로. 전국은 "" (전체), '강남11개구' 같은 묶음은 null.
// 이름 맞추기는 supply.js supPermits와 같다 (KB '경기도/의왕' ↔ '경기도/의왕시')
function schPath(kbKey) {
  if (kbKey === "전국") return "";
  const r = reRegion(kbKey);
  if (r?.agg || /개구$/.test(kbKey.split("/").pop())) return null;
  const parts = kbKey.split("/").filter((x) => !/개구$/.test(x));
  const last = parts.pop(), base = parts.length ? parts.join("/") + "/" : "";
  const cands = [last, last + "시", last.replace(/시$/, "")].map((x) => base + x);
  return cands.find((c) => SCH.known.has(c)) || cands[0];
}

function schClear() {
  for (const id of SCH_CHARTS) if (charts[id]) { charts[id].destroy(); delete charts[id]; }
}

function schRender(key) {
  const box = document.getElementById("re-school");
  const sub = document.getElementById("re-sub"), note = document.getElementById("re-note");
  document.getElementById("re-title").textContent = reTitle(key);
  const stop = (msg) => { schClear(); box.hidden = true; sub.textContent = msg; note.textContent = ""; };
  const path = schPath(key);
  if (path == null) return stop("학군 자료는 시·군·구를 골라 주세요.");
  const d = SCH.data;
  if (!d) {
    return stop(SCH.missing ? "학군 자료를 아직 받지 못했습니다 (매주 자동으로 받습니다)."
      : SCH.failed ? "학군 자료를 불러오지 못했습니다." : "학군 자료를 불러오는 중…");
  }
  if (!d.schools.length && !Object.keys(d.academy || {}).length && !(d.pending || []).length) {
    return stop("학군 자료를 아직 받지 못했습니다 (매주 자동으로 받는 중).");
  }
  const meta = d.meta || {};
  // 고른 지역 안, 다 받은 시군구만
  const inside = (p) => path === "" || p === path || p.startsWith(path + "/");
  const pend = new Set(d.pending || []);
  const pendIn = [...pend].filter(inside);
  const ok = (p) => inside(p) && !pend.has(p);
  const schools = d.schools.filter((s) => ok(s.path)).sort((a, b) => schColl.compare(a.path, b.path) ||
    schColl.compare(String(a.dong ?? ""), String(b.dong ?? "")) || schColl.compare(String(a.name ?? ""), String(b.name ?? "")));
  const aca = Object.entries(d.academy || {}).filter(([p]) => ok(p));
  const wait = pendIn.length ? `받는 중: ${schRel(pendIn[0], path)}${pendIn.length > 1 ? ` 외 ${pendIn.length - 1}곳` : ""}` : "";
  if (!schools.length && !aca.length) return stop(wait || "이 지역은 학군 자료가 아직 없습니다.");
  box.hidden = false;

  // 동별 묶음 (경로|동 — 다른 시군구의 같은 이름 동은 따로)
  const dongs = new Map();
  const dongOf = (p, dong) => {
    const k = `${p}|${dong}`;
    if (!dongs.has(k)) dongs.set(k, { path: p, dong, sido: p.split("/")[0], gu: schGu(p), ele: 0, mid: 0, high: 0, sum: 0, aca: 0, tm: 0, sm: 0 });
    return dongs.get(k);
  };
  const kindKey = { 초: "ele", 중: "mid", 고: "high" };
  for (const s of schools) {
    const g = dongOf(s.path, s.dong);
    if (kindKey[s.knd]) { g[kindKey[s.knd]]++; g.sum++; }
    if (s.knd === "중" && s.tm != null) g.tm += s.tm;
    if (s.knd === "고") g.sm += (s.snu || 0) + (s.med || 0);
  }
  let acaTotal = 0;
  for (const [p, by] of aca) {
    for (const [dong, n] of Object.entries(by)) {
      acaTotal += n;
      if (dong !== "?") dongOf(p, dong).aca += n;   // 동을 못 찾은 학원은 동 순위에서 뺀다 (지역 합계에는 넣음)
    }
  }

  // ── 막대 4개 ──
  const top = (arr, f) => arr.filter((x) => f(x) > 0).sort((a, b) => f(b) - f(a)).slice(0, SCH_TOP);
  const G = [...dongs.values()].filter((g) => g.dong !== "?");
  const dongBar = (f) => top(G, f).map((g) => ({ label: [g.dong, g.gu], v: f(g), tip: `${g.path.split("/").join(" ")} ${g.dong}` }));
  // ① 학원 많은 지역: 바로 아래 지역 합계. 고른 곳 바로 아래가 동이면 숨긴다
  const depth = path ? path.split("/").length : 0;
  const leaf = ![...schools.map((s) => s.path), ...aca.map(([p]) => p)].some((p) => p.split("/").length > depth);
  document.getElementById("sch-p1").hidden = leaf;
  if (leaf) { if (charts["chart-sch1"]) { charts["chart-sch1"].destroy(); delete charts["chart-sch1"]; } }
  else {
    const reg = new Map();
    for (const [p, by] of aca) {
      const c = p.split("/")[depth];
      if (c == null) continue;
      reg.set(c, (reg.get(c) || 0) + Object.values(by).reduce((a, b) => a + b, 0));
    }
    const items = top([...reg].map(([c, v]) => ({ label: c, v, tip: path ? `${path.split("/").join(" ")} ${c}` : c })), (x) => x.v);
    schBar(1, items, SCH_COLOR.aca, "곳", "이 지역은 학원 자료가 없습니다.");
  }
  schBar(2, dongBar((g) => g.aca), SCH_COLOR.aca, "곳", "이 지역은 학원 자료가 없습니다.");
  schBar(3, meta.career_year ? dongBar((g) => g.tm) : [], SCH_COLOR.tm, "명",
    meta.career_year ? "이 지역은 특목·자사고 진학자가 없습니다." : "특목·자사고 진학 자료가 아직 없습니다.");
  schBar(4, meta.snu_year ? dongBar((g) => g.sm) : [], SCH_COLOR.sm, "명",
    meta.snu_year ? "이 지역은 서울대·의대 합격자 자료가 없습니다." : "서울대·의대 자료 입력 전 (베리타스알파 기사로 1년에 한 번 입력)");

  // ── 표 4개 ──
  const one = (v) => (v == null ? "-" : Number(v).toFixed(1));
  const pct = (v) => (v == null ? "-" : `${Number(v).toFixed(1)}%`);
  const ach = (v) => (v == null ? (meta.achieve_term ? "-" : "준비 중") : String(v));
  const base = [{ k: "gu", label: "시군구" }, { k: "dong", label: "동", fmt: schDong }, { k: "name", label: "학교명" }, { k: "fond", label: "구분" }];
  const rowsOf = (knd) => schools.filter((s) => s.knd === knd).map((s) => ({ ...s, gu: schGu(s.path) }));
  schTable("sch-t-dong", [
    { k: "sido", label: "시·도" }, { k: "gu", label: "시군구" }, { k: "dong", label: "동", fmt: schDong },
    { k: "ele", label: "초", num: true, heat: true }, { k: "mid", label: "중", num: true, heat: true },
    { k: "high", label: "고", num: true, heat: true }, { k: "sum", label: "합산", num: true, heat: true, sort0: true },
  ], [...dongs.values()].filter((g) => g.sum > 0));
  schTable("sch-t-ele", [...base,
    ...[1, 2, 3, 4, 5, 6].map((i) => ({ k: `g${i}`, label: `${i}학년`, num: true, heat: true })),
    { k: "grow", label: "증감수(6학년−3학년)", num: true, heat: "div", fmt: schSigned, sort0: true },
    { k: "students", label: "학생 수", num: true, heat: true },
    { k: "per_class", label: "학급당", num: true, heat: true, fmt: one },
  ], rowsOf("초").map((r) => { (r.g || []).forEach((v, i) => { r[`g${i + 1}`] = v; }); return r; }));
  schTable("sch-t-mid", [...base, { k: "coedu", label: "남녀공학", fmt: schCoedu },
    { k: "grad", label: "졸업생 수", num: true, heat: true },
    { k: "sci", label: "과학고", num: true, heat: true },
    { k: "flang", label: "외고(외고+국제고)", num: true, heat: true },
    { k: "auto", label: "자사고", num: true, heat: true },
    { k: "tm", label: "합산", num: true, heat: true, sort0: true },
    { k: "tm_rate", label: "진학률(합산÷졸업생)", num: true, heat: true, fmt: pct },
    { k: "achieve", label: "학업성취", num: true, heat: true, fmt: ach },
  ], rowsOf("중"));
  schTable("sch-t-high", [...base, { k: "coedu", label: "남녀공학", fmt: schCoedu },
    { k: "grad", label: "졸업생 수", num: true, heat: true, sort0: !meta.snu_year },
    { k: "med", label: "의대(의치한수약)", num: true, heat: true },
    { k: "snu", label: "서울대", num: true, heat: true },
    { k: "sm", label: "서울대+의대", num: true, heat: true, sort0: !!meta.snu_year },
    { k: "achieve", label: "학업성취", num: true, heat: true, fmt: ach },
  ], rowsOf("고").map((r) => ({ ...r, sm: r.snu == null && r.med == null ? null : (r.snu || 0) + (r.med || 0) })));

  // ── 위 한 줄과 아래 안내 ──
  sub.textContent = `학교 ${schools.length.toLocaleString("ko-KR")}곳 · 국영수 학원 ${acaTotal.toLocaleString("ko-KR")}곳 · ` +
    "막대는 많은 순 TOP 7, 표는 칸 제목을 누르면 정렬";
  const day = (t) => { const x = new Date(t * 1000); return `${x.getFullYear()}.${String(x.getMonth() + 1).padStart(2, "0")}.${String(x.getDate()).padStart(2, "0")}`; };
  note.textContent = [
    "출처: 학교알리미(학교·학생 수·졸업생 진로), 나이스 학원교습소정보(학원)" + (meta.snu_year ? ", 베리타스알파(서울대·의대)." : "."),
    (meta.academy_at ? `학원: ${day(meta.academy_at)} 기준,` : "학원: 전국을 아직 다 받지 못했고,") +
      " 국영수(입시·검정 및 보습) 학원만 셌습니다(1인 교습소·예체능 학원 제외). 동을 못 찾은 학원은 '학원 많은 지역' 합계에만 들어갑니다.",
    meta.grade_year ? `학생 수: 학교알리미 ${meta.grade_year}년 공시. 증감수 = 6학년 − 3학년 (플러스면 고학년이 늘어나는 곳).` : "",
    meta.career_year
      ? `특목·자사고 진학: 학교알리미 공개용데이터 ${meta.career_year}년 공시 (${meta.career_year}년 2월 졸업생). ` +
        "과학고 숫자에 영재학교 진학은 따로 나오지 않아 빠져 있습니다."
      : "특목·자사고 진학: 자료가 아직 없습니다.",
    meta.achieve_term
      ? `학업성취: ${meta.achieve_term} 공시, 국어·영어·수학 A(우수) 비율의 전국 백분위(100 = 전국 최상위). 내신 기반이라 학교마다 시험 난이도 차이가 있어 보조 지표.`
      : "학업성취: 에듀데이터서비스 자료 신청 중 (받으면 표시).",
    meta.snu_year
      ? `서울대·의대: ${meta.snu_year}년 입시, 베리타스알파 집계, 상위권 학교 위주·공개 거부 학교 제외. 의대(의치한수약) = 의대·치대·한의대·수의대·약대 합격자 합계.`
      : "서울대·의대: 자료 입력 전 (베리타스알파 기사로 1년에 한 번 입력).",
    meta.unmatched?.length ? `맞추지 못한 학교: ${meta.unmatched.join(", ")}.` : "",
    wait ? `${wait}.` : "",
  ].filter(Boolean).join(" ");
}

// 가로 막대 끝에 값 (글자는 본문 색)
const schVals = {
  id: "schVals",
  afterDatasetsDraw(chart) {
    const { ctx } = chart, ds = chart.data.datasets[0], meta = chart.getDatasetMeta(0);
    ctx.save();
    ctx.font = "600 11px Pretendard Variable, sans-serif";
    ctx.fillStyle = css("--ink"); ctx.textAlign = "left"; ctx.textBaseline = "middle";
    meta.data.forEach((el, j) => ctx.fillText(Math.round(ds.data[j]).toLocaleString("ko-KR"), el.x + 6, el.y));
    ctx.restore();
  },
};

// n번 막대 (items: [{label, v, tip}]). 값이 없으면 막대 대신 안내 글
function schBar(n, items, color, unit, empty) {
  const id = `chart-sch${n}`;
  if (charts[id]) { charts[id].destroy(); delete charts[id]; }
  const canvas = document.getElementById(id), msg = document.getElementById(`sch-e${n}`);
  canvas.parentElement.hidden = !items.length;
  msg.hidden = !!items.length;
  msg.textContent = items.length ? "" : empty;
  if (!items.length) return;
  const muted = css("--muted"), rule = css("--rule"), ink = css("--ink");
  charts[id] = new Chart(canvas, {
    type: "bar",
    data: { labels: items.map((x) => x.label),
      datasets: [{ data: items.map((x) => x.v), backgroundColor: color, borderColor: color, borderRadius: 4, maxBarThickness: 24 }] },
    options: {
      indexAxis: "y", responsive: true, maintainAspectRatio: false, animation: false,
      layout: { padding: { right: 48 } },
      plugins: {
        legend: { display: false },
        tooltip: { cornerRadius: 10, padding: 10, displayColors: false,
          callbacks: { title: (its) => items[its[0].dataIndex].tip, label: (it) => `${Math.round(it.parsed.x).toLocaleString("ko-KR")}${unit}` } },
      },
      scales: {
        y: { ticks: { color: ink, autoSkip: false, font: { size: 11 } }, grid: { display: false } },
        x: { beginAtZero: true, ticks: { color: muted, precision: 0, maxTicksLimit: 5 }, grid: { color: rule }, border: { display: false } },
      },
    },
    plugins: [schVals],
  });
}

/* ── 표: 칸 제목 클릭 → 내림↔오름, 학교·동 이름 검색, 숫자 칸은 값 크기에 따라 옅은 색 ── */
// cols: [{k, label, num?, heat? (true | "div"), fmt?, sort0? (처음 정렬 칸)}]
function schTable(elId, cols, rows) {
  SCH.tables[elId] = { cols, rows };
  schDraw(elId);
}

function schSortNow(elId) {
  const { cols } = SCH.tables[elId];
  const c0 = cols.find((c) => c.sort0) || cols[0];
  const st = SCH.sort[elId];
  const col = (st && cols.find((c) => c.k === st.k)) || c0;
  return { col, dir: st && col.k === st.k ? st.dir : (c0.num ? -1 : 1) };
}

function schDraw(elId) {
  // 지금 그리면 검색어도 이미 최신이라, 이 표에 남은 검색 예약은 필요 없다 (다른 표의 예약은 그대로)
  clearTimeout(SCH.wait[elId]);
  delete SCH.wait[elId];
  const t = SCH.tables[elId];
  if (!t) return;
  const { cols, rows } = t;
  const { col, dir } = schSortNow(elId);
  const q = (SCH.q[elId] || "").replace(/\s/g, "");
  const has = (v) => String(v ?? "").replace(/\s/g, "").includes(q);
  const shown = q ? rows.filter((r) => has(r.name) || has(r.dong)) : rows.slice();
  const empty = (v) => v == null || v === "";
  shown.sort((a, b) => {
    const x = a[col.k], y = b[col.k];
    if (empty(x) || empty(y)) return empty(x) === empty(y) ? 0 : empty(x) ? 1 : -1;   // 빈 값은 늘 아래
    return (col.num ? x - y : schColl.compare(String(x), String(y))) * dir;
  });
  // 색 단계는 검색과 상관없이 이 지역 전체에서 가장 큰 값 기준
  const mx = {};
  for (const c of cols) if (c.heat) mx[c.k] = rows.reduce((m, r) => (r[c.k] == null ? m : Math.max(m, Math.abs(r[c.k]))), 0);
  const td = (c, r) => {
    const v = r[c.k];
    const txt = esc(c.fmt ? c.fmt(v) : c.num ? schN(v) : (v ?? "-"));
    if (!c.num) return `<td class="t">${txt}</td>`;
    if (!c.heat || v == null || v === 0 || !mx[c.k]) return `<td>${txt}</td>`;
    const hue = c.heat === "div" ? (v < 0 ? SCH_DOWN : SCH_UP) : SCH_HEAT;
    return `<td style="background:${alpha(hue, (0.05 + 0.4 * Math.abs(v) / mx[c.k]).toFixed(3))}">${txt}</td>`;
  };
  const th = (c) => `<th data-k="${c.k}" tabindex="0" title="눌러서 정렬" aria-sort="${c.k === col.k ? (dir < 0 ? "descending" : "ascending") : "none"}">${esc(c.label)}</th>`;
  document.getElementById(elId).innerHTML =
    `<table class="sup-t sch-t"><thead><tr>${cols.map(th).join("")}</tr></thead><tbody>` +
    (shown.length ? shown.map((r) => `<tr>${cols.map((c) => td(c, r)).join("")}</tr>`).join("")
      : `<tr><td colspan="${cols.length}">${rows.length ? "검색에 맞는 곳이 없습니다." : "이 지역에는 해당 학교가 없습니다."}</td></tr>`) +
    "</tbody></table>";
  document.getElementById(elId.replace("-t-", "-n-")).textContent =
    `${rows.length.toLocaleString("ko-KR")}곳 중 ${shown.length.toLocaleString("ko-KR")}곳`;
}

function schSortBy(th, keyboard) {
  const elId = th.closest(".sch-scroll")?.id, t = SCH.tables[elId];
  if (!t) return;
  const k = th.dataset.k, c = t.cols.find((x) => x.k === k);
  if (!c) return;
  const now = schSortNow(elId);
  SCH.sort[elId] = { k, dir: now.col.k === k ? -now.dir : (c.num ? -1 : 1) };   // 같은 칸이면 뒤집고, 새 칸은 숫자 내림·글자 오름부터
  schDraw(elId);
  if (keyboard) document.querySelector(`#${elId} th[data-k="${k}"]`)?.focus();
}

document.addEventListener("DOMContentLoaded", () => {
  const box = document.getElementById("re-school");
  if (!box) return;
  box.addEventListener("click", (e) => {
    const th = e.target.closest("th[data-k]");
    if (th) schSortBy(th, false);
  });
  box.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target.matches("th[data-k]")) { e.preventDefault(); schSortBy(e.target, true); }
  });
  box.addEventListener("input", (e) => {
    if (!e.target.matches(".sch-q")) return;
    const id = e.target.dataset.t;
    SCH.q[id] = e.target.value;
    // 표마다 따로 예약: 한 칸에서 치는 동안 다른 칸의 예약이 지워지지 않게
    clearTimeout(SCH.wait[id]);
    SCH.wait[id] = setTimeout(() => schDraw(id), SCH_TYPE_MS);
  });
});
