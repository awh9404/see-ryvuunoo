"""아파트 단지와 동·구 이름 → static/places.json (미분양 지도용).
자료: OpenStreetMap(ODbL, 화면에 출처 표시). 가끔 손으로 다시 돌린다: python make_places.py (3~5분)"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from make_subway import AREA, ask, dist

OUT = Path(__file__).resolve().parent / "static" / "places.json"
APT = '(nwr["landuse"="residential"]["name"](area.k);nwr["building"="apartments"]["name"](area.k););out tags center;'
PLACE = 'node["place"~"^(suburb|quarter|borough|town)$"]["name"](area.k);out tags;'
# 단지 이름이 아닌 것: '101동' '103' 'A동' '1단지' 등
NOT_NAME = re.compile(r"^(제?\s*[\dA-Za-z가-힣]{1,3}\s*[-~]?\s*\d*\s*(동|호|단지|차)?|[\d\s,.~\-]+)$")


def _name(t: dict) -> str:
    n = (t.get("name:ko") or t.get("name") or "").strip()
    n = re.sub(r"\s*\(.*?\)\s*$", "", n)
    n = re.sub(r"\s*(제?\s*\d+\s*동|\d+동\s*[~\-]\s*\d+동)$", "", n)       # '청구아파트 102동' → '청구아파트'
    n = re.sub(r"\s+\d{3,4}[A-Za-z]?$", "", n)                                # '더샵센텀포레 107' → '더샵센텀포레'
    return re.sub(r"\s*아파트$", "", n).strip()


def apartments(raw: list[dict]) -> list[list]:
    """[이름, 경도, 위도]. 단지 구역 이름을 먼저 쓰고, 건물 이름은 가까이에 같은 이름이 없을 때만 (동마다 이름이 붙은 단지는 하나로)."""
    seen: dict[str, list] = {}
    out = []
    for e in sorted(raw, key=lambda e: e["tags"].get("landuse") != "residential"):
        n, c = _name(e["tags"]), e.get("center") or e
        if len(n) < 3 or len(n) > 24 or NOT_NAME.match(n) or not re.search(r"[가-힣]", n) or "lon" not in c:
            continue
        at = (c["lon"], c["lat"])
        key = re.sub(r"\s", "", n)
        if any(dist(at, p) < 500 for p in seen.get(key, [])):
            continue
        seen.setdefault(key, []).append(at)
        out.append([n, round(at[0], 5), round(at[1], 5)])
    return out


def places(raw: list[dict]) -> dict[str, list]:
    """{'gu': 구·군, 'dong': 동·읍·면}"""
    out: dict[str, list] = {"gu": [], "dong": []}
    for e in raw:
        n = (e["tags"].get("name:ko") or e["tags"]["name"]).strip()
        if n.endswith("지구"):   # 택지지구 이름은 동 이름이 아님
            continue
        kind = "gu" if re.search(r"(구|군)$", n) and e["tags"]["place"] in ("borough", "suburb", "town") else "dong"
        if re.search(r"[가-힣]$", n) and not any(x[0] == n and dist(x[1:], (e["lon"], e["lat"])) < 1500 for x in out[kind]):
            out[kind].append([n, round(e["lon"], 5), round(e["lat"], 5)])
    return out


def write(apt_raw: list[dict], place_raw: list[dict]) -> None:
    d = {"apt": apartments(apt_raw), **places(place_raw)}
    OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(OUT, OUT.stat().st_size, {k: len(v) for k, v in d.items()})


if __name__ == "__main__":
    a = ask(f"{AREA}{APT}")
    time.sleep(20)
    write(a, ask(f"{AREA}{PLACE}"))
