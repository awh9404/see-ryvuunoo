// '부동산 정책' 탭: 지금 적용 중인 규제(대출·세금) + 지역별 규제 + 새 정부 발표(매일 자동) + 정책 목록
// 내용은 policy.json(정부 발표 원문으로 확인해서 적음), 새 발표 목록은 data.json의 policy_news
(() => {
  const TAGS = ["대출", "세금", "규제지역"];
  const NEWS_SHOW = 5;         // 처음에 보이는 새 발표 수
  let data = null, loading = false, tag = "전체", newsAll = false;

  const box = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const dot = (d) => esc(String(d || "").replace(/(\d{4})-(\d\d)(?:-(\d\d))?/g, (_, y, m, x) => `${y}.${m}${x ? "." + x : ""}`));
  const link = (url, text) => (/^https:\/\//.test(url || "") ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(text)}</a>` : "");
  const tagsHtml = (tags) => tags.map((t) => `<span class="pol-tag t${TAGS.indexOf(t)}">${esc(t)}</span>`).join("");

  // '앞으로 바뀜' 띠 머리말: 문장 속 첫 날짜('2027년 1월부터' → '2027.01부터'). 날짜가 없으면 개편안/곧 바뀜
  function nextWhen(t) {
    const m = /(\d{4})년(?:\s*(\d{1,2})월)?(?:\s*(\d{1,2})일)?\s*(부터|까지)?/.exec(t);
    if (!m) return /개편안|추진/.test(t) ? "개편안" : "곧 바뀜";
    const d = [m[1], m[2] && m[2].padStart(2, "0"), m[3] && m[3].padStart(2, "0")].filter(Boolean).join(".");
    return `${m[2] ? d : d + "년"}${m[4] || "~"}`;
  }
  const nextBand = (t, cls = "") => `<p class="pol-next${cls}"><span class="pn-when">${esc(nextWhen(t))}</span><span>${esc(t)}</span></p>`;

  // 타일 안 작은 표 (예: 집 수별 세율). 첫 줄이 제목, 각 줄 첫 칸이 지역
  const pkTable = (t) => (t?.head?.length ? `<table class="pk-t"><thead><tr>${t.head.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
    <tbody>${t.rows.map((r) => `<tr>${r.map((c, i) => (i ? `<td class="${/^\+|%$/.test(c) && !/^1~3%$/.test(c) ? "hi" : ""}">${esc(c)}</td>` : `<th scope="row">${esc(c)}</th>`)).join("")}</tr>`).join("")}</tbody></table>` : "");

  function renderKey() {
    const k = data.key || [];
    box("pol-key").hidden = !k.length;
    // 초등학생도 알아보게: 무엇인지(label) → 숫자 → 어디에 적용(where) → 쉬운 설명(sub) → 예시(ex) → 앞으로 바뀜(next)
    box("pol-key").innerHTML = k.map((x) => `<div class="pol-k g${TAGS.indexOf(x.group)}">
      <span class="pk-label">${esc(x.label)}</span><b class="pk-val">${esc(x.value)}</b>
      <span class="pk-where">${esc(x.where || "")}</span>
      <span class="pk-sub">${esc(x.sub)}</span>${pkTable(x.table)}${x.ex ? `<span class="pk-ex">${esc(x.ex)}${x.url ? " " + link(x.url, "근거") : ""}</span>` : ""}
      ${x.next ? `<p class="pol-next pk-next">${esc(x.next)}</p>` : ""}</div>`).join("");
  }

  function renderNow() {
    box("pol-checked").textContent = `${data.checked.replaceAll("-", ".")} 확인`;
    renderKey();
    box("pol-now").innerHTML = data.now.map((g) => `<section class="panel" aria-label="${esc(g.group)} 규제">
      <div class="panel-head"><h2>${esc(g.group)}</h2></div>
      <dl class="pol-now">${g.rows.map((r) => `<div><dt>${esc(r.item)}</dt><dd>${esc(r.value)}
        ${r.next ? nextBand(r.next) : ""}
        <p class="pol-src">${dot(r.since)}부터 ${link(r.url, "정부 발표")}</p></dd></div>`).join("")}</dl></section>`).join("");
  }

  const isReg = (a) => Boolean(a.adj || a.hot || a.permit);
  // 칸 지도: 17개 시·도를 실제 위치와 비슷하게 4칸 × 5줄에 놓는다 [줄, 칸, 짧은 이름]
  const MAP = {
    "인천광역시": [1, 1, "인천"], "서울특별시": [1, 2, "서울"], "경기도": [1, 3, "경기"], "강원도": [1, 4, "강원"],
    "충청남도": [2, 1, "충남"], "세종특별자치시": [2, 2, "세종"], "충청북도": [2, 3, "충북"], "경상북도": [2, 4, "경북"],
    "전라북도": [3, 1, "전북"], "대전광역시": [3, 2, "대전"], "대구광역시": [3, 3, "대구"], "울산광역시": [3, 4, "울산"],
    "광주광역시": [4, 1, "광주"], "전라남도": [4, 2, "전남"], "경상남도": [4, 3, "경남"], "부산광역시": [4, 4, "부산"],
    "제주특별자치도": [5, 1, "제주"],
  };
  const unit = (s) => (s === "서울특별시" ? "개 구" : "곳");
  const stOf = (r) => {
    const on = r.areas.filter(isReg).length;
    return !on ? ["비규제", "off"] : on < r.areas.length ? ["일부 규제", "part"] : ["전체 규제", "all"];
  };
  let pick = "서울특별시";   // 처음엔 서울을 펼쳐 둔다

  function renderRegions() {
    box("pol-diff").innerHTML = data.diff.map((d) => `<tr><th scope="row">${esc(d.item)}</th><td>${esc(d.reg)}</td><td>${esc(d.non)}</td></tr>`).join("");
    box("pol-map").innerHTML = data.regions.map((r) => {
      const [row, col, short] = MAP[r.sido] || [5, 2, r.sido.slice(0, 2)];
      const st = stOf(r), n = r.areas.filter(isReg).length;
      return `<button type="button" class="pm-tile ${st[1]}" data-s="${esc(r.sido)}" style="grid-row:${row};grid-column:${col}"
        aria-pressed="${r.sido === pick}" aria-label="${esc(r.sido)} ${st[0]}${n ? ` ${n}${unit(r.sido)}` : ""}">
        <b>${esc(short)}</b><span>${n ? n + unit(r.sido) : st[0]}</span></button>`;
    }).join("");
    renderPick();
    box("pol-region-note").textContent = data.region_note;
  }

  // 고른 시·도의 자세한 내용 (지정 날짜가 같은 곳끼리 묶음)
  function renderPick() {
    const r = data.regions.find((x) => x.sido === pick) || data.regions[0];
    for (const b of box("pol-map").querySelectorAll(".pm-tile")) b.setAttribute("aria-pressed", String(b.dataset.s === r.sido));
    const on = r.areas.filter(isReg), off = r.areas.filter((a) => !isReg(a)), st = stOf(r);
    const cnt = (k) => { const n = r.areas.filter((a) => a[k]).length; return n ? n + unit(r.sido) : "-"; };
    let body;
    if (!on.length) {
      body = `<p class="pd-none">조정대상지역 · 투기과열지구 · 토지거래허가구역으로 지정된 곳이 없습니다. 아래 표의 비규제지역 기준을 따릅니다.</p>`;
    } else {
      const groups = new Map();
      for (const a of on) {
        const k = [a.adj, a.hot, a.permit, a.permit_end].join("|");
        groups.set(k, [...(groups.get(k) || []), a]);
      }
      body = [...groups.values()].map((g) => `<div class="pd-g"><p><b>규제 ${g.length}${unit(r.sido)}</b> ${g.map((a) => esc(a.name)).join(" · ")}</p>
        <p class="pol-src">조정대상지역 ${dot(g[0].adj)}부터 · 투기과열지구 ${dot(g[0].hot)}부터 · 토지거래허가구역 ${dot(g[0].permit)}부터 ${dot(g[0].permit_end)}까지</p></div>`).join("") +
        (off.length ? `<div class="pd-g off"><p><b>비규제 ${off.length}${unit(r.sido)}</b> ${off.map((a) => esc(a.name)).join(" · ")}</p></div>` : "");
    }
    box("pol-pick").innerHTML = `<div class="pd-head"><h3>${esc(r.sido)}</h3><span class="pol-st ${st[1]}">${st[0]}</span></div>
      <dl class="pd-cnt"><div><dt>조정대상지역</dt><dd>${cnt("adj")}</dd></div><div><dt>투기과열지구</dt><dd>${cnt("hot")}</dd></div>
      <div><dt>토지거래허가구역</dt><dd>${cnt("permit")}</dd></div></dl>${body}`;
  }

  function renderNews() {
    const news = (typeof state !== "undefined" && state.data?.policy_news) || [];
    box("pol-news-panel").hidden = !news.length;
    box("pol-news").innerHTML = (newsAll ? news : news.slice(0, NEWS_SHOW)).map((n) =>
      `<li><span class="pn-date">${dot(n.date)}</span><span class="pn-dept">${esc(n.dept)}</span>` +
      `${link(`https://www.korea.kr/briefing/pressReleaseView.do?newsId=${encodeURIComponent(n.id)}`, n.title)}</li>`).join("");
    const more = box("pol-news-more");
    more.hidden = news.length <= NEWS_SHOW;
    more.textContent = newsAll ? "접기" : `${news.length - NEWS_SHOW}건 더 보기`;
  }

  function renderList() {
    const rows = data.list.filter((x) => tag === "전체" || x.tags.includes(tag));
    let year = "";
    box("pol-list").innerHTML = rows.map((x) => {
      const y = x.date.slice(0, 4);
      const head = y !== year ? `<h3 class="pol-year">${y}</h3>` : "";
      year = y;
      return `${head}<details><summary class="pol-row pl"><span class="pl-date">${dot(x.date)}</span>
        <span class="pl-main"><b>${esc(x.name)}</b> ${tagsHtml(x.tags)}${x.status === "시행 중" ? "" : `<span class="pol-tag st">${esc(x.status)}</span>`}
        <span class="pl-sum">${esc(x.summary)}</span></span><i aria-hidden="true"></i></summary>
        <div class="pol-body"><ul>${x.points.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
        <p class="pol-src">시행: ${dot(x.effective)} ${link(x.url, "정부 발표 원문")}</p></div></details>`;
    }).join("");
  }

  async function init() {
    renderNews();
    if (data || loading) return;
    loading = true;
    try {
      const r = await fetch("policy.json", { cache: "no-cache" });
      if (!r.ok) throw new Error(r.status);
      data = await r.json();
      renderNow(); renderRegions(); renderList();
      box("pol-content").hidden = false;
      box("pol-fail").hidden = true;
    } catch (e) {
      data = null;
      box("pol-fail").hidden = false;
      console.warn("정책 자료를 불러오지 못함", e);
    } finally { loading = false; }
  }
  window.policyInit = init;
  window.policyNews = renderNews;   // 새 발표 목록은 data.json을 다 받은 뒤 다시 그린다

  document.addEventListener("DOMContentLoaded", () => {
    box("pol-tags").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b || !data) return;
      tag = b.dataset.t;
      for (const x of box("pol-tags").querySelectorAll("button")) {
        x.classList.toggle("on", x === b);
        x.setAttribute("aria-pressed", String(x === b));
      }
      renderList();
    });
    box("pol-news-more").addEventListener("click", () => { newsAll = !newsAll; renderNews(); });
    box("pol-map").addEventListener("click", (e) => {
      const b = e.target.closest(".pm-tile"); if (!b || !data) return;
      pick = b.dataset.s; renderPick();
    });
  });
})();
