"use strict";
/* 부동산 > 미분양 지도.
   - 바탕 지도: OpenStreetMap 자료(OpenFreeMap)를 MapLibre로 직접 그린다 → 확대·이동이 부드럽고 글자가 또렷하다. 색은 umapStyle에서 정한다.
   - 단지 위치: 열 때마다 서버가 브이월드(국토교통부)에 물어본다. 내 컴퓨터에서는 로컬 서버가, 공개 사이트에서는 Cloudflare의
     작은 서버(worker/unsold-map.js)가 묻는다. 키는 서버에만 있고 좌표는 저장하지 않는다(약관).
   - 겹치는 단지는 동그라미로 묶고, 가까이 가면 풀리면서 이름이 나온다. 누르면 지도 아래쪽에 상세 카드가 뜬다.
   unsold.js의 unsId, unsName, unsEst, unsDetail, unsN과 realestate.js의 esc를 함께 쓴다. */

const UMAP = { map: null, marks: [], pins: new Map(), active: "", view: "", sido: "", points: null, seq: 0, lib: null, pend: false, busy: "", step: null };
const UMAP_LIB = "https://cdn.jsdelivr.net/npm/maplibre-gl@5.6.0/dist/maplibre-gl.";
// 단지 위치를 찾는 동안 먼저 보여 줄 시·도의 대략 가운데와 배율
const UMAP_SIDO = { 경기: [37.4, 127.2, 8], 대전: [36.35, 127.39, 11], 충북: [36.65, 127.7, 8], 서울: [37.56, 126.99, 10.2], 부산: [35.18, 129.07, 10], 대구: [35.86, 128.58, 10.6],
  광주: [35.16, 126.86, 11], 울산: [35.55, 129.27, 10], 강원: [37.75, 128.3, 7.4], 충남: [36.55, 126.95, 8], 전북: [35.75, 127.1, 8], 전남: [34.85, 127.0, 8], 경북: [36.25, 128.8, 7.5],
  경남: [35.25, 128.4, 8], 제주: [33.4, 126.55, 9] };

function umapLib() {   // 지도 도구(MapLibre)는 지도를 처음 열 때만 받는다
  return UMAP.lib ||= new Promise((ok, no) => {
    const css = document.createElement("link");
    css.rel = "stylesheet"; css.href = UMAP_LIB + "css"; css.crossOrigin = "";
    css.integrity = "sha384-Nq6PQ+9vJPvw7U/VfDELyrWoGQMsy0gi6QShhaSrGzkpF5KkM40csg2leky+YMTd";
    const js = document.createElement("script");
    js.src = UMAP_LIB + "js"; js.crossOrigin = "";
    js.integrity = "sha384-GfxBM9x46BaAFxtCq39Fxir8fNZ4VDnwgfi6Kzi5/F1tAFsm0amuuV8kd+Pxzuf/";
    js.onload = ok; js.onerror = () => { UMAP.lib = null; no(new Error("지도 도구를 받지 못했습니다")); };
    document.head.append(css, js);
  });
}

