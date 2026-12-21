"""시계열 계산 도우미. 시계열은 [(날짜 'YYYY-MM-DD', 값), ...] 형식의 리스트(날짜 오름차순)."""
from __future__ import annotations

import calendar
from datetime import date

Series = list[tuple[str, float]]


def month_key(d: str) -> str:
    return d[:7]


def shift_month(ym: str, months: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    total = y * 12 + (m - 1) + months
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _by_month(s: Series) -> dict[str, float]:
    return {month_key(d): v for d, v in s}


def pct_change_months(s: Series, months: int) -> Series:
    """n개월 전 대비 증감률(%). 월별 시계열 전용."""
    idx = _by_month(s)
    out: Series = []
    for d, v in s:
        prev = idx.get(shift_month(month_key(d), -months))
        if prev:
            out.append((d, round((v / prev - 1) * 100, 4)))
    return out


def yoy(s: Series) -> Series:
    return pct_change_months(s, 12)


def mom(s: Series) -> Series:
    return pct_change_months(s, 1)


def ratio_pct(a: Series, b: Series) -> Series:
    """a / b * 100 (같은 달끼리)."""
    bi = _by_month(b)
    return [(d, round(v / bi[month_key(d)] * 100, 4)) for d, v in a if bi.get(month_key(d))]


def diff(a: Series, b: Series) -> Series:
    """a - b (같은 달끼리)."""
    bi = _by_month(b)
    return [(d, round(v - bi[month_key(d)], 4)) for d, v in a if month_key(d) in bi]


def monthly_mean(daily: Series) -> Series:
    """일별 값 → 달마다 있는 값들의 단순 평균 (그 달 1일 날짜로)."""
    acc: dict[str, list[float]] = {}
    for d, v in daily:
        acc.setdefault(month_key(d), []).append(v)
    return [(f"{m}-01", round(sum(vs) / len(vs), 4)) for m, vs in sorted(acc.items())]


def monthly_average_step(daily: Series) -> Series:
    """일별(변경일만 있어도 됨) 계단형 시계열 → 달력일 가중 월평균.

    각 날짜의 값은 그 날짜 이전 마지막 관측값을 사용한다. 첫 관측 달은 관측일부터만 평균.
    마지막 달은 마지막 관측일까지만 평균한다.
    """
    if not daily:
        return []
    out: Series = []
    first = date.fromisoformat(daily[0][0])
    last = date.fromisoformat(daily[-1][0])
    i = 0
    cur = None
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        days = calendar.monthrange(y, m)[1]
        total, n = 0.0, 0
        for day in range(1, days + 1):
            dt = date(y, m, day)
            if dt > last:
                break
            while i < len(daily) and date.fromisoformat(daily[i][0]) <= dt:
                cur = daily[i][1]
                i += 1
            if cur is not None:
                total += cur
                n += 1
        if n:
            out.append((f"{y:04d}-{m:02d}-01", round(total / n, 4)))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def scale(s: Series, factor: float) -> Series:
    return [(d, round(v * factor, 4)) for d, v in s]
