"""시·도청 '미분양주택 현황' 엑셀(업체별 현황)을 단지 목록으로 바꾼다.

국토부 양식(지역·소재지·시공사·시행사·규모별·총분양·미분양(전월/당월)·입주예정·준공여부)을
대부분의 시·도가 그대로 쓴다. 칸 위치만 조금씩 달라서 머리줄의 글자로 칸을 찾는다.
한 단지가 평형마다 여러 줄이라, 소재지가 새로 적힌 줄에서 새 단지를 시작하고 합친다.
세대수 칸에 '비공개'·'미공개'·'요청'·'알수없음'이 적히면 그 단지는 세대수 비공개.
"""
from __future__ import annotations

import csv
import os
import re
import sys
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from kb import Book
from pdfgrid import PdfGrid
from xls import MAGIC as XLS_MAGIC
from xls import Xls

DATA = Path(__file__).resolve().parent / "data"
# 시·도 → 시군구 코드 앞 두 자리 (광주·전남은 2026년부터 '전남광주통합특별시' 12)
SIDO_CODE = {"서울": "11", "부산": "26", "대구": "27", "인천": "28", "광주": "12", "대전": "30", "울산": "31",
             "세종": "36", "경기": "41", "강원": "51", "충북": "43", "충남": "44", "전북": "52", "전남": "12",
             "경북": "47", "경남": "48", "제주": "50"}

HIDE = re.compile(r"비공개|미공개|요청|알\s*수\s*없")
SKIP = re.compile(r"소\s*계|합\s*계|^계$|총\s*계|사업장|해\s*당\s*없")
NAME_HINT = re.compile(r"[\(\[]([^()\[\]]{2,40})[\)\]]")
ADDR_LIKE = re.compile(r"(번지|일원|일대|\d+-\d+|^\d+$|[동리가]\s*\d|외\s*\d|필지)")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\n", " ")).strip()


def _int(s: str) -> int | None:
    s = _clean(s).replace(",", "")
    m = re.fullmatch(r"-?\d+(?:\.0+)?", s)
    return int(float(s)) if m else None


