"use strict";
/* 부동산 > 미분양: 시·도청이 매달 올리는 '미분양주택 현황(업체별)' 파일의 단지 목록.
   왼쪽에서 고른 시·도/시·군·구의 단지를 시·군·구별로 묶어 보여 준다. 줄을 누르면 자세한 내용이 펼쳐진다.
   위 숫자(전체 미분양·지난달보다)는 국토부 통계(re.data.series.unsold, 시·군·구별)다.
   realestate.js의 re, esc, reRegion, reTitle와 migration.js의 MIG_SHORT를 함께 쓴다. */

const UNS = {
  data: null, loading: false, err: "",
  filter: "all",       // all | done(준공 후) | notyet(미준공)
  sort: "unsold",      // unsold(미분양 많은 순) | movein(입주 빠른 순) | name(이름 순)
  open: new Set(),     // 펼친 단지
};
const UNS_FULL = Object.fromEntries(Object.entries(MIG_SHORT).map(([full, short]) => [short, full]));
const unsN = (v) => Number(v).toLocaleString("ko-KR");
const unsKey = (s) => String(s || "").replace(/\s/g, "");

async function unsLoad() {
  if (UNS.data || UNS.loading) return;
  UNS.loading = true;
  try {
    const r = await fetch(window.STATIC_UNSOLD_URL || "/api/unsold", { cache: "no-cache" });
    const d = await r.json();
    if (!d || !d.sido) throw new Error("자료 모양이 다릅니다");
    for (const [k, sd] of Object.entries(d.sido)) sd.items.forEach((it, i) => { it._id = `${k}-${i}`; });
    if (window.STATIC_GEO_URL) d.map = true;   // 공개 사이트: 지도 위치는 Cloudflare의 작은 서버가 찾아 준다
    UNS.data = d;
    // 로컬: 처음엔 뒤에서 받는 중이라 비어 있을 수 있다 → 20초 뒤 한 번 더
    if (!Object.keys(d.sido).length && !window.STATIC_UNSOLD_URL) setTimeout(() => { UNS.data = null; unsLoad(); }, 20000);
  } catch (e) {
    UNS.err = String(e.message || e);
  } finally {
    UNS.loading = false;
    if (re.sub === "unsold") reRender();
  }
}

// 고른 지역 키 → {sido(짧은 이름), names(시·군·구 이름들, 비면 시·도 전체)}
function unsScope(key) {
  const r = reRegion(key);
  if (!r) return null;
  const top = key.split("/")[0];
  const sido = MIG_SHORT[top] || top;
  if (r.level === 0) return { sido, names: null };
  // 묶음(강남11개구 등)이나 시(구가 있는 시)를 고르면 그 아래 모든 이름
  const names = [r.name, ...re.data.regions.filter((x) => x.key.startsWith(key + "/")).map((x) => x.name)];
  return { sido, names: names.map(unsKey) };
}

function unsMatch(it, names, parentName) {
  if (!names) return true;
  const s = unsKey(it.sgg);
  // '천안시서북구' ↔ '서북구'(부모 '천안시') 또는 '천안시'(아래 구 모두)
  return names.some((n) => s === n || s === unsKey(parentName) + n || s.startsWith(n) && /시$/.test(n));
}

// 국토부 통계: 지역 키의 마지막 두 달 값
function unsMolit(key) {
  const p = key ? rePoints("unsold", key) : [];   // [['YYYY-MM-01', 값], ...]
  if (!p.length) return null;
  const [d, v] = p.at(-1), prev = p.at(-2);
  const sameRun = prev && reMonth(0) && (+d.slice(0, 4) * 12 + +d.slice(5, 7)) - (+prev[0].slice(0, 4) * 12 + +prev[0].slice(5, 7)) === 1;
  return { v, d: sameRun ? v - prev[1] : null, ym: `${+d.slice(0, 4)}년 ${+d.slice(5, 7)}월` };
}

const unsDelta = (d) => d == null ? "" : d === 0 ? `<span class="uns-d">±0</span>` :
  `<span class="uns-d ${d > 0 ? "up" : "down"}">${d > 0 ? "▲" : "▼"}${unsN(Math.abs(d))}</span>`;
const unsYM = (s) => s ? `${s.slice(2, 4)}.${s.slice(5, 7)}` : "";

