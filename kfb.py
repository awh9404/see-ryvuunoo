"""은행연합회 소비자포털: 코픽스(COFIX, 신규취급액 기준), 매달.

공식 오픈API가 없어서 소비자포털의 공시 표(cofix.php, 연도별 페이지)를 읽는다 (키 필요 없음).
- 표의 줄: 공시일 / 대상월 / 신규취급액기준 / 잔액기준 / 신 잔액기준. 신규취급액기준만 쓴다.
- 날짜는 대상월(예: 2026/11 → 2026-11-01). 공시는 다음 달 15일쯤.
- 2010년 1월(대상월)부터 있다. 페이지 연도는 공시일 기준.
"""
from __future__ import annotations

import re
import time
import urllib.request
from datetime import date

from sources import NET_TRIES, SourceError, net_reason

URL = "https://portal.kfb.or.kr/fingoods/cofix.php?BasicYear={year}"
FIRST_YEAR = 2010
_ROW = re.compile(r"<td>\s*\d{4}/\d{2}/\d{2}\s*</td>\s*<td>\s*(\d{4})/(\d{2})\s*</td>\s*<td>\s*([\d.]+)\s*</td>")


def parse(html: str) -> dict[str, float]:
    """공시 표 → {'YYYY-MM-01'(대상월): 신규취급액기준 COFIX}."""
    return {f"{y}-{m}-01": float(v) for y, m, v in _ROW.findall(html)}


def _get(year: int) -> str:
    req = urllib.request.Request(URL.format(year=year), headers={"User-Agent": "Mozilla/5.0"})
    for i in range(NET_TRIES):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("cp949", "replace")
        except Exception as e:  # noqa: BLE001 — 접속 실패는 잠깐 쉬었다가 다시
            if i == NET_TRIES - 1:
                raise SourceError(f"은행연합회 접속 실패({NET_TRIES}번 시도): {net_reason(e)}") from None
            time.sleep(5 * (i + 1))


def fetch_cofix(today: date) -> list[tuple[str, float]]:
    out: dict[str, float] = {}
    for year in range(FIRST_YEAR, today.year + 1):
        out.update(parse(_get(year)))
    if len(out) < 100:
        raise SourceError(f"코픽스 표를 제대로 읽지 못함({len(out)}개, 페이지 모양이 바뀌었을 수 있음)")
    return sorted(out.items())
