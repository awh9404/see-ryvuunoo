"""KB부동산 월간 주택 시계열(엑셀) 받기·읽기.

KB부동산은 공식 API가 없어서, KB통계 자료실 화면이 쓰는 주소에서 최신 파일을 찾아 내려받는다.
(공식 API가 아니므로 KB가 사이트를 바꾸면 동작하지 않을 수 있다. 그때는 이전 데이터를 그대로 쓴다.)

결과 구조 (kb.json):
{
  "source_file": "202611_월간 주택 시계열.xlsx", "fetched_at": "...",
  "base": "1986-01",                       # 모든 시계열의 월 번호 기준(0 = 1986-01)
  "regions": [{"key","name","parent","level","agg"}, ...],   # 매매 시트 순서
  "series": {"sale": {"meta": {...}, "data": {key: [시작월번호, [값...]]}}, ...}
}
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import defusedxml.ElementTree as SafeET  # 외부 엑셀의 XML을 안전하게 읽기 (XXE 등 차단)

from sources import SourceError

UA = "Mozilla/5.0 (econ-dashboard personal use)"
REF_URL = "https://api.kbland.kr/land-extra/statistics/reference"
DOWN_URL = "https://api.kbland.kr/land-extra/statistics/getfiledown"
BASE_YEAR = 1986
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

# 화면에 보여줄 KB 지표: (키, 시트 이름, 한 지역당 열에서 찾을 측정항목 이름 또는 None, 이름, 단위)
SERIES = [
    ("sale", "2.매매APT", None, "매매", "지수"),
    ("jeonse", "6.전세APT", None, "전세", "지수"),
    ("ratio", "28.아파트매매전세비", None, "전세가율", "%"),
    ("buyer", "21.매수우위", "매수우위지수", "매수우위", "지수"),
    ("sale_active", "22.매매거래활발", "매매거래활발지수", "매매거래", "지수"),
    ("supply", "23.전세수급", "전세수급지수", "전세수급", "지수"),
    ("jeonse_active", "24.전세거래활발", "전세거래활발지수", "전세거래", "지수"),
    ("sale_outlook", "25.KB부동산 매매가격 전망지수", "매매전망지수", "매매전망", "지수"),
    ("jeonse_outlook", "26.KB부동산 전세가격 전망지수", "전세전망지수", "전세전망", "지수"),
    ("rent", "9.KB아파트 월세지수", None, "월세", "지수"),
    # 지역 목록을 비싼 곳부터 정렬하는 데 쓴다 (차트에는 안 그림). 2행(시·도·시)과 3행(구)에 지역 이름이 나뉘어 있음
    ("price", "47.㎡당아파트평균매매", None, "㎡당 아파트 평균매매가", "만원/㎡"),
]

# 매매 시트 2행에 나오는 이름 중 '최상위'로 둘 것 (나머지 2행 이름은 바로 앞 최상위의 하위)
TOP = {"전국", "서울특별시", "6개광역시", "부산광역시", "대구광역시", "인천광역시", "전남광주통합특별시",
       "(구)광주광역시", "대전광역시", "울산광역시", "5개광역시", "수도권", "세종특별자치시", "경기도",
       "강원특별자치도", "충청북도", "충청남도", "전북특별자치도", "(구)전라남도", "경상북도", "경상남도",
       "제주특별자치도", "기타지방"}
AGG = {"전국", "6개광역시", "5개광역시", "수도권", "기타지방", "강북14개구", "강남11개구"}


# ── KB 자료실에서 최신 파일 찾기·받기 ─────────────────────────────────
def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://kbland.kr/"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"KB부동산 접속 실패: {e}") from None


def latest_file(today: date | None = None) -> dict:
    """가장 최근 '월간 주택 시계열' 파일 정보 {원본파일명, 파일경로, 파일명}."""
    today = today or date.today()
    found = []
    for year in (today.year, today.year - 1):
        q = urllib.parse.urlencode({"주월간구분": 1, "기준년월시작일": f"{year}-01-01",
                                    "기준년월종료일": f"{year}-12-31"})
        data = json.loads(_get(f"{REF_URL}?{q}").decode("utf-8"))
        def walk(v):
            if isinstance(v, dict):
                if "월간 주택 시계열" in str(v.get("원본파일명", "")):
                    found.append(v)
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        walk(data.get("dataBody", {}).get("data", {}))
        if found:
            break
    if not found:
        raise SourceError("KB 자료실에서 '월간 주택 시계열' 파일을 찾지 못함 (사이트 구조가 바뀌었을 수 있음)")
    return max(found, key=lambda f: f["원본파일명"])  # 파일명 앞 YYYYMM이 가장 큰 것


def download(info: dict) -> bytes:
    q = urllib.parse.urlencode({"urlpath": f"{info['파일경로']}/{info['파일명']}",
                                "filename": info["원본파일명"]})
    data = _get(f"{DOWN_URL}?{q}", timeout=180)
    if not data.startswith(b"PK"):
        raise SourceError("KB 파일이 엑셀 형식이 아님")
    return data


# ── 엑셀 읽기 (표준 zip + 안전한 XML 파서) ──────────────────────────────
def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


class Book:
    def __init__(self, data: bytes):
        self.z = zipfile.ZipFile(BytesIO(data))
        self.shared = []
        if "xl/sharedStrings.xml" in self.z.namelist():
            for si in SafeET.fromstring(self.z.read("xl/sharedStrings.xml")).iter(NS + "si"):
                self.shared.append("".join(t.text or "" for t in si.iter(NS + "t")))
        wb = SafeET.fromstring(self.z.read("xl/workbook.xml"))
        rels = SafeET.fromstring(self.z.read("xl/_rels/workbook.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels}
        self.sheets = {s.get("name"): "xl/" + target[s.get(RID)].lstrip("/").removeprefix("xl/")
                       for s in wb.iter(NS + "sheet")}

    def rows(self, name: str):
        """(행번호, {열번호: 문자열}) 를 차례로."""
        with self.z.open(self.sheets[name]) as f:
            for _, el in SafeET.iterparse(f):
                if el.tag == NS + "row":
                    vals = {}
                    for c in el.iter(NS + "c"):
                        v = c.find(NS + "v")
                        if v is not None and v.text is not None:
                            vals[_col(c.get("r"))] = self.shared[int(v.text)] if c.get("t") == "s" else v.text
                        else:
                            is_ = c.find(NS + "is")
                            if is_ is not None:
                                vals[_col(c.get("r"))] = "".join(t.text or "" for t in is_.iter(NS + "t"))
                    yield int(el.get("r")), vals
                    el.clear()


def norm(s: str) -> str:
    """'부산광역시  Busan' → '부산광역시', '5개광역시 (인천外)' → '5개광역시', 공백 제거."""
    s = (s or "").replace("\n", " ")
    s = re.sub(r"\s+\d*\s*[A-Za-z].*$", "", s)  # 뒤에 붙은 영어 이름 ('5 Large Cities' 등) 제거
    s = s.replace("(인천外)", "").replace(" ", "").strip()
    return s


def parse_period(label: str, prev_year: int | None) -> tuple[int, int] | None:
    """'86.1' / "'00.1" / '2015.12' / '2' (같은 해의 월) → (연, 월)."""
    s = str(label).strip().strip("'").strip()
    m = re.fullmatch(r"(\d{2}|\d{4})\.(\d{1,2})", s)
    if m:
        y = int(m.group(1))
        if y < 100:
            y += 1900 if y >= 50 else 2000
        return y, int(m.group(2))
    m = re.fullmatch(r"(\d{1,2})(\.0)?", s)
    if m and prev_year:
        return prev_year, int(m.group(1))
    return None


# 가격지수·전세가율은 0이 나올 수 없는 값. KB가 없어진 지역(2026.7 개편된 인천 중구·동구·서구 등)의 빈 달에
# 0을 넣어 두어서 그래프가 바닥으로 꽂히므로, 이 지표들의 0은 '자료 없음'으로 본다
NO_ZERO = {"sale", "jeonse", "ratio", "rent", "price"}


def cell_value(sid: str, v) -> float | None:
    """엑셀 칸 값 → 숫자 (숫자가 아니거나, 0이 될 수 없는 지표의 0이면 None)."""
    try:
        x = round(float(v), 3)
    except (TypeError, ValueError):
        return None
    return None if x == 0 and sid in NO_ZERO else x


def month_no(y: int, m: int) -> int:
    return (y - BASE_YEAR) * 12 + (m - 1)


def build_regions(book: Book) -> list[dict]:
    """매매 시트 2·3행에서 지역 계층을 만든다 (열 순서 유지)."""
    hdr = {}
    for r, vals in book.rows("2.매매APT"):
        if r in (2, 3):
            hdr[r] = vals
        if r > 3:
            break
    regions, top, mid = [], None, None
    for c in sorted(set(hdr[2]) | set(hdr[3])):
        if c == 0:
            continue
        if c in hdr[2]:
            name = norm(hdr[2][c])
            if name == "제주/서귀포":
                parent, level = "제주특별자치도", 1   # 엑셀상 제주특별자치도보다 앞에 있음
            elif name in TOP:
                top, mid, parent, level = name, None, None, 0
            else:
                parent, level, mid = top, 1, name
            key = name if level == 0 else f"{parent}/{name}"
            if level == 1:
                mid = key
        else:
            name = norm(hdr[3][c])
            parent_key = mid or top
            key, parent, level = f"{parent_key}/{name}", parent_key, 2 if mid else 1
        regions.append({"key": key, "name": name, "parent": parent if level else None,
                        "level": level, "agg": name in AGG, "col": c})
    # 제주/서귀포는 제주특별자치도 키로 연결
    for rg in regions:
        if rg["name"] == "제주/서귀포":
            rg["key"], rg["parent"] = "제주특별자치도/제주·서귀포", "제주특별자치도"
    return regions


def _align(labels: list[tuple[int, str]], regions: list[dict]) -> dict[int, str]:
    """다른 시트의 (열, 지역이름) 목록을 매매 시트 지역 순서에 맞춰 키로 연결."""
    def same(a: str, b: str) -> bool:  # '의왕' = '의왕시'
        return a == b or a + "시" == b or b + "시" == a

    out, used, i = {}, set(), 0
    for col, label in labels:
        n = norm(label)
        if not n:
            continue
        # 1) 순서대로 다음에 나오는 같은 이름 (구 이름이 여러 시에 겹치므로 순서가 중요)
        j = i
        while j < len(regions) and not same(norm(regions[j]["name"]), n):
            j += 1
        if j < len(regions):
            out[col] = regions[j]["key"]
            used.add(j)
            i = j + 1
            continue
        # 2) 시트마다 순서가 조금 다른 큰 지역(제주, 수도권 등): 아직 안 쓴 같은 이름의 최상위·2단계 지역
        for k, rg in enumerate(regions):
            if k not in used and rg["level"] <= 1 and same(norm(rg["name"]), n):
                out[col] = rg["key"]
                used.add(k)
                break
    return out


# 지역 합치기: {새 키: (주 지역, 이어 붙일 지역)}
#  광주: 2026.7 전남광주통합특별시(광주+전남)가 새로 생겼지만 (구)광주광역시도 계속 나온다.
#  → '광주광역시' 하나로 보여주고 숫자는 (구)광주광역시를 쓴다. 나중에 (구)광주가 끊기면
#    그 다음 달부터 전남광주 값으로 이어 붙인다 (지역 범위가 넓어져 값이 튈 수 있음).
MERGE = {"광주광역시": ("(구)광주광역시", "전남광주통합특별시")}
# 이름만 바꾸기: KB가 붙인 '(구)'를 떼서 보여준다
RENAME = {"(구)전라남도": "전라남도"}


def merge_regions(out: dict) -> dict:
    regions, series = out["regions"], out["series"]
    for new, (main, extra) in MERGE.items():
        # 지역 목록: 주 지역을 새 이름으로, 하위 지역 키도 바꾸고, 이어 붙일 지역은 목록에서 뺀다
        rekey = lambda k: new + k[len(main):] if k == main or k.startswith(main + "/") else k
        kept = []
        for rg in regions:
            if rg["key"] == extra:
                continue
            rg = dict(rg, key=rekey(rg["key"]), parent=rekey(rg["parent"]) if rg["parent"] else None)
            if rg["key"] == new:
                rg["name"] = new
            kept.append(rg)
        regions[:] = kept
        joined = {}
        for sid, s in series.items():
            d = s["data"]
            a, b = d.pop(main, None), d.pop(extra, None)
            for k in [k for k in d if k.startswith(main + "/")]:
                d[rekey(k)] = d.pop(k)
            if not a and not b:
                continue
            if not a:
                d[new] = b
                continue
            d[new] = a
            if b:
                a_end = a[0] + len(a[1]) - 1
                while a_end >= a[0] and a[1][a_end - a[0]] is None:
                    a_end -= 1
                b_start, b_vals = b
                tail = [v for i, v in enumerate(b_vals) if b_start + i > a_end]
                if tail and any(v is not None for v in tail):
                    first = max(b_start, a_end + 1)
                    d[new] = [a[0], a[1][: a_end - a[0] + 1] + [None] * (first - a_end - 1) + tail]
                    joined[sid] = f"{1986 + first // 12}-{first % 12 + 1:02d}"
        if joined:
            out.setdefault("joined", {})[new] = {"from": extra, "since": joined}
    for old, new in RENAME.items():
        rekey = lambda k: new + k[len(old):] if k and (k == old or k.startswith(old + "/")) else k
        for rg in regions:
            if rg["key"] == old:
                rg["name"] = new
            rg["key"], rg["parent"] = rekey(rg["key"]), rekey(rg["parent"])
        for s in series.values():
            d = s["data"]
            for k in [k for k in d if rekey(k) != k]:
                d[rekey(k)] = d.pop(k)
    return out


# ── 지방 시군구 전세가율: KB 데이터허브 ─────────────────────────────────
# 월간 엑셀의 전세가율 시트에는 지방이 도 단위까지만 있다 (포항·청주·창원 등은 없음).
# 같은 KB 주택가격동향조사 값이 KB부동산 데이터허브(data.kbland.kr)에는 시군구까지 있어서
# 엑셀에 전세가율이 없는 지역만 여기서 채운다 (지방 시군구는 2022.01부터).
# 공식 API가 아니라 데이터허브 화면이 쓰는 주소라, 바뀌면 채우지 못하고 엑셀 값만 쓴다.
HUB_URL = "https://data-api.kbland.kr/bfmstat/weekMnthlyHuseTrnd/dealCntstTnantRato"
# 우리 시·도 키 → 데이터허브 지역코드 (전라남도 시·군은 허브에서 '광주'(전남광주통합) 아래에 있음)
HUB_CODES = {"강원특별자치도": "5100000000", "충청북도": "4300000000", "충청남도": "4400000000",
             "전북특별자치도": "5200000000", "전라남도": "1200000000", "경상북도": "4700000000",
             "경상남도": "4800000000"}


def hub_fetch(code: str) -> dict:
    """데이터허브에서 시·도 하나의 하위 지역 아파트 전세가율 전체 기간 → {"dates": [YYYYMM], "rows": [(이름, 값들)]}."""
    q = urllib.parse.urlencode({"title": "아파트 매매가격대비 전세가격비율", "기간": "99", "매물종별구분": "01",
                                "단위": "(단위:%)", "지역코드": code})
    req = urllib.request.Request(f"{HUB_URL}?{q}", headers={"User-Agent": UA, "Referer": "https://data.kbland.kr/"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8"))["dataBody"]["data"]
        return {"dates": data["날짜리스트"], "rows": [(x["지역명"], x["dataList"]) for x in data["데이터리스트"]]}
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"KB 데이터허브 전세가율 받기 실패({code}): {e}") from None


def hub_match(key: str, names: list[str]) -> str | None:
    """'경상북도/포항시/남구' ↔ 허브 이름 '포항시 남구', '경상남도/거제' ↔ '거제시'."""
    def same(a: str, b: str) -> bool:
        return a == b or a + "시" == b or b + "시" == a

    parts = key.split("/")[1:]
    for n in names:
        hp = n.split()
        if len(hp) == len(parts) and all(same(a, b) for a, b in zip(parts, hp)):
            return n
    return None


def fill_ratio_from_hub(out: dict, fetch=hub_fetch) -> dict:
    """엑셀에 전세가율이 없는 지방 시군구를 데이터허브 값으로 채운다. 실패하면 out["hub_error"]에 적고 엑셀 값만 둔다."""
    ratio = out["series"].get("ratio")
    if not ratio:
        return out
    d = ratio["data"]
    out.pop("hub_error", None)
    want: dict[str, list[str]] = {}
    for rg in out["regions"]:
        top = rg["key"].split("/")[0]
        if rg["level"] >= 1 and top in HUB_CODES and rg["key"] not in d:
            want.setdefault(top, []).append(rg["key"])
    filled, errors = [], []
    for top, keys in want.items():
        try:
            hub = fetch(HUB_CODES[top])
        except Exception as e:  # noqa: BLE001 — 허브 쪽 문제로 KB 자료 전체를 버리지 않게
            errors.append(str(e))
            continue
        months = [month_no(int(ym[:4]), int(ym[4:6])) for ym in hub["dates"]]
        rows = dict(hub["rows"])
        for key in keys:
            name = hub_match(key, list(rows))
            if not name:
                continue
            vals = {m: round(float(v), 3) for m, v in zip(months, rows[name])
                    if isinstance(v, (int, float)) and v > 0}
            if vals:
                lo, hi = min(vals), max(vals)
                d[key] = [lo, [vals.get(m) for m in range(lo, hi + 1)]]
                filled.append(key)
    ratio["hub"] = sorted(filled)
    if errors:
        out["hub_error"] = "; ".join(errors)
    return out


def parse(data: bytes) -> dict:
    book = Book(data)
    regions = build_regions(book)
    series = {}
    for sid, sheet, metric, label, unit in SERIES:
        if sheet not in book.sheets:
            continue
        head, body = {}, []
        for r, vals in book.rows(sheet):
            if r <= 4:
                head[r] = vals
            else:
                body.append(vals)
        if sid in ("sale", "jeonse"):
            colkey = {rg["col"]: rg["key"] for rg in regions}
        elif metric:
            # 2행: 지역이름(묶음 시작 열), 3행: 측정항목 → 측정항목 열을 그 묶음의 지역으로
            starts = sorted((c, v) for c, v in head.get(2, {}).items() if c > 0 and norm(v))
            start_key = _align(starts, regions)
            colkey = {}
            for c, v in head.get(3, {}).items():
                if metric.replace(" ", "") in v.replace(" ", ""):
                    owner = max((s for s, _ in starts if s <= c), default=None)
                    if owner in start_key:
                        colkey[c] = start_key[owner]
        elif sid == "price":
            # 2행(시·도·시)과 3행(구)을 열 순서대로 합쳐 지역 이름 목록으로
            row = {**head.get(3, {}), **head.get(2, {})}
            colkey = _align(sorted((c, v) for c, v in row.items() if c > 0), regions)
        else:
            # 지역이 한 행(2행)에 모두 나열된 시트
            row = head.get(2, {})
            colkey = _align(sorted((c, v) for c, v in row.items() if c > 0), regions)
        data_by_key: dict[str, dict[int, float]] = {k: {} for k in colkey.values()}
        year = None
        for vals in body:
            p = parse_period(vals.get(0, ""), year)
            if not p:
                continue
            year = p[0]
            mn = month_no(*p)
            for c, k in colkey.items():
                x = cell_value(sid, vals.get(c))
                if x is not None:
                    data_by_key[k][mn] = x
        packed = {}
        for k, d in data_by_key.items():
            if not d:
                continue
            lo, hi = min(d), max(d)
            packed[k] = [lo, [d.get(m) for m in range(lo, hi + 1)]]
        series[sid] = {"meta": {"name": label, "unit": unit, "sheet": sheet}, "data": packed}
    return merge_regions({
        "base": f"{BASE_YEAR}-01",
        "regions": [{k: v for k, v in rg.items() if k != "col"} for rg in regions],
        "series": series,
    })


def fetch(prev: dict | None = None) -> dict:
    """최신 파일이 이전과 같으면 이전 결과를 그대로, 아니면 새로 받아 읽는다."""
    info = latest_file()
    if prev and prev.get("source_file") == info["원본파일명"] and prev.get("version") == VERSION:
        prev.pop("error", None)
        if prev.get("hub_error"):   # 지난번 데이터허브 받기가 실패했으면 그것만 다시
            fill_ratio_from_hub(prev)
        return prev
    out = fill_ratio_from_hub(parse(download(info)))
    out["source_file"] = info["원본파일명"]
    out["fetched_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    out["version"] = VERSION
    return out


# ── 내 PC 서버용 캐시 ─────────────────────────────────────────────────
VERSION = 6  # 읽는 방식이 바뀌면 올려서 다시 읽게 함 (4: 지수의 0을 빈칸으로, 5: ㎡당 평균매매가 추가,
#              6: 지방 시군구 전세가율을 데이터허브로 채움)
CACHE = Path(__file__).resolve().parent / "cache" / "kb.json"
_lock = threading.Lock()


def load_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def get(hours: float = 6, force: bool = False) -> dict:
    """캐시가 오래됐으면 KB 자료실을 확인. 실패하면 이전 데이터 + error."""
    with _lock:
        prev = load_cache()
        fresh = prev and not force and time.time() - prev.get("checked_at", 0) < hours * 3600
        if fresh:
            return prev
        try:
            out = fetch(prev)
        except Exception as e:  # noqa: BLE001 — KB 쪽 문제로 경제지표까지 멈추지 않게
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            if prev:
                prev["error"] = msg
                return prev
            return {"error": msg}
        out["checked_at"] = time.time()
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return out
