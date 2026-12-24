"""최근 통계: 통계마다 '새 자료(새 기준월)가 처음 들어온 시각'을 기록한다.

- 매일·매주 바뀌는 지표(환율·금리 일별, 일별 값의 월평균)와 계속 쌓이는 자료(실거래 거래량, 시군구 인허가)는 뺀다.
- 기록은 이전 기록과 비교해 만든다: 기준월이 새로 바뀌었으면 받은 시각 = 지금, 아니면 이전 시각 그대로.
  (깃허브: build.py가 배포된 사이트의 recent.json을 받아 비교 / 내 PC: cache/recent.json)
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "recent.json"
VERSION = 2   # 2: 기록을 처음 시작할 때 한꺼번에 들어간 것에 'first' 표시 (기록 표·날짜 줄에서 뺌, 사용자 요청 2026-12-21)

# 묶음 키 → (표에 나올 이름, 주기, 경제지표 series 키들, 부동산 realestate 키들). 주기: M 달, Q 분기, Y 해, H 반년(파일 기준일)
# 새 자료를 사이트에 넣으면 여기(또는 매일 바뀌면 SKIP)와 지표일정 표(static/index.html)에 꼭 같이 적는다 — tests/test_recent.py가 확인한다.
GROUPS: dict[str, tuple[str, str, tuple[str, ...], tuple[str, ...]]] = {
    "fx_reserves": ("외환보유액", "M", ("kr_fx_reserves", "kr_fx_reserves_long"), ()),
    "mortgage":    ("주담대·전세대출 금리", "M", ("kr_mortgage", "kr_mortgage_fixed"), ("mort_rate", "jeonse_rate")),
    "cofix":       ("코픽스", "M", ("kr_cofix",), ()),
    "hh_loan":     ("지역별 가계대출", "M", (), ("hh_loan",)),
    "gdp":         ("실질 GDP·내수경기", "Q", ("kr_gdp_yoy", "kr_dd_domestic", "kr_dd_consume", "kr_dd_construct", "kr_dd_equip"), ()),
    "cpi":         ("소비자물가", "M", ("kr_cpi_yoy",), ()),
    "money":       ("통화량 M1·M2", "M", ("m1_yoy", "m2_yoy_new", "m2_yoy_old", "m1_mom", "m2_mom_new", "m2_mom_old"), ()),
    "kb_seoul":    ("KB 서울 아파트 매매지수", "M", ("kr_house_seoul_apt",), ()),
    "survey":      ("대출행태서베이", "Q", tuple(f"svy_{a}_{b}" for a in ("attitude", "risk", "demand")
                                          for b in ("total", "large", "sme", "hh_housing", "hh_general")), ()),
    "credit_gap":  ("신용갭 (BIS)", "Q", ("kr_credit_gap",), ()),
    "us_money":    ("미국 M1·M2", "M", ("us_m1_yoy", "us_m2_yoy", "us_m1_mom", "us_m2_mom"), ()),
    "us_cpi":      ("미국 CPI", "M", ("us_cpi_yoy", "us_core_cpi_yoy"), ()),
    "us_pce":      ("미국 PCE", "M", ("us_pce_yoy", "us_core_pce_yoy"), ()),
    "us_unrate":   ("미국 실업률", "M", ("us_unrate",), ()),
    "us_cli":      ("미국 경기선행지수", "M", ("us_cli",), ()),
    "copper":      ("구리 가격", "M", ("copper",), ()),
    "kb_month":    ("KB 월간 시계열", "M", (), ()),            # kb.json에서
    "unsold":      ("미분양·준공후미분양", "M", (), ("unsold", "unsold_done")),
    "khai":        ("주택구입부담지수", "Q", (), ("khai",)),
    "conv":        ("전월세전환율", "M", (), ("conv",)),
    "supply":      ("인허가·착공·분양 (전국)", "M", (), ("supply_permit", "supply_start", "supply_sale")),
    "supply_size": ("평형별 인허가", "M", (), ("supply_size",)),
    "population":  ("시군구 인구", "M", (), ("population",)),   # realestate.population.month
    "migration":   ("인구이동", "Y", (), ("migration",)),       # realestate.migration.year
    # 아래는 경제지표 자료 밖에서 온다 (others())
    "unsold_list": ("미분양 단지 목록", "M", (), ()),
    "plan":        ("입주예정 단지 파일", "H", (), ()),
    "area":        ("아파트 평형(공시가격) 파일", "H", (), ()),
    "students":    ("학교·학년별 학생 수", "Y", (), ()),
    "career":      ("졸업생 진로", "Y", (), ()),
    "achieve":     ("교과별 학업성취", "Y", (), ()),
}
# 기록에 넣지 않는 것: 매일·매주 바뀌거나, 위 묶음의 자료로 계산한 값
SKIP = {"kr_base_rate", "kr_usdkrw", "kr_ktb10", "kr_usdkrw_m_long", "us_fed_upper", "us_fed_lower", "us_ust10", "kr_bank_bond5", "kr_base_rate_m", "us_fed_m",
        "us_icsa", "oil_wti", "oil_brent", "gold", "silver", "us_real10", "ktb10", "kr_fixed_spread", "kr_mortgage_spread", "m1m2_new", "m1m2_long", "m1m2_long_new"}
# 기록에 넣기 전에 들어온 자료 중 들어온 때를 아는 것 (2026-12-17 오후에는 9월분, 12-22 07:33 사이트에는 10월분)
KNOWN = {("hh_loan", "2026-10"): {"seen_at": "2026-12-22 07:33", "about": "2026.12.17~22 사이"}}


def missing(data: dict | None) -> list[str]:
    """기록 묶음에도 SKIP에도 없는 자료 이름 (새로 넣고 빠뜨린 것)."""
    known = SKIP | {k for g in GROUPS.values() for k in g[2] + g[3]}
    d = data or {}
    return sorted(k for k in [*(d.get("series") or {}), *(d.get("realestate") or {})] if k not in known)


def _ym(index: int) -> str:
    """부동산 자료의 달 번호(1986-01 = 0) → 'YYYY-MM'."""
    return f"{1986 + index // 12}-{index % 12 + 1:02d}"


def _last_ym(pair) -> str | None:
    """[시작 달 번호, [값, ...]]에서 값이 있는 마지막 달."""
    try:
        start, vals = pair
    except (TypeError, ValueError):
        return None
    for i in range(len(vals) - 1, -1, -1):
        if vals[i] is not None:
            return _ym(start + i)
    return None


def _max(a: str | None, b: str | None) -> str | None:
    return b if a is None or (b is not None and b > a) else a


def others(school_meta: dict | None = None, unsold_state: dict | None = None) -> dict[str, str]:
    """경제지표 자료 밖의 기준: 학군(해), 미분양 단지 목록(시·도 절반 이상이 온 달), 파일로 받는 자료(기준일의 달)."""
    import portal
    out: dict[str, str] = {}
    m = school_meta or {}
    for key, k in (("students", "grade_year"), ("career", "career_year"), ("achieve", "achieve_term")):
        y = re.match(r"20\d\d", str(m.get(k) or ""))
        if y:
            out[key] = f"{y[0]}-01"
    months = sorted((d.get("month") for d in ((unsold_state or {}).get("sido") or {}).values() if d.get("month")), reverse=True)
    if months:
        out["unsold_list"] = months[len(months) // 2]
    for key in ("plan", "area"):
        d = str(portal.current(key)[1].get("date") or "")
        if len(d) == 8:
            out[key] = f"{d[:4]}-{d[4:6]}"
    return out


def latest_periods(data: dict | None, kb: dict | None = None) -> dict[str, str]:
    """묶음별 가장 늦은 기준월('YYYY-MM'). 자료가 없거나 샘플이면 그 묶음은 빠진다."""
    data = data or {}
    series = data.get("series") or {}
    re_ = data.get("realestate") or {}
    out: dict[str, str] = {}
    for key, (_, _, s_keys, r_keys) in GROUPS.items():
        p = None
        for k in s_keys:
            s = series.get(k)
            if s and not s.get("sample") and s.get("points"):
                p = _max(p, s["points"][-1][0][:7])
        for k in r_keys:
            for pair in ((re_.get(k) or {}).get("data") or {}).values():
                p = _max(p, pair.get("last") if isinstance(pair, dict) else _last_ym(pair))   # 평형별 인허가는 {'last': '2026-10', ...}
        if p:
            out[key] = p
    year = str((re_.get("migration") or {}).get("year") or "")
    if year:
        out["migration"] = f"{year}-01"
    pop = (re_.get("population") or {}).get("month")
    if pop:
        out["population"] = pop[:7]
    if kb and not kb.get("error") and isinstance(kb.get("series"), dict):
        p = None
        base = kb.get("base") or "1986-01"
        off = (int(base[:4]) - 1986) * 12 + int(base[5:7]) - 1
        for pair in ((kb["series"].get("sale") or {}).get("data") or {}).values():
            if isinstance(pair, list) and len(pair) == 2:
                p = _max(p, _last_ym([pair[0] + off, pair[1]]))
        if p:
            out["kb_month"] = p
    return out


def update(prev: dict | None, periods: dict[str, str], now: str) -> dict:
    """이전 기록 + 이번 기준월 → 새 기록. 기준월이 앞으로 갔을 때만 받은 시각을 now로 바꾼다."""
    ver = (prev or {}).get("version")
    old = dict((prev or {}).get("items") or {}) if ver in (1, VERSION) else {}
    if ver == 1:   # 예전 기록: 처음 시작할 때 같은 시각에 한꺼번에 들어간 것(5개 이상)은 발표된 게 아니라서 'first'
        first_at = min((o.get("seen_at", "") for o in old.values()), default="")
        if sum(o.get("seen_at") == first_at for o in old.values()) >= 5:
            old = {k: ({**o, "first": True} if o.get("seen_at") == first_at else o) for k, o in old.items()}
    items = {}
    for key, (name, freq, _, _) in GROUPS.items():
        o = old.get(key)
        p = periods.get(key)
        if p and (not o or p > o.get("period", "")):
            items[key] = {"name": name, "freq": freq, "period": p, "seen_at": now}
            if not o:   # 처음 기록: 이때 발표된 게 아니라 기록을 시작한 때라서 날짜 줄에는 찍지 않는다
                items[key]["first"] = True
                if (key, p) in KNOWN:
                    items[key].pop("first")
                    items[key].update(KNOWN[key, p])
        elif o:                                   # 그대로이거나, 이번에 자료가 빠졌거나 뒤로 갔으면 이전 기록 유지
            items[key] = {**o, "name": name, "freq": freq}
    return {"version": VERSION, "items": items}


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def load_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_cache(rec: dict) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE)


def refresh_local(data: dict | None, kb: dict | None, extra: dict[str, str] | None = None) -> dict:
    """내 PC 서버용: cache/recent.json과 비교해 갱신하고 돌려준다."""
    rec = update(load_cache(), {**latest_periods(data, kb), **(extra or {})}, now_str())
    save_cache(rec)
    return rec
