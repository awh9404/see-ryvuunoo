"""학군: 법정동 이름표와 학원 주소 → 법정동 묶기.

- 동 = 법정동. 읍·면은 읍·면까지 (리 코드는 끝 2자리를 00으로 올림)
- 국영수 학원 = 학원(교습소 제외) + 개원 + 분야 '입시.검정 및 보습'
"""
from __future__ import annotations

import re
from pathlib import Path

import molit

ROOT = Path(__file__).resolve().parent
NAMES = ROOT / "data" / "bjdong_names.csv"
UNKNOWN = "?"
# 학원 주소에 옛 이름으로 남아 있는 시·도 → molit.load_codes()의 현재 이름
SIDO_ALIAS = {
    "강원도": "강원특별자치도",
    "전라북도": "전북특별자치도",
    "전북도": "전북특별자치도",
    "광주광역시": "전남광주통합특별시",
    "전라남도": "전남광주통합특별시",
    "전남도": "전남광주통합특별시",
}
_PAREN = re.compile(r"\(([^)]*)\)")


def dong_code(code10: str) -> str:
    """리 코드면 끝 2자리를 00으로 (읍·면 코드). 동 코드는 그대로."""
    return code10[:8] + "00"


def load_dong_index() -> tuple[dict[tuple[str, str], str], dict[str, str]]:
    """({(시군구5, 이름): code10}, {code10: 이름})"""
    by_name, by_code = {}, {}
    for line in NAMES.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or line.startswith("code10"):
            continue
        code, name = line.split(",", 1)
        by_name[(code[:5], name)] = code
        by_code[code] = name
    return by_name, by_code


def _dong_candidates(rdnma: str, rdnda: str) -> list[str]:
    """상세주소 괄호 안 동·가·읍·면 이름들(두 글자 이상), 그다음 도로명주소의 읍·면 단어."""
    out = []
    for group in _PAREN.findall(rdnda or ""):
        for name in group.split(","):
            name = name.strip()
            if len(name) > 1 and name.endswith(("동", "가", "읍", "면")):
                out.append(name)
    out += [w for w in (rdnma or "").split() if len(w) > 1 and w.endswith(("읍", "면"))]
    return out


def dong_of_academy(rdnma: str, rdnda: str) -> str | None:
    """첫 후보(괄호 안 이름 → 도로명주소 읍·면). 이름표로 가려내기는 academy_counts가 한다."""
    c = _dong_candidates(rdnma, rdnda)
    return c[0] if c else None


def _sgg_lookup(codes: dict[str, str]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """(전체 이름 → 코드, 시·도를 뺀 이름 → 코드들)"""
    tails: dict[str, list[str]] = {}
    for code, name in codes.items():
        tails.setdefault(name.split(" ", 1)[-1], []).append(code)
    return {name: code for code, name in codes.items()}, tails


def _sgg_of(rdnma: str, lookup) -> str | None:
    by_name, tails = lookup
    t = (rdnma or "").split()
    if not t:
        return None
    t[0] = SIDO_ALIAS.get(t[0], t[0])
    for n in (3, 2, 1):   # 시+구 → 시·군·구 → 세종처럼 시·도 하나
        code = by_name.get(" ".join(t[:n]))
        if code:
            return code
    for n in (2, 1):   # 시·도가 달라진 곳(경북 군위군 → 대구): 시군구 이름이 전국에서 하나뿐일 때만
        found = tails.get(" ".join(t[1:1 + n]), [])
        if len(found) == 1:
            return found[0]
    return None


def academy_counts(rows: list[dict], index) -> dict[str, dict[str, int]]:
    """국영수 학원 수 → {시군구5: {code10 또는 "?": 수}}. 시군구를 못 찾은 학원은 세지 않고, 동을 못 찾으면 "?"."""
    by_name, _ = index
    sgg_by_name = _sgg_lookup(molit.load_codes())
    out: dict[str, dict[str, int]] = {}
    for r in rows:
        if (r.get("ACA_INSTI_SC_NM") != "학원" or r.get("REG_STTUS_NM") != "개원"
                or r.get("REALM_SC_NM") != "입시.검정 및 보습"):
            continue
        sgg = _sgg_of(r.get("FA_RDNMA", ""), sgg_by_name)
        if not sgg:
            continue
        code = UNKNOWN
        for dong in _dong_candidates(r.get("FA_RDNMA", ""), r.get("FA_RDNDA", "")):
            code = by_name.get((sgg, dong)) or by_name.get((sgg, re.sub(r"\d+", "", dong)))
            if code:
                break
        code = code or UNKNOWN
        out.setdefault(sgg, {})
        out[sgg][code] = out[sgg].get(code, 0) + 1
    return out