def _xl_date(s: str) -> str:
    """'44942' 같은 엑셀 날짜 숫자 → 'YYYY-MM'. 글자는 숫자만 뽑아 'YYYY-MM'."""
    s = _clean(s)
    if re.fullmatch(r"\d{5}(\.\d+)?", s):
        d = date(1899, 12, 30) + timedelta(days=int(float(s)))
        return f"{d.year}-{d.month:02d}"
    m = re.search(r"(20\d\d|19\d\d)\D{0,3}(\d{1,2})", s)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    m = re.fullmatch(r"(20\d\d)(\d\d)", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return ""


def _month_of(label: str) -> tuple[int, int] | None:
    """'당해월('26.10월)' '(26.10.31.)' '26.11월말' → (2026, 10)."""
    m = re.search(r"(?:20)?(\d\d)\s*[.년]\s*(\d{1,2})", label)
    if m and 1 <= int(m.group(2)) <= 12:
        return 2000 + int(m.group(1)), int(m.group(2))
    return None


# '업성3구역 A1BL'·'B-1블럭'처럼 구역·블록 이름만 있는 글 ('대구역'은 구역이 아님)
BLOCK = re.compile(r"(지구|(?<!대)구역)\s*[\dA-Za-z-]*\s*(BL|블럭|블록|L)?$|^[\dA-Za-z-]*\s*(BL|블럭|블록|로트)$", re.I)
NOT_NAME = re.compile(r"외\s*\d+\s*필?지?|\d+\s*단지|\d+\s*차|(도시형\s*생활\s*주택|연립\s*주택|공동\s*주택|다세대\s*주택|아파트)")


def _name_ok(t: str) -> bool:
    return bool(t) and not ADDR_LIKE.search(t) and not re.fullmatch(r"[\d\s.,-]+", t) \
        and not HIDE.search(t) and not NOT_NAME.fullmatch(t)


def name_from_addr(addr: str) -> str:
    """소재지 칸의 단지 이름: 괄호 속(주소·구역처럼 보이는 괄호는 뺌) → 괄호 앞 글(충남) → 지번 뒤에 붙은 글(경남) → 글 전체(대구 동구)."""
    m = re.search(r"\(([^()]+\([^()]*\))\)", addr)   # (양정문동지구 아이파크(2단지))
    if m and _name_ok(_clean(m[1])):
        return _clean(m[1])
    for m in NAME_HINT.finditer(addr):
        t = _clean(m.group(1))
        if _name_ok(t) and not BLOCK.search(t):
            return t
    words = []   # 맨 앞의 이름: 동·읍·지구·지번이 나오기 전까지 ('경일리버뷰 황성동 800-50' → '경일리버뷰')
    for w in _clean(re.split(r"[(\[]", addr)[0]).split():
        if re.search(r"^산?\d+(-\d+)?(번지)?$|(?<!대)구역$|(지구|신도시|[가-힣]동\d*|\d가|[가-힣][읍면리])$|^[가-힣]+(동|읍|면|리)\d", w) \
                or (not words and re.search(r"(동|리|가|읍|면|시|군|구|도|로|길)$", w)):
            break
        words.append(w)
    head = " ".join(words)
    if len(head) >= 4 and _name_ok(head) and re.search(r"[가-힣]{2}", head) and not BLOCK.search(head):
        return head
    if "(" not in addr and "[" not in addr:
        m = re.search(r"\d+(?:-\d+)?(?:번지|블럭|블록|BL)?(?:\s*(?:일원|일대|외\s*\d+\s*필지|외(?=\s)))?\s+([가-힣A-Za-z][^※]{2,40})$", addr)
        if m:
            t = _clean(m.group(1))
            if _name_ok(t) and not BLOCK.search(t) and not re.match(r"[가-힣]+(동|리|가|읍|면|로|길)\s*\d", t) and not re.search(r"(동|리|가|읍|면)$", t.split()[0]):
                return t
    return ""


def title_month(rows: list[list[str]]) -> tuple[int, int] | None:
    """제목 줄의 기준월: "('26. 10. 31.)", '2026년 10월말', "('26.9.30.기준)"."""
    for r in rows[:4]:
        t = " ".join(r)
        m = re.search(r"(20\d\d)\s*년\s*(\d{1,2})\s*월", t) or re.search(r"'\s*(\d\d)\s*\.\s*(\d{1,2})\s*\.", t)
        if m:
            y = int(m.group(1))
            return (y if y > 2000 else 2000 + y), int(m.group(2))
    return None


def _book(data: bytes):
    """받은 파일의 앞머리를 보고 알맞은 읽개로 연다: 엑셀(xlsx) · 옛 엑셀(xls) · 엑셀에서 저장한 PDF."""
    if data[:2] == b"PK":
        return Book(data)
    if data[:8] == XLS_MAGIC:
        return Xls(data)
    if data[:5] == b"%PDF-":
        return PdfGrid(data)
    raise SourceError("받은 파일이 엑셀이 아님 (사이트가 막았거나 모양이 바뀜)")


def _sheet(book) -> tuple[str, list[list[str]]] | None:
    """'업체별'·'단지별' 시트(없으면 '소재지' 머리줄이 있는 첫 시트)."""
    names = list(book.sheets)
    order = [n for n in names if re.search(r"업체|단지|사업장", n)] + [n for n in names if "총괄" not in n]
    for n in order:
        rows = []
        for _, vals in book.rows(n):
            if vals:
                rows.append([_clean(vals.get(i, "")) for i in range(max(vals) + 1)])
        if any(any("소재지" in x for x in r) for r in rows[:15]):
            return n, rows
    return None


def _columns(rows: list[list[str]]) -> tuple[dict, int]:
    """머리줄 → {이름: 칸}, 자료 시작 줄."""
    h = next(i for i, r in enumerate(rows) if any("소재지" in x for x in r))
    lab: dict[int, str] = {}
    for r in rows[h:h + 2]:
        for i, x in enumerate(r):
            if x:
                lab[i] = lab.get(i, "") + " " + x
    col: dict = {}

    def find(*keys, exclude=()):
        for i in sorted(lab):
            if any(k in lab[i] for k in keys) and not any(e in lab[i] for e in exclude):
                return i
        return None

    col["addr"] = find("소재지")
    col["sgg"] = find("시군구", "시군")
    col["dong"] = find("읍면동")
    col["builder"] = find("시공사")
    col["developer"] = find("시행사")
    col["area"] = find("규모별")
    col["total"] = find("총분양", "총세대")
    col["unsold"] = find("미분양가구", "미분양수")
    col["approve"] = find("승인일", "청약일")
    col["movein"] = find("입주예정", "준공일")
    col["done"] = find("준공여부")
    col["open"] = find("공개여부")
    col["kind"] = find("임대")
    col["zone"] = find("지구명")
    start = h + 2
    # 미분양 칸이 전월·당월 두 칸이면 셋째 머리줄의 달로 당월을 고른다
    u = col["unsold"]
    third = rows[h + 2] if h + 2 < len(rows) else []
    a = third[u] if u is not None and u < len(third) else ""
    b = third[u + 1] if u is not None and u + 1 < len(third) else ""
    if u is not None and (_month_of(a) or "월" in a) and (_month_of(b) or "월" in b):
        ma, mb = _month_of(a), _month_of(b)
        if ("당" in b) or (ma and mb and mb > ma):
            col["prev"], col["unsold"] = u, u + 1
        else:
            col["prev"], col["unsold"] = u + 1, u
        col["month"] = max(m for m in (ma, mb) if m) if (ma or mb) else None
        start = h + 3
    return col, start


def parse(data: bytes, sido: str) -> dict:
    """엑셀 바이트 → {'sido', 'month', 'items': [단지...]}. 단지: sgg, dong, addr, name, builder, developer,
    total, unsold(None=비공개), prev, movein('YYYY-MM'), done(True/False/None), areas[[면적, 총, 미분양]]."""
    book = _book(data)
    found = _sheet(book)
    if not found:
        raise ValueError("업체별 현황 시트를 찾지 못함")
    _, rows = found
    col, start = _columns(rows)
    # 기준월: 제목 줄과 머리줄 중 늦은 달 (서울은 머리줄이, 경북은 제목이 지난달 그대로 남아 있음)
    tm = title_month(rows)
    if tm and (not col.get("month") or tm > col["month"]):
        col["month"] = tm
    # 분양결과(총분양 다음 ~ 승인일 앞) 칸: 여기 '비공개'가 적히면 세대수 비공개
    res_lo = (col["total"] or 0) + 1
    res_hi = col["approve"] if col["approve"] is not None else res_lo + 2

    def cell(r, key):
        i = col.get(key)
        return r[i] if i is not None and i < len(r) else ""

    items: list[dict] = []
    cur = None
    sgg = dong = ""
    pdf, acc = isinstance(book, PdfGrid), 0   # PDF는 '소계'로 잘못 읽은 숫자가 없는지 확인한다
    addr_hi = col["builder"] if col["builder"] is not None else (col["addr"] or 0) + 3
    for r in rows[start:]:
        line = " ".join(r)
        if pdf and re.search(r"소\s*계", line):
            want = _int(cell(r, "unsold"))
            if want is not None and want != acc:
                raise SourceError(f"PDF 숫자가 소계와 다름 ({acc} / {want})")
            acc = 0
            continue
        if not line.strip() or SKIP.search(cell(r, "addr") + cell(r, "builder") + cell(r, "area")):
            continue
        g = cell(r, "sgg")
        if col["sgg"] is not None and col["dong"] is not None:   # 충북: 시군구 칸이 둘(청주시 | 상당구)
            g = next((r[i] for i in range(min(col["dong"], len(r)) - 1, col["sgg"] - 1, -1) if r[i]), "")
        if col["sgg"] is not None and g and not SKIP.search(g):
            sgg = re.sub(r"\s*\(\d+\)$", "", g).replace(" ", "")
            dong = ""
            if re.search(r"(읍|면)$", sgg):   # 충북: 군 이름 없이 읍만 적힌 줄 (보은읍 → 보은군)
                sgg, dong = "", sgg
        if cell(r, "dong"):
            dong = cell(r, "dong")
        # 소재지: 소재지 칸부터 시공사 칸 앞까지 중 가장 긴 글
        parts = [x for x in r[col["addr"]:addr_hi] if x] if col["addr"] is not None else []
        addr = max(parts, key=len) if parts else ""
        if col["sgg"] is None and len(parts) > 1 and len(parts[0]) <= 5 and parts[0].endswith(("시", "군", "구")):
            sgg = parts[0]  # 제주: 소재지 첫 칸이 시
        total, uns_raw = cell(r, "total"), cell(r, "unsold")
        if col["area"] is not None and not cell(r, "area") and not addr:
            continue  # 면적 없이 숫자만 있는 줄 = 합계 줄
        if addr.startswith("※") or ("비공개" in addr and "조치" in addr):
            # 부산·대전: 비공개 단지는 소재지 대신 '※ 비공개 조치'만 (입주 시기·준공 여부는 나옴, 대전은 동·지구 이름도)
            zone = cell(r, "zone").strip("- ") if sido == "대전" else ""
            items.append({"sgg": sgg, "dong": cell(r, "dong") if sido == "대전" else "", "addr": "",
                          "label": f"비공개 단지 ({zone})" if zone else "",
                          "name": "", "builder": "", "developer": "",
                          "total": 0, "unsold": None, "prev": None, "hidden": True, "group": True,
                          "movein": _xl_date(cell(r, "movein")),
                          "done": ("미" not in cell(r, "done")) if cell(r, "done") else None, "areas": []})
            cur = None
            continue
        if addr and (cur is None or addr != cur["addr"] or cell(r, "builder") not in ("", cur["builder"])):
            cur = {"sgg": sgg, "dong": dong, "addr": addr, "name": name_from_addr(addr),
                   "builder": cell(r, "builder"), "developer": cell(r, "developer"),
                   "total": 0, "unsold": 0, "prev": 0, "hidden": False, "movein": _xl_date(cell(r, "movein")),
                   "done": ("미" not in cell(r, "done")) if cell(r, "done") else None, "areas": []}
            items.append(cur)
        if cur is None:
            continue
        result = " ".join(r[res_lo:res_hi])
        hidden = bool(HIDE.search(result)) or bool(HIDE.search(cell(r, "open"))) or bool(HIDE.search(cell(r, "builder"))) \
            or "비공개" in addr
        if hidden:
            cur["hidden"] = True
        t, u, p = _int(total), _int(uns_raw), _int(cell(r, "prev"))
        if t is None and u is None:
            continue
        cur["total"] += t or 0
        cur["unsold"] += u or 0
        acc += u or 0
        cur["prev"] += p or 0
        cur["areas"].append([cell(r, "area"), t, None if hidden else 0 if uns_raw == "-" else u])
        if not cur["movein"]:
            cur["movein"] = _xl_date(cell(r, "movein"))
    for it in items:
        it["sgg_code"], it["sgg"], it["bjd"] = locate(sido, it["sgg"], it["dong"], it["addr"])
    _fix_by_neighbors(sido, items)
    out = []
    for it in items:
        if it.get("group"):
            out.append(it)
            continue
        if it["hidden"]:
            it["unsold"] = it["prev"] = None
            for a in it["areas"]:
                a[2] = None
        if it["total"] or it["hidden"] or it["areas"]:
            out.append(it)
    out = [it for it in out if not re.match(r"\d+\s*개\s*단지", it["addr"])]   # 인천: '37개 단지 · 비공개 요청' 한 줄
    m = col.get("month")
    return {"sido": sido, "month": f"{m[0]}-{m[1]:02d}" if m else "", "items": out}


def add_totals(d: dict, data: bytes) -> dict:
    """인천: 단지 이름을 공개하지 않아 '총괄표'의 구별 합계(준공 후 / 미준공)를 줄로 넣는다.
    이름이 공개된 단지가 있으면 그만큼 뺀 나머지만."""
    book = _book(data)
    name = next((n for n in book.sheets if "총괄" in n), None)
    if name is None:
        raise SourceError("총괄표를 찾지 못함")
    parts, whole = [], []   # [전체, 준공 후], 각각 {구: (이번 달, 지난달)}
    for _, v in book.rows(name):
        k = _clean(v.get(0, "")).replace(" ", "")
        if k.startswith("시군"):
            parts.append({})
            whole.append(None)
        elif parts and _int(v.get(2, "")) is not None:
            pair = (_int(v[2]), _int(v.get(7, "")) or 0)
            if re.search(r"(구|군)$", k):
                parts[-1][k] = pair
            elif whole[-1] is None:
                whole[-1] = pair
    if len(parts) < 2 or any(w is None or sum(x[0] for x in p.values()) != w[0] for p, w in zip(parts[:2], whole)):
        raise SourceError("총괄표의 구별 합이 전체와 다름")
    count = 0
    s = _sheet(book)
    for r in s[1] if s else []:
        m = re.search(r"(\d+)\s*개\s*단지", " ".join(r))
        count = int(m[1]) if m else count
    for k, (cur, prev) in parts[0].items():
        dn = parts[1].get(k, (0, 0))
        for done, u, p in ((True, dn[0], dn[1]), (False, cur - dn[0], prev - dn[1])):
            known = [it for it in d["items"] if it["sgg"].replace(" ", "") == k and it["done"] is done and not it.get("sum")]
            u, p = u - sum(it["unsold"] or 0 for it in known), p - sum(it["prev"] or 0 for it in known)
            if u > 0:
                code, sgg, _ = locate(d["sido"], k, "")
                d["items"].append({"sgg": sgg, "sgg_code": code, "bjd": "", "dong": "", "addr": "", "name": "", "builder": "",
                                   "developer": "", "total": 0, "unsold": u, "prev": max(p, 0), "hidden": False, "group": True,
                                   "sum": True, "label": "비공개 단지 합계", "movein": "", "done": done, "areas": []})
    if count:
        d["note"] = f"{d['sido']}시는 단지 이름을 공개하지 않아({count}개 단지) 구별 합계만 나옵니다."
    return d


def parse_gyeonggi(rows: list[dict], month: str) -> dict:
    """경기데이터드림 표(평형마다 한 줄, 순서 섞임) → 단지 목록. 주소가 같은 줄을 한 단지로 묶는다.
    '단지 요청에 의한 미공개'는 주소·이름이 없지만 세대수는 나온다: 비고의 (A)·(B)로 단지를 가른다."""
    by: dict = {}
    for x in rows:
        v = {k: _clean(str(x.get(k) or "")) for k in (
            "sigun_nm", "jurisd_signgu_nm", "jurisd_emd_nm", "cnstrct_locplc_addr", "cnstrct_biznes_info", "implcmpy_info",
            "scale_accto_ar", "tot_lotout_hshld_noc", "tmon_non_lotout_hshld_noc", "move_prearnge_ymd", "cmcn_yn_div_nm", "rm")}
        gu, dong = v["jurisd_signgu_nm"], v["jurisd_emd_nm"]
        if dong.endswith("구"):   # 안양: 읍면동 칸에 구 이름
            gu, dong = dong, ""
        addr, rm = v["cnstrct_locplc_addr"], v["rm"]
        builder, developer = ("" if re.fullmatch(r"00건설|-", v[k]) else v[k] for k in ("cnstrct_biznes_info", "implcmpy_info"))
        secret = bool(re.search(r"공개", rm))
        if not addr and rm and not secret:
            addr = f"{'' if v['sigun_nm'] in rm else v['sigun_nm'] + ' '}{rm}"   # 주소 칸이 비고 비고에 적힌 단지
        letter = re.search(r"\(\s*([A-Z])\s*(?:단지)?\s*\)", rm)
        label = ""
        if not addr and (secret or not builder):
            label = f"비공개 단지 {letter[1]}" if letter else "비공개 단지 (여러 곳일 수 있음)"
        key = (v["sigun_nm"], re.sub(r"[\s번지]", "", addr) or (label, "" if letter else f"{gu} {dong}", builder))
        it = by.get(key)
        if it is None:
            it = by[key] = {"sgg": f"{v['sigun_nm']} {gu}".strip(), "dong": dong, "addr": addr or ("" if label else dong),
                            "name": name_from_addr(addr) if addr else "", "label": label, "builder": builder, "developer": developer,
                            "total": 0, "unsold": 0, "prev": None, "hidden": False, "movein": "", "done": None, "areas": [],
                            **({"group": True} if label else {})}
        t, u = _int(v["tot_lotout_hshld_noc"]) or 0, _int(v["tmon_non_lotout_hshld_noc"]) or 0
        it["total"] += t
        it["unsold"] += u
        it["areas"].append([v["scale_accto_ar"], t, u])
        it["movein"] = it["movein"] or _xl_date(v["move_prearnge_ymd"])
        if it["done"] is None and v["cmcn_yn_div_nm"]:
            it["done"] = "미" not in v["cmcn_yn_div_nm"]
        it["dong"] = it["dong"] or dong
    items = list(by.values())
    for it in items:
        if not it["dong"]:   # 읍면동 칸이 비면 주소에서 ('평택시 현덕면 화양지구 5BL' → 현덕면)
            m = re.search(r"[가-힣]+\d*(?:동|읍|면)(?=\s)", it["addr"])
            it["dong"] = m[0] if m else ""
        it["areas"].sort(key=lambda a: float(re.sub(r"[^\d.]", "", a[0]) or 0))
        it["sgg_code"], it["sgg"], it["bjd"] = locate("경기", it["sgg"], it["dong"], it["addr"], it["sgg"].split()[0])
    return {"sido": "경기", "month": month, "items": items,
            "note": "경기도는 비공개 단지도 세대수는 알려 주고 이름·위치만 숨깁니다. A·B는 자료에 적힌 구분이고, "
                    "'여러 곳일 수 있음'은 구분이 없어 하나로 합친 것입니다."}


def _rows(path: Path):
    with open(path, encoding="utf-8") as f:
        return [r for r in csv.reader(f) if r and not r[0].startswith("#")]


@lru_cache(maxsize=1)
def _tables():
    """시군구 {코드: 이름('천안시 서북구')}, 읍면동 {코드10: 이름}."""
    sgg = {}
    for r in _rows(DATA / "lawd_sgg.csv")[1:]:
        parts = r[1].split()
        sgg[r[0]] = " ".join(parts[1:]) if len(parts) > 1 else parts[0]
    dong = {r[0]: r[1] for r in _rows(DATA / "bjdong_names.csv")[1:] if len(r) > 1}
    return sgg, dong


def _key(s: str) -> str:
    return re.sub(r"[\s()\d]", "", s or "")


def locate(sido: str, sgg_label: str, dong_label: str, addr: str = "", city: str = "") -> tuple[str, str, str]:
    """(시군구 코드, 시군구 이름, 법정동 코드10). 동 이름이 그 시군구에 없으면 같은 시·도에서 그 동이
    하나뿐일 때 그 시군구로 고친다(파일에 구 이름이 빠진 줄). 못 찾으면 빈 글자.
    city: 시가 확실할 때 그 시 안에서만 찾는다 (화성시 오산동 ↔ 오산시 오산동)."""
    sggs, dongs = _tables()
    pre = SIDO_CODE.get(sido, "")
    cand = {c: n for c, n in sggs.items() if c.startswith(pre) and (not city or n.split()[0] == city)}
    lab = _key(sgg_label)
    code = ""
    if lab:
        hits = [c for c, n in cand.items() if _key(n) == lab] or \
               [c for c, n in cand.items() if _key(n).endswith(lab) or lab.endswith(_key(n))]
        if len(hits) == 1:
            code = hits[0]
    words = re.findall(r"[가-힣]+\d*[가-힣]*(?:동|읍|면|가)(?=\s|$|\d)", f"{dong_label} {addr}")
    bjd = ""
    where = [[c for c, n in dongs.items() if n == w and c[:5] in cand] for w in words]
    if code:   # 적힌 시군구 안에 있는 동이 하나라도 있으면 그것 (대구 중구 '삼덕동 삼덕동2가 5' → 중구)
        for found in where:
            inside = [c for c in found if c.startswith(code)]
            if inside:
                return code, cand[code], inside[0]
    for found in where:
        sg = {c[:5] for c in found}
        if len(sg) > 1:   # 여러 시군구에 있는 동: 글에 시군구 이름이 있으면 그곳 ('송정동 1048 (강릉 우미 린)')
            named = {c for c in sg if re.sub(r"(시|군|구)$", "", cand[c].split()[0]) in addr}
            if len(named) == 1:
                sg = named
                found = [c for c in found if c[:5] in named]
        if len(sg) == 1:
            if not code or not any(c.startswith(code) for c in found):
                code = next(iter(sg)) if not code or len(found) else code
            bjd = found[0] if found[0].startswith(code) else ""
            if bjd:
                break
    return code, (cand.get(code, sgg_label) if code else sgg_label), bjd


def _fix_by_neighbors(sido: str, items: list[dict]) -> None:
    """시군구 칸이 비어 윗줄 것을 이어 쓴 단지 중 그 시군구에 없는 동: 바로 이어지는 줄의 시군구에 그 동이 있으면 그곳으로."""
    sggs, dongs = _tables()
    for i, it in enumerate(items):
        if it["bjd"] or it.get("group"):
            continue
        w = re.findall(r"[가-힣]+\d*(?:동|읍|면|가)$", (it.get("dong") or "").strip())
        found = {c[:5]: c for c, n in dongs.items() if w and n == w[0] and c.startswith(SIDO_CODE.get(sido, "-"))}
        for j in [*range(i + 1, min(i + 6, len(items))), *range(i - 1, max(i - 6, -1), -1)]:
            c = items[j]["sgg_code"]
            if items[j]["bjd"] and c in found and c in sggs:
                it["sgg_code"], it["sgg"], it["bjd"] = c, items[j]["sgg"], found[c]
                break


def _ym(s: str) -> int | None:
    m = re.match(r"(\d{4})-?(\d{2})", s or "")
    return int(m.group(1)) * 12 + int(m.group(2)) if m else None


def kapt_index(kapt_state: dict) -> dict[str, list[tuple[str, int, int | None]]]:
    """K-apt 단지 → {법정동 앞 8자리: [(이름, 세대수, 사용승인 달)]}."""
    from kapt import households  # 늦게 불러 순환 피함
    idx: dict[str, list] = {}
    for rec in (kapt_state.get("info") or {}).values():
        bjd = str(rec.get("bjd") or "")
        if len(bjd) >= 8 and rec.get("name"):
            idx.setdefault(bjd[:8], []).append((rec["name"], households(rec), _ym(rec.get("use") or "")))
    return idx


# 이름에 이 브랜드가 있으면 시공사에 이 글자가 있어야 한다 (다른 회사 단지 이름을 잘못 붙이지 않게)
BRANDS = [("힐스테이트|디에이치", "현대"), ("자이", "GS|지에스|자이"), ("e편한|이편한|아크로", "대림|DL|디엘"), ("푸르지오", "대우건설"),
          ("롯데캐슬", "롯데"), ("아이파크", "현대산업|아이파크|HDC"), ("더샵", "포스코"), ("래미안", "삼성"), ("동문", "동문"),
          ("서희", "서희"), ("호반", "호반"), ("풍경채", "제일"), ("로제비앙", "대광|로제비앙"), ("우방", "우방|SM|에스엠"),
          ("해링턴", "효성|진흥"), ("두산위브", "두산"), ("스위첸", "KCC|케이씨씨"), ("센트레빌", "동부"), ("칸타빌", "대원"),
          ("이안", "대우산업"), ("반도유보라", "반도"), ("우미린", "우미"), ("중흥", "중흥"), ("모아미래도|모아엘가", "모아|미래도|혜림"),
          ("비발디", "한라|HL|에이치엘"), ("신원아침", "신원"), ("브라운스톤", "이수"), ("빌리브", "신세계"), ("데시앙", "태영"),
          ("하늘채", "코오롱"), ("더휴", "한신"), ("프라힐스", "현대아산")]


def _name_fits(name: str, it: dict) -> bool:
    """K-apt 이름이 그 단지의 시공사·블록과 어긋나지 않는지."""
    builder = it.get("builder") or ""
    n = re.sub(r"\s", "", name)
    if builder and any(re.search(b, n) and not re.search(c, builder) for b, c in BRANDS):
        return False
    a, b = (re.search(r"(\d+(?:-\d+)?)\s*(?:BL|블럭|블록)", x, re.I) for x in (it.get("addr") or "", name))
    return not (a and b and a[1] != b[1])


def fill_names(items: list[dict], idx: dict) -> int:
    """이름 없는 준공 단지에 같은 법정동의 K-apt 단지 이름을 붙인다:
    사용승인이 입주예정 ±12달 안이고, 세대수가 분양 세대의 0.7~3배이고, 시공사와 브랜드가 어긋나지 않는 단지.
    한 이름은 가장 잘 맞는 단지 하나에만. 붙인 이름은 name_src='kapt'. 붙인 수를 돌려준다."""
    pairs = []
    for i, it in enumerate(items):
        if it.get("name") or not it.get("bjd") or it.get("group"):
            continue
        mv, total = _ym(it.get("movein")), it.get("total") or 0
        for k, (name, hh, use) in enumerate(idx.get(it["bjd"][:8], [])):
            if not hh or not total or not (0.7 * total <= hh <= 3 * total + 30):
                continue
            if mv is None or use is None or abs(use - mv) > 12 or not _name_fits(name, it):
                continue
            pairs.append((abs(use - mv) + abs(hh - total) / max(total, 1) * 6, i, k, name))
    used, n = set(), 0
    for _, i, k, name in sorted(pairs):
        it = items[i]
        if it.get("name") or (it["bjd"][:8], k) in used:
            continue
        used.add((it["bjd"][:8], k))
        it["name"], it["name_src"] = name.strip(" \\"), "kapt"
        n += 1
    return n


def _plain(name: str) -> str:
    return re.sub(r"\s|아파트|주상복합|\([^)]*\)|\\", "", name or "")


def _danji(name: str) -> str:
    m = re.search(r"(\d+)\s*(?:단지|차|BL|블럭|블록)", name or "", re.I)
    return m[1] if m else ""


def kapt_codes(items: list[dict], kapt_state: dict) -> list[str]:
    """단지마다 K-apt 단지코드(없으면 빈 글자): 같은 법정동에서 이름이 서로 들어맞고 입주 시기가 2년 안인 단지가 하나뿐일 때."""
    by: dict[str, list] = {}
    for code, rec in (kapt_state.get("info") or {}).items():
        by.setdefault(str(rec.get("bjd") or "")[:8], []).append((_plain(rec.get("name")), rec, code))
    out = []
    for it in items:
        q, got = _plain(it.get("name")), []
        for n, rec, code in by.get((it.get("bjd") or "-")[:8], []) if len(q) >= 3 else []:
            if len(n) < 3 or not (q in n or n in q) or (_danji(it["name"]) and _danji(rec["name"]) and _danji(it["name"]) != _danji(rec["name"])):
                continue
            a, b = _ym(it.get("movein")), _ym(rec.get("use") or "")
            if a is None or b is None or abs(a - b) <= 24:
                got.append((n != q, code))
        got.sort()
        out.append(got[0][1] if len(got) == 1 or (len(got) > 1 and not got[0][0] and got[1][0]) else "")
    return out


def notice_address(it: dict, rows: list[dict]) -> str:
    """청약홈 분양 공고에 적힌 그 단지의 주소 (없으면 빈 글자). 세대수 등 숫자는 쓰지 않고 위치 찾기에만 쓴다."""
    q, sgg = _plain(it.get("name")), (it.get("sgg") or "").split()
    if len(q) < 4 or not sgg or it.get("name_src") == "kapt":
        return ""
    hit = []
    for r in rows:
        n = _plain(r.get("name"))
        if len(n) >= 4 and (q in n or n in q) and all(w in r.get("addr", "") for w in sgg) \
                and (_danji(it["name"]) == _danji(r["name"]) or not _danji(it["name"]) or not _danji(r["name"])):
            hit.append((n != q, _clean(r["addr"])))
    hit.sort()
    return hit[0][1] if hit and (not hit[0][0] or len({a for _, a in hit}) == 1) else ""


def add_addresses(state: dict, kapt_state: dict, key: str, limit: int = 600, notices: list | None = None, seconds: float = 0) -> int:
    """지도용: K-apt에 있는 단지는 지금 주소(도로명·지번)를 붙인다. 재개발로 시·도청 파일의 옛 지번이 없어진 단지가 많다.
    받은 주소는 kapt_addr에 모아 두고 새 단지만 다시 묻는다. 새로 물은 수를 돌려준다.
    seconds: 이만큼 지나면 멈추고 나머지는 다음에 (깃허브에서는 K-apt가 느려 사이트 만들기가 시간 안에 못 끝날 수 있다, 2026-12-23)."""
    import kapt
    import applyhome
    notices = (applyhome.load_cache() or {}).get("rows") or [] if notices is None else notices
    known = state.setdefault("kapt_addr", {})
    want: dict[str, list] = {}
    for d in state["sido"].values():
        for it, code in zip(d["items"], kapt_codes(d["items"], kapt_state)):
            it.pop("now", None)
            a = "" if code or not it.get("addr") else notice_address(it, notices)
            it.pop("pub", None)
            if a:
                it["pub"] = a
            if code:
                want.setdefault(code, []).append(it)
    ask = [c for c in want if c not in known][:limit]

    fails, i, start = 0, 0, time.time()
    while i < len(ask) and fails < 12 and not (seconds and time.time() - start > seconds):   # 1초에 여러 번 물으면 거절된다 → 하나씩 천천히, 계속 안 되면 다음에
        time.sleep(kapt.GAP_S * (1 + 2 * fails))
        try:
            x = kapt._get(kapt.INFO_URL, {"kaptCode": ask[i]}, key).get("item") or {}
            known[ask[i]] = [_clean(x.get("doroJuso")), _clean(x.get("kaptAddr"))]
        except kapt.LimitReached as e:
            fails += 1
            if "PER_SECOND" in str(e):
                continue   # 같은 단지를 조금 뒤에 다시
            break
        except Exception:  # noqa: BLE001  (이 단지만 건너뛴다)
            pass
        fails, i = 0, i + 1
    for code, its in want.items():
        for it in its:
            if any(known.get(code) or []):
                it["now"] = known[code]
    return i


# ---------------------------------------------------------------- 시·도청에서 최신 파일 받기
import html as _html  # noqa: E402
import http.cookiejar  # noqa: E402
import json  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import urllib.parse  # noqa: E402
import urllib.request  # noqa: E402

from sources import SourceError, net_reason  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
TIMEOUT = 30
CACHE = Path(__file__).resolve().parent / "cache" / "unsold.json"
VERSION = 3   # 2: 단지 이름·시군구 찾기 고침, 3: 경기·인천·대전·충북 추가


class _Web:
    """시·도청 사이트 하나와 이야기하는 창구 (쿠키 유지, 받은 쪽 주소를 Referer로)."""

    def __init__(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.last = ""

    def get(self, url: str, data: dict | None = None, raw: bool = False, referer: str = ""):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9",   # 없으면 경기 화면이 중간에 끊긴다
                                                               "Referer": referer or self.last or url})
        for i in range(2):   # 부산 등은 가끔 첫 연결을 끊는다
            try:
                with self.op.open(req, timeout=TIMEOUT) as r:
                    b = r.read()
                break
            except Exception as e:  # noqa: BLE001
                if i:
                    raise SourceError(f"접속 실패: {net_reason(e)}") from None
                time.sleep(2)
        if not raw:
            self.last = url
        if raw:
            return b
        for enc in ("utf-8", "cp949"):
            try:
                return b.decode(enc)
            except UnicodeDecodeError:
                pass
        return b.decode("utf-8", "replace")


