"""학교알리미 공개용데이터 '졸업생의 진로 현황' 엑셀(전국 중학교·고등학교) → data/career.csv.

쓰는 법: python -I tools/make_career.py <연도> <중학교.xlsx> <고등학교.xlsx> <출력 csv>
엑셀은 내려받은 믿을 수 없는 자료다: 표준 라이브러리(zipfile, xml)로만 읽고, 이 폴더 밖에서 -I로 돌린다.
1·2행이 두 줄 머리글(1행 = 묶음 이름이 칸마다 반복, 2행 = 남/여/합계/비율)이라 열 번호가 아니라
'묶음 이름 + 합계'로 열을 찾고, 못 찾으면 어느 머리글이 없는지 밝히고 멈춘다.
"""
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
HEADER = ("# 학교알리미 공개용데이터 '졸업생의 진로 현황' {year} (중·고 전국 엑셀) → 학교별 졸업자·특목·자사고 진학자. "
          "매년 5월 공시 뒤 다시 만든다.")
# 출력 이름 → 1행 묶음 이름에 들어 있어야 할 말 (중학교만; 영재학교는 '기타' 안이라 따로 없다)
MID_GROUPS = {"sci": "과학고", "flang": "외고", "auto": "자율형사립고"}


def _norm(v) -> str:
    return re.sub(r"\s+", "", v or "")


def _find(h1, h2, group, label="합계"):
    """1행에 group이 들어 있고 2행이 label인 열 번호. 없거나 여럿이면 ValueError."""
    hits = [i for i, (a, b) in enumerate(zip(h1, h2)) if group in _norm(a) and _norm(b) == label]
    if len(hits) != 1:
        raise ValueError(f"머리글 '{group}' {label} 열을 찾지 못함 (찾은 수 {len(hits)}) — 엑셀 형식이 바뀐 듯")
    return hits[0]


def _count(row, i) -> int:
    try:
        return int(float(row[i]))
    except (IndexError, TypeError, ValueError):
        return 0


def map_rows(h1: list, h2: list, rows: list[list], knd: str) -> list[dict]:
    """머리글 두 줄 + 데이터 줄들 → [{code, grad, sci, flang, auto}]. 제외여부 Y는 뺀다, 졸업자 0명은 둔다.
    knd '04'(고등학교)는 졸업자만 (sci·flang·auto는 None)."""
    code_i = next((i for i, a in enumerate(h1) if "학교코드" in _norm(a)), None)
    excl_i = next((i for i, a in enumerate(h1) if _norm(a) == "제외여부"), None)
    if code_i is None or excl_i is None:
        raise ValueError("머리글 '학교코드' 또는 '제외여부' 열을 찾지 못함 — 엑셀 형식이 바뀐 듯")
    cols = {"grad": _find(h1, h2, "졸업자")}
    if knd == "03":
        cols.update({k: _find(h1, h2, g) for k, g in MID_GROUPS.items()})
    out = []
    for row in rows:
        code = (row[code_i] if code_i < len(row) else None) or ""
        if not code.strip() or (row[excl_i] if excl_i < len(row) else "") == "Y":
            continue
        rec = {"code": code.strip(), "grad": _count(row, cols["grad"])}
        for k in MID_GROUPS:
            rec[k] = _count(row, cols[k]) if knd == "03" else None
        out.append(rec)
    return out


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_sheet(path: str):
    """첫 시트의 (1행, 2행, 3행부터)."""
    rows = read_rows(path)
    if len(rows) < 3:
        raise ValueError(f"{path}: 머리글 두 줄과 자료가 있어야 함")
    width = max(len(rows[0]), len(rows[1]))
    pad = lambda r: r + [None] * (width - len(r))  # noqa: E731
    return pad(rows[0]), pad(rows[1]), rows[2:]


def read_rows(path: str) -> list[list]:
    """첫 시트의 모든 줄 — 문자열 칸은 inlineStr 또는 sharedStrings."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(NS + "si"):
                shared.append("".join(t.text or "" for t in si.iter(NS + "t")))
        rows = []
        with z.open("xl/worksheets/sheet1.xml") as f:
            for _, el in ET.iterparse(f):
                if el.tag != NS + "row":
                    continue
                r: list = []
                for c in el.findall(NS + "c"):
                    i = _col(c.get("r"))
                    r.extend([None] * (i + 1 - len(r)))
                    if c.get("t") == "inlineStr":
                        r[i] = "".join(t.text or "" for t in c.iter(NS + "t"))
                    else:
                        v = c.find(NS + "v")
                        r[i] = None if v is None else (shared[int(v.text)] if c.get("t") == "s" else v.text)
                rows.append(r)
                el.clear()
    return rows


def convert(year: int, mid_xlsx: str, high_xlsx: str, dst: str) -> dict[str, int]:
    lines, counts = [], {}
    for knd, path in (("03", mid_xlsx), ("04", high_xlsx)):
        h1, h2, rows = read_sheet(path)
        recs = map_rows(h1, h2, rows, knd)
        counts[knd] = len(recs)
        for r in recs:
            opt = lambda v: "" if v is None else str(v)  # noqa: E731
            lines.append(f"{r['code']},{year},{knd},{r['grad']},{opt(r['sci'])},{opt(r['flang'])},{opt(r['auto'])}")
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER.format(year=year) + "\n")
        f.write("code,year,knd,grad,sci,flang,auto\n")
        f.write("\n".join(lines) + "\n")
    return counts


if __name__ == "__main__":
    c = convert(int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4])
    print(c)
