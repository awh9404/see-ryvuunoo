"use strict";
/* 부동산 탭 > 급지
   위: 아파트 구성 표 (구·군마다 전세가율·아파트 수·평균 연식·노후도·평형 분포, stock.py output)
   아래: 급지표 — 동마다 '84㎡ 이상 거래 중 비싼 쪽 20%의 가운데 평당가'(보정 없는 실제 가격)를 100만 원 구간 줄에 넣은 표.
   줄 = 평당가(옆에 84㎡ 가격), 칸 = 고른 지역의 바로 아래 지역, 칸 안 = 동 이름 (비싼 것부터).
   자료: /api/grade (grade.py output). realestate.js(re, reRegion, reTitle, reName, esc)를 함께 쓴다. */

const GRD = { data: null, failed: false, known: new Set() };
const GRD_STEP = 100;    // 만 원
const GRD_PY = 34;       // 84㎡ ≈ 34평 (공급)

function grdLoad(d) {
  GRD.known = new Set([...Object.keys(d.regions), ...(d.pending || [])]);
  GRD.data = d;
}

// KB 지역 키 → 실거래 지역 경로 ('서울특별시/강남11개구/강남구' → '서울특별시/강남구', '경상남도/양산' → '경상남도/양산시')
function grdPath(key) {
  const parts = key.split("/").filter((x) => !/개구$/.test(x));
  const last = parts.pop(), base = parts.length ? parts.join("/") + "/" : "";
  const cands = [last, last + "시", last.replace(/시$/, "")].map((x) => base + x);
  const has = (p) => [...GRD.known].some((k) => k === p || k.startsWith(p + "/"));
  return cands.find(has) || cands[0];
}

// 칸이 될 지역: 바로 아래 지역들 ('강남11개구' 같은 묶음은 풀어서). 아래가 없으면 그 지역 하나
function grdColumns(key) {
  const kids = (k) => re.data.regions.filter((r) => r.parent === k).flatMap((r) => (/개구$/.test(r.name) ? kids(r.key) : [r]));
  const list = kids(key);
  return list.length ? list : [reRegion(key)];
}

// 칸 순서용 지역 값: 동 평당가를 거래 건수로 가중 평균
function grdMean(dongs) {
  let sum = 0, n = 0;
  for (const d of dongs) if (d.pp != null) { sum += d.pp * d.n; n += d.n; }
  return n ? sum / n : -1;
}

// 평형 이름: 국토부 구분 40/60/85/135㎡ (2026-12-17 사용자), 괄호는 공급 평수
const GRD_AREA = [["초소형", "17평 이하", "전용 40㎡ 이하"], ["소형", "18~25평", "전용 40~60㎡"], ["중소형", "26~34평", "전용 60~85㎡"],
  ["중대형", "35~54평", "전용 85~135㎡"], ["대형", "55평 이상", "전용 135㎡ 초과"]];
const GRD_AREA_MIN = 0.9;   // 평형 정보를 이만큼은 받아야 비율을 보여준다 (일부만으로 낸 비율은 틀리므로)
const GRD_APT_MIN = 0.7;    // 단지 정보를 이만큼은 받아야 아파트 수·연식을 보여준다
const GRD_AGE = ["분양권", "10년 이하", "11~20년", "21~30년", "30년 초과"];

// 고른 지역 아래 시·군·구의 건수를 모두 더한다 (구가 있는 시도 한 줄로)
function grdStockOf(key) {
  const p = grdPath(key), sum = { n: 0, age: 0, ages: [0, 0, 0, 0], plan: 0, area: [0, 0, 0, 0, 0], guess: 0, noarea: 0, wait: 0, left: 0 };
  for (const [path, d] of Object.entries(GRD.data.stock || {})) {
    if (path !== p && !path.startsWith(p + "/")) continue;
    for (const k of ["n", "age", "plan", "guess", "noarea", "wait", "left"]) sum[k] += d[k];
    for (const k of ["ages", "area"]) d[k].forEach((v, i) => { sum[k][i] += v; });
  }
  return sum.n + sum.left ? sum : null;
}

// KB 전세가율 최신 달 [값, 'YYYY-MM-01']. 없으면 null
function grdRatio(key) {
  const p = rePoints("ratio", key);
  return p.length ? [p[p.length - 1][1], p[p.length - 1][0]] : null;
}

