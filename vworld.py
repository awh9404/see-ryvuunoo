"""브이월드(국토교통부) 지도: 미분양 단지 주소 → 위치.

- 내 컴퓨터(로컬 서버)에서는 여기서 바로 묻는다. 키는 config.json의 vworld_api_key에만 있고 브라우저로 내보내지 않는다.
- 공개 사이트에서는 Cloudflare의 작은 서버(worker/unsold-map.js)가 plans()에 적힌 대로 묻는다. 키는 그 서버의 비밀 칸에만 있다.
- 브이월드 약관: 지오코딩 결과는 실시간으로만 쓰고 저장하지 않는다 → 파일로 남기지 않는다 (하루 4만 건까지 무료).
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from sources import SourceError

ADDR_URL = "https://api.vworld.kr/req/address"
SEARCH_URL = "https://api.vworld.kr/req/search"
DATA_URL = "https://api.vworld.kr/req/data"   # 지적도(땅 번호 지도)
TIMEOUT = 6
SIDO_FULL = {"서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시",
             "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도", "강원": "강원특별자치도",
             "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도", "전남": "전라남도", "경북": "경상북도",
             "경남": "경상남도", "제주": "제주특별자치도"}

# 광주·전남은 2026년에 합쳐져 브이월드가 새 이름으로 답한다
ALIAS = {"광주": ["광주광역시", "전남광주"], "전남": ["전라남도", "전남광주"], "강원": ["강원"], "전북": ["전북", "전라북도"]}
_UNIT = r"[가-힣]+\d*(?:동(?:\d+가)?|리|가)"   # '대봉동590-395'처럼 붙여 쓴 번지를 동 이름에 넣지 않게
# 단지 자리가 아닌 곳 (이름으로 찾을 때)
_NOT_SITE = re.compile(r"모델하우스|견본|홍보|분양사무|입구|후문|정문|정류|주차|버스|상가|관리사무|어린이집|경로당|놀이터|유치원|부동산|공인중개|의원|약국|마트|편의점")
_LOT = r"(산\s*)?(\d+(?:-\d+)?)(?![\d-])(?!\s*(?:블록|블럭|로트|단지|차|BL|블|지구|구역|필지|세대|층|[A-Za-z]))"


_gap = threading.Lock()


def _get(url: str) -> bytes:
    for i in range(3):   # 가끔 답이 늦거나 바쁘다고 끊는다 → 조금 쉬고 다시
        if i:
            time.sleep(0.7 * i)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=TIMEOUT) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001  (주소에 키가 들어 있어 원래 오류 글은 내보내지 않는다)
            if i == 2:
                raise SourceError(f"브이월드 접속 실패: {type(e).__name__}") from None
    raise SourceError("브이월드 접속 실패")


def _json(url: str, **params) -> dict:
    with _gap:   # 한꺼번에 몰아 물으면 서비스가 끊긴다 (2026-12-22)
        time.sleep(0.03)
    try:
        return json.loads(_get(url + "?" + urllib.parse.urlencode(params))).get("response") or {}
    except ValueError:
        raise SourceError("브이월드 응답을 읽지 못함") from None


def queries(sido: str, it: dict) -> list[tuple[str, str]]:
    """단지 한 곳 → 찾아볼 주소들 [(PARCEL|ROAD, 주소)]."""
    head = f"{SIDO_FULL.get(sido, sido)} {it.get('sgg') or ''}".strip()
    dong, addr = it.get("dong") or "", it.get("addr") or ""
    text = f"{dong} {addr}"
    eup = re.search(r"[가-힣]+\d*[읍면](?=\s|$)", re.sub(r"[(\[].*", "", text))
    eup = eup.group(0) + " " if eup else ""
    out = []
    m = re.search(rf"(?<![가-힣])({_UNIT})\s*{_LOT}", addr)
    if m:
        out.append(("PARCEL", f"{head} {eup}{m[1]} {'산' if m[2] else ''}{m[3]}"))
    else:
        m = re.match(rf"\s*{_LOT}", addr)
        unit = re.findall(_UNIT, dong)
        if m and unit:
            out.append(("PARCEL", f"{head} {eup}{unit[-1]} {'산' if m[1] else ''}{m[2]}"))
    m = re.search(r"(?<![가-힣\d])([가-힣]+\d*(?:대로|로|길)(?:\d+번?길)?)\s*(\d+(?:-\d+)?)", addr)
    if m:
        out.append(("ROAD", f"{head} {m[1]} {m[2]}"))
    return out


def _point(p: dict) -> tuple[float, float] | None:
    try:
        x, y = float(p["x"]), float(p["y"])
    except (KeyError, TypeError, ValueError):
        return None
    return (round(y, 6), round(x, 6)) if 124 < x < 132.5 and 32.5 < y < 39 else None


def _same_sgg(sido: str, it: dict, text: str) -> bool:
    """찾은 곳이 같은 시·도, 같은 시군구인지 ('중구'·'서구'는 여러 시에 있어 시·도도 본다)."""
    words = text.split()
    return bool(words) and any(words[0].startswith(a) for a in ALIAS.get(sido, [SIDO_FULL.get(sido, sido)])) \
        and all(w in words for w in (it.get("sgg") or "").split())


def _name_forms(name: str) -> list[str]:
    """단지 이름을 조금씩 바꿔 가며 찾아본다 (띄어쓰기, 끝의 '아파트'·'1단지'·'2차')."""
    base = re.sub(r"\s*(아파트|주상복합)$", "", name.strip())
    short = re.sub(r"\s*\(?\d+\s*(단지|차|BL)\)?$", "", base, flags=re.I)
    return list(dict.fromkeys(x for x in (name.strip(), base, base.replace(" ", ""), short, short.replace(" ", "")) if len(x) >= 4))


def _squash(t: str) -> str:
    return re.sub(r"\s|-0(?=$|\s)", "", t or "")


def _address(sido: str, it: dict, typ: str, addr: str, key: str) -> dict | None:
    """주소 → 위치. 물어본 번지가 없으면 엉뚱한 번지로 답할 때가 있어(동인동1가 211 → 동인동3가 211-1),
    답한 주소가 물어본 것과 같을 때만 믿는다."""
    r = _json(ADDR_URL, service="address", request="getCoord", version="2.0", crs="EPSG:4326", type=typ, address=addr, key=key)
    if r.get("status") == "ERROR":
        raise SourceError(f"브이월드 오류: {(r.get('error') or {}).get('code', '')}")
    ref = r.get("refined") or {}
    s = ref.get("structure") or {}
    p = _point((r.get("result") or {}).get("point") or {}) if r.get("status") == "OK" else None
    if not p or not _same_sgg(sido, it, f"{s.get('level1', '')} {s.get('level2', '')}"):
        return None
    text = re.sub(r"\(.*?\)", "", ref.get("text") or "").strip()
    if not _squash(text).endswith(_squash("".join(addr.split()[-2:]))):
        return None
    return {"lat": p[0], "lng": p[1]}


def _center(feature: dict) -> tuple[float, float] | None:
    """땅 모양(다각형)의 가운데."""
    try:
        ring = feature["geometry"]["coordinates"][0][0]
        return _point({"x": sum(a[0] for a in ring) / len(ring), "y": sum(a[1] for a in ring) / len(ring)})
    except (KeyError, IndexError, TypeError, ZeroDivisionError):
        return None


def _near(sido: str, it: dict, typ_addr: list[tuple[str, str]], key: str) -> dict | None:
    """재개발로 없어진 번지: 지적도에서 바로 옆 번지를 찾는다 (같은 본번의 가까운 부번 → 옆 본번)."""
    a = next((a for t, a in typ_addr if t == "PARCEL"), "")
    m = re.search(r"(\S+) (산?)(\d+)(?:-(\d+))?$", a)
    if not m:
        return None
    unit, mt, bon, bu = m[1], "2" if m[2] else "1", int(m[3]), int(m[4] or 0)
    bjd = str(it.get("bjd") or "")
    if len(bjd) == 10 and not unit.endswith("리"):
        for b in (bon, bon - 1, bon + 1, bon - 2, bon + 2):
            if b <= 0:
                continue
            r = _json(DATA_URL, service="data", request="GetFeature", data="LP_PA_CBND_BUBUN", format="json", size=100,
                      domain="http://127.0.0.1", geometry="true", attribute="true", crs="EPSG:4326",
                      attrFilter=f"pnu:like:{bjd}{mt}{b:04d}", key=key)
            fs = ((r.get("result") or {}).get("featureCollection") or {}).get("features") or [] if r.get("status") == "OK" else []
            fs = [(abs(int(str(f["properties"]["pnu"])[-4:]) - (bu if b == bon else 0)), c) for f in fs if (c := _center(f))]
            if fs:
                c = min(fs)[1]
                return {"lat": c[0], "lng": c[1], "by": "near"}
        return None
    head = a[:m.start(2)]   # 리는 법정동 코드가 없어 주소로 하나씩
    for lot in dict.fromkeys(x for x in (f"{bon}", f"{bon}-1", f"{bon}-2", f"{bon - 1}", f"{bon + 1}", f"{bon - 2}", f"{bon + 2}")
                             if not x.startswith(("0", "-"))):
        p = _address(sido, it, "PARCEL", f"{head}{m[2]}{lot}", key)
        if p:
            return {**p, "by": "near"}
    return None


def locate(sido: str, it: dict, key: str) -> dict | None:
    """{lat, lng, by}: by = lot(주소) / name(단지 이름) / near(옆 번지, 대략) / dong(동 가운데, 대략)."""
    own = queries(sido, it)
    now = [q for t in it.get("now") or [] for q in queries(sido, {"sgg": it.get("sgg"), "addr": re.sub(r"(\d)-(?=\s|$)", r"\1", t)})]
    # K-apt의 지금 주소가 가장 정확하다. 다만 이름을 짐작해 붙인 단지(추정)나 두 자료의 번지가 같은 단지는 번지를 먼저
    # (대구역 한라하우젠트: 번지는 같은데 K-apt 도로명만 1.9km 떨어진 곳)
    lot_first = it.get("name_src") == "kapt" or any(q[0] == "PARCEL" and q in own for q in now)
    pub = queries(sido, {"sgg": it.get("sgg"), "addr": it.get("pub") or ""})   # 분양 공고에 적힌 주소
    for typ, a in (own + now if lot_first else now + own) + pub:
        p = _address(sido, it, typ, a, key)
        if p:
            return {**p, "by": "lot"}

    def search(q, **kw):
        r = _json(SEARCH_URL, service="search", request="search", version="2.0", crs="EPSG:4326", size=10, query=q, key=key, **kw)
        return ((r.get("result") or {}).get("items") or []) if r.get("status") == "OK" else []

    units = [u for _, a in own + [q for q in pub if q[0] == "PARCEL"] for u in a.split()[-2:-1]] + (it.get("dong") or "").split()
    units = list(dict.fromkeys(x for x in units if re.search(r"(동|리|가|읍|면)$", x)))
    for q in _name_forms(it.get("name") or ""):
        for x in search(q, type="place"):
            a = x.get("address") or {}
            at = f"{a.get('parcel') or ''} {a.get('road') or ''}"
            p = _point(x.get("point") or {})
            if p and not _NOT_SITE.search(x.get("title") or "") and (not units or units[0] in at.split()) \
                    and (_same_sgg(sido, it, a.get("parcel") or "") or _same_sgg(sido, it, a.get("road") or "")):
                return {"lat": p[0], "lng": p[1], "by": "name"}
    for qs in (own, pub):
        p = _near(sido, it, qs, key) if qs else None
        if p:
            return p
    for u in units:
        for x in search(f"{it.get('sgg') or ''} {u}", type="district", category="L4"):
            p = _point(x.get("point") or {})
            if p and str(x.get("id") or "").startswith(it.get("sgg_code") or "-") and u in (x.get("title") or "").split():
                return {"lat": p[0], "lng": p[1], "by": "dong"}
    return None


def plan(sido: str, it: dict) -> dict:
    """locate가 물어볼 것을 미리 적은 목록: 공개 사이트에서는 worker/unsold-map.js가 이대로 묻는다 (좌표는 들어 있지 않다).
    a=주소들, n=단지 이름들, u=동 이름들, s=시군구, c=시군구 코드, near=옆 번지 찾기. locate를 고치면 여기와 worker도 같이 고친다."""
    own = queries(sido, it)
    now = [q for t in it.get("now") or [] for q in queries(sido, {"sgg": it.get("sgg"), "addr": re.sub(r"(\d)-(?=\s|$)", r"\1", t)})]
    lot_first = it.get("name_src") == "kapt" or any(q[0] == "PARCEL" and q in own for q in now)
    pub = queries(sido, {"sgg": it.get("sgg"), "addr": it.get("pub") or ""})
    units = [u for _, a in own + [q for q in pub if q[0] == "PARCEL"] for u in a.split()[-2:-1]] + (it.get("dong") or "").split()
    near = []
    for qs in (own, pub):
        a = next((a for t, a in qs if t == "PARCEL"), "")
        m = re.search(r"(\S+) (산?)(\d+)(?:-(\d+))?$", a)
        if not m:
            continue
        bon, bu, bjd = int(m[3]), int(m[4] or 0), str(it.get("bjd") or "")
        if len(bjd) == 10 and not m[1].endswith("리"):
            near.append({"pnu": [[f"{bjd}{'2' if m[2] else '1'}{b:04d}", bu if b == bon else 0]
                                 for b in (bon, bon - 1, bon + 1, bon - 2, bon + 2) if b > 0]})
        else:
            near.append({"addr": [f"{a[:m.start(2)]}{m[2]}{lot}" for lot in dict.fromkeys(
                (f"{bon}", f"{bon}-1", f"{bon}-2", f"{bon - 1}", f"{bon + 1}", f"{bon - 2}", f"{bon + 2}")) if not lot.startswith(("0", "-"))]})
    return {"a": [list(q) for q in dict.fromkeys((own + now if lot_first else now + own) + pub)], "n": _name_forms(it.get("name") or ""),
            "u": list(dict.fromkeys(x for x in units if re.search(r"(동|리|가|읍|면)$", x))),
            "s": (it.get("sgg") or "").split(), "c": it.get("sgg_code") or "", "near": near}


def plans(state: dict) -> dict:
    """사이트에 올리는 시·도별 파일 {파일 이름: 내용}. plans는 단지 목록과 같은 순서, stamp가 목록과 다르면 worker가 답하지 않는다.
    파일 이름은 시·도 이름의 UTF-8 16진수 (worker의 무료 계산 시간이 짧아 작게 나눈다)."""
    return {k.encode().hex() + ".json": {"stamp": state.get("checked_at"), "not_site": _NOT_SITE.pattern, "alias": ALIAS.get(k, [SIDO_FULL.get(k, k)]),
                                         "plans": [None if it.get("group") and not it.get("dong") else plan(k, it) for it in d["items"]]}
            for k, d in state["sido"].items()}


def locate_all(sido: str, items: list[dict], key: str) -> dict:
    """단지 목록과 같은 순서의 위치 목록. 비공개라 주소가 없는 줄은 None."""
    def one(it):
        if it.get("group") and not it.get("dong"):   # 비공개라도 동을 알면 동 가운데에 (대전, 양주 옥정동 등)
            return None, None
        try:
            return locate(sido, it, key), None
        except SourceError as e:
            return None, str(e)

    with ThreadPoolExecutor(max_workers=4) as ex:
        got = list(ex.map(one, items))
    errs = [e for _, e in got if e]
    return {"points": [p for p, _ in got], "error": errs[0] if errs else ""}