function unsClear() { document.getElementById("re-unsold").hidden = true; }
const unsId = (it) => it._id;
const unsName = (it) => it.name || it.label || (it.group ? "비공개 단지" : it.addr.replace(/^경기도 /, "") || "이름 없음");
const unsEst = (it) => it.name_src === "kapt" ? `<span class="uns-est" title="파일에 이름이 없어 K-apt에서 찾아 붙인 이름">추정</span>` : "";

function unsRender(key) {
  document.getElementById("re-title").textContent = reTitle(key);
  document.getElementById("re-note").textContent = "";
  const box = document.getElementById("re-unsold"), body = document.getElementById("uns-body");
  box.hidden = false;
  document.getElementById("uns-map-box").hidden = true;   // 목록이 있는 지역이면 맨 아래에서 다시 켠다
  const sub = document.getElementById("re-sub");
  if (!UNS.data) {
    sub.textContent = UNS.err ? `미분양 단지 · 자료를 받지 못했습니다 (${UNS.err})` : "미분양 단지 · 불러오는 중…";
    body.innerHTML = "";
    unsLoad();
    return;
  }
  const sc = unsScope(key);
  if (!sc || key === "전국") {
    sub.textContent = "미분양 단지 · 왼쪽에서 시·도나 시·군·구를 골라 주세요";
    body.innerHTML = unsNation();
    return;
  }
  const sd = UNS.data.sido[sc.sido];
  if (!sd) {
    const why = UNS.data.not_yet?.[sc.sido] || UNS.data.errors?.[sc.sido] || "자료를 아직 받지 못했습니다";
    sub.textContent = `미분양 단지 · ${sc.sido}: ${why}`;
    body.innerHTML = `<p class="note">${esc(sc.sido)}는 단지 목록이 없습니다 — ${esc(why)}.</p>`;
    return;
  }
  const parent = reRegion(key)?.parent ? reRegion(reRegion(key).parent)?.name : "";
  let items = sd.items.filter((it) => unsMatch(it, sc.names, parent));
  const all = items.length;
  if (UNS.filter === "done") items = items.filter((it) => it.done === true);
  if (UNS.filter === "notyet") items = items.filter((it) => it.done === false);
  const mol = unsMolit(key);
  sub.innerHTML = "";
  sub.append(`미분양 단지 · 단지 목록 ${sd.month.replace("-", "년 ")}월 기준 · `);
  if (sd.post && /^https:\/\//.test(sd.post)) {
    const a = document.createElement("a"); a.href = sd.post; a.target = "_blank"; a.rel = "noopener";
    a.textContent = `${sc.sido} 공개 자료`; sub.append(a);
  } else sub.append(`${sc.sido} 공개 자료`);

  // 시·군·구별로 묶기
  const groups = new Map();
  for (const it of items) (groups.get(it.sgg) || groups.set(it.sgg, []).get(it.sgg)).push(it);
  const cmp = {
    unsold: (a, b) => (b.unsold ?? -1) - (a.unsold ?? -1) || (b.total || 0) - (a.total || 0),
    movein: (a, b) => String(a.movein || "9").localeCompare(String(b.movein || "9")),
    name: (a, b) => String(a.name || a.addr).localeCompare(String(b.name || b.addr), "ko"),
  }[UNS.sort];
  const top = key.split("/")[0];
  const gkeys = [...groups.keys()].sort((a, b) => {
    // 국토부 숫자가 없는 곳(양주시, 구로 나뉜 시 등)은 공개된 세대수로 견준다
    const size = (g) => unsMolit(unsMolitKey(top, g))?.v ?? groups.get(g).reduce((s, x) => s + (x.hidden ? 0 : x.unsold || 0), 0);
    const va = size(a), vb = size(b);
    return vb - va || a.localeCompare(b, "ko");
  });
  const head = mol ? `<div class="uns-top"><span>${esc(reTitle(key))} 전체 미분양</span> <b>${unsN(mol.v)}</b>세대 ` +
    `<span class="uns-sm">지난달보다</span> ${unsDelta(mol.d)} <span class="uns-sm">· 국토교통부 통계(${mol.ym})</span></div>` : "";
  const rows = gkeys.map((g) => {
    const list = groups.get(g).sort(cmp);
    const m = unsMolit(unsMolitKey(top, g));
    const open = list.filter((x) => !x.hidden).reduce((s, x) => s + (x.unsold || 0), 0);
    const gh = `<div class="uns-g"><b>${esc(g)}</b>` + (m ? ` <span class="uns-sm">전체 미분양 ${unsN(m.v)}세대</span> ${unsDelta(m.d)}` : "") +
      ` <span class="uns-sm">· 공개 ${unsN(open)}세대${list.some((x) => x.sum) ? "" : ` · ${list.length}곳`}</span></div>`;
    return gh + list.map(unsRow).join("");
  }).join("");
  const hid = items.filter((x) => x.hidden).length;
  const cnt = (a) => a.filter((x) => !x.sum).length;   // 인천의 구별 합계 줄은 단지로 세지 않는다
  const view = `${key}|${UNS.filter}|${UNS.sort}`;   // 같은 목록을 다시 그릴 때(단지 펼치기)는 보던 자리를 지킨다
  const keep = UNS.view === view ? body.querySelector(".uns-list")?.scrollTop || 0 : 0;
  UNS.view = view;
  body.innerHTML = head +
    `<div class="uns-bar"><div class="seg" id="uns-filter" role="group" aria-label="준공 여부">` +
    [["all", "전체"], ["done", "준공 후"], ["notyet", "미준공"]].map(([k, t]) =>
      `<button type="button" data-k="${k}" class="${UNS.filter === k ? "on" : ""}">${t}</button>`).join("") + `</div>` +
    `<select id="uns-sort" aria-label="정렬">` + [["unsold", "미분양 많은 순"], ["movein", "입주 빠른 순"], ["name", "이름 순"]].map(([k, t]) =>
      `<option value="${k}"${UNS.sort === k ? " selected" : ""}>${t}</option>`).join("") + `</select></div>` +
    `<p class="uns-legend"><span class="uns-dot done"></span>준공 후 미분양 <span class="uns-dot notyet"></span>미준공 ${items.some((x) => x.done == null) ? '<span class="uns-dot unk"></span>모름 ' : ""}· ` +
    (items.some((x) => x.sum) && !cnt(items) ? "단지 이름 비공개" : `단지 ${unsN(cnt(items))}곳`) + `${items.length !== all && !items.some((x) => x.sum) ? ` (전체 ${unsN(all)}곳 중)` : ""}${hid ? ` · 세대수 비공개 ${unsN(hid)}곳` : ""}</p>` +
    (items.length ? `<div class="uns-list">${rows}</div>` : `<p class="note">해당하는 단지가 없습니다.</p>`) +
    (sd.note ? `<p class="note">${esc(sd.note)}</p>` : "") +
    `<p class="note">단지 목록은 ${esc(sc.sido)}청이 매달 공개하는 '미분양주택 현황(업체별)' 파일입니다. 건설사가 공개를 원하지 않은 단지는 세대수가 '비공개'로 나오고, ` +
    `일부는 위치도 빠져 있습니다. 그래서 공개된 세대수를 더해도 국토교통부 전체 미분양보다 적을 수 있습니다. ` +
    `단지 이름이 파일에 없으면 같은 동의 K-apt 단지 중 입주 시기·세대수가 맞는 것을 붙였고, 이름 옆에 '추정'이라고 적었습니다.</p>`;
  const list = body.querySelector(".uns-list");
  if (list && keep) list.scrollTop = keep;
  if (UNS.data.map && sd.items.some((x) => x.addr || x.dong)) umapShow(sc.sido, sd.items, items, `${key}|${UNS.filter}`);   // 지도 (unsoldmap.js)
}