function grdStock(regions) {
  const rows = regions.map((r) => ({ r, d: grdStockOf(r.key), ratio: grdRatio(r.key) })).filter((x) => x.d);
  const box = document.getElementById("grd-stock"), note = document.getElementById("grd-stock-note");
  if (!rows.length) { box.innerHTML = ""; note.textContent = "아파트 구성 자료는 아직 받지 않았습니다."; return; }
  // 비율 칸: 클수록 진하게
  const cell = (v, total, color, unit) => {
    if (!total) return "<td>-</td>";
    const pct = v / total * 100;
    return `<td style="background:color-mix(in srgb, ${color} ${Math.round(Math.min(pct, 60) * 0.9)}%, transparent)" title="${v.toLocaleString("ko-KR")}${unit}">${Math.round(pct)}%</td>`;
  };
  const sum = (a) => a.reduce((x, y) => x + y, 0);
  box.innerHTML = `<table class="grd-s"><thead><tr><th rowspan="2" scope="col">구·군</th><th rowspan="2" scope="col">전세가율</th>` +
    `<th rowspan="2" scope="col">아파트 수</th><th rowspan="2" scope="col">평균 연식</th>` +
    `<th colspan="5" scope="colgroup">연식 분포 (노후도)</th><th colspan="5" scope="colgroup">평형 분포</th></tr><tr>` +
    GRD_AGE.map((x) => `<th scope="col">${x}</th>`).join("") +
    GRD_AREA.map(([a, b, c]) => `<th scope="col" title="${c}">${a}<br><small>(${b})</small></th>`).join("") + "</tr></thead><tbody>" +
    rows.map(({ r, d, ratio }) => {
      const all = d.n + d.plan, hh = sum(d.area);
      if (!d.n || d.n / (d.n + d.left) < GRD_APT_MIN) {
        return `<tr><th scope="row">${esc(reName(r))}</th><td>${ratio ? Math.round(ratio[0]) + "%" : "-"}</td>` +
          `<td colspan="12" class="grd-wait">단지 정보 받는 중 (${d.n.toLocaleString("ko-KR")} / ${(d.n + d.left).toLocaleString("ko-KR")}곳)</td></tr>`;
      }
      return `<tr><th scope="row">${esc(reName(r))}</th><td>${ratio ? Math.round(ratio[0]) + "%" : "-"}</td>` +
        `<td title="완공 ${d.n}곳 + 분양권 ${d.plan}곳">${all.toLocaleString("ko-KR")}</td><td>${Math.round(d.age / d.n)}년</td>` +
        [d.plan, ...d.ages].map((v) => cell(v, all, "#e0525e", "곳")).join("") +
        (d.wait <= d.n * (1 - GRD_AREA_MIN) ? d.area.map((v) => cell(v, hh, "#7b61d1", "세대")).join("")
          : `<td colspan="5" class="grd-wait">받는 중 (${(d.n - d.wait).toLocaleString("ko-KR")} / ${d.n.toLocaleString("ko-KR")}곳)</td>`) + "</tr>";
    }).join("") + "</tbody></table>";
  const ym = rows.map((x) => x.ratio?.[1]).filter(Boolean).sort().pop();
  const no = sum(rows.map((x) => x.d.noarea)), guess = sum(rows.map((x) => x.d.guess)), wait = sum(rows.map((x) => x.d.wait)), left = sum(rows.map((x) => x.d.left)), n = sum(rows.map((x) => x.d.n));
  note.textContent = `전세가율은 KB부동산${ym ? ` ${ym.slice(0, 7).replace("-", ".")}` : ""} 값입니다. 아파트 수·평균 연식·연식 분포는 단지 수, 평형 분포는 세대수 기준입니다 (K-apt, 임대 포함).` +
    " 평형은 국토교통부 공동주택 공시가격(2026.1.1)의 전용면적으로 나눴습니다." +
    (guess ? ` 여기에 없는 ${guess.toLocaleString("ko-KR")}곳은 K-apt 평형을 쓰고, 40㎡ 경계만 비슷한 단지의 비율로 나눴습니다.` : "") +
    " 분양권은 아직 입주하지 않은 분양 단지입니다 (한국부동산원 입주예정)." +
    (no ? ` 완공 ${n.toLocaleString("ko-KR")}곳 중 ${no.toLocaleString("ko-KR")}곳은 평형별 세대수가 자료에 없거나 전체 세대수와 안 맞아 평형 분포에서 뺐습니다.` : "") +
    (wait ? ` ${wait.toLocaleString("ko-KR")}곳은 평형 자료를 아직 받지 못했습니다.` : "") +
    (left ? ` 아직 받지 못한 단지 ${left.toLocaleString("ko-KR")}곳은 빠져 있습니다.` : "");
}

// 2026년 인천 개편으로 없어진 구 → 새 구 (실거래·단지 자료는 새 구로만 나온다)
const GRD_OLD = { "인천광역시/중구": "제물포구·영종구", "인천광역시/동구": "제물포구", "인천광역시/서구": "서해구·검단구" };

const grdEok = (pp) => (pp * GRD_PY / 10000).toFixed(1) + "억";

