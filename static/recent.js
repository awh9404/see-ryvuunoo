// 탭 줄 아래 날짜 줄: 지난 2주 동안 새로 들어온 통계(●) ~ 오늘 ~ 다음 2주 안에 나올 통계(○)
// 예정일은 지표일정 표의 규칙으로 계산한 대략의 날짜. + [기록 ▾] 새 자료 받은 시각 표, [지표일정 ▾] 발표일정 표 (둘 중 하나만 펼침)
(() => {
  const SPAN = 14;    // 오늘 앞뒤로 며칠
  const DAY = 86400000;
  const sortState = { key: "seen_at", desc: true };
  let items = [];

  // 발표 규칙 (지표일정 표와 같은 내용). d: [시작일, 끝일] (끝일 < 시작일이면 다음 달로 넘어감),
  // months: 그 달에만, nth: [요일(0=일), 몇째] + plus: 며칠 뒤 (정확한 날)
  const RULES = [
    { k: "fx_reserves", name: "외환보유액", d: [3, 5] },
    { k: "money", name: "통화량 M1·M2", d: [13, 16] },
    { k: "conv", name: "전월세전환율", d: [15, 15] },
    { k: "cofix", name: "코픽스", d: [15, 17] },
    { k: "hh_loan", name: "지역별 가계대출", d: [17, 25] },
    { k: "cpi", name: "소비자물가", d: [2, 6] },
    { k: "gdp", name: "실질 GDP·내수경기", d: [15, 28], months: [1, 4, 7, 10] },
    { k: "migration", name: "인구이동", d: [25, 31], months: [1] },
    { k: "mortgage", name: "주담대·전세대출 금리", d: [25, 30] },
    { k: "survey", name: "대출행태서베이", d: [15, 28], months: [1, 4, 7, 10] },
    { k: "credit_gap", name: "신용갭 (BIS)", d: [7, 16], months: [3, 6, 9, 12] },
    { k: "kb_month", name: "KB 월간 주택 통계", d: [28, 3] },
    { k: "unsold", name: "미분양", d: [25, 31] },
    { k: "supply", name: "인허가·착공·분양", d: [25, 31] },
    { k: "population", name: "주민등록인구", d: [1, 5] },
    { k: "us_cpi", name: "미국 CPI", d: [10, 15] },
    { k: "us_pce", name: "미국 PCE", d: [25, 31] },
    { k: "us_unrate", name: "미국 실업률", nth: [5, 1], plus: 0 },
    { k: "us_cli", name: "미국 경기선행지수", d: [15, 17] },
    { k: "us_money", name: "미국 M1·M2", nth: [2, 4], plus: 1 },
  ];

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toDate = (s) => new Date(s.replace(" ", "T"));     // "2026-12-14 07:02" (한국 시간)
  const period = (it) => {
    const [y, m] = it.period.split("-").map(Number);
    if (it.freq === "Y") return `${y}년`;
    return it.freq === "Q" ? `${y} ${Math.floor((m - 1) / 3) + 1}분기` : `${y}.${String(m).padStart(2, "0")}`;
  };
  const seen = (s) => s.slice(0, 10).replaceAll("-", ".") + s.slice(10);
  const day0 = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const md = (d) => `${d.getMonth() + 1}.${String(d.getDate()).padStart(2, "0")}`;
  const lastDay = (y, m) => new Date(y, m + 1, 0).getDate();   // m: 0~11

  // 그 달(y, m)의 발표 기간 [시작, 끝]
  function windowOf(r, y, m) {
    if (r.months && !r.months.includes(m + 1)) return null;
    if (r.nth) {
      const [wd, n] = r.nth;
      const first = new Date(y, m, 1);
      const d = 1 + ((wd - first.getDay() + 7) % 7) + (n - 1) * 7 + r.plus;
      const x = new Date(y, m, d);
      return { s: x, e: x };
    }
    const [a, b] = r.d;
    const s = new Date(y, m, Math.min(a, lastDay(y, m)));
    const e = b < a ? new Date(y, m + 1, b) : new Date(y, m, Math.min(b, lastDay(y, m)));
    return { s, e };
  }
  const winLabel = (w) => {
    if (+w.s === +w.e) return `${md(w.s)}쯤`;
    const end = w.s.getMonth() === w.e.getMonth() ? String(w.e.getDate()).padStart(2, "0") : md(w.e);
    return `${md(w.s)}~${end}쯤`;
  };

  // 날짜 줄에 찍을 것: [{t: 'past'|'soon', s, e, label, date, keys: [..]}]
  function events(today) {
    const from = new Date(+today - SPAN * DAY), to = new Date(+today + SPAN * DAY);
    const byKey = Object.fromEntries(items.map((it) => [it.key, it]));
    // 기록을 처음 시작한 때 들어간 것(first)은 발표일이 아니라서 뺀다
    const past = new Map();
    for (const it of items) {
      if (it.first) continue;
      const d = day0(toDate(it.seen_at));
      if (d < from || d > today) continue;
      const g = past.get(+d) || { t: "past", s: d, e: d, names: [], keys: [] };
      g.names.push(it.name); g.keys.push(it.key);
      past.set(+d, g);
    }
    const soon = new Map();
    for (const r of RULES) {
      for (let k = -1; k <= 1; k++) {
        const w = windowOf(r, today.getFullYear(), today.getMonth() + k);
        if (!w || w.e < today || w.s > to) continue;
        const got = byKey[r.k];   // 이미 이번 것을 받았으면(기간 시작 3일 전 이후에 받음) 빼기
        if (got && day0(toDate(got.seen_at)) >= new Date(+w.s - 3 * DAY)) continue;
        const s = w.s < today ? today : w.s;   // 같은 날 시작하는 것끼리 동그라미 하나
        const g = soon.get(+s) || { t: "soon", s, e: s, whens: [], names: [], keys: [] };
        g.names.push(r.name); g.keys.push(r.k); g.whens.push(winLabel(w));
        soon.set(+s, g);
      }
    }
    const all = [...past.values(), ...soon.values()].sort((a, b) => a.s - b.s || a.e - b.e);
    for (const g of all) {
      g.label = g.names.length > 1 ? `${g.names[0]} 외 ${g.names.length - 1}개` : g.names[0];
      if (g.t === "past") {
        g.when = (g.keys.length === 1 && byKey[g.keys[0]].about?.replace(/^\d{4}\./, "")) || md(g.s);   // 며칠인지 정확히 모르는 것
        g.title = `${g.when} 들어옴: ${g.names.join(", ")}`;
      } else {
        g.when = new Set(g.whens).size === 1 ? g.whens[0] : `${md(g.s)}부터`;
        g.title = "나올 예정: " + g.names.map((n, i) => `${n} ${g.whens[i]}`).join(", ");
        g.list = g.names.map((n, i) => `${n} ${g.whens[i]}`);
      }
    }
    return { all, from, to };
  }

  const hasRow = (keys) => keys.some((k) => document.querySelector(`#sched-full tr[data-k="${k}"]`));

  function renderLine() {
    const today = day0(new Date());
    const { all, from, to } = events(today);
    const x = (d) => ((d - from) / (to - from)) * 100;
    const tag = (g) => (hasRow(g.keys) ? "button" : "span");
    const attrs = (g) => (hasRow(g.keys) ? ` type="button" data-keys="${esc(g.keys.join(" "))}"` : "");
    const box = document.getElementById("tl-h");
    box.innerHTML = `<div class="tl-axis"></div><div class="tl-today" style="left:${x(today)}%"></div>` +
      all.map((g) => {
        const mid = x(g.s);
        const mark = `<span class="tl-dot ${g.t}" style="left:${mid}%"></span>`;
        const side = mid < 10 ? "l" : mid > 90 ? "r" : "c";
        return mark + `<${tag(g)} class="tl-lab ${g.t} ${side}" style="left:${mid}%" title="${esc(g.title)}" aria-label="${esc(g.title)}"${attrs(g)}>` +
          `<b>${esc(g.label)}</b> <span>${esc(g.when)}</span></${tag(g)}>`;
      }).join("") +
      `<span class="tl-lab today c" style="left:${x(today)}%">오늘 ${md(today)}</span>`;
    layout();
    document.getElementById("tl-from").textContent = md(from);
    document.getElementById("tl-to").textContent = md(to);

    // 휴대폰: 세로 목록 (지난 것 → 오늘 → 다가올 것)
    const past = all.filter((g) => g.t === "past"), soon = all.filter((g) => g.t === "soon");
    const row = (g) => `<li class="${g.t}"><span class="tv-when">${esc(g.t === "past" ? g.when : md(g.s))}</span><span class="tv-dot"></span>` +
      `<${tag(g)} class="tv-names"${attrs(g)}>${(g.list || g.names).map(esc).join(" · ")}</${tag(g)}></li>`;
    document.getElementById("tl-v").innerHTML =
      (past.length ? past.map(row).join("") : `<li class="past empty"><span class="tv-when"></span><span class="tv-dot"></span><span class="tv-names">지난 2주 동안 새로 들어온 통계 없음</span></li>`) +
      `<li class="today"><span class="tv-when">오늘 ${md(today)}</span><span class="tv-dot"></span><span class="tv-names"></span></li>` +
      (soon.length ? soon.map(row).join("") : `<li class="soon empty"><span class="tv-when"></span><span class="tv-dot"></span><span class="tv-names">다음 2주 안에 나올 통계 없음</span></li>`);
  }

  // 글자가 겹치지 않게 위·아래 줄로 나눠 놓기
  const LANE = 20, AXIS = 14;
  function layout() {
    const box = document.getElementById("tl-h");
    if (!box.offsetWidth) return;
    const labs = [...box.querySelectorAll(".tl-lab")].sort((a, b) => a.classList.contains("today") ? -1 : b.classList.contains("today") ? 1 : 0);
    const lanes = { top: [], bot: [] };      // 줄마다 차지한 [왼쪽, 오른쪽] 목록
    const free = (used, l, r) => used.every(([a, b]) => r + 8 < a || l > b + 8);
    const placed = [];
    for (const el of labs) {
      const r = el.getBoundingClientRect(), base = box.getBoundingClientRect();
      const l0 = r.left - base.left, r0 = l0 + r.width;
      const order = el.classList.contains("today") ? [["bot", 0]] : [];
      for (let i = 0; i < 6; i++) order.push(["top", i], ["bot", i]);
      for (const [side, i] of order) {
        const used = (lanes[side][i] ||= []);
        if (free(used, l0, r0) || i === 5) { used.push([l0, r0]); placed.push([el, side, i]); break; }
      }
    }
    const nTop = Math.max(1, lanes.top.length), nBot = Math.max(1, lanes.bot.length);
    const axis = nTop * LANE + 6;
    box.style.height = `${axis + AXIS + nBot * LANE}px`;
    box.style.setProperty("--axis", `${axis + AXIS / 2}px`);
    for (const [el, side, i] of placed) {
      el.style.top = side === "top" ? `${axis - (i + 1) * LANE}px` : `${axis + AXIS + i * LANE}px`;
    }
  }

  function renderTable() {
    const { key, desc } = sortState;
    const val = (it) => (key === "period" ? it.period : key === "name" ? it.name : it.seen_at);
    const rows = items.filter((it) => !it.first).sort((a, b) => {   // 자동으로 새로 들어온 것만
      const c = val(a).localeCompare(val(b), "ko");
      return (desc ? -c : c) || b.seen_at.localeCompare(a.seen_at);
    });
    document.querySelector("#recent-table tbody").innerHTML = rows.map((it) =>
      `<tr><td>${esc(it.name)}</td><td>${esc(it.about || seen(it.seen_at))}</td><td>${esc(period(it))}</td></tr>`).join("");
    for (const th of document.querySelectorAll("#recent-table th[data-k]")) {
      const on = th.dataset.k === key;
      th.setAttribute("aria-sort", on ? (desc ? "descending" : "ascending") : "none");
      th.querySelector("i").textContent = on ? (desc ? "▼" : "▲") : "↕";
    }
  }

  // [기록] / [지표일정] 펼치기 (둘 중 하나만)
  const PANES = { log: ["recent-toggle", "recent-full", "기록"], sched: ["sched-toggle", "sched-full", "지표일정"] };
  function openPane(which) {
    for (const [k, [b, p, label]] of Object.entries(PANES)) {
      const on = k === which;
      document.getElementById(p).hidden = !on;
      const btn = document.getElementById(b);
      btn.setAttribute("aria-expanded", String(on));
      btn.textContent = `${label} ${on ? "▴" : "▾"}`;
    }
  }
  window.recentOpen = openPane;   // 예전 주소 #schedule 로 들어오면 app.js가 지표일정을 펼친다

  function showRows(keys) {
    openPane("sched");
    const rows = keys.map((k) => document.querySelector(`#sched-full tr[data-k="${k}"]`)).filter(Boolean);
    for (const tr of document.querySelectorAll("#sched-full tr.hl")) tr.classList.remove("hl");
    for (const tr of rows) tr.classList.add("hl");
    rows[0]?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function load() {
    try {
      const r = await fetch(window.STATIC_RECENT_URL || "/api/recent", { cache: "no-cache" });
      if (!r.ok) throw new Error(r.status);
      items = Object.entries((await r.json()).items || {}).map(([key, it]) => ({ ...it, key }));
    } catch {
      items = [];
    }
    document.getElementById("recent-toggle").hidden = !items.some((it) => !it.first);
    renderLine();
    renderTable();
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("recent-toggle").addEventListener("click", (e) =>
      openPane(e.currentTarget.getAttribute("aria-expanded") === "true" ? null : "log"));
    document.getElementById("sched-toggle").addEventListener("click", (e) =>
      openPane(e.currentTarget.getAttribute("aria-expanded") === "true" ? null : "sched"));
    document.getElementById("recent").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-keys]");
      if (b) showRows(b.dataset.keys.split(" "));
    });
    for (const th of document.querySelectorAll("#recent-table th[data-k]")) {
      th.addEventListener("click", () => {
        sortState.desc = sortState.key === th.dataset.k ? !sortState.desc : th.dataset.k !== "name";
        sortState.key = th.dataset.k;
        renderTable();
      });
    }
    new ResizeObserver(() => layout()).observe(document.getElementById("tl-h"));
    load();
    setInterval(load, 60 * 60 * 1000);
  });
})();