def _first(pattern: str, text: str, what: str) -> re.Match:
    m = re.search(pattern, text, re.S)
    if not m:
        raise SourceError(f"{what}을(를) 찾지 못함 (사이트 모양이 바뀌었을 수 있음)")
    return m


def _abs(base: str, href: str) -> str:
    return urllib.parse.urljoin(base, _html.unescape(href))


# 각 함수: 최신 글을 찾아 (엑셀 바이트, 글 주소, 글 제목) 을 돌려준다.
def _seoul(w):
    u = "https://land.seoul.go.kr/land/rent/rentCivilHouse.do"
    m = _first(r"downloadFileNm\('(/main/htrend/\d+/)',\s*'(unsold_\d+\.xlsx)'\)", w.get(u), "서울 업체별 현황 파일")
    f = f"https://land.seoul.go.kr/land/common/downloadFileNm.do?filePath={m.group(1)}&fileName={m.group(2)}"
    return w.get(f, raw=True), u, m.group(2)


def _busan(w):
    u = "https://www.busan.go.kr/depart/absalesinfo"
    m = _first(r'href="(/depart/absalesinfo/\d+)[^"]*"[^>]*>\s*([^<]*미분양[^<]*)<', w.get(u), "부산 미분양 글")
    post = _abs(u, m.group(1))
    t = w.get(post)
    f = _first(r'([^<>]*\.xlsx)\s*(?:<[^>]*>\s*)*?[^<]*<a[^>]*href="(/comm/getFile\?[^"]+)"|href="(/comm/getFile\?[^"]+)"[^>]*>\s*(?:<[^>]*>\s*)*([^<]*\.xlsx)',
               t, "부산 엑셀 첨부")
    return w.get(_abs(post, f.group(2) or f.group(3)), raw=True), post, m.group(2).strip()


