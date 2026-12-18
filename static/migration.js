"use strict";
/* 부동산 > 인구이동: 고른 지역과 다른 시·군·구 사이에 오간 사람 수 (통계청, 최신 연도 1년 합계).
   왼쪽 표(칸 안 막대, 제목 눌러 정렬) + 오른쪽 TOP 10 막대. 정렬 버튼이 표와 막대를 함께 바꾼다.
   realestate.js의 re, esc, reRegion, reTitle와 app.js의 charts, css, alpha를 함께 쓴다. */

const MIG = {
  data: null,          // {year, names: ['경기도/고양시', ...], flows: [[전출지, 전입지, 사람 수], ...]}
  sort: { k: "in", dir: -1 },   // 처음엔 전입 많은 순 (참고 사진과 같음)
  cache: {},           // 지역 키 → 계산한 줄 (지역을 다시 고를 때 빨리)
};
const MIG_TOP = 10;
// 정렬 버튼: 전입·전출·순유입은 많은 순, 순유출은 순유입이 작은(마이너스가 큰) 순
const MIG_BTN = { in: ["in", -1], out: ["out", -1], net: ["net", -1], neg: ["net", 1] };
const MIG_SHORT = { "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "광주광역시": "광주",
  "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원",
  "충청북도": "충북", "충청남도": "충남", "전북특별자치도": "전북", "전라남도": "전남", "경상북도": "경북",
  "경상남도": "경남", "제주특별자치도": "제주" };
const migLabel = (path) => {
  const [sido, name] = path.split("/");
  return sido === name ? (MIG_SHORT[sido] || sido) : `${MIG_SHORT[sido] || sido} ${name}`;   // '세종특별자치시/세종특별자치시' → '세종'
};
const migN = (v) => v.toLocaleString("ko-KR");
const migSigned = (v) => (v > 0 ? "+" : "") + migN(v);

function migLoad(d) {
  if (d && Array.isArray(d.names) && Array.isArray(d.flows)) { MIG.data = d; MIG.cache = {}; }
}

// KB 지역 키 → 인구이동 자료의 지역 번호들. {ids, used, note}
// - 시·도: 그 아래 시·군·구 모두 / 강남11개구 같은 묶음: 아래 구를 모두
// - '제주·서귀포'처럼 묶인 이름: 각각 / 시 아래 구(수원시 장안구 등): 자료가 시 단위라 시 전체로
function migIds(key) {
  const names = MIG.data.names, at = {};
  names.forEach((n, i) => { at[n] = i; });
  const r = reRegion(key);
  if (!r) return { ids: [] };
  if (r.level === 0) return { ids: names.flatMap((n, i) => (n.startsWith(key + "/") ? [i] : [])) };
  if (/개구$/.test(r.name)) {
    const ids = new Set();
    for (const k of re.data.regions.filter((x) => x.parent === key)) for (const i of migIds(k.key).ids) ids.add(i);
    return { ids: [...ids] };
  }
  const parts = key.split("/").filter((x) => !/개구$/.test(x));
  const top = parts[0], last = parts.pop(), base = parts.join("/") + "/";
  const find = (b, n) => [n, n + "시", n.replace(/시$/, "")].map((x) => b + x).find((c) => at[c] != null);
  if (last.includes("·")) {
    const hits = last.split("·").map((n) => find(top + "/", n));
    return { ids: hits.filter(Boolean).map((h) => at[h]) };
  }
  const hit = find(base, last);
  if (hit) return { ids: [at[hit]] };
  if (parts.length >= 2) {   // 시 아래 구: 시 전체 값
    const city = find(top + "/", parts[parts.length - 1]);
    if (city) return { ids: [at[city]], used: city, note: `통계청 자료에 구별 숫자가 없어 ${migLabel(city)} 전체 값입니다.` };
  }
  return { ids: [] };
}

// 고른 지역 밖의 상대 지역마다 {name, label, out(고른 곳 → 상대), in(상대 → 고른 곳), net}
function migRows(key) {
  if (MIG.cache[key]) return MIG.cache[key];
  const sel = migIds(key), mine = new Set(sel.ids), acc = new Map();
  const get = (i) => { let x = acc.get(i); if (!x) acc.set(i, (x = { out: 0, in: 0 })); return x; };
  for (const [a, b, n] of MIG.data.flows) {
    if (mine.has(a) && !mine.has(b)) get(b).out += n;
    else if (mine.has(b) && !mine.has(a)) get(a).in += n;
  }
  const rows = [...acc].map(([i, x]) => ({ name: MIG.data.names[i], label: migLabel(MIG.data.names[i]), out: x.out, in: x.in, net: x.in - x.out }));
  return (MIG.cache[key] = { rows, note: sel.note, empty: !sel.ids.length });
}

function migSorted(rows) {
  const { k, dir } = MIG.sort;
  return rows.slice().sort((a, b) => (a[k] - b[k]) * dir || (b.in + b.out) - (a.in + a.out));
}

function migClear() {
  if (charts["chart-mig"]) { charts["chart-mig"].destroy(); delete charts["chart-mig"]; }
}