function grdRender(key) {
  const box = document.getElementById("re-grade");
  const sub = document.getElementById("re-sub"), note = document.getElementById("re-note");
  document.getElementById("re-title").textContent = `${reTitle(key)} 급지`;
  const stop = (msg) => { box.hidden = true; sub.textContent = msg; note.textContent = ""; };
  if (!GRD.data) return stop(GRD.failed ? "급지 자료를 불러오지 못했습니다." : "급지 자료를 불러오는 중…");

  if (GRD_OLD[key]) return stop(`2026년에 ${GRD_OLD[key]}로 바뀐 곳입니다. 왼쪽 목록에서 새 구를 골라 주세요.`);

  const missing = [], cols = [];
  for (const r of grdColumns(key)) {
    if (GRD_OLD[r.key]) continue;
    const p = grdPath(r.key), dongs = [];
    for (const [path, list] of Object.entries(GRD.data.regions)) {
      if (path !== p && !path.startsWith(p + "/")) continue;
      for (const [name, [pp, n, months, alt]] of Object.entries(list)) dongs.push({ name, pp, n, months, alt });
    }
    if (dongs.length) cols.push({ r, name: reName(r), dongs: dongs.sort((a, b) => b.pp - a.pp) });
    else missing.push(reName(r));
  }
  cols.sort((a, b) => grdMean(b.dongs) - grdMean(a.dongs));   // 비싼 지역부터
  if (!cols.length) return stop("이 지역은 아직 실거래 가격을 받지 않았습니다.");

  const step = (d) => Math.floor(d.pp / GRD_STEP) * GRD_STEP;
  const priced = cols.flatMap((c) => c.dongs).filter((d) => d.pp != null);
  if (!priced.length) return stop("거래가 너무 적어 급지를 나눌 수 없습니다.");
  const top = Math.max(...priced.map(step)), bottom = Math.min(...priced.map(step));
  const tag = (d) => {
    const t = d.pp == null ? `거래 ${d.n}건 (최근 24개월, 모든 평수)`
      : d.alt ? `평당 ${d.pp.toLocaleString("ko-KR")}만 원 · 84㎡로 치면 ${grdEok(d.pp)} · 모든 평수 거래 ${d.n.toLocaleString("ko-KR")}건 (최근 ${d.months}개월) · 84㎡ 이상 거래가 부족한 동`
      : `평당 ${d.pp.toLocaleString("ko-KR")}만 원 · 84㎡로 치면 ${grdEok(d.pp)} · 84㎡ 이상 거래 ${d.n.toLocaleString("ko-KR")}건 (최근 ${d.months}개월)`;
    return `<span class="grd-d" title="${esc(`${d.name}: ${t}`)}">${esc(d.name)}${d.alt ? "*" : ""}</span>`;
  };
  const row = (head, pick, attr = "") => `<tr${attr}><th scope="row">${head}</th>` +
    cols.map((c) => `<td>${c.dongs.filter(pick).map(tag).join(", ")}</td>`).join("") + "</tr>";
  let body = "";
  for (const s of [...new Set(priced.map(step))].sort((a, b) => b - a)) {   // 동이 있는 구간만 (빈 줄은 만들지 않는다)
    // 비쌈(빨강) → 싼 쪽(파랑)
    const t = top === bottom ? 0 : (top - s) / (top - bottom);
    const hue = `color-mix(in srgb, #3b7be0 ${Math.round(t * 100)}%, #e0525e)`;
    body += row(`<b>${s.toLocaleString("ko-KR")}</b> <small>(${grdEok(s)})</small>`, (d) => d.pp != null && step(d) === s, ` style="--g:${hue}"`);
  }
  if (cols.some((c) => c.dongs.some((d) => d.pp == null))) body += row("자료 부족", (d) => d.pp == null, ' class="grd-few"');
  grdStock(cols.map((c) => c.r));
  document.getElementById("grd-table").innerHTML = `<table class="grd-t${cols.length === 1 ? " one" : ""}"><thead><tr><th scope="col">평당가 <small>(84㎡)</small></th>` +
    cols.map((c) => `<th scope="col">${esc(c.name)}</th>`).join("") + `</tr></thead><tbody>${body}</tbody></table>`;
  box.hidden = false;
  sub.textContent = "급지표는 위로 갈수록 비싼 동네입니다 · 평당가 단위 만 원 · 동 이름에 마우스를 올리면 자세한 값이 나옵니다";
  note.textContent = "그 동네에서 비싸게 팔리는 아파트가 얼마인지로 나눈 표입니다. 최근 12개월 84㎡ 이상(전용 80㎡ 이상) 아파트 매매 중 평당가가 비싼 쪽 20%의 가운데 값이고, 연식은 보정하지 않았습니다." +
    " 새 아파트가 들어온 동은 높게 나올 수 있습니다. 평당가는 공급면적 기준이고, 괄호 안은 84㎡(34평)로 바꾼 가격입니다. 12개월에 84㎡ 이상 거래가 5건 미만이면 24개월로 늘려 봅니다." +
    " 그래도 모자란 동은 모든 평수로 계산해 이름 뒤에 *를 붙였고, 모든 평수로도 5건 미만이면 '자료 부족'에 넣었습니다. 출처: 국토교통부 실거래가" +
    (GRD.data.updated_at ? ` (${GRD.data.updated_at} 받음)` : "") + "." +
    (missing.length ? ` 아직 받지 않은 곳: ${missing.join(", ")}.` : "");
}
