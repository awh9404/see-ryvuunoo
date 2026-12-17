"""급지 탭의 '아파트 구성' 표: 구·군마다 아파트 수, 평균 연식, 노후도, 평형 분포 (공동주택관리정보 K-apt).

사용자 요청 (2026-12-15): 전세가율·아파트 수·평균 연식·연식 분포·평형 분포. 평형은 초소형/소형/중소형/중대형/대형에 평수를 함께 (국토부 구분 40/60/85/135㎡, 2026-12-17).
- 아파트·주상복합만 센다 (입주물량 kapt.py와 같은 규칙, 임대 포함).
- 연식은 단지 수 기준, 평형은 세대수 기준. 공시가격의 호별 전용면적(apt_area.csv, gongsi.py)을 먼저 쓴다.
- 공시가격에 없는 단지(새 단지·일부 임대)는 K-apt 평형을 쓴다. 60㎡ 이하가 한 칸이라, 같은 시·도에서 분양형태가 같은
  단지들의 비율로 40㎡를 나눈다. 빼 버리면 임대가 많이 빠져 서울 몇몇 구의 작은 평형이 4~12%p 적게 나온다.
- 최근 단지는 면적별 세대수가 비어 있는 곳이 많다 → 평형 분포에서만 빼고, 몇 곳을 뺐는지 같이 내보낸다.
- 분양권: 입주예정 자료(ipju_plan.csv, portal.py)에서 아직 입주하지 않은 단지.
- 전세가율은 화면(grade.js)이 KB 자료에서 붙인다.

자료는 입주물량 상태(cache/kapt.json)를 같이 쓴다. GitHub(kapt.yml)가 매일 밤 받고 내 PC는 복사만 해 온다.
면적은 2026-12-15부터 받기 시작해서, 그 전에 받은 단지는 kapt.AREA_FIRST 시·도만 다시 받는다.
"""
from __future__ import annotations

from datetime import date

import gongsi
import kapt
import molit
import portal


def presale(today: date, names: dict[str, str]) -> dict[str, int]:
    """시군구코드 → 아직 입주하지 않은 분양 단지 수 (임대만 있는 단지는 분양권이 없으니 뺀다)."""
    import csv
    try:
        with portal.path("plan").open(encoding="utf-8-sig") as f:
            rows = [r for r in csv.DictReader(f) if "분양" in (r.get("사업유형") or "")]
    except OSError:
        return {}
    sale = {((r.get("아파트명") or "").strip(), (r.get("입주예정월") or "").strip()) for r in rows}
    out: dict[str, int] = {}
    for p in kapt.load_plan(names):
        if p["ym"] > today.strftime("%Y-%m") and (p["name"], p["ym"]) in sale:
            out[p["sgg"]] = out.get(p["sgg"], 0) + 1
    return out


def split40(known: dict[tuple, list[int]], sido: str, sale: str, n: int) -> int:
    """60㎡ 이하 n세대 중 40㎡ 이하로 볼 세대수. known: (시도, 분양형태) → [40㎡ 이하, 60㎡ 이하] 세대수."""
    for key in ((sido, sale), ("", sale), ("", "")):
        a, b = known.get(key, (0, 0))
        if b >= 1000:
            return round(n * a / b)
    return 0


def output(apts: dict | None, today: date | None = None, plan: dict[str, int] | None = None,
           houses: dict[str, list[int]] | None = None) -> dict:
    """화면용 {지역경로: 건수들}. 화면에서 여러 시군구를 더할 수 있게 비율이 아니라 건수로 준다.
    n 완공 단지, age 연식 합, ages [10년 이하, 11~20, 21~30, 30년 초과] 단지 수, plan 분양권 단지 수,
    area [~40, ~60, ~85, ~135, 135㎡ 초과] 세대수, guess 그중 40㎡ 경계를 비율로 나눈 단지,
    noarea 면적 정보가 비었거나 세대수와 안 맞는 단지, wait 면적을 아직 못 받은 단지, left 단지 정보를 아예 못 받은 단지.
    apts: 입주물량 상태(cache/kapt.json), houses: 단지코드 → 공시가격 평형 5칸"""
    today = today or date.today()
    names = molit.load_codes()
    plan = presale(today, names) if plan is None else plan
    houses = gongsi.load() if houses is None else houses
    listed, info, out = (apts or {}).get("codes", {}), (apts or {}).get("info", {}), {}
    known: dict[tuple, list[int]] = {}
    for c, v in houses.items():
        if c in info:
            for key in ((str(listed.get(c, ""))[:2], info[c].get("sale", "")), ("", info[c].get("sale", "")), ("", "")):
                k = known.setdefault(key, [0, 0])
                k[0] += v[0]
                k[1] += v[0] + v[1]
    for c, bjd in listed.items():
        sgg = str(bjd)[:5]
        if sgg not in names:
            continue
        path = "/".join(molit.region_path(names[sgg]))
        d = out.setdefault(path, {"n": 0, "age": 0, "ages": [0] * 4, "plan": 0, "area": [0] * 5, "guess": 0, "noarea": 0, "wait": 0, "left": 0, "_s": set()})
        if sgg not in d["_s"]:
            d["_s"].add(sgg)
            d["plan"] += plan.get(sgg, 0)
        rec = info.get(c)
        if not rec:
            d["left"] += 1
            continue
        use = rec["use"]
        if rec["kind"] not in kapt.KINDS or len(use) < 4 or not use[:4].isdigit():
            continue
        age = max(0, today.year - int(use[:4]))
        d["n"] += 1
        d["age"] += age
        d["ages"][0 if age <= 10 else 1 if age <= 20 else 2 if age <= 30 else 3] += 1
        if c in houses:
            d["area"] = [a + b for a, b in zip(d["area"], houses[c])]
        elif "area" not in rec:
            d["wait"] += 1
        elif area := kapt.areas(rec):
            tiny = split40(known, sgg[:2], rec.get("sale", ""), area[0])
            d["area"] = [a + b for a, b in zip(d["area"], [tiny, area[0] - tiny, *area[1:]])]
            d["guess"] += area[0] > 0
        else:
            d["noarea"] += 1
    for d in out.values():
        del d["_s"]
    return out