// 시·군·구 이름 → 국토부 통계 지역 키 (realestate.js가 KB 지역 키로 맞춰 둔 것 중에서)
function unsMolitKey(top, sgg) {
  const s = unsKey(sgg), cand = re.data.regions.filter((r) => r.key.startsWith(top + "/"));
  const hit = cand.find((r) => unsKey(r.name) === s) || cand.find((r) => s.endsWith(unsKey(r.name)) && unsKey(reRegion(r.parent)?.name || "") + unsKey(r.name) === s)
    || cand.find((r) => s.startsWith(unsKey(r.name)) && /시$/.test(r.name));
  return hit ? hit.key : "";
}

function unsRow(it) {
  const id = unsId(it), name = unsName(it), est = unsEst(it);
  const meta = [it.dong, it.movein ? `입주 ${unsYM(it.movein)}` : ""].filter(Boolean).join(" · ");
  const right = it.hidden || it.unsold == null ? `<span class="uns-hid">비공개</span>` :
    `<b>${unsN(it.unsold)}</b>세대 ${it.prev != null ? unsDelta(it.unsold - it.prev) : ""}`;
  const isOpen = UNS.open.has(id);
  const det = isOpen ? unsDetail(it) : "";
  return `<div class="uns-row${isOpen ? " open" : ""}" data-id="${esc(id)}" role="button" tabindex="0" aria-expanded="${isOpen}">` +
    `<span class="uns-dot ${it.done === false ? "notyet" : it.done == null ? "unk" : "done"}"></span>` +
    `<span class="uns-name"><b>${esc(name)}</b>${est} <span class="uns-sm">${esc(meta)}</span></span>` +
    `<span class="uns-num">${right}</span></div>` + det;
}

