"""API 키가 없을 때 화면을 확인하기 위한 가짜(샘플) 원자료. 실제 값이 아님."""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

from calc import Series, shift_month
from indicators import GROWTH_START, RAW, START


def _weekdays(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def _months(start_ym: str, end_ym: str):
    ym = start_ym
    while ym <= end_ym:
        yield ym
        ym = shift_month(ym, 1)


def _step(schedule: list[tuple[str, float]], d: str) -> float:
    v = schedule[0][1]
    for since, val in schedule:
        if d >= since:
            v = val
    return v


KR_BASE = [("2000-01-01", 1.5), ("2017-11-30", 1.5), ("2018-11-30", 1.75), ("2019-07-18", 1.5),
           ("2019-10-16", 1.25), ("2020-03-17", 0.75), ("2020-05-28", 0.5), ("2021-08-26", 0.75),
           ("2021-11-25", 1.0), ("2022-01-14", 1.25), ("2022-04-14", 1.5), ("2022-05-26", 1.75),
           ("2022-07-13", 2.25), ("2022-08-25", 2.5), ("2022-10-12", 3.0), ("2022-11-24", 3.25),
           ("2023-01-13", 3.5), ("2024-10-11", 3.25), ("2024-11-28", 3.0), ("2025-02-25", 2.75),
           ("2025-05-29", 2.5)]
US_FF = [("2000-01-01", 0.4), ("2017-01-01", 0.65), ("2018-01-01", 1.4), ("2019-01-01", 2.4),
         ("2019-09-01", 1.9), ("2020-04-01", 0.05), ("2022-04-01", 0.33), ("2022-07-01", 1.68),
         ("2022-10-01", 3.08), ("2023-02-01", 4.57), ("2023-08-01", 5.33), ("2024-10-01", 4.83),
         ("2025-01-01", 4.33), ("2025-10-01", 4.09), ("2025-12-01", 3.64)]


def _walk(rng, n, start, vol, lo, hi, pull=0.01, mean=None):
    mean = start if mean is None else mean
    v, out = start, []
    for _ in range(n):
        v += rng.gauss(0, vol) + (mean - v) * pull
        v = min(max(v, lo), hi)
        out.append(v)
    return out


def generate(today: date | None = None) -> dict[str, Series]:
    today = today or date.today()
    rng = random.Random(42)
    start = START
    days = list(_weekdays(start, today))
    cur_ym = today.strftime("%Y-%m")
    last_ym = shift_month(cur_ym, -2)  # 월 지표는 보통 1~2달 늦게 발표
    raw: dict[str, Series] = {}

    raw["kr_base_rate"] = [(d.isoformat(), _step(KR_BASE, d.isoformat())) for d in days]
    raw["kr_usdkrw"] = list(zip((d.isoformat() for d in days),
                                (round(v, 1) for v in _walk(rng, len(days), 1150, 6, 1050, 1480, 0.002, 1300))))
    raw["kr_ktb10"] = list(zip((d.isoformat() for d in days),
                               (round(v, 3) for v in _walk(rng, len(days), 2.3, 0.03, 1.3, 4.6, 0.003, 2.9))))
    raw["us_ust10"] = list(zip((d.isoformat() for d in days),
                               (round(v, 2) for v in _walk(rng, len(days), 2.4, 0.04, 0.6, 5.0, 0.002, 3.4))))

    months = list(_months(start.strftime("%Y-%m"), last_ym))
    raw["kr_fx_reserves"] = [(f"{m}-01", round(v, 1)) for m, v in
                             zip(months, _walk(rng, len(months), 3850, 25, 3700, 4400, 0.02, 4150))]
    raw["kr_base_rate_long"] = [(d.isoformat(), _step(KR_BASE, d.isoformat()))
                                for d in _weekdays(GROWTH_START, today)]
    base_m = {}
    for d, v in raw["kr_base_rate_long"]:
        base_m.setdefault(d[:7], v)
    raw["kr_mortgage"] = [(f"{m}-01", round(base_m.get(m, 2.5) + 1.6 + rng.gauss(0, 0.15), 2))
                          for m in _months("2001-09", last_ym)]
    raw["kr_mortgage_fixed"] = [(d, round(v + 0.1, 2)) for d, v in raw["kr_mortgage"] if d >= "2013-01-01"]
    raw["us_fed_upper"] = [(d.isoformat(), _step(US_FF, d.isoformat()) + 0.25) for d in days]
    raw["us_fed_lower"] = [(d.isoformat(), _step(US_FF, d.isoformat())) for d in days]

    def money(first_ym, end_ym, lvl0, growth, wiggle):
        sa, nsa = [], []
        lvl = lvl0
        for i, m in enumerate(_months(first_ym, end_ym)):
            g = growth + wiggle * math.sin(i / 30) + rng.gauss(0, 0.002)
            lvl *= 1 + g / 12
            season = 1 + 0.012 * math.sin(int(m[5:7]) / 12 * 2 * math.pi)
            sa.append((f"{m}-01", round(lvl, 1)))
            nsa.append((f"{m}-01", round(lvl * season, 1)))
        return sa, nsa

    raw["m1_sa"], raw["m1_nsa"] = money("2003-10", last_ym, 290_000, 0.075, 0.05)
    raw["us_m1_sa"], raw["us_m1_nsa"] = money("1960-01", last_ym, 140, 0.06, 0.04)
    raw["us_m2_sa"], raw["us_m2_nsa"] = money("1960-01", last_ym, 300, 0.07, 0.03)
    raw["us_cpi_sa"], _ = money("1960-01", last_ym, 30, 0.035, 0.02)
    raw["us_core_cpi_sa"], _ = money("1960-01", last_ym, 30, 0.03, 0.01)
    raw["us_pce"], _ = money("1960-01", last_ym, 18, 0.03, 0.02)
    raw["us_core_pce"], _ = money("1960-01", last_ym, 18, 0.028, 0.01)
    raw["m2_sa_new"], raw["m2_nsa_new"] = money("2003-10", last_ym, 900_000, 0.068, 0.025)
    # 구 M2 = 신 M2 + 수익증권(시간이 갈수록 비중 증가)
    for k in ("sa", "nsa"):
        raw[f"m2_{k}_old"] = [(d, round(v * (1.03 + 0.07 * i / len(raw[f"m2_{k}_new"])), 1))
                              for i, (d, v) in enumerate(raw[f"m2_{k}_new"])]
    # 과거 통계(1986.01~2004.09)
    _, raw["m2_nsa_hist"] = money("1986-01", "2004-09", 75_000, 0.13, 0.04)
    raw["m1_nsa_hist"] = [(d, round(v * (0.30 + 0.04 * math.sin(i / 25)), 1))
                          for i, (d, v) in enumerate(raw["m2_nsa_hist"])]
    fx_months = list(_months("1986-01", last_ym))
    close_months = list(_months("1990-03", last_ym))
    raw["kr_usdkrw_m_long"] = [(f"{m}-01", round(v, 2)) for m, v in
                               zip(close_months, _walk(rng, len(close_months), 700, 18, 680, 1700, 0.01, 1150))]
    raw["kr_fx_reserves_long"] = [(f"{m}-01", round(30 + 4300 * (i / len(fx_months)) ** 1.6, 1))
                                  for i, m in enumerate(fx_months)]
    # KB 서울 아파트 매매가격지수(2026.01=100)
    lvl, apt = 14.0, []
    for i, m in enumerate(_months("1986-01", shift_month(cur_ym, -1))):
        lvl *= 1 + (0.055 + 0.08 * math.sin(i / 40)) / 12 + rng.gauss(0, 0.003)
        apt.append((f"{m}-01", lvl))
    k = 100 / dict(apt).get(f"{today.year}-01-01", apt[-1][1])
    raw["kr_house_seoul_apt"] = [(d, round(v * k, 2)) for d, v in apt]
    # 국고채 10년 월평균(2000.10~): 장기채금리 (부동산 멀티차트)
    ktb_m = list(_months("2000-10", last_ym))
    raw["kr_ktb10_m"] = [(f"{m}-01", round(v, 3)) for m, v in
                         zip(ktb_m, _walk(rng, len(ktb_m), 8.0, 0.15, 1.3, 9.0, 0.02, 3.5))]

    # 전세자금대출 금리(2015.01~): 부동산 전월세전환율 차트
    jl_m = list(_months("2015-01", last_ym))
    raw["kr_jeonse_loan"] = [(f"{m}-01", round(v, 2)) for m, v in
                             zip(jl_m, _walk(rng, len(jl_m), 3.5, 0.08, 2.3, 6.0, 0.02, 3.8))]

    # 대출행태서베이: START ~ 이번 분기(전망)
    quarters = []
    y, q = START.year, (START.month - 1) // 3 + 1
    while (y, q) <= (today.year, (today.month - 1) // 3 + 1):
        quarters.append(f"{y}-{(q - 1) * 3 + 1:02d}-01")
        q += 1
        if q > 4:
            y, q = y + 1, 1
    unsold_months = list(_months("2007-01", shift_month(cur_ym, -2)))
    for key in RAW:
        if key.startswith("unsold_"):
            raw[key] = [(f"{m}-01", round(v)) for m, v in
                        zip(unsold_months, _walk(rng, len(unsold_months), 3000, 300, 0, 20000, 0.03, 3000))]
        if key.startswith("kr_dd_"):
            raw[key] = [(d, round(v, 1)) for d, v in zip(quarters, _walk(rng, len(quarters), 2, 2, -15, 15, 0.1, 2))]
        if key.startswith("svy_"):
            base = {"attitude": 0, "risk": 15, "demand": 15}[key.split("_")[1]]
            raw[key] = [(d, round(v)) for d, v in
                        zip(quarters, _walk(rng, len(quarters), base, 7, -50, 50, 0.15, base))]
    # 국제유가 월평균(달러/배럴): 다른 샘플 값이 바뀌지 않게 따로 난수를 쓴다
    orng = random.Random(7)
    wti_m, brent_m = list(_months("2000-08", cur_ym)), list(_months("2007-07", cur_ym))
    raw["oil_wti"] = [(f"{m}-01", round(v, 2)) for m, v in
                      zip(wti_m, _walk(orng, len(wti_m), 30, 3, 15, 140, 0.02, 70))]
    wti = dict(raw["oil_wti"])
    raw["oil_brent"] = [(f"{m}-01", round(wti[f"{m}-01"] + 3 + orng.gauss(0, 1), 2)) for m in brent_m]
    # 미국 실업률(월, 1948~)·신규 실업수당청구(주간 토요일, 1967~)
    urng = random.Random(11)
    un_m = list(_months("1948-01", last_ym))
    raw["us_unrate"] = [(f"{m}-01", round(v, 1)) for m, v in
                        zip(un_m, _walk(urng, len(un_m), 4.0, 0.15, 2.5, 11.0, 0.03, 5.5))]
    sat = date(1967, 1, 7)
    weeks = []
    while sat <= today:
        weeks.append(sat.isoformat())
        sat += timedelta(days=7)
    # 금속·선행지수·실질금리: 유가 모양을 크기만 바꿔 쓴다 (샘플)
    for sid, a, b in (("gold", 20, 300), ("silver", .3, 2), ("copper", 80, 1500), ("us_cli", .03, 97), ("us_real10", .02, -.5)):
        raw[sid] = [(d, round(v * a + b, 2)) for d, v in raw["oil_wti"]]
    raw["us_icsa"] = [(w, round(v, -3)) for w, v in
                      zip(weeks, _walk(urng, len(weeks), 250_000, 8_000, 150_000, 700_000, 0.02, 330_000))]
    # 경제성장률·물가·미국 기준금리 장기 (2000~): 다른 샘플 값이 바뀌지 않게 따로 난수를 쓴다
    grng = random.Random(23)
    gdp_q = [f"{m}-01" for m in _months("2000-01", shift_month(cur_ym, -3)) if int(m[5:7]) % 3 == 1]
    raw["kr_gdp_yoy"] = [(d, round(v, 1)) for d, v in zip(gdp_q, _walk(grng, len(gdp_q), 4.5, 0.8, -3, 9, 0.1, 3))]
    cpi_m = list(_months("1999-01", last_ym))
    lvl, cpi = 60.0, []
    for m in cpi_m:
        lvl *= 1 + (0.0022 + grng.gauss(0, 0.002))
        cpi.append((f"{m}-01", round(lvl, 3)))
    raw["kr_cpi"] = cpi
    raw["us_fed_target_old"] = [(d.isoformat(), _step(US_FF, d.isoformat()) + 0.25)
                                for d in _weekdays(GROWTH_START, date(2008, 12, 15))]
    raw["us_fed_upper_long"] = [(d.isoformat(), _step(US_FF, d.isoformat()) + 0.25)
                                for d in _weekdays(date(2008, 12, 16), today)]
    return raw
