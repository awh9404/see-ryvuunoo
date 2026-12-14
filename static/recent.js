// 최근 통계: 탭 줄 아래 얇은 띠 (최근 7일 새로 들어온 통계) + '전체 보기'로 펼치는 표
(() => {
  const SHOW = 3;     // 카드에 보이는 최근 통계 수
  const sortState = { key: "seen_at", desc: true };
  let items = [];

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toDate = (s) => new Date(s.replace(" ", "T"));     // "2026-12-14 07:02" (한국 시간)
  const period = (it) => {
    const [y, m] = it.period.split("-").map(Number);
    return it.freq === "Q" ? `${y} ${Math.floor((m - 1) / 3) + 1}분기` : `${y}.${String(m).padStart(2, "0")}`;
  };
  const seen = (s) => s.slice(0, 10).replaceAll("-", ".") + s.slice(10);
  const ago = (s) => {
    const d = Math.floor((startOfDay(new Date()) - startOfDay(toDate(s))) / 86400000);
    return d <= 0 ? "오늘" : d === 1 ? "어제" : `${d}일 전`;
  };
  function startOfDay(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()); }

  function renderList() {
    const top = [...items].sort((a, b) => b.seen_at.localeCompare(a.seen_at)).slice(0, SHOW);
    document.getElementById("recent-list").innerHTML = top.map((it) =>
      `<li><span class="rl-name">${esc(it.name)}</span><span class="rl-period">${esc(period(it))}</span>` +
      `<span class="rl-ago">${ago(it.seen_at)}</span></li>`).join("");
  }

  function renderTable() {
    const { key, desc } = sortState;
    const val = (it) => (key === "period" ? it.period : key === "name" ? it.name : it.seen_at);
    const rows = [...items].sort((a, b) => {
      const c = val(a).localeCompare(val(b), "ko");
      return (desc ? -c : c) || b.seen_at.localeCompare(a.seen_at);
    });
    document.querySelector("#recent-table tbody").innerHTML = rows.map((it) =>
      `<tr><td>${esc(it.name)}</td><td>${esc(seen(it.seen_at))}</td><td>${esc(period(it))}</td></tr>`).join("");
    for (const th of document.querySelectorAll("#recent-table th[data-k]")) {
      const on = th.dataset.k === key;
      th.setAttribute("aria-sort", on ? (desc ? "descending" : "ascending") : "none");
      th.querySelector("i").textContent = on ? (desc ? "▼" : "▲") : "↕";
    }
  }

  async function load() {
    try {
      const url = window.STATIC_RECENT_URL ? `${window.STATIC_RECENT_URL}?t=${Date.now()}` : "/api/recent";
      const r = await fetch(url);
      if (!r.ok) throw new Error(r.status);
      items = Object.values((await r.json()).items || {});
    } catch {
      items = [];
    }
    document.getElementById("recent").hidden = !items.length;
    if (!items.length) return;
    renderList();
    renderTable();
  }

  document.addEventListener("DOMContentLoaded", () => {
    const btn = document.getElementById("recent-toggle");
    const box = document.getElementById("recent-full");
    btn.addEventListener("click", () => {
      box.hidden = !box.hidden;
      btn.setAttribute("aria-expanded", String(!box.hidden));
      btn.textContent = box.hidden ? "전체 보기 ▾" : "접기 ▴";
    });
    for (const th of document.querySelectorAll("#recent-table th[data-k]")) {
      th.addEventListener("click", () => {
        sortState.desc = sortState.key === th.dataset.k ? !sortState.desc : th.dataset.k !== "name";
        sortState.key = th.dataset.k;
        renderTable();
      });
    }
    load();
    setInterval(load, 60 * 60 * 1000);
  });
})();