// 자세한 내용: 목록에서 펼친 칸과 지도 팝업이 같이 쓴다
function unsDetail(it) {
  const areas = (it.areas || []).filter((a) => a[1] != null);
  return `<div class="uns-det">` +
      (it.addr ? `<p>${esc(it.addr)}</p>` : "") +
      `<dl><div><dt>미분양</dt><dd>${it.unsold == null ? "비공개" : unsN(it.unsold) + "세대"}</dd></div>` +
      `<div><dt>분양 세대</dt><dd>${it.total ? unsN(it.total) + "세대" : "-"}</dd></div>` +
      `<div><dt>준공 여부</dt><dd>${it.done === true ? "준공" : it.done === false ? "미준공" : "-"}</dd></div>` +
      `<div><dt>입주(예정)</dt><dd>${it.movein ? it.movein.replace("-", ".") : "-"}</dd></div>` +
      `<div><dt>전월 미분양</dt><dd>${it.prev == null ? "-" : unsN(it.prev) + "세대"}</dd></div></dl>` +
      ((it.builder || it.developer) ? `<p class="uns-sm">시공 · 시행: ${esc([it.builder, it.developer].filter(Boolean).join(" · "))}</p>` : "") +
      (areas.length ? `<table class="uns-area"><thead><tr><th>전용면적(㎡)</th><th>분양</th><th>미분양</th></tr></thead><tbody>` +
        areas.map((a) => `<tr><td>${esc(String(a[0]).replace(/(\.\d{2})\d+/, "$1"))}</td><td>${unsN(a[1])}</td><td>${a[2] == null ? "비공개" : unsN(a[2])}</td></tr>`).join("") +
        `</tbody></table>` : "") + `</div>`;
}

// 전국: 시·도별 요약 (단지 수, 공개 세대, 기준월)
function unsNation() {
  const d = UNS.data, rows = [];
  for (const [full, short] of Object.entries(MIG_SHORT)) {
    const sd = d.sido[short];
    const m = unsMolit(full);
    if (sd) {
      const open = sd.items.reduce((s, x) => s + (x.hidden ? 0 : x.unsold || 0), 0);
      rows.push(`<tr><td>${esc(short)}</td><td>${m ? unsN(m.v) : "-"}</td><td>${sd.items.some((x) => x.sum) ? "구별 합계만" : unsN(sd.items.length) + "곳"}</td><td>${unsN(open)}</td><td>${esc(sd.month)}</td></tr>`);
    } else {
      rows.push(`<tr class="uns-no"><td>${esc(short)}</td><td>${m ? unsN(m.v) : "-"}</td><td colspan="3">${esc(d.not_yet?.[short] || d.errors?.[short] || "자료 없음")}</td></tr>`);
    }
  }
  return `<table class="uns-nat"><thead><tr><th>시·도</th><th>전체 미분양(국토부)</th><th>단지 목록</th><th>공개 미분양</th><th>목록 기준월</th></tr></thead>` +
    `<tbody>${rows.join("")}</tbody></table>`;
}

document.addEventListener("DOMContentLoaded", () => {
  const box = document.getElementById("re-unsold");
  if (!box) return;
  box.addEventListener("click", (e) => {
    const f = e.target.closest("#uns-filter [data-k]");
    if (f) { UNS.filter = f.dataset.k; reRender(); return; }
    const row = e.target.closest(".uns-row");
    if (row) { const id = row.dataset.id; const show = !UNS.open.has(id); show ? UNS.open.add(id) : UNS.open.delete(id); reRender(); if (show && UNS.data?.map) umapFocus(id); }
  });
  box.addEventListener("keydown", (e) => {
    const row = e.target.closest(".uns-row");
    if (row && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); row.click(); }
  });
  box.addEventListener("change", (e) => { if (e.target.id === "uns-sort") { UNS.sort = e.target.value; reRender(); } });
});
