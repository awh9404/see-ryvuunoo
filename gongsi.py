"""단지별 전용면적 구성 (국토교통부 공동주택 공시가격, 집 한 채마다 전용면적이 있다) → data/apt_area.csv

급지 탭 '평형 분포'를 국토부 구분 40/60/85/135㎡로 나누는 데 쓴다 (사용자 결정 2026-12-17).
K-apt는 60㎡ 이하를 한 칸으로만 주고, 잘못 적힌 단지(분양면적으로 적음)도 있어서 공시가격 쪽을 먼저 쓴다.

해마다 10월에 새 파일이 나온다 (data.go.kr 3073746, 약 155MB). portal.py가 매주 확인해서 알아서 받는다.
손으로 할 때: python gongsi.py <받은 zip>  (data/files.json의 판도 고친다)
단지코드가 서로 달라 동·이름·세대수로 짝을 맞춘다. 애매한 짝은 버린다
(2026-12-17 확인: 평형을 아는 K-apt 단지와 비교해 97%가 일치. 이름만 비슷하고 세대수가 다른 짝은 절반 이상 틀려서 안 쓴다).
"""
from __future__ import annotations

import csv
import io
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import kapt
import portal

OUT = Path(__file__).resolve().parent / "data" / "apt_area.csv"
LIMITS = (40, 60, 85, 135)
MIN_HOUSES = 20          # 이보다 작은 공시 단지는 짝 후보에서 뺀다 (K-apt에는 작은 단지가 없다)
# 2026년 개편으로 바뀐 시군구코드 → 공시가격 파일(2026.1.1)의 옛 코드. 새 파일에 새 코드가 있으면 쓰지 않는다
OLD = {"12110": ["46110"], "12130": ["46130"], "12150": ["46150"], "12170": ["46170"], "12190": ["46230"], "12210": ["29110"],
       "12240": ["29140"], "12270": ["29155"], "12300": ["29170"], "12330": ["29200"], "12710": ["46710"], "12720": ["46720"],
       "12730": ["46730"], "12740": ["46770"], "12750": ["46780"], "12760": ["46790"], "12770": ["46800"], "12780": ["46810"],
       "12790": ["46820"], "12800": ["46830"], "12810": ["46840"], "12820": ["46860"], "12830": ["46870"], "12840": ["46880"],
       "12850": ["46890"], "12860": ["46900"], "28125": ["28110", "28140"], "28155": ["28110"], "28275": ["28260"],
       "28290": ["28260"], "41591": ["41590"], "41593": ["41590"], "41595": ["41590"], "41597": ["41590"]}


def band(m2: float) -> int:
    return sum(m2 > x for x in LIMITS)


def read(path: str) -> list[tuple[str, str, list[int]]]:
    """공시가격 zip → [(법정동코드, 단지명, [~40, ~60, ~85, ~135, 135㎡ 초과] 세대수)]."""
    out: dict[tuple, list[int]] = {}
    with zipfile.ZipFile(path) as z, z.open(max(z.infolist(), key=lambda i: i.file_size)) as f:
        rows = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig", errors="replace", newline=""))
        head = next(rows)
        bjd, name, code, area = (head.index(x) for x in ("법정동코드", "단지명", "단지코드", "전용면적"))
        for r in rows:
            try:
                b = band(float(r[area]))
            except ValueError:
                continue
            out.setdefault((r[bjd], r[name], r[code]), [0] * 5)[b] += 1
    return [(b, n, v) for (b, n, _), v in out.items()]


def norm(name: str) -> str:
    x = (re.sub(r"\(.*?\)", "", name) or name).lower()
    for a, b in (("이편한세상", "e편한세상"), ("에스케이", "sk"), ("엘지", "lg"), ("지에스", "gs"), ("엘에이치", "lh")):
        x = x.replace(a, b)
    return re.sub(r"아파트|[^0-9a-z가-힣]", "", x)


def similar(a: str, b: str) -> float:
    """다듬은 이름 두 개가 얼마나 같은지 0~1. 차수·단지 숫자가 다르면 깎는다."""
    if not a or not b:
        return 0
    if a == b:
        return 1
    x, y = ({s[i:i + 2] for i in range(len(s) - 1)} or {s} for s in (a, b))
    s = 2 * len(x & y) / (len(x) + len(y))
    if a in b or b in a:
        s = max(s, 0.75)
    na, nb = re.findall(r"\d+", a), re.findall(r"\d+", b)
    return s - 0.25 if na and nb and na != nb else s


def match(codes: dict[str, str], info: dict[str, dict], houses: list[tuple[str, str, list[int]]]) -> dict[str, list[int]]:
    """K-apt 단지코드 → 평형별 세대수 5칸. 세대수가 2% 안으로 같은 짝만 쓴다."""
    by = defaultdict(list)
    for bjd, name, v in houses:
        if sum(v) >= MIN_HOUSES:
            by[bjd[:5]].append((bjd[5:], norm(name), sum(v), v))
    out = {}
    for c, r in info.items():
        n = kapt.households(r)
        if r["kind"] not in kapt.KINDS or n <= 0:
            continue
        bjd, name = codes.get(c) or r["bjd"], norm(r["name"])
        moved = bjd[:5] not in by       # 개편된 곳은 동 코드가 바뀌었을 수 있어 옛 시군구 전체에서 찾는다
        near = []
        for x in (x for o in (OLD.get(bjd[:5], []) if moved else [bjd[:5]]) for x in by.get(o, [])):
            same = x[0] == bjd[5:]
            if same or moved or x[0][:3] == bjd[5:8]:
                near.append((similar(name, x[1]), same, x))
        equal = [(s + 0.1 * same, x) for s, same, x in near if s >= 0.35 and abs(x[2] - n) <= max(2, n * 0.02)]
        if equal:
            out[c] = list(max(equal, key=lambda e: e[0])[1][3])
            continue
        parts = [x for s, same, x in near if same and s >= 0.6 and x[2] < n]   # 임대동·분양동이나 차수로 나뉜 단지
        if len(parts) > 1 and abs(sum(x[2] for x in parts) - n) <= n * 0.03:
            out[c] = [sum(x[3][i] for x in parts) for i in range(5)]
            continue
        only = [x for _, same, x in near if same and abs(x[2] - n) <= 1]       # 이름은 달라도 동에서 세대수가 같은 곳이 하나뿐
        if n >= 60 and len(only) == 1:
            out[c] = list(only[0][3])
    return out


def load() -> dict[str, list[int]]:
    try:
        with portal.path("area").open(encoding="utf-8") as f:
            return {r[0]: [int(x) for x in r[1:6]] for r in csv.reader(f) if len(r) == 6 and r[1].isdigit()}
    except OSError:
        return {}


def to_csv(found: dict[str, list[int]]) -> str:
    f = io.StringIO(newline="")
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["단지코드", "40이하", "60이하", "85이하", "135이하", "135초과"])
    w.writerows([c, *v] for c, v in sorted(found.items()))
    return f.getvalue()


if __name__ == "__main__":
    state = kapt.load_cache()
    found = match(state["codes"], state["info"], read(sys.argv[1]))
    OUT.write_text(to_csv(found), encoding="utf-8", newline="")
    print(f"K-apt 단지 {len(state['info']):,}곳 중 {len(found):,}곳의 전용면적 구성을 저장했습니다: {OUT.name}")