def _daegu(w):
    u = "https://www.daegu.go.kr/build/index.do?menu_id=00001338&searchCnd=0&searchWrd=%EB%AF%B8%EB%B6%84%EC%96%91"
    m = _first(r"'view',\s*'(\d+)'\)[^>]*>\s*([^<]*미분양[^<]*)<", w.get(u), "대구 미분양 글")
    post = ("https://www.daegu.go.kr/build/index.do?menu_link=/icms/bbs/selectBoardArticle.do"
            f"&menu_id=00001338&bbsId=BBS_00153&nttId={m.group(1)}")
    f = _first(r"fn_egov_downFile\('(FILE_\d+)','(\d+)'\)\"[^>]*>\s*<span>[^<]*\.xlsx", w.get(post), "대구 엑셀 첨부")
    return (w.get(f"https://www.daegu.go.kr/icms/cmm/fms/FileDown.do?atchFileId={f.group(1)}&fileSn={f.group(2)}",
                  raw=True, referer=post), post, m.group(2).strip())


def _gwangju(w):
    u = "https://www.gwangju.go.kr/build/boardList.do?boardId=BD_0000000288&pageId=build23"
    m = _first(r'href="(/build/boardView\.do\?[^"]*seq=\d+[^"]*)"[^>]*>\s*([^<]*미분양[^<]*)<', w.get(u), "광주 미분양 글")
    post = _abs(u, m.group(1))
    f = _first(r'href="(/fileDownload\.do\?[^"]+)"[^>]*>[^<]*\.xlsx', w.get(post), "광주 엑셀 첨부")
    return w.get(_abs(post, f.group(1)), raw=True), post, m.group(2).strip()


