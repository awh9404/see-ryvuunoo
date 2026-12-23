/* 미분양 지도의 단지 위치를 브이월드에 대신 물어봐 주는 작은 서버 (Cloudflare Worker 'unsold-map').
   - 브이월드 키는 여기 비밀 칸(VWORLD_KEY)에만 있고 사이트에는 나가지 않는다.
   - 무엇을 물어볼지는 사이트의 unsold_geo 폴더(vworld.py plans가 만듦)에 적힌 것만 → 남이 다른 주소를 찾는 데 쓸 수 없다.
   - 브이월드 약관: 찾은 위치는 저장하지 않는다 (물을 때마다 새로 찾고 캐시도 하지 않음).
   - fetch() 대신 connect(): fetch로 물으면 브이월드가 답을 끊는다 (2026-12-23 확인). 가끔 502도 나서 다시 묻는다.
   고치면 Cloudflare 화면의 '코드 편집'에 이 파일을 통째로 붙여 넣고 배포한다. */
import { connect } from "cloudflare:sockets";

const SITE = "https://awh9404.github.io";
const GEO = SITE + "/see-ryvuunoo/unsold_geo/";
const HOST = "api.vworld.kr";
const MAX_ASK = 46;    // 무료 한도: 한 번 부를 때 바깥 요청 50번
const MAX_ITEMS = 8;

class Busy extends Error {}      // 이번 부름의 요청 수를 다 씀 → 화면이 다시 부른다
class Failed extends Error {}    // 브이월드가 여러 번 답을 안 줌

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const words = (t) => String(t || "").split(/\s+/).filter(Boolean);
const squash = (t) => String(t || "").replace(/\s|-0(?=$|\s)/g, "");

async function raw(path) {
  const s = connect({ hostname: HOST, port: 443 }, { secureTransport: "on", allowHalfOpen: false });
  let timer;
  try {
    return await Promise.race([
      (async () => {
        const w = s.writable.getWriter();
        await w.write(new TextEncoder().encode(`GET ${path} HTTP/1.0\r\nHost: ${HOST}\r\nUser-Agent: Mozilla/5.0\r\nConnection: close\r\n\r\n`));
        return await new Response(s.readable).text();
      })(),
      new Promise((_, no) => { timer = setTimeout(() => no(new Error("늦음")), 6000); }),
    ]);
  } finally {
    clearTimeout(timer);
    s.close().catch(() => {});
  }
}

function asker(key) {
  let used = 0;
  return async function ask(kind, params) {
    const q = new URLSearchParams({ ...params, key });
    for (let i = 0; i < 5; i++) {
      if (used >= MAX_ASK) throw new Busy();
      used++;
      if (i) await wait(80 * i);
      try {
        const t = await raw(`/req/${kind}?${q}`), at = t.indexOf("\r\n\r\n");
        if (at < 0 || !/^HTTP\/1\.\d 200/.test(t)) continue;
        return JSON.parse(t.slice(at + 4)).response || {};
      } catch (e) { /* 다시 묻는다. 주소에 키가 들어 있어 원래 오류 글은 내보내지 않는다 */ }
    }
    throw new Failed("브이월드가 답하지 않음");
  };
}

function point(p) {
  const x = parseFloat(p?.x), y = parseFloat(p?.y);
  return x > 124 && x < 132.5 && y > 32.5 && y < 39 ? { lat: +y.toFixed(6), lng: +x.toFixed(6) } : null;
}