function migRender(key) {
  document.getElementById("re-title").textContent = reTitle(key);
  const box = document.getElementById("re-mig"), note = document.getElementById("re-note");
  note.textContent = "";
  box.hidden = false;
  if (!MIG.data) {
    migClear();
    document.getElementById("re-sub").textContent = "인구이동 · 자료를 아직 받지 못했습니다";
    document.getElementById("mig-body").hidden = true;
    return;
  }
  document.getElementById("re-sub").textContent = `인구이동 · ${MIG.data.year}년 1년 합계 (통계청 국내인구이동통계)`;
  const { rows, note: why, empty } = migRows(key);
  document.getElementById("mig-body").hidden = empty;
  document.getElementById("mig-why").textContent = empty
    ? `${reTitle(key)}은(는) ${MIG.data.year}년 통계청 자료에 없는 지역입니다 (그 뒤에 새로 생긴 구 등).`
    : (why || "");
  document.getElementById("mig-why").hidden = !(empty || why);
  if (empty) { migClear(); return; }
  for (const b of document.querySelectorAll("#mig-sort [data-k]")) {
    const [k, dir] = MIG_BTN[b.dataset.k];
    b.classList.toggle("on", MIG.sort.k === k && MIG.sort.dir === dir);
  }
  const shown = migSorted(rows);
  migTable(shown);
  migChart(shown.slice(0, MIG_TOP));
}

// 표: 숫자 칸에 값 크기만큼 옅은 막대 (전출 파랑 · 전입 빨강 · 순유입 +청록 / −회색)
function migTable(rows) {
  const up = css("--up"), down = css("--down"), kr = css("--kr"), muted = css("--muted");
  const mx = { out: 0, in: 0, net: 0 };
  for (const r of rows) { mx.out = Math.max(mx.out, r.out); mx.in = Math.max(mx.in, r.in); mx.net = Math.max(mx.net, Math.abs(r.net)); }
  const bar = (v, m, c) => {
    const w = m ? Math.round(100 * Math.abs(v) / m) : 0;
    return w ? `background:linear-gradient(to right, ${alpha(c, 0.22)} ${w}%, transparent ${w}%)` : "";
  };
  const { k, dir } = MIG.sort;
  const th = (key, label) => `<th data-k="${key}" tabindex="0" title="눌러서 정렬" aria-sort="${k === key ? (dir < 0 ? "descending" : "ascending") : "none"}">${label}</th>`;
  document.getElementById("mig-table").innerHTML =
    `<table class="sup-t sch-t mig-t"><thead><tr><th>순위</th><th class="t">상대 지역</th>${th("out", "전출")}${th("in", "전입")}${th("net", "순유입")}</tr></thead><tbody>` +
    rows.map((r, i) => `<tr><td>${i + 1}</td><td class="t">${esc(r.label)}</td>` +
      `<td style="${bar(r.out, mx.out, down)}">${migN(r.out)}</td>` +
      `<td style="${bar(r.in, mx.in, up)}">${migN(r.in)}</td>` +
      `<td class="${r.net < 0 ? "neg" : ""}" style="${bar(r.net, mx.net, r.net < 0 ? muted : kr)}">${migSigned(r.net)}</td></tr>`).join("") +
    "</tbody></table>";
  document.getElementById("mig-n").textContent = `${migN(rows.length)}곳`;
}

// TOP 10 막대: 지역마다 전출·전입·순유입 세 막대 (순유입은 마이너스면 아래로)
function migChart(top) {
  migClear();
  const name = { in: "전입", out: "전출", net: "순유입" }[MIG.sort.k];
  document.getElementById("mig-chart-title").textContent =
    `${MIG.sort.k === "net" && MIG.sort.dir > 0 ? "순유출" : name} 많은 지역 TOP ${top.length}`;
  const muted = css("--muted"), rule = css("--rule"), ink = css("--ink");
  const sets = [["out", "전출", css("--down")], ["in", "전입", css("--up")], ["net", "순유입", css("--kr")]];
  charts["chart-mig"] = new Chart(document.getElementById("chart-mig"), {
    type: "bar",
    data: {
      labels: top.map((r) => r.label),
      datasets: sets.map(([k, label, c]) => ({ label, data: top.map((r) => r[k]), backgroundColor: c, borderRadius: 3, maxBarThickness: 22 })),
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { position: "top", align: "end", labels: { color: ink, boxWidth: 12, boxHeight: 12, useBorderRadius: true, borderRadius: 3 } },
        tooltip: { cornerRadius: 10, padding: 10,
          callbacks: { label: (it) => ` ${it.dataset.label} ${it.datasetIndex === 2 ? migSigned(it.parsed.y) : migN(it.parsed.y)}명` } },
      },
      scales: {
        x: { ticks: { color: ink, autoSkip: false, maxRotation: 50, font: { size: 11 } }, grid: { display: false } },
        y: { ticks: { color: muted, maxTicksLimit: 6, callback: (v) => migN(v) }, grid: { color: rule }, border: { display: false } },
      },
    },
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const box = document.getElementById("re-mig");
  if (!box) return;
  document.getElementById("mig-sort").addEventListener("click", (e) => {
    const b = e.target.closest("[data-k]"); if (!b) return;
    const [k, dir] = MIG_BTN[b.dataset.k];
    MIG.sort = { k, dir };
    if (re.region) migRender(re.region);
  });
  // 표 제목: 같은 칸을 다시 누르면 뒤집기, 새 칸은 많은 순부터
  const byTh = (th) => {
    const k = th.dataset.k;
    MIG.sort = { k, dir: MIG.sort.k === k ? -MIG.sort.dir : -1 };
    if (re.region) migRender(re.region);
    document.querySelector(`#mig-table th[data-k="${k}"]`)?.focus();
  };
  document.getElementById("mig-table").addEventListener("click", (e) => { const th = e.target.closest("th[data-k]"); if (th) byTh(th); });
  document.getElementById("mig-table").addEventListener("keydown", (e) => {
    const th = e.target.closest("th[data-k]");
    if (th && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); byTh(th); }
  });
});