def _ulsan(w):
    u = "https://www.ulsan.go.kr/u/metro/bbs/list.ulsan?bbsId=BBS_0000000000000102&mId=001004013000000000"
    m = _first(r"fn_view\('(\d+)'\);return false;\">\s*([^<]*미분양[^<]*)<", w.get(u), "울산 미분양 글")
    post = f"https://www.ulsan.go.kr/u/metro/bbs/view.do?mId=001004013000000000&bbsId=BBS_0000000000000102&dataId={m.group(1)}"
    f = _first(r"EncDownFile\('/u','(BBS_\d+)','([^']+)','([^']+)'\)", w.get(post), "울산 첨부")
    url = ("https://www.ulsan.go.kr/u/enc/media/bbsFileDown.do?bbsId=" + f.group(1) + "&atchFileId="
           + urllib.parse.quote(f.group(2), safe="") + "&fileSn=" + urllib.parse.quote(f.group(3), safe=""))
    return w.get(url, raw=True, referer=post), post, m.group(2).strip()


def _gangwon(w):
    u = ("https://state.gwd.go.kr/portal/bulletin/notice?pageIndex=1&recordCountPerPage=15&searchCondition=TITLE"
         "&searchKeyword=%EB%AF%B8%EB%B6%84%EC%96%91")
    t = w.get(u)
    m = _first(r"goPage\((\d+)\);\s*return false;\"\s*>\s*([^<]*미분양[^<]*)<", t, "강원 미분양 글")
    f = _first(r'href="(/egf/bp/common/front/\d+/download)"[^>]*>[^<]*\.xlsx', t[t.find(m.group(0)):], "강원 엑셀 첨부")
    return w.get(_abs(u, f.group(1)), raw=True), f"https://state.gwd.go.kr/portal/bulletin/notice?articleSeq={m.group(1)}", m.group(2).strip()