// vworld.py의 locate와 같은 순서: 주소 → 단지 이름 → 옆 번지 → 동 가운데
async function locate(p, alias, notSite, ask) {
  const here = (text) => {
    const w = words(text);
    return w.length > 0 && alias.some((a) => w[0].startsWith(a)) && p.s.every((x) => w.includes(x));
  };
  const address = async (type, addr) => {
    const r = await ask("address", { service: "address", request: "getCoord", version: "2.0", crs: "EPSG:4326", type, address: addr });
    if (r.status === "ERROR") throw new Failed("브이월드 오류: " + (r.error?.code || ""));
    const ref = r.refined || {}, st = ref.structure || {}, at = r.status === "OK" ? point(r.result?.point) : null;
    if (!at || !here(`${st.level1 || ""} ${st.level2 || ""}`)) return null;
    const tail = squash(words(addr).slice(-2).join(""));
    return squash(String(ref.text || "").replace(/\(.*?\)/g, "").trim()).endsWith(tail) ? at : null;
  };
  const search = async (query, more) => {
    const r = await ask("search", { service: "search", request: "search", version: "2.0", crs: "EPSG:4326", size: 10, query, ...more });
    return r.status === "OK" ? r.result?.items || [] : [];
  };

  for (const [type, addr] of p.a) {
    const at = await address(type, addr);
    if (at) return { ...at, by: "lot" };
  }
  for (const name of p.n) {
    for (const x of await search(name, { type: "place" })) {
      const a = x.address || {}, at = point(x.point);
      if (at && !notSite.test(x.title || "") && (!p.u.length || words(`${a.parcel || ""} ${a.road || ""}`).includes(p.u[0]))
        && (here(a.parcel) || here(a.road))) return { ...at, by: "name" };
    }
  }
  for (const near of p.near) {
    for (const [pnu, want] of near.pnu || []) {
      const r = await ask("data", { service: "data", request: "GetFeature", data: "LP_PA_CBND_BUBUN", format: "json", size: 100,
        geometry: "true", attribute: "true", crs: "EPSG:4326", attrFilter: `pnu:like:${pnu}` });
      const found = [];
      for (const f of r.status === "OK" ? r.result?.featureCollection?.features || [] : []) {
        const ring = f.geometry?.coordinates?.[0]?.[0];
        if (!ring?.length) continue;
        const at = point({ x: ring.reduce((s, c) => s + c[0], 0) / ring.length, y: ring.reduce((s, c) => s + c[1], 0) / ring.length });
        if (at) found.push([Math.abs(parseInt(String(f.properties.pnu).slice(-4), 10) - want), at]);
      }
      if (found.length) {
        found.sort((a, b) => a[0] - b[0] || a[1].lat - b[1].lat || a[1].lng - b[1].lng);
        return { ...found[0][1], by: "near" };
      }
    }
    for (const addr of near.addr || []) {
      const at = await address("PARCEL", addr);
      if (at) return { ...at, by: "near" };
    }
  }
  for (const u of p.u) {
    for (const x of await search(`${p.s.join(" ")} ${u}`, { type: "district", category: "L4" })) {
      const at = point(x.point);
      if (at && p.c && String(x.id || "").startsWith(p.c) && words(x.title).includes(u)) return { ...at, by: "dong" };
    }
  }
  return null;
}

export default {
  async fetch(request, env) {
    const head = { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "access-control-allow-origin": SITE, vary: "Origin" };
    const reply = (status, body) => new Response(JSON.stringify(body), { status, headers: head });
    if (request.method !== "GET") return reply(405, { error: "GET만 됩니다" });
    if (request.headers.get("origin") !== SITE) return reply(403, { error: "SEE:리얼 사이트에서만 쓸 수 있습니다" });
    if (!env.VWORLD_KEY) return reply(500, { error: "브이월드 키가 아직 없습니다" });
    const url = new URL(request.url), sido = url.searchParams.get("sido") || "", v = url.searchParams.get("v") || "";
    const want = [...new Set((url.searchParams.get("i") || "").split(",").filter((x) => /^\d{1,4}$/.test(x)).map(Number))].slice(0, MAX_ITEMS);
    let geo;
    try {
      const name = [...new TextEncoder().encode(sido.slice(0, 4))].map((b) => b.toString(16).padStart(2, "0")).join("");
      geo = await (await fetch(`${GEO}${name}.json?v=${encodeURIComponent(v)}`)).json();
    } catch (e) {
      return reply(502, { error: "사이트의 단지 목록을 읽지 못했습니다" });
    }
    const plans = geo.plans;
    if (String(geo.stamp) !== v) return reply(409, { error: "목록이 바뀌었습니다. 새로고침해 주세요" });

    const ask = asker(env.VWORLD_KEY.trim()), notSite = new RegExp(geo.not_site), points = {}, again = [];
    let error = "";
    const line = [...want];
    await Promise.all([0, 1, 2, 3].map(async () => {   // 동시에 네 곳씩
      while (line.length) {
        const i = line.shift();
        try {
          points[i] = plans[i] ? await locate(plans[i], geo.alias, notSite, ask) : null;
        } catch (e) {
          if (e instanceof Busy) { if (want.length > 1) again.push(i); else points[i] = null; }
          else { points[i] = null; error = e instanceof Failed ? e.message : "위치 찾기 오류"; }
        }
      }
    }));
    return reply(200, { points, again, error });
  },
};