// 바탕 지도의 모양: 땅은 옅은 회색, 길은 흰색, 물·녹지는 연하게 → 단지 표시가 가장 먼저 보이게
function umapStyle() {
  const name = ["coalesce", ["get", "name:ko"], ["get", "name"]];
  const w = (...s) => ["interpolate", ["exponential", 1.5], ["zoom"], ...s];
  const cls = (...c) => ["match", ["get", "class"], c, true, false];
  const open = ["match", ["get", "brunnel"], ["tunnel"], false, true];
  const fill = (id, layer, color, filter, more = {}) => ({ id, type: "fill", source: "o", "source-layer": layer, ...(filter ? { filter } : {}), paint: { "fill-color": color }, ...more });
  const line = (id, layer, color, width, filter, more = {}) => ({ id, type: "line", source: "o", "source-layer": layer, filter,
    layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": color, "line-width": width }, ...more });
  const text = (id, layer, filter, size, color, more = {}, layout = {}, paint = {}) => ({ id, type: "symbol", source: "o", "source-layer": layer, filter, ...more,
    layout: { "text-field": name, "text-font": ["Noto Sans Regular"], "text-size": size, "text-padding": 6, "text-max-width": 7, ...layout },
    paint: { "text-color": color, "text-halo-color": "rgba(255,255,255,.92)", "text-halo-width": 1.4, ...paint } });
  const road = ["all", open], main = cls("primary", "secondary", "trunk"), mid = cls("tertiary"), small = cls("minor", "service"), fast = cls("motorway");
  const W = { small: w(12.5, 0, 14, 1.6, 16, 6, 18, 18), mid: w(10, .4, 13, 2.2, 15, 6, 18, 24), main: w(8, .5, 11, 1.6, 13, 4, 15, 9, 18, 32), fast: w(6, .7, 10, 2.2, 13, 5, 15, 11, 18, 34) };
  const rim = (x) => { const y = x.slice(); for (let i = 4; i < y.length; i += 2) y[i] = y[i] ? y[i] + 1.4 : 0; return y; };
  return { version: 8, glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: { o: { type: "vector", url: "https://tiles.openfreemap.org/planet" } },
    layers: [
      { id: "land", type: "background", paint: { "background-color": "#f4f5f7" } },
      fill("wood", "landcover", "#e4ede1", cls("wood", "grass")),
      fill("park", "park", "#dfebdb"),
      fill("campus", "landuse", "#eceff3", cls("school", "hospital", "industrial", "commercial", "railway")),
      fill("water", "water", "#c8deee", ["!=", ["get", "brunnel"], "tunnel"]),
      line("stream", "waterway", "#c8deee", w(10, .6, 16, 4), cls("river", "stream", "canal")),
      fill("building", "building", "#e7eaee", null, { minzoom: 14.5 }),
      line("small-rim", "transportation", "#e3e7ec", rim(W.small), ["all", small, ...road.slice(1)], { minzoom: 13.5 }),
      line("mid-rim", "transportation", "#dfe4ea", rim(W.mid), ["all", mid, open]),
      line("main-rim", "transportation", "#d6dce4", rim(W.main), ["all", main, open]),
      line("fast-rim", "transportation", "#ecd3a0", rim(W.fast), ["all", fast, open]),
      line("small", "transportation", "#ffffff", W.small, ["all", small, open]),
      line("mid", "transportation", "#ffffff", W.mid, ["all", mid, open]),
      line("main", "transportation", "#ffffff", W.main, ["all", main, open]),
      line("fast", "transportation", "#fdebc6", W.fast, ["all", fast, open]),
      line("rail", "transportation", "#c5ccd5", w(9, .6, 14, 1.4, 17, 2.4), ["all", cls("rail", "transit"), open, ["!", ["has", "service"]]]),
      { id: "border", type: "line", source: "o", "source-layer": "boundary", filter: ["all", ["<=", ["get", "admin_level"], 6], ["!=", ["get", "maritime"], 1]],
        paint: { "line-color": "#b7c0cb", "line-width": w(6, .6, 12, 1.2), "line-dasharray": [3, 2.5] } },
      text("road-name", "transportation_name", ["any", main, mid, small], w(12, 10, 17, 12.5), "#8b96a3", { minzoom: 12.4 }, { "symbol-placement": "line", "symbol-spacing": 420 }),
      text("peak", "mountain_peak", ["has", "name"], 10.5, "#6f9468", { minzoom: 11 }, { "text-field": ["concat", "▲ ", name] }),
      text("city", "place", cls("city"), w(6, 12, 11, 16), "#4a5764", { maxzoom: 11.3 }, { "text-font": ["Noto Sans Bold"] }),
    ] };
}

// 지하철·경전철·광역전철: 호선 색 선과 역 (static/subway.json, make_subway.py가 OpenStreetMap 자료로 만듦)
async function umapSubway(map) {
  const d = await (await fetch("subway.json")).json(), before = "road-name";
  const w = (...s) => ["interpolate", ["exponential", 1.4], ["zoom"], ...s];
  const pick = (features) => ({ type: "geojson", data: { type: "FeatureCollection", features } });
  map.addSource("subway", pick(d.lines.map((l) => ({ type: "Feature", properties: { n: l.n.replace(/^\S+ /, ""), c: l.c }, geometry: { type: "MultiLineString", coordinates: l.p } }))));
  map.addSource("stations", pick(d.stations.map(([n, x, y, ls]) => ({ type: "Feature", properties: { n, c: ls.length > 1 ? "#4a5764" : d.lines[ls[0]].c, k: ls.length },
    geometry: { type: "Point", coordinates: [x, y] } }))));
  const round = { "line-cap": "round", "line-join": "round" };
  map.addLayer({ id: "subway-rim", type: "line", source: "subway", layout: round, paint: { "line-color": "#fff", "line-width": w(8, 1.6, 11, 3.6, 14, 5.6, 17, 9), "line-opacity": .8 } }, before);
  map.addLayer({ id: "subway", type: "line", source: "subway", layout: round, paint: { "line-color": ["get", "c"], "line-width": w(8, 1, 11, 2, 14, 3.4, 17, 6), "line-opacity": .82 } }, before);
  map.addLayer({ id: "station-dot", type: "circle", source: "stations", minzoom: 11, paint: { "circle-color": "#fff", "circle-stroke-color": ["get", "c"],
    "circle-radius": w(11, ["case", [">", ["get", "k"], 1], 2, 1.2], 14, ["case", [">", ["get", "k"], 1], 4.6, 3.4], 17, ["case", [">", ["get", "k"], 1], 8, 6]), "circle-stroke-width": w(11, 1, 14, 2, 17, 3) } }, before);
  const font = { "text-font": ["Noto Sans Bold"], "text-field": ["get", "n"] }, halo = { "text-halo-color": "#fff", "text-halo-width": 1.8 };
  map.addLayer({ id: "subway-name", type: "symbol", source: "subway", minzoom: 10.5, layout: { ...font, "symbol-placement": "line", "symbol-spacing": 320, "text-size": 11, "text-rotation-alignment": "viewport", "text-padding": 12 },
    paint: { "text-color": ["get", "c"], ...halo } });
  map.addLayer({ id: "station", type: "symbol", source: "stations", minzoom: 12.2, layout: { ...font, "text-size": w(12, 10, 16, 12.5), "text-anchor": "top", "text-offset": [0, .65], "text-padding": 3, "symbol-sort-key": ["-", 0, ["get", "k"]] },
    paint: { "text-color": "#46535f", ...halo } });
}

// 동네 이름과 시설: 구·동·아파트 단지(static/places.json, make_places.py), 학교·병원·공원·마트 등(바탕 지도 자료)
async function umapPlaces(map) {
  const d = await (await fetch("places.json")).json();
  const w = (...s) => ["interpolate", ["linear"], ["zoom"], ...s], has = (...c) => ["match", ["get", "class"], c, true, false];
  const label = ["coalesce", ["get", "name:ko"], ["get", "name"]];
  for (const k of ["gu", "dong", "apt"]) map.addSource(k, { type: "geojson", data: { type: "FeatureCollection",
    features: d[k].map(([n, x, y]) => ({ type: "Feature", properties: { n }, geometry: { type: "Point", coordinates: [x, y] } })) } });
  const text = (id, source, size, color, more = {}, layout = {}, extra = {}) => map.addLayer({ id, type: "symbol", source, ...extra, ...more,
    layout: { "text-field": ["get", "n"], "text-font": ["Noto Sans Regular"], "text-size": size, "text-max-width": 7, "text-padding": 4, ...layout },
    paint: { "text-color": color, "text-halo-color": "rgba(255,255,255,.95)", "text-halo-width": 1.5 } }, "subway-rim");
  // 시설: 색 점 + 이름. [묶음, 색, 보이기 시작하는 배율, 고르는 조건]
  const big = ["any", ...["이마트", "홈플러스", "롯데마트", "코스트코", "트레이더스", "백화점", "아울렛", "스타필드", "하나로마트"].map((x) => ["in", x, ["coalesce", label, ""]])];
  const small = ["any", ...["편의점", "세븐일레븐", "CU", "GS25", "emart24", "이마트24", "에브리데이", "익스프레스", "ATM", "정문", "후문", "운동장", "어린이집", "유치원"].map((x) => ["in", x, ["coalesce", label, ""]])];
  const kinds = [
    ["shop", "#4b86d8", 13, ["all", has("shop", "grocery", "clothing_store"), big, ["!", small]]],
    ["univ", "#8a6fc7", 13, ["all", has("college"), ["!", small]]],
    ["hosp", "#e0757c", 13.6, ["all", has("hospital"), ["any", ["in", "대학교", ["coalesce", label, ""]], ["in", "의료원", ["coalesce", label, ""]], ["in", "병원", ["coalesce", label, ""]]]]],
    ["park", "#67a865", 13.4, has("park", "zoo", "theme_park", "stadium")],
    ["school", "#e2a03c", 13.9, ["all", has("school"), ["any", ...["초등학교", "중학교", "고등학교", "학교"].map((x) => ["in", x, ["coalesce", label, ""]])], ["!", small]]],
    ["public", "#7f8c99", 14.8, has("town_hall", "library", "museum", "theatre", "cinema", "police", "fire_station", "post", "art_gallery")],
    ["etc", "#a9b3bd", 16.2, ["all", has("bank", "cafe", "restaurant", "fast_food", "bakery", "pharmacy", "lodging", "fuel", "grocery", "shop", "place_of_worship", "doctors", "dentist"), ["!", big]]],
  ];
  for (const [id, color, minzoom, filter] of kinds.reverse()) {
    map.addLayer({ id: `p-${id}`, type: "symbol", source: "o", "source-layer": "poi", minzoom, filter: ["all", ["has", "name"], filter],
      layout: { "text-field": ["format", "●", { "font-scale": 1.15, "text-color": color }, "\n", {}, label, {}], "text-font": ["Noto Sans Regular"], "text-size": id === "etc" ? 10 : 11, "text-line-height": 1.05, "text-max-width": 7,
        "text-padding": 3, "symbol-sort-key": ["get", "rank"] },
      paint: { "text-color": "#6d7985", "text-halo-color": "rgba(255,255,255,.95)", "text-halo-width": 1.5 } }, "subway-rim");
  }
  text("apt", "apt", w(13.6, 10, 16, 12), "#596674", { minzoom: 13.6 }, { "text-font": ["Noto Sans Bold"] });
  text("dong", "dong", w(11.4, 10.5, 15, 14), "#8a7f73", { minzoom: 11.4 }, { "text-letter-spacing": .04, "text-padding": 10 });
  text("gu", "gu", w(8.6, 11, 13, 16), "#4a5764", { minzoom: 8.6, maxzoom: 13.8 }, { "text-font": ["Noto Sans Bold"], "text-letter-spacing": .05 });
}

function umapMake() {
  const box = document.getElementById("uns-map");
  const map = UMAP.map = new maplibregl.Map({ container: box, style: umapStyle(), center: [127.8, 36.3], zoom: 6.2, minZoom: 5.6, maxZoom: 18,
    maxBounds: [[122.5, 32], [133.5, 40]], dragRotate: false, pitchWithRotate: false, touchPitch: false, attributionControl: false, fadeDuration: 220,
    localIdeographFontFamily: '"Pretendard Variable", Pretendard, "Malgun Gothic", sans-serif' });
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();
  map.scrollZoom.setWheelZoomRate(1 / 260);
  const ui = document.createElement("div");
  ui.className = "um-ui";
  ui.innerHTML = `<div class="um-zoom"><button type="button" aria-label="확대">+</button><button type="button" aria-label="축소">−</button></div>` +
    `<div class="um-card" hidden></div><p class="um-src">© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> · OpenFreeMap · 위치 브이월드</p>`;
  box.append(ui);
  const [zin, zout] = ui.querySelectorAll(".um-zoom button");
  zin.onclick = () => map.easeTo({ zoom: map.getZoom() + 1, duration: 320, essential: true });
  zout.onclick = () => map.easeTo({ zoom: map.getZoom() - 1, duration: 320, essential: true });
  // essential: 윈도우 '애니메이션 효과'가 꺼져 있어도 지도는 부드럽게 움직이게 (사용자 요청 2026-12-22)
  map.on("zoom", () => { const s = Math.round(map.getZoom() * 2.5); if (s !== UMAP.step) umapPins(); });   // 조금 움직일 때마다 묶음을 다시
  map.on("click", umapClose);
  map.once("load", () => umapSubway(map).then(() => umapPlaces(map)).catch(() => {}));   // 못 받아도 바탕 지도는 그대로
  new ResizeObserver(() => { if (UMAP.pend && box.clientWidth) { map.resize(); umapFit(false); } }).observe(box);
}

// 단지 위치 묻기 → { points: [위치|null…], error }. 공개 사이트는 한 번에 물을 수 있는 수가 정해져 있어 다섯 곳씩 나눠 네 줄로 묻는다
async function umapWhere(sido, all, tell, alive) {
  if (!window.STATIC_GEO_URL) return (await fetch(`/api/unsold-geo?sido=${encodeURIComponent(sido)}`)).json();
  const points = all.map(() => null), ask = [], line = [];
  all.forEach((it, i) => { if (!it.group || it.dong) ask.push(i); });   // 비공개라 동도 모르는 곳은 묻지 않는다 (vworld.py plans와 같은 조건)
  for (let i = 0; i < ask.length; i += 5) line.push(ask.slice(i, i + 5));
  let error = "", done = 0;
  await Promise.all([0, 1, 2, 3].map(async () => {
    while (line.length && alive()) {
      const some = line.shift();
      let d = null;
      for (let t = 0; t < 2 && !d; t++) {   // 연결이 잠깐 끊기면 한 번 더
        try {
          d = await (await fetch(`${window.STATIC_GEO_URL}?sido=${encodeURIComponent(sido)}&i=${some}&v=${UNS.data.checked_at}`)).json();
        } catch (e) { /* 아래에서 */ }
      }
      if (!d) { error = "지도 서버에 연결하지 못했습니다"; continue; }
      if (!d.points) { error = d.error || "지도 서버 오류"; line.length = 0; return; }   // 목록이 바뀜, 키 없음 등: 더 물어도 같다
      for (const [i, p] of Object.entries(d.points)) { points[i] = p; done++; }
      for (const i of d.again || []) line.push([i]);
      if (d.error) error = d.error;
      tell(Math.round(done / ask.length * 100));
    }
  }));
  if (error && !points.some(Boolean)) throw new Error(error);
  return { points, error };
}

// all: 시·도 전체 단지(서버가 준 위치와 같은 순서), items: 지금 목록에 보이는 단지
async function umapShow(sido, all, items, view) {
  const box = document.getElementById("uns-map-box"), note = document.getElementById("uns-map-note");
  box.hidden = false;
  if (UMAP.view === view && UMAP.points) return;   // 단지를 펼치거나 정렬만 바꾼 경우: 지도는 그대로
  const seq = ++UMAP.seq;
  UMAP.view = view;
  try {
    await umapLib();
    if (!UMAP.map) umapMake();
    if (UMAP.sido !== sido || !UMAP.points) {
      UMAP.points = null; UMAP.marks = [];
      umapClose(); umapPins();
      note.textContent = "단지 위치를 찾는 중…";
      const c = UMAP_SIDO[sido];
      if (c) UMAP.map.easeTo({ center: [c[1], c[0]], zoom: c[2], duration: 900, essential: true });
      const d = await umapWhere(sido, all, (n) => { if (seq === UMAP.seq) note.textContent = `단지 위치를 찾는 중… ${n}%`; }, () => seq === UMAP.seq);
      if (seq !== UMAP.seq) return;   // 그사이 다른 지역을 고름
      if (d.points.length !== all.length) throw new Error(d.error || "목록이 바뀌었습니다. 새로고침해 주세요");
      UMAP.points = d.points; UMAP.sido = sido;
      UMAP.busy = d.error || "";
    }
    if (seq === UMAP.seq) umapDraw(all, items);
  } catch (e) {
    if (seq === UMAP.seq) { UMAP.view = ""; note.textContent = `지도를 띄우지 못했습니다 (${e.message || e})`; }
  }
}

function umapDraw(all, items) {
  const at = new Map(all.map((it, i) => [it, UMAP.points[i]]));
  let none = 0;
  UMAP.marks = [];
  for (const it of items) {
    const p = at.get(it);
    if (p) UMAP.marks.push({ it, id: unsId(it), lat: p.lat, lng: p.lng, by: p.by }); else none++;
  }
  UMAP.marks.sort((a, b) => (b.it.unsold ?? -1) - (a.it.unsold ?? -1));   // 많은 곳이 묶음의 중심이 되게
  umapClose();
  umapPins();
  umapFit(true);
  const rough = UMAP.marks.filter((m) => m.by === "dong").length;
  document.getElementById("uns-map-note").textContent = [`지도에 ${unsN(UMAP.marks.length)}곳`,
    rough ? `점선 ${unsN(rough)}곳은 번지를 몰라 동 가운데에 표시` : "", none ? `위치를 몰라 뺀 곳 ${unsN(none)}곳` : "",
    UMAP.busy ? "지도 서비스가 바빠 일부를 못 찾았습니다. 잠시 뒤 새로고침해 주세요" : ""].filter(Boolean).join(" · ");
}

const umapKind = (it) => it.done === false ? "notyet" : it.done == null ? "unk" : "done";
function umapXY(m, z) {   // 위치 → 그 배율에서의 화면 좌표
  const s = 512 * 2 ** z, r = Math.sin(m.lat * Math.PI / 180);
  return { x: (m.lng + 180) / 360 * s, y: (.5 - Math.log((1 + r) / (1 - r)) / (4 * Math.PI)) * s };
}

// 표시 올리기: 겹칠 만큼 가까운 단지는 하나로 묶는다. 바뀐 것만 새로 그려 부드럽게 나타나고 사라진다
function umapPins() {
  const map = UMAP.map;
  if (!map) return;
  const z = map.getZoom(), named = z >= 14.4, gx = z >= 16.6 ? 7 : named ? 84 : 58, gy = z >= 16.6 ? 7 : named ? 40 : 52, groups = [];
  UMAP.step = Math.round(z * 2.5);
  for (const m of UMAP.marks) {
    const p = umapXY(m, z), solo = m.id === UMAP.active;
    const g = solo ? null : groups.find((g) => !g.solo && Math.abs(g.p.x - p.x) < gx && Math.abs(g.p.y - p.y) < gy);
    g ? g.list.push(m) : groups.push({ p, list: [m], solo });
  }
  const keep = new Set();
  for (const { list, solo } of groups) {
    const one = list.length === 1 ? list[0] : null, key = `${list.map((x) => x.id).join()}|${one ? `${named}|${solo}` : ""}`;
    keep.add(key);
    if (UMAP.pins.has(key)) continue;
    const el = document.createElement("div"), rough = list.every((x) => x.by === "dong") ? " rough" : "";
    el.className = "um-at";
    if (one) {
      const hush = one.it.unsold == null, label = named || solo;   // 세대수 비공개: 멀리서는 작은 점, 가까이서는 이름만
      el.innerHTML = hush && !label ? `<button type="button" class="um-dot ${umapKind(one.it)}${rough}"></button>` :
        `<button type="button" class="um-chip${rough}${solo ? " on" : ""}"><span class="um-s ${umapKind(one.it)}"></span>${label ? `<i>${esc(unsName(one.it))}</i>` : ""}${hush ? "" : `<b>${unsN(one.it.unsold)}</b>`}</button>`;
      el.firstChild.title = unsName(one.it);
    } else {
      const open = list.every((x) => x.it.unsold != null), sum = list.reduce((s, x) => s + (x.it.unsold || 0), 0);   // 비공개가 섞이면 합계는 안 적는다
      // 테두리 색: 준공 후 · 미준공 · 모름의 비율
      const part = (k) => list.filter((x) => umapKind(x.it) === k).length / list.length * 100, a = part("done"), b = a + part("notyet");
      el.innerHTML = `<button type="button" class="um-many${rough}" style="--d:${Math.round(38 + Math.min(20, Math.sqrt(list.length) * 4))}px;--a:${a}%;--b:${b}%">` +
        (open ? `<b>${unsN(sum)}</b><i>${list.length}곳</i>` : `<b>${list.length}곳</b>`) + `</button>`;
      el.firstChild.title = list.slice(0, 8).map((x) => unsName(x.it)).join("\n") + (list.length > 8 ? "\n…" : "");
    }
    el.style.zIndex = solo ? 50 : one ? 1 : 10;
    el.firstChild.onclick = (e) => { e.stopPropagation(); one ? umapOpen(one.id) : umapInto(list); };
    const lng = list.reduce((s, x) => s + x.lng, 0) / list.length, lat = list.reduce((s, x) => s + x.lat, 0) / list.length;
    UMAP.pins.set(key, new maplibregl.Marker({ element: el, subpixelPositioning: true }).setLngLat([lng, lat]).addTo(map));
  }
  for (const [key, mk] of UMAP.pins) if (!keep.has(key)) {
    UMAP.pins.delete(key);
    mk.getElement().classList.add("out");
    setTimeout(() => mk.remove(), 160);
  }
}

// 단지가 모인 곳에 맞춘다: 외딴 몇 곳만 빼고(85% 이상) 화면에 남는 만큼 당긴다
function umapFit(move) {
  const map = UMAP.map, box = document.getElementById("uns-map"), n = UMAP.marks.length;
  UMAP.pend = false;
  if (!n) return;
  if (!box.clientWidth) { UMAP.pend = true; return; }   // 다른 메뉴로 가서 지도가 숨은 동안: 다시 보일 때 맞춘다
  const base = UMAP.marks.map((m) => umapXY(m, 0)), xs = base.map((p) => p.x), ys = base.map((p) => p.y);
  const w = Math.max(120, box.clientWidth - 110), h = Math.max(120, box.clientHeight - 110);
  let zoom = Math.min(14.5, Math.log2(Math.min(w / (Math.max(...xs) - Math.min(...xs) + 1e-9), h / (Math.max(...ys) - Math.min(...ys) + 1e-9))));
  let at = { x: (Math.max(...xs) + Math.min(...xs)) / 2, y: (Math.max(...ys) + Math.min(...ys)) / 2 };
  while (zoom < 14.5) {
    const c = umapBest(base, w / 2 ** (zoom + .25), h / 2 ** (zoom + .25));
    if (c.n < n * .85) break;
    zoom += .25; at = c.at;
  }
  const center = [at.x / 512 * 360 - 180, Math.atan(Math.sinh(Math.PI * (1 - 2 * at.y / 512))) * 180 / Math.PI];
  move ? map.easeTo({ center, zoom, duration: 900, essential: true }) : map.jumpTo({ center, zoom });
}

function umapBest(px, w, h) {   // 크기 w×h 안에 점이 가장 많이 들어오는 자리
  let best = { n: 0, at: px[0] };
  for (const a of px) for (const b of px) {   // 왼쪽 끝을 a, 위쪽 끝을 b에 맞춰 본다
    const inn = px.filter((p) => p.x >= a.x && p.x <= a.x + w && p.y >= b.y && p.y <= b.y + h);
    if (inn.length > best.n) {
      const xs = inn.map((p) => p.x), ys = inn.map((p) => p.y);
      best = { n: inn.length, at: { x: (Math.min(...xs) + Math.max(...xs)) / 2, y: (Math.min(...ys) + Math.max(...ys)) / 2 } };
    }
  }
  return best;
}

function umapInto(list) {   // 묶음을 누르면 풀릴 때까지 가까이. 같은 자리(동 가운데 등)라 안 풀리면 목록을 띄운다
  const map = UMAP.map, lng = list.map((x) => x.lng), lat = list.map((x) => x.lat);
  const b = [[Math.min(...lng), Math.min(...lat)], [Math.max(...lng), Math.max(...lat)]];
  if ((b[1][0] - b[0][0]) + (b[1][1] - b[0][1]) < .0005 || map.getZoom() > 17.4) {
    umapCard(`<h4>이 자리의 단지 ${list.length}곳</h4><div class="um-list">` + list.map((x) =>
      `<button type="button" data-id="${esc(x.id)}"><span class="um-s ${umapKind(x.it)}"></span><i>${esc(unsName(x.it))}</i><b>${x.it.unsold == null ? "비공개" : unsN(x.it.unsold)}</b></button>`).join("") + `</div>`);
    return;
  }
  const c = map.cameraForBounds(b, { padding: 110, maxZoom: 17.5 });
  map.easeTo({ center: c.center, zoom: Math.max(c.zoom, map.getZoom() + .8), duration: 700, essential: true });
}

function umapOpen(id, fly) {   // 단지 하나를 골라 상세 카드를 띄운다
  const m = UMAP.marks.find((x) => x.id === id), map = UMAP.map;
  if (!m) return;
  UMAP.active = id;
  umapPins();
  const why = { dong: "정확한 번지를 몰라 동 가운데에 표시했습니다", near: "옛 번지가 없어져 바로 옆 번지에 표시했습니다" }[m.by];
  umapCard(`<h4>${esc(unsName(m.it))}${unsEst(m.it)}</h4>${why ? `<p class="uns-sm">${why}</p>` : ""}${unsDetail(m.it)}`);
  const card = document.querySelector("#uns-map .um-card"), wide = map.getContainer().clientWidth > 520;
  const offset = wide ? [card.offsetWidth / 2, 0] : [0, -card.offsetHeight / 2];   // 카드에 가리지 않는 자리의 가운데로
  if (fly) map.flyTo({ center: [m.lng, m.lat], zoom: Math.max(map.getZoom(), m.by === "dong" ? 13.4 : 15.2), offset, curve: 1.3, duration: 1300, essential: true });
  else map.easeTo({ center: [m.lng, m.lat], offset, duration: 600, essential: true });
}

function umapCard(html) {
  const card = document.querySelector("#uns-map .um-card");
  card.innerHTML = `<button type="button" class="um-x" aria-label="닫기">×</button>${html}`;
  card.hidden = false;
  card.scrollTop = 0;
  card.classList.remove("in"); void card.offsetWidth; card.classList.add("in");
  card.onclick = (e) => {
    e.stopPropagation();
    if (e.target.closest(".um-x")) umapClose();
    const t = e.target.closest(".um-list button");
    if (t) umapOpen(t.dataset.id);
  };
}

function umapClose() {
  const card = document.querySelector("#uns-map .um-card");
  if (card) card.hidden = true;
  if (UMAP.active) { UMAP.active = ""; umapPins(); }
}

function umapFocus(id) {   // 목록에서 단지를 누르면 지도도 그곳으로 날아간다
  if (UMAP.map) umapOpen(id, true);
}