def _chungnam(w):
    u = "https://www.chungnam.go.kr/cnportal/bbs/B0000134/list.do?menuNo=500176"
    m = _first(r'href="(/cnportal/bbs/B0000134/view\.do\?nttId=\d+[^"]*)"[^>]*title="([^"]*미분양[^"]*)"', w.get(u), "충남 미분양 글")
    post = _abs(u, m.group(1))
    f = _first(r'\.xlsx\s*\[[^\]]*\]\s*<a href="(/cnportal/cmmn/file/fileDown\.do\?[^"]+)"', w.get(post), "충남 엑셀 첨부")
    return w.get(_abs(post, f.group(1)), raw=True), post, m.group(2).strip()


def _jeonbuk(w):
    u = "https://www.jeonbuk.go.kr/index.jeonbuk?menuCd=DOM_000000104012004007"
    m = _first(r'href="(/board/view\.jeonbuk\?[^"]*dataSid=\d+[^"]*)"[^>]*>\s*([^<]*미분양[^<]*)<', w.get(u), "전북 미분양 글")
    post = _abs(u, m.group(1))
    f = _first(r'href="(/board/download\.jeonbuk\?[^"]+)"[^>]*title="[^"]*\.xlsx', w.get(post), "전북 엑셀 첨부")
    return w.get(_abs(post, f.group(1)), raw=True), post, m.group(2).strip()


