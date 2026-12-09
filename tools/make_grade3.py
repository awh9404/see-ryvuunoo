"""학교알리미 공개용데이터 '학년별·학급별 학생수'(초등학교, 전체 시도) 파일 → data/grade3.csv
(학교별 3학년 학생 수 n3, 1~6학년 학생 수 합 total — total은 전교생이 2배 넘게 는 학교를 증감수에서 빼는 데 쓴다).

쓰는 법: python -I tools/make_grade3.py <공시연도> <받은 파일(.xlsx 또는 .csv)> <출력 csv>
증감수(올해 6학년 − 3년 전 3학년)에 쓴다. 공개 API는 최근 3년치만 줘서, 그보다 옛 해만 이 파일로 넣는다
(2026년 화면용 2023년). 출력 파일에 이미 있는 다른 해 줄은 그대로 두고 그 해 줄만 바꾼다.
받은 파일은 믿을 수 없는 자료다: 표준 라이브러리로만 읽고, 이 폴더 밖에서 -I로 돌린다.
머리글은 한 줄('3학년 학생수')이든 두 줄('3학년' 묶음 + '학생수')이든 칸 이름으로 찾는다. 특수·순회학급은 합에 안 넣는다.
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # -I로 돌려도 옆의 make_career를 찾게
from make_career import _norm, read_rows  # noqa: E402

HEADER = ("# 학교알리미 공개용데이터 '학년별·학급별 학생수' (초등학교 전국) → 학교별 3학년 학생 수(n3)·1~6학년 합(total). "
          "공개 API가 최근 3년치만 줘서 그보다 옛 해만 여기에 (tools/make_grade3.py).")


def _fill(h: list) -> list:
    """합친 칸(묶음 이름이 첫 칸에만 있음)을 오른쪽으로 채운다."""
    out, last = [], ""
    for v in h:
        last = _norm(v) or last
        out.append(last)
    return out


def _header(rows: list[list]) -> tuple[int, int, int, list[int]]:
    """(자료 첫 줄 번호, 학교코드 열, 제외여부 열, [1~6학년 학생수 열])."""
    for hi, h in enumerate(rows[:5]):
        h = [_norm(v) for v in h]
        code_i = next((i for i, a in enumerate(h) if "학교코드" in a), None)
        if code_i is None:
            continue
        excl_i = next((i for i, a in enumerate(h) if a == "제외여부"), None)
        grades = [[i for i, a in enumerate(h) if a == f"{g}학년학생수"] for g in range(1, 7)]
        start = hi + 1
        if not any(grades) and hi + 1 < len(rows):   # 두 줄 머리글
            sub = [_norm(v) for v in rows[hi + 1]]
            grades = [[i for i, (a, b) in enumerate(zip(_fill(h), sub)) if a == f"{g}학년" and b == "학생수"]
                      for g in range(1, 7)]
            start = hi + 2
        bad = [f"{g}학년 학생수" for g, hits in zip(range(1, 7), grades) if len(hits) != 1]
        if excl_i is None or bad:
            raise ValueError(f"머리글 '제외여부' 또는 {', '.join(bad)} 열을 찾지 못함 — 파일 형식이 바뀐 듯")
        return start, code_i, excl_i, [hits[0] for hits in grades]
    raise ValueError("머리글 '학교코드' 열을 찾지 못함 — 파일 형식이 바뀐 듯")


def _int(v: str) -> int | None:
    try:
        return int(float(v)) if v else None
    except ValueError:
        return None


def map_rows(rows: list[list]) -> list[tuple[str, int, int]]:
    """[(학교코드, 3학년 학생 수, 1~6학년 합)]. 제외여부 Y, 학교코드 없음, 3학년 칸이 빈 줄은 뺀다 (0명은 둔다).
    다른 학년 칸이 비었으면 0으로 센다."""
    start, code_i, excl_i, g_i = _header(rows)
    out = []
    for row in rows[start:]:
        cell = lambda i: (str(row[i]).strip() if i < len(row) and row[i] is not None else "")  # noqa: E731
        code, n3 = cell(code_i), _int(cell(g_i[2]))
        if not code or cell(excl_i) == "Y" or n3 is None:
            continue
        out.append((code, n3, sum(_int(cell(i)) or 0 for i in g_i)))
    return out


def read_any(path: str) -> list[list]:
    if path.lower().endswith(".csv"):
        raw = Path(path).read_bytes()
        for enc in ("utf-8-sig", "cp949"):
            try:
                return list(csv.reader(raw.decode(enc).splitlines()))
            except UnicodeDecodeError:
                pass
        raise ValueError(f"{path}: 글자 형식을 모름 (UTF-8·CP949 아님)")
    return read_rows(path)


def convert(year: int, src: str, dst: str) -> int:
    recs = map_rows(read_any(src))
    keep = []
    d = Path(dst)
    if d.exists():
        for line in d.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#") and not line.startswith("year,") and not line.startswith(f"{year},"):
                keep.append(line)
    lines = keep + [f"{year},{code},{n3},{total}" for code, n3, total in recs]
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER + "\n")
        f.write("year,code,n3,total\n")
        f.write("\n".join(lines) + "\n")
    return len(recs)


if __name__ == "__main__":
    print(convert(int(sys.argv[1]), sys.argv[2], sys.argv[3]))
