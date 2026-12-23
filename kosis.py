"""통계청 KOSIS 오픈API: 국토교통부 미분양주택현황 (시·군·구, 월별).

- DT_MLTM_2082 시·군·구별 미분양현황 (2000.01~)
- DT_MLTM_5328 공사완료후(준공 후) 미분양현황 (2007.01~)

결과 키는 'KB 부동산 탭의 시·도 이름' 또는 '시·도/시군구 이름' (예: '대구광역시', '대구광역시/수성구').
화면(JS)에서 KB 지역 키에 맞춘다.

2026.07부터 광주·전남은 '전남광주' 아래에 함께 나오지만 시·군·구는 따로 나오므로,
광주광역시 = 광주 5개 구의 합, 전라남도 = 나머지 시·군의 합 으로 계산해 섞이지 않게 잇는다.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date

from sources import NET_TRIES, SourceError, net_reason

URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"
ORG = "116"
SIDO = {"전국": "전국", "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시",
        "광주": "광주광역시", "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도",
        "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도", "전남": "전라남도",
        "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도", "전남광주": "전남광주"}
GWANGJU_GU = {"동구", "서구", "남구", "북구", "광산구"}
TOTAL = {"계", "합계"}

# (화면 키, 통계표, 시도 분류ID, 시군구 분류ID, 시작, 추가 고정 분류 {objL3: 코드, ...})
TABLES = [
    ("unsold", "DT_MLTM_2082", "13102871087A", "13102871087B", "200001", {}),
    ("unsold_done", "DT_MLTM_5328", "13102871088A", "13102871088B", "200701",
     {"objL3": "13102871088C.0001", "objL4": "13102871088D.0001"}),  # 부문 계, 규모 계
]


DOWN_S = 600            # 끝내 접속하지 못했으면 이만큼은 막힌 것으로 보고, 다음 자료는 한 번만 짧게 묻는다
DOWN_TIMEOUT = 15       # (2026-12-23 깃허브에서 자료마다 90초씩 세 번 기다리다 25분을 넘겨 사이트를 못 올림)
_down_at: float | None = None


def _get(params: dict, timeout: float = 90, tries: int = NET_TRIES) -> list:
    global _down_at
    if _down_at is not None and time.monotonic() - _down_at < DOWN_S:
        timeout, tries = min(timeout, DOWN_TIMEOUT), 1
    q = urllib.parse.urlencode({**params, "method": "getList", "format": "json", "jsonVD": "Y"})
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{URL}?{q}", timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            _down_at = None
            break
        except Exception as e:  # noqa: BLE001 — 접속 실패는 잠깐 쉬었다가 다시
            if i == tries - 1:
                _down_at = time.monotonic()
                raise SourceError(f"KOSIS 접속 실패({tries}번 시도): {net_reason(e)}") from None
            time.sleep(5 * (i + 1))
    if isinstance(data, dict):  # 오류는 {err, errMsg}
        raise SourceError(f"KOSIS {data.get('err')}: {str(data.get('errMsg', ''))[:120]}")
    return data


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


WINDOW_YEARS = 7  # 한 번 요청에 받는 기간 (시군구 220여 개 × 84개월 < 4만 칸)


def _windows(start: str, end: str):
    y0, m0, y1, m1 = int(start[:4]), int(start[4:]), int(end[:4]), int(end[4:])
    a = y0 * 12 + m0 - 1
    b = y1 * 12 + m1 - 1
    while a <= b:
        e = min(a + WINDOW_YEARS * 12 - 1, b)
        yield f"{a // 12}{a % 12 + 1:02d}", f"{e // 12}{e % 12 + 1:02d}"
        a = e + 1


def fetch_table(key: str, tbl: str, sido_cls: str, sgg_cls: str, start: str, fixed: dict,
                today: date | None = None) -> dict:
    """{'대구광역시': {month_no: 값}, '대구광역시/수성구': {...}, ...} (month_no: 1986.01=0)."""
    today = today or date.today()
    out: dict[str, dict[int, float]] = defaultdict(dict)
    jn_parts: dict[str, dict[int, float]] = defaultdict(dict)   # 전남광주 시군구 → 광주/전남 합계용
    # 시도마다 따로 요청 (KOSIS는 한 번에 받을 수 있는 칸 수가 정해져 있음)
    rows = []
    for i in range(1, 20):
        sido_code = f"{sido_cls}.{i:04d}"
        for a, b in _windows(start, today.strftime("%Y%m")):
            try:
                rows += _get({"apiKey": key, "orgId": ORG, "tblId": tbl, "itmId": "ALL", "objL1": sido_code,
                              "objL2": "ALL", **fixed, "prdSe": "M", "startPrdDe": a, "endPrdDe": b})
            except SourceError as e:
                if "30" in str(e)[:9]:   # 30: 데이터 없음 (그 기간에 해당 시도 자료 없음)
                    continue
                raise
    if True:
        for r in rows:
            sido = SIDO.get(str(r.get("C1_NM", "")).strip())
            sgg = str(r.get("C2_NM", "")).strip()
            v, prd = _num(r.get("DT")), str(r.get("PRD_DE", ""))
            if not sido or v is None or len(prd) != 6:
                continue
            m = (int(prd[:4]) - 1986) * 12 + int(prd[4:]) - 1
            if sido == "전남광주":
                if sgg and sgg not in TOTAL:
                    top = "광주광역시" if sgg in GWANGJU_GU else "전라남도"
                    out[f"{top}/{sgg}"][m] = v
                    jn_parts[top][m] = jn_parts[top].get(m, 0) + v
                continue
            out[sido if sgg in TOTAL or not sgg else f"{sido}/{sgg}"][m] = v
    # 광주·전남 시도 합계가 끊긴 달은 시군구 합으로 채운다
    for top, months in jn_parts.items():
        for m, v in months.items():
            out[top].setdefault(m, v)
    return out


def pack(d: dict[int, float]) -> list:
    lo, hi = min(d), max(d)
    return [lo, [d.get(m) for m in range(lo, hi + 1)]]


def unpack(p: list) -> dict[int, float]:
    st, vals = p
    return {st + i: v for i, v in enumerate(vals) if v is not None}


def fetch_unsold(key: str, prev: dict | None = None, today: date | None = None) -> dict:
    """{'unsold': {지역: [시작월, [값...]]}, 'unsold_done': {...}}

    prev(이전 결과)가 있으면 최근 2년치만 새로 받아 덮어쓴다 (과거 값은 그대로, 수정분은 반영).
    """
    today = today or date.today()
    res = {}
    for sid, tbl, sido_cls, sgg_cls, start, fixed in TABLES:
        old = (prev or {}).get(sid)
        recent = f"{today.year - 2}{today.month:02d}"
        data = fetch_table(key, tbl, sido_cls, sgg_cls, max(start, recent) if old else start, fixed, today)
        if not data:
            raise SourceError(f"KOSIS {tbl}: 자료가 비어 있음")
        merged = {k: unpack(v) for k, v in (old or {}).items()}
        for k, months in data.items():
            merged.setdefault(k, {}).update(months)
        res[sid] = {k: pack(v) for k, v in merged.items() if v}
    return res


# ── 한국부동산원 전월세전환율 (아파트, 시·군·구, 2011.01~) ─────────────────
CONV_ORG, CONV_TBL, CONV_START = "408", "DT_30404_N0010", "201101"
CONV_TYPE = "01"   # 주택유형: 00 종합, 01 아파트, 02 연립다세대, 03 단독주택
# 부동산원 지역 코드 중 시·도에 해당하는 것 (그 아래 코드는 시·군·구)
CONV_SIDO = {"a0": "전국", "a7": "서울특별시", "a8": "부산광역시", "a9": "대구광역시", "a10": "인천광역시",
             "a11": "광주광역시", "a12": "대전광역시", "a13": "울산광역시", "a14": "세종특별자치시", "a15": "경기도",
             "a16": "강원특별자치도", "a17": "충청북도", "a18": "충청남도", "a19": "전북특별자치도", "a20": "전라남도",
             "a21": "경상북도", "a22": "경상남도", "a23": "제주특별자치도"}
# 서울 권역 → KB의 묶음 이름
CONV_GROUP = {"a701": "서울특별시/강북14개구", "a702": "서울특별시/강남11개구"}


def conv_key(code: str, name: str) -> str | None:
    """부동산원 지역 코드·이름 → 결과 키. '대구광역시/수성'처럼 시·도 전체 이름 + 부동산원 짧은 이름.
    (화면에서 KB 이름 '수성구'의 끝 글자 구·시·군을 떼고 맞춘다.) 권역(도심권 등)·묶음(수도권 등)은 None."""
    if code in CONV_SIDO:
        return CONV_SIDO[code]
    if code in CONV_GROUP:
        return CONV_GROUP[code]
    if code in {"a703", "a704", "a705", "a706", "a707"}:   # 서울 도심권·동북권 등 작은 권역
        return None
    for sc in sorted(CONV_SIDO, key=len, reverse=True):
        if sc != "a0" and code.startswith(sc) and len(code) > len(sc):
            return f"{CONV_SIDO[sc]}/{name.strip()}"
    return None


def fetch_conv(key: str, today: date | None = None) -> dict:
    """{'대구광역시': [시작월, [값...]], '대구광역시/수성': [...], ...} (단위 %, 매번 전체를 새로 받음)."""
    today = today or date.today()
    out: dict[str, dict[int, float]] = defaultdict(dict)
    for a, b in _windows(CONV_START, today.strftime("%Y%m")):
        try:
            rows = _get({"apiKey": key, "orgId": CONV_ORG, "tblId": CONV_TBL, "itmId": "ALL",
                         "objL1": CONV_TYPE, "objL2": "ALL", "prdSe": "M", "startPrdDe": a, "endPrdDe": b})
        except SourceError as e:
            if "30" in str(e)[:9]:
                continue
            raise
        for r in rows:
            k = conv_key(str(r.get("C2", "")), str(r.get("C2_NM", "")))
            v, prd = _num(r.get("DT")), str(r.get("PRD_DE", ""))
            if k and v is not None and len(prd) == 6:
                out[k][(int(prd[:4]) - 1986) * 12 + int(prd[4:]) - 1] = round(v, 3)
    if "서울특별시" not in out:
        raise SourceError("전월세전환율(부동산원): 자료가 비어 있음")
    return {k: pack(v) for k, v in out.items() if v}


# ── 행정안전부 주민등록인구 (시·군·구, 최신 달): 지역 목록을 인구순으로 정렬하는 데 쓴다 ─────────
def fetch_population(key: str) -> dict:
    """{'month': '2026-11', 'data': {'충청북도/청주시/상당구': 192286, ...}} (전국·전남광주 묶음은 뺌)."""
    rows = _get({"apiKey": key, "orgId": "101", "tblId": "DT_1B040A3", "itmId": "T20", "objL1": "ALL",
                 "prdSe": "M", "newEstPrdCnt": "1"})
    names = {str(r.get("C1", "")): str(r.get("C1_NM", "")).strip() for r in rows}
    out, month = {}, None
    for r in rows:
        code, name, v = str(r.get("C1", "")), str(r.get("C1_NM", "")).strip(), _num(r.get("DT"))
        if v is None or code == "00" or len(code) not in (2, 5):
            continue
        month = month or f"{str(r.get('PRD_DE'))[:4]}-{str(r.get('PRD_DE'))[4:6]}"
        sido = names.get(code[:2], "")
        if sido == "전남광주통합특별시":   # 2026 통합: 광주 5개 구 / 전남 시·군으로 나눠 (KB 지역에 맞춤)
            if len(code) == 2:
                continue
            sido = "광주광역시" if name in GWANGJU_GU else "전라남도"
        if len(code) == 2:
            out[sido] = int(v)
            continue
        parent = names.get(code[:4] + "0", "")
        # 시 아래 구(청주시 상당구 등): 코드 끝이 0이 아니고, 끝이 0인 같은 앞자리 지역이 '시'일 때
        if code[4] != "0" and parent.endswith("시") and name.endswith("구"):
            out[f"{sido}/{parent}/{name}"] = int(v)
        else:
            out[f"{sido}/{name}"] = int(v)
    if not out:
        raise SourceError("주민등록인구: 자료가 비어 있음")
    for sido in ("광주광역시", "전라남도"):   # 2026 통합으로 시·도 합계가 따로 안 나온다 → 시·군·구를 더한다
        parts = [v for k, v in out.items() if k.count("/") == 1 and k.startswith(sido + "/")]
        if sido not in out and parts:
            out[sido] = sum(parts)
    return {"month": month, "data": out}


# ── 국토교통부 주택 공급: 아파트 인허가·착공, 공동주택 분양 (시·도, 월별) ─────────────
# (키, 통계표, 시작, 고정 분류, 누계 여부)  인허가는 '월별 누계'라 당월 = 이번 달 누계 − 지난달 누계
SUPPLY = [
    ("permit", "DT_MLTM_1948", "200701",
     {"objL1": "ALL", "objL2": "13102871090B.0006", "objL3": "13102871090C.0007", "objL4": "13102871090D.0009"}, True),
    ("start", "DT_MLTM_5387", "201101",
     {"objL1": "ALL", "objL2": "13102766969B.0006", "objL3": "13102766969C.0007", "objL4": "13102766969D.0008"}, False),
    ("sale", "DT_MLTM_5557", "201301",   # 공동주택 분양실적: 분양+임대+조합 합계, 순계
     {"itmId": "13103133605T1", "objL1": "ALL", "objL2": "ALL", "objL3": "13102133605C.0001"}, False),
]
SUPPLY_TOTAL = {"전국", "총계", "합계"}


def _supply_region(r: dict) -> str | None:
    """행 → 지역 키 ('부산광역시', '전국', '전남광주'). 수도권·지방소계 같은 묶음은 None."""
    names = [str(r.get(f"C{i}_NM", "")).strip() for i in (1, 2)]
    if names[0] in SUPPLY_TOTAL and names[1] in ("", "합계", "아파트", "계(다가구동수기준)") or \
            names[0] == "합계" and names[1] == "합계":
        return "전국"
    for n in names:
        if n in SIDO:
            return SIDO[n]
    return None


def fetch_supply(key: str, today: date | None = None) -> dict:
    """{'permit': {지역: [시작월, [당월 값...]]}, 'start': {...}, 'sale': {...}} (단위 호, 매번 전체를 새로 받음)."""
    today = today or date.today()
    res = {}
    for sid, tbl, start, fixed, cumulative in SUPPLY:
        raw: dict[str, dict[int, float]] = defaultdict(dict)
        for a, b in _windows(start, today.strftime("%Y%m")):
            try:
                rows = _get({"apiKey": key, "orgId": ORG, "tblId": tbl, "itmId": "ALL", **fixed,
                             "prdSe": "M", "startPrdDe": a, "endPrdDe": b})
            except SourceError as e:
                if "30" in str(e)[:9]:
                    continue
                raise
            for r in rows:
                k = _supply_region(r)
                v, prd = _num(r.get("DT")), str(r.get("PRD_DE", ""))
                # 2026.07부터 광주·전남은 '전남광주'로 합쳐져 나와 따로 볼 수 없으므로 뺀다 (광주·전남은 2026.06까지)
                if k and k != "전남광주" and v is not None and len(prd) == 6:
                    raw[k][(int(prd[:4]) - 1986) * 12 + int(prd[4:]) - 1] = v
        out = {}
        for k, d in raw.items():
            if cumulative:   # 누계 → 당월 (1월은 누계 그대로, 지난달 누계가 없으면 비움)
                d = {m: (v if m % 12 == 0 else (v - d[m - 1] if m - 1 in d else None)) for m, v in d.items()}
                d = {m: v for m, v in d.items() if v is not None}
            elif d:   # 착공·분양은 실적이 없는 달(0)을 아예 빼고 보내므로 사이 빈 달은 0
                d = {m: d.get(m, 0) for m in range(min(d), max(d) + 1)}
            if d:
                out[k] = pack(d)
        if "부산광역시" not in out:
            raise SourceError(f"KOSIS {tbl}: 자료가 비어 있음")
        res[sid] = out
    return res

# ── 국토교통부 주택규모별 인허가 (시·도, 연도별): 공급물량 탭 '평형별 인허가' ─────────────
# 전체 주택(아파트·연립·다세대·단독) 기준. 아파트만 평형으로 나눈 공식 표는 없다 (2026-12-15 확인, 사용자에게 알림).
SIZE_FROM = 2007


def _size_col(name: str) -> int | None:
    """규모 이름 → 칸 번호 [0 계, 1 ~40, 2 ~60, 3 ~85, 4 ~135, 5 135㎡ 초과]. 표마다 '40㎡∼60㎡', '40초과~60㎡이하'로 다르게 적는다."""
    n = name.replace(" ", "")
    if n in TOTAL:
        return 0
    if n == "40㎡이하":
        return 1
    return next((i for i, p in ((2, "40"), (3, "60"), (4, "85"), (5, "135")) if n.startswith(p)), None)


def fetch_supply_size(key: str, today: date | None = None) -> dict:
    """{'대전광역시': {'from': 2007, 'last': '2026-10', 'rows': [[계, ~40, ~60, ~85, ~135, 135 초과], ...]}} (단위 호, 한 해 합계).

    확정된 해는 연도별 표(DT_MLTM_668), 그 뒤는 월별 누계 표(DT_MLTM_1952)의 가장 늦은 달 누계를 쓴다.
    광주·전남은 2026.07부터 '전남광주'로만 나와서 2026.06 누계까지.
    """
    today = today or date.today()
    got: dict[str, dict[int, tuple[str, list]]] = defaultdict(dict)   # 지역 → 연도 → (기준월, 6칸)

    def take(rows, size, region):
        for r in rows:
            k, i = SIDO.get(str(r.get(f"C{region}_NM", "")).strip()), _size_col(str(r.get(f"C{size}_NM", "")))
            v, prd = _num(r.get("DT")), str(r.get("PRD_DE", ""))
            if not k or k == "전남광주" or i is None or v is None:
                continue
            y, month = int(prd[:4]), prd if len(prd) == 6 else prd + "12"
            old = got[k].get(y)
            if not old or old[0] < month:
                old = got[k][y] = (month, [None] * 6)
            if old[0] == month:
                old[1][i] = int(v)

    base = {"apiKey": key, "orgId": ORG, "itmId": "ALL"}
    take(_get({**base, "tblId": "DT_MLTM_668", "objL1": "ALL", "objL2": "ALL", "objL3": "ALL",
               "prdSe": "Y", "startPrdDe": str(SIZE_FROM), "endPrdDe": str(today.year)}), 3, 2)
    done = max((y for d in got.values() for y in d), default=SIZE_FROM - 1)
    if done < today.year:
        try:
            take(_get({**base, "tblId": "DT_MLTM_1952", "objL1": "ALL", "objL2": "ALL", "objL3": "ALL", "objL4": "ALL",
                       "prdSe": "M", "startPrdDe": f"{done + 1}01", "endPrdDe": today.strftime("%Y%m")}), 1, 4)
        except SourceError as e:
            if "30" not in str(e)[:9]:   # 30: 아직 올해 자료가 없음 (1~2월)
                raise
    out = {}
    for k, d in got.items():
        d = {y: v for y, v in d.items() if v[1][0] is not None}
        if not d:
            continue
        y0, y1 = min(d), max(d)
        rows = [[x or 0 for x in d[y][1]] if y in d else None for y in range(y0, y1 + 1)]
        out[k] = {"from": y0, "last": f"{d[y1][0][:4]}-{d[y1][0][4:]}", "rows": rows}
    if "부산광역시" not in out:
        raise SourceError("KOSIS 주택규모별 인허가: 자료가 비어 있음")
    return out


# ── 통계청 국내인구이동통계: 시·군·구끼리 오간 사람 수 (최신 연도, 인구이동 탭) ─────────────
# DT_1B26003_A02 '전출지/전입지(시군구)/성별 이동자수' — T70 이동자수, 성별 0 계, 연간.
# 시 아래 구(수원시 장안구 등)는 따로 없고 시 단위로만 나온다. 같은 곳 안의 이동(전출지 = 전입지)은 뺀다.
MIG_TBL = "DT_1B26003_A02"
MIG_BUDGET = 300   # 깃허브 서버에서 통계청이 느리면 5분 뒤 포기하고 이전 값을 쓴다 (사이트 작업 25분 제한)


def _mig_name(sido: str, name: str) -> str | None:
    """'시·도 이름' + '시·군·구 이름' → '경기도/고양시'. 2026 통합 '전남광주'는 광주 구 / 전남 시·군으로 나눈다."""
    sido, name = sido.replace(" ", ""), name.replace(" ", "")
    if not sido or not name:
        return None
    if sido == "전남광주통합특별시":
        sido = "광주광역시" if name in GWANGJU_GU else "전라남도"
    return f"{sido}/{name}"


def fetch_migration(key: str, prev: dict | None = None, budget: float = MIG_BUDGET) -> dict:
    """{'year': 2025, 'names': ['서울특별시/종로구', ...], 'flows': [[전출지 번호, 전입지 번호, 사람 수], ...]}.

    최신 연도가 지난번과 같으면 다시 받지 않는다. 한 번에 4만 칸까지라 전출지를 시·도별로 나눠 받는다.
    """
    base = {"apiKey": key, "orgId": "101", "tblId": MIG_TBL, "itmId": "T70", "objL3": "0", "prdSe": "Y"}
    head = _get({**base, "objL1": "ALL", "objL2": "00", "newEstPrdCnt": "1"})   # 전국으로 간 = 전출지 목록 + 최신 연도
    year = max((int(str(r.get("PRD_DE", ""))[:4]) for r in head if str(r.get("PRD_DE", ""))[:4].isdigit()), default=None)
    if year is None:
        raise SourceError("인구이동: 자료가 비어 있음")
    if prev and prev.get("year") == year and prev.get("flows"):
        return prev
    sidos = {str(r.get("C1", "")): str(r.get("C1_NM", "")) for r in head if len(str(r.get("C1", ""))) == 2}
    codes = defaultdict(list)
    for r in head:
        c = str(r.get("C1", ""))
        if len(c) == 5 and _num(r.get("DT")):   # 그해 전출이 있는 곳만 (없어진 옛 군 등은 뺌)
            codes[c[:2]].append(c)
    names: list[str] = []
    idx: dict[str, int] = {}

    def at(code: str, name: str) -> int | None:
        path = _mig_name(sidos.get(code[:2], ""), name)
        if path is None:
            return None
        if path not in idx:
            idx[path] = len(names)
            names.append(path)
        return idx[path]

    flows: dict[tuple[int, int], int] = defaultdict(int)
    t0 = time.monotonic()
    for sd, list_ in sorted(codes.items()):
        if time.monotonic() - t0 > budget:   # 중간까지만 받은 표는 쓰지 않는다
            raise SourceError(f"인구이동: {budget:.0f}초 안에 다 받지 못함")
        rows = _get({**base, "objL1": "+".join(list_), "objL2": "ALL",
                     "startPrdDe": str(year), "endPrdDe": str(year)}, 45, 2)
        for r in rows:
            o, d, v = str(r.get("C1", "")), str(r.get("C2", "")), _num(r.get("DT"))
            if len(o) != 5 or len(d) != 5 or not v:
                continue
            a, b = at(o, str(r.get("C1_NM", ""))), at(d, str(r.get("C2_NM", "")))
            if a is None or b is None or a == b:
                continue
            flows[(a, b)] += int(v)
    if not flows:
        raise SourceError("인구이동: 시·군·구 자료가 비어 있음")
    return {"year": year, "names": names, "flows": [[a, b, n] for (a, b), n in sorted(flows.items())]}