def _jeonnam(w):
    u = "https://www.jeonnam.go.kr/M5004/boardList.do?menuId=jeonnam0505040000"
    m = _first(r'href="(/M5004/boardView\.do\?seq=(\d+)[^"]*)"[^>]*title="([^"]*미분양[^"]*)"', w.get(u), "전남 미분양 글")
    post = _abs(u, m.group(1))
    f = _first(r'href="(https://www\.jeonnam\.go\.kr/boardDown\.do\?[^"]+|/boardDown\.do\?[^"]+)"[^>]*title="[^"]*\.xlsx', w.get(post), "전남 엑셀 첨부")
    return w.get(_abs(post, f.group(1)), raw=True), post, m.group(3).strip()


def _gyeongnam(w):
    u = "https://gis.gyeongnam.go.kr/srp/unsoldAptStat.do"
    w.get(u)
    t = w.get("https://gis.gyeongnam.go.kr/srp/moduleRetrivePagingMapper.do",
              data={"gubun": "", "search": "", "sqlId": "unsold.selectUnsoldList",
                    "sqlIdListCnt": "unsold.selectUnsoldCnt", "pageIndex": 1, "pageunit": 10}, referer=u)
    rows = [r for r in json.loads(t).get("list", []) if r.get("us_file_id") and r.get("us_file_ext") == ".xlsx"]
    if not rows:
        raise SourceError("경남 미분양 파일을 찾지 못함")
    r = rows[0]
    url = f"https://gis.gyeongnam.go.kr/srp/unsold/{r['us_id']}/{r['us_file_new_nm']}{r['us_file_ext']}"
    return w.get(url, raw=True, referer=u), u, r.get("us_title", "")


def _incheon(w):
    u = "https://www.incheon.go.kr/build/BU050301"
    m = _first(r'href="(/build/BU050301/\d+)[^"]*"[^>]*>\s*(?:<!--[^>]*-->\s*)*([^<]*미분양[^<]*)<', w.get(u), "인천 미분양 글")
    post = _abs(u, m.group(1))
    for h in list(dict.fromkeys(re.findall(r'href="(/comm/getFile\?[^"]+)"', w.get(post))))[:5]:
        b = w.get(_abs(post, h), raw=True)
        if b[:8] == XLS_MAGIC or b[:2] == b"PK":
            return b, post, m.group(2).strip()
    raise SourceError("인천 엑셀 첨부를 찾지 못함 (사이트 모양이 바뀌었을 수 있음)")


GG_ID = "EF0EEXM6XLFQK6DWAKUT18918283"


def _gyeonggi(w):
    """경기데이터드림(공공데이터) '경기도_공동주택 미분양 현황' 표."""
    u = f"https://data.gg.go.kr/portal/data/service/selectServicePage.do?infId={GG_ID}&infSeq=1"
    page = w.get(u)
    tok = _first(r'csrf" content="([^"]+)"', page, "경기 화면 값").group(1)
    base = _first(r"데이터\s*기준일자\s*(?:<[^>]*>\s*)*(20\d\d)-(\d\d)-\d\d", page, "경기 기준일자")
    t = w.get("https://data.gg.go.kr/portal/data/sheet/searchSheetData.do?page=1",
              data={"_csrf": tok, "CSRFToken": tok, "rows": "5000", "infId": GG_ID, "infSeq": "1", "downloadType": "", "loc": "",
                    "SIGUN_NM": ""}, referer=u)
    try:
        j = json.loads(t)
        rows, total = j["data"], int(j["total"])
    except (ValueError, KeyError, TypeError):
        raise SourceError("경기 미분양 표를 읽지 못함 (사이트 모양이 바뀌었을 수 있음)") from None
    if not rows or len(rows) != total:
        raise SourceError(f"경기 미분양 표를 다 받지 못함 ({len(rows)}/{total}줄)")
    return parse_gyeonggi(rows, f"{base.group(1)}-{base.group(2)}"), u, "경기도 공동주택 미분양 현황 (경기데이터드림)"


# 대전·충북·경북·제주: 사이트가 자동 수집을 막는다(robots.txt) → 프로그램이 받지 않는다.
# 사용자가 "받아줘"라고 할 때만 받아서 data/unsold 폴더에 넣고, 여기서는 그 파일을 읽기만 한다.
# 파일 이름에 시·도와 기준월이 있어야 한다: '대전_2026-10.pdf'. 여러 개면 가장 늦은 달.
FILES = DATA / "unsold"
BY_HAND = {"대전": "https://www.daejeon.go.kr/urb/UrbNormalboardList.do?boardId=normal_0033&menuSeq=1246",
           "충북": "https://www.chungbuk.go.kr/www/selectBbsNttList.do?bbsNo=97&key=646",
           "경북": "https://www.gb.go.kr/page/12811/11895.do",
           "제주": "https://www.jeju.go.kr/group/part6/notice/news.htm"}


def hand_file(sido: str) -> tuple[Path, str] | None:
    found = []
    for f in FILES.glob("*") if FILES.is_dir() else []:
        m = re.search(r"(20\d\d)[-_. ]?(\d\d)", f.name)
        if sido in f.name and m and "01" <= m[2] <= "12" and f.suffix.lower() in (".pdf", ".xlsx", ".xls"):
            found.append((f"{m[1]}-{m[2]}", f))
    return (max(found)[1], max(found)[0]) if found else None


def _hand(sido):
    def get(_w):
        hit = hand_file(sido)
        if not hit:
            raise SourceError(f"{sido} 파일이 아직 없음 (사이트가 자동으로 받는 것을 막아, 요청할 때만 받음)")
        d = parse(hit[0].read_bytes(), sido)
        d["month"] = hit[1]   # 대전 파일은 머리줄의 달이 옛날 그대로 남아 있어 파일 이름의 달을 쓴다
        if sido == "충북":
            d["note"] = "충북 자료에는 공개하기로 한 단지만 나와서, 전체 미분양보다 훨씬 적습니다."
        return d, BY_HAND[sido], hit[0].name
    return get


SITES = {"인천": _incheon, "경기": _gyeonggi, **{k: _hand(k) for k in BY_HAND}, "서울": _seoul, "부산": _busan, "대구": _daegu, "광주": _gwangju, "울산": _ulsan, "강원": _gangwon,
         "충남": _chungnam, "전북": _jeonbuk, "전남": _jeonnam, "경남": _gyeongnam}
# 아직 못 읽는 곳 (화면에 이유를 적는다)
NOT_YET = {"세종": "세종시는 단지별 자료를 공개하지 않음"}


