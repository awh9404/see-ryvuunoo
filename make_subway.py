"""지하철·경전철·광역전철 노선과 역 → static/subway.json (미분양 지도용).
자료: OpenStreetMap(ODbL, 화면에 출처 표시). 새 노선이 생겼을 때만 손으로 다시 돌린다: python make_subway.py"""
from __future__ import annotations

import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://overpass-api.de/api/interpreter"
OUT = Path(__file__).resolve().parent / "static" / "subway.json"
AREA = 'area["ISO3166-1"="KR"][admin_level=2]->.k;'
PICK = ('(relation["type"="route"]["route"~"^(subway|light_rail|monorail)$"]["colour"](area.k);'
        'relation["type"="route"]["route"="train"]["colour"](area.k);)')
# 다른 도시에도 있는 숫자 호선: 도시 이름을 붙인다
CITY = {"대전": "대전", "광주": "광주", "대구": "대구", "부산": "부산"}
NAMES = {"BGL": "김해경전철", "I2": "인천2호선", "인천1": "인천1호선", "Silim": "신림선", "U": "의정부경전철", "W": "우이신설선", "용인": "용인경전철",
         "김포 골드라인": "김포골드라인", "GTX-A": "GTX-A", "경강": "경강선", "경의·중앙": "경의중앙선", "경춘": "경춘선", "공항철도": "공항철도",
         "대경": "대경선", "동해": "동해선", "서해": "서해선", "수인·분당": "수인분당선", "신분당": "신분당선"}


def ask(q: str) -> list[dict]:
    r = urllib.request.Request(URL, data=urllib.parse.urlencode({"data": f"[out:json][timeout:170];{q}"}).encode(), headers={"User-Agent": "subway-map-build/1.0"})
    for i in range(5):   # 무료로 함께 쓰는 서버라 가끔 바쁘다 → 쉬었다가 다시
        try:
            with urllib.request.urlopen(r, timeout=200) as f:
                return json.loads(f.read())["elements"]
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 504) or i == 4:
                raise
            time.sleep(30 * (i + 1))
    return []


def line_name(t: dict) -> str:
    """노선 이름. 쓰지 않을 노선(직통·ITX·무궁화·공항 셔틀 등)은 빈 글자."""
    ref, net = t.get("ref") or "", t.get("network") or ""
    if ref in NAMES:
        return NAMES[ref]
    if re.fullmatch(r"\d", ref):
        return next((f"{c} {ref}호선" for k, c in CITY.items() if k in net), f"{ref}호선" if "수도권" in net else "")
    return ""


def dist(a, b) -> float:
    return 111200 * math.hypot(a[1] - b[1], (a[0] - b[0]) * math.cos(math.radians(a[1])))


def simplify(p: list, tol: float = 7) -> list:
    """거의 곧은 구간의 점을 줄인다 (7m 안쪽)."""
    if len(p) < 3:
        return p
    a, b = p[0], p[-1]
    k = math.cos(math.radians(a[1]))
    ax, ay, bx, by = a[0] * k, a[1], b[0] * k, b[1]
    ln = math.hypot(bx - ax, by - ay) or 1e-12
    far, at = 0, 0
    for i in range(1, len(p) - 1):
        x, y = p[i][0] * k, p[i][1]
        d = abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / ln if ln > 1e-9 else math.hypot(x - ax, y - ay)
        if d > far:
            far, at = d, i
    return [a, b] if far * 111200 < tol else simplify(p[:at + 1], tol)[:-1] + simplify(p[at:], tol)


def join(ways: list[list]) -> list[list]:
    """끝이 맞닿은 조각을 잇는다."""
    out = [list(w) for w in ways if len(w) > 1]
    moved = True
    while moved:
        moved = False
        for i in range(len(out)):
            for j in range(len(out)):
                if i != j and out[i] and out[j]:
                    a, b = out[i], out[j]
                    if a[-1] == b[0]:
                        out[i] = a + b[1:]
                    elif a[-1] == b[-1]:
                        out[i] = a + b[::-1][1:]
                    elif a[0] == b[0]:
                        out[i] = b[::-1] + a[1:]
                    else:
                        continue
                    out[j] = []
                    moved = True
    return [w for w in out if w]


def build(rels: list[dict], names: dict[int, str]) -> dict:
    lines: dict[str, dict] = {}
    for r in sorted(rels, key=lambda r: -len(r["members"])):
        n = line_name(r["tags"])
        if not n or (n != "GTX-A" and re.search(r"급행|특급", r["tags"].get("name") or "")):
            continue
        ln = lines.setdefault(n, {"color": r["tags"]["colour"], "ways": [], "ids": set(), "cells": set(), "stops": {}})
        fresh = []
        for m in r["members"]:
            if m["type"] == "way" and not m["role"] and m["ref"] not in ln["ids"] and m.get("geometry"):
                ln["ids"].add(m["ref"])
                p = [(round(g["lon"], 5), round(g["lat"], 5)) for g in m["geometry"] if g]
                cells = [(round(x * 2200), round(y * 2750)) for x, y in p]   # 한 칸 약 40m
                # 상·하행이 따로 그려진 나란한 선로는 하나만
                near = sum(any((cx + dx, cy + dy) in ln["cells"] for dx in (-1, 0, 1) for dy in (-1, 0, 1)) for cx, cy in cells)
                if near < len(cells) * .8:
                    fresh.append((p, cells))
            elif m["type"] == "node" and m["role"].startswith("stop") and names.get(m["ref"]):
                ln["stops"].setdefault(re.sub(r"\s*\(.*?\)|역$", "", names[m["ref"]]).strip(), []).append((m["lon"], m["lat"]))
        for p, cells in fresh:
            ln["ways"].append(p)
            for (ax, ay), (bx, by) in zip(cells, cells[1:]):   # 긴 직선도 빈틈없이
                k = max(abs(bx - ax), abs(by - ay), 1)
                ln["cells"].update((round(ax + (bx - ax) * i / k), round(ay + (by - ay) * i / k)) for i in range(k + 1))
    keys = sorted(lines)
    spots: list[dict] = []
    for i, k in enumerate(keys):
        for name, ps in lines[k]["stops"].items():
            c = (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps))
            s = next((s for s in spots if s["n"] == name and dist(s["at"], c) < 700), None)
            if s:
                s["l"].append(i)
            else:
                spots.append({"n": name, "at": c, "l": [i]})
    return {"lines": [{"n": k, "c": lines[k]["color"], "p": [simplify(w) for w in join(lines[k]["ways"])]} for k in keys],
            "stations": [[s["n"] if s["n"].endswith("역") else s["n"] + "역", round(s["at"][0], 5), round(s["at"][1], 5), s["l"]] for s in spots]}


def main() -> None:
    rels = ask(f"{AREA}{PICK};out geom;")
    nodes = ask(f"{AREA}{PICK}->.r;node(r.r);out tags;")
    d = build(rels, {n["id"]: (n.get("tags") or {}).get("name:ko") or (n.get("tags") or {}).get("name") or "" for n in nodes})
    OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(OUT, OUT.stat().st_size)
    for i, x in enumerate(d["lines"]):
        print(x["n"], x["c"], "조각", len(x["p"]), "점", sum(map(len, x["p"])), "역", sum(i in s[3] for s in d["stations"]))


if __name__ == "__main__":
    main()