def fetch_one(sido: str, kidx: dict | None = None) -> dict:
    """시·도 하나: 최신 파일 받아 단지 목록으로. 실패하면 SourceError."""
    w = _Web()
    data, post, title = SITES[sido](w)
    try:
        d = data if isinstance(data, dict) else parse(data, sido)   # 경기·대전·충북은 이미 읽은 것
        if sido == "인천":
            d = add_totals(d, data)
    except SourceError:
        raise
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"파일 읽기 실패: {type(e).__name__}: {e}") from None
    if not d["month"]:
        tm = title_month([[title]])
        d["month"] = f"{tm[0]}-{tm[1]:02d}" if tm else ""
    if kidx:
        fill_names(d["items"], kidx)
    d.update({"post": post, "title": title, "fetched_at": time.time()})
    return d


# ---------------------------------------------------------------- 내 PC가 받아 올린 것 (unsold-data 브랜치)
# 깃허브(해외) 서버에서는 이 세 곳이 매번 시간 초과 (2026-12-22~23 세 번 연속, 내 PC에서는 1~3초) → 은행채처럼 내 PC가 대신 받는다
VIA_PC = ("경기", "부산", "대구")
BRANCH, FILE = "unsold-data", "unsold_pc.json"
MIRROR_URL = f"https://raw.githubusercontent.com/awh9404/see-ryvuunoo/{BRANCH}/{FILE}"


def fetch_mirror() -> dict:
    """{'경기': {...}, ...} 내 PC가 올린 세 곳의 목록."""
    req = urllib.request.Request(MIRROR_URL, headers={"User-Agent": UA, "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            d = json.loads(r.read().decode("utf-8")).get("sido")
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"내 PC가 올린 미분양 파일을 못 읽음: {net_reason(e)}") from None
    if not isinstance(d, dict):
        raise SourceError("내 PC가 올린 미분양 파일의 모양이 이상함")
    return d


def main(argv: list[str]) -> None:
    """python unsold.py --push → 세 곳을 받아 unsold-data 브랜치에 올림 (예약 작업 kofia_daily.pyw가 부름)"""
    import kapt
    import kofia
    try:
        old = fetch_mirror()
    except SourceError:   # 처음이거나 잠깐 못 읽음: 이 PC에 저장된 것으로
        old = {k: v for k, v in ((load_cache() or {}).get("sido") or {}).items() if k in VIA_PC}
    st = fetch({"version": VERSION, "sido": old}, kapt.load_cache(), list(VIA_PC))
    for k in VIA_PC:
        d = st["sido"].get(k)
        print(f"미분양 {k}: " + (f"{d['month']} {len(d['items'])}곳" if d else "없음") + (f" (이번엔 실패: {st['errors'][k]})" if k in st["errors"] else ""), flush=True)
    if "--push" in argv and st["sido"]:
        keep = {k: {**d, "items": [{x: y for x, y in it.items() if x not in ("now", "pub")} for it in d["items"]]} for k, d in st["sido"].items()}
        c = kofia.push_file(BRANCH, FILE, {"fetched_at": time.time(), "sido": keep}, "미분양 단지 목록 (경기·부산·대구)")
        print(f"unsold-data 브랜치에 올림: {c[:7]}", flush=True)


def fetch(prev: dict | None = None, kapt_state: dict | None = None, only: list[str] | None = None) -> dict:
    """모든 시·도. 못 받은 곳은 지난번 것을 그대로 두고 error에 이유를 적는다."""
    prev = prev if (prev or {}).get("version") in (2, VERSION) else {}   # 2번 목록도 모양이 같아, 이번에 못 받은 곳에 쓴다
    kidx = kapt_index(kapt_state) if kapt_state else None
    out = {"version": VERSION, "sido": dict((prev or {}).get("sido") or {}), "errors": {}, "kapt_addr": (prev or {}).get("kapt_addr") or {},
           "not_yet": NOT_YET, "checked_at": time.time()}
    # 여러 시·도를 동시에 받는다 (한 곳이 막혀 오래 기다려도 전체가 늦어지지 않게)
    from concurrent.futures import ThreadPoolExecutor

    mirror = {}
    if os.environ.get("GITHUB_ACTIONS"):
        try:
            mirror = fetch_mirror()
        except SourceError as e:
            print(e)

    def one(sido):
        try:
            if sido in VIA_PC and os.environ.get("GITHUB_ACTIONS"):   # 직접 접속은 시간만 버린다
                if sido not in mirror:
                    raise SourceError("내 PC가 올린 목록을 읽지 못함")
                return sido, mirror[sido], None
            return sido, fetch_one(sido, kidx), None
        except SourceError as e:
            return sido, None, str(e)
        except Exception as e:  # noqa: BLE001  (파일 모양이 바뀐 경우 등: 그 시·도만 건너뜀)
            return sido, None, f"읽기 실패: {type(e).__name__}"

    with ThreadPoolExecutor(max_workers=6) as ex:
        for sido, d, err in ex.map(one, list(only or SITES)):
            if err:
                out["errors"][sido] = err
            else:
                out["sido"][sido] = d
    return out


def load_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_cache(state: dict) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


_running = threading.Event()


def refresh_in_background(hours: float = 24, kapt_state: dict | None = None, key: str = "") -> None:
    """하루 한 번만 시·도청 사이트를 다시 본다 (시·도청 파일은 한 달에 한 번 바뀜)."""
    st = load_cache()
    if _running.is_set():
        return
    new = max((f.stat().st_mtime for f in FILES.glob("*")), default=0) if FILES.is_dir() else 0   # 방금 넣은 파일
    if (st and st.get("version") == VERSION and time.time() - st.get("checked_at", 0) < hours * 3600
            and new < st.get("checked_at", 0)):
        if not (key and kapt_state and "kapt_addr" not in st):
            return
    else:
        st = None   # 새로 받을 때
    _running.set()

    def run():
        try:
            new_st = st or fetch(load_cache(), kapt_state)
            if key and kapt_state:   # 지도용 주소 (내 컴퓨터에서만)
                add_addresses(new_st, kapt_state, key)
            save_cache(new_st)
        finally:
            _running.clear()
    threading.Thread(target=run, daemon=True).start()


def output(state: dict | None) -> dict:
    """화면용: 시·도마다 기준월·글 주소·단지 목록, 못 받은 곳과 아직 못 읽는 곳의 이유."""
    state = state or {}
    sido = {}
    for k, d in (state.get("sido") or {}).items():
        sido[k] = {"month": d.get("month", ""), "post": d.get("post", ""), "title": d.get("title", ""),
                   "note": d.get("note", ""),
                   "items": [{x: it.get(x) for x in ("label", "sum", "sgg", "sgg_code", "dong", "addr", "name", "name_src", "builder",
                                                    "developer", "total", "unsold", "prev", "hidden", "group",
                                                    "movein", "done", "areas")} for it in d.get("items", [])]}
    return {"sido": sido, "errors": state.get("errors") or {}, "not_yet": state.get("not_yet") or NOT_YET,
            "checked_at": state.get("checked_at")}


if __name__ == "__main__":
    main(sys.argv[1:])
