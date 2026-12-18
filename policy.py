"""새로 나온 부동산 대출·세금·규제지역 정부 발표 (정책브리핑 보도자료 목록, 키 필요 없음).

'부동산 정책' 탭의 '새로 나온 정부 발표'에 쓴다. 정책 설명과 규제 요약은 static/policy.json에 따로 있다.
공급·분양·청약만 다룬 발표는 뺀다 (사용자 요청).
"""
from __future__ import annotations

import html
import re
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta

from sources import NET_TRIES, TIMEOUT, UA, SourceError, net_reason

LIST_URL = "https://www.korea.kr/briefing/pressReleaseList.do"
VIEW_URL = "https://www.korea.kr/briefing/pressReleaseView.do?newsId="
KEEP_DAYS = 60
OVERLAP_DAYS = 7     # 이미 받아 둔 목록이 있으면 마지막 발표 며칠 전부터만 다시 본다
MAX_PAGES = 8
# 깃허브(미국) 서버에서 정책브리핑이 느릴 때 사이트 작업 전체(25분 제한)가 멈추지 않게:
# 한 번 요청은 20초까지, 2번만 시도하고, 모두 합쳐 2분이 넘으면 그때까지 받은 것만 쓴다
REQ_TIMEOUT = 20
REQ_TRIES = 2
BUDGET = 120
# 부처 번호(정책브리핑) → 찾을 말. 검색은 본문까지 넓게 걸리므로 제목으로 한 번 더 거른다
DEPTS = {
    "A00006": ("토지거래허가", "규제지역", "주택시장", "부동산", "공시가격"),      # 국토교통부
    "C00003": ("가계부채", "가계대출", "주택담보대출", "전세대출"),              # 금융위원회
    "A00041": ("부동산", "양도소득세", "종합부동산세", "세제개편"),              # 재정경제부
    "B00004": ("종합부동산세", "양도소득세", "부동산"),                        # 국세청
    "A00031": ("취득세", "재산세", "지방세제"),                              # 행정안전부
}
_YES = re.compile(r"토지거래허가|규제지역|조정대상지역|투기과열|투기지역|주담대|주택담보대출|가계부채|가계대출|전세대출|보금자리론|디딤돌|DSR|LTV"
                  r"|종부세|종합부동산세|양도세|양도소득세|취득세|재산세|세제개편|지방세제|공시가격|주택시장|부동산\s*(시장|대책|세제|정책|관계장관|금융|거래|감독)")
_NO = re.compile(r"공급|분양|청약|착공|상장주식|가상자산|체납")
_NEVER = re.compile(r"포럼|세미나|공모전")
_STRONG = re.compile(r"토지거래허가|규제지역|조정대상지역|투기과열|대출|가계부채|DSR|LTV|종부세|종합부동산세|양도세|양도소득세|취득세|대책")


def wanted(title: str) -> bool:
    """대출·세금·규제지역 발표만. 공급·분양·청약 이야기만 있는 제목은 뺀다."""
    return bool(_YES.search(title)) and not _NEVER.search(title) and not (_NO.search(title) and not _STRONG.search(title))


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def parse(page: str) -> list[dict]:
    out = []
    for m in re.finditer(r'pressReleaseView\.do\?newsId=(\d+)[^>]*>(.*?)</li>', page, re.S):
        t = re.search(r"<strong[^>]*>(.*?)</strong>", m[2], re.S)
        d = re.search(r"(20\d\d)[.-](\d\d)[.-](\d\d)\s+(\S+)\s*$", _text(re.sub(r"<[^>]+>", " ", m[2])))
        if t and d:
            out.append({"id": m[1], "date": f"{d[1]}-{d[2]}-{d[3]}", "dept": d[4], "title": _text(t[1])})
    return out


def _get(url: str, tries: int = NET_TRIES, timeout: float = TIMEOUT) -> str:
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except OSError as e:
            if i == tries - 1:
                raise SourceError(f"정책브리핑 접속 실패: {net_reason(e)}") from None
            time.sleep(2 * (i + 1))
    raise SourceError("정책브리핑 접속 실패")


def fetch_news(today: date, prev: list[dict] | None = None, budget: float = BUDGET) -> list[dict]:
    """[{id, date, dept, title}, ...] 최신순, 최근 60일. budget초가 넘으면 그때까지 받은 것 + 이전 목록만 쓴다."""
    t0 = time.monotonic()
    first = (today - timedelta(days=KEEP_DAYS)).isoformat()
    found = {x["id"]: x for x in prev or []}
    start = first
    if found:
        last = date.fromisoformat(max(x["date"] for x in found.values()))
        start = max(first, (last - timedelta(days=OVERLAP_DAYS)).isoformat())
    seen = 0
    jobs = [(dept, word) for dept, words in DEPTS.items() for word in words]
    for dept, word in jobs:
        if time.monotonic() - t0 > budget:
            break
        for page in range(1, MAX_PAGES + 1):
            if time.monotonic() - t0 > budget:
                break
            q = urllib.parse.urlencode({"repCodeType": "", "repCode": dept, "startDate": start, "endDate": today.isoformat(),
                                        "srchWord": word, "pageIndex": page})
            rows = parse(_get(f"{LIST_URL}?{q}", REQ_TRIES, REQ_TIMEOUT))
            seen += len(rows)
            # 결과가 끝나면 상관없는 목록을 보여 주므로 날짜가 맞는 것만 쓴다
            rows = [x for x in rows if start <= x["date"] <= today.isoformat()]
            found.update({x["id"]: x for x in rows if wanted(x["title"])})
            if len(rows) < 10:
                break
    if not seen:   # 화면 모양이 바뀌었거나 시간 안에 하나도 못 읽으면 실패로 쳐서 이전 목록을 지킨다
        raise SourceError("정책브리핑 목록을 읽지 못함(화면 모양이 바뀌었거나 너무 느림)")
    keep = [x for x in found.values() if x["date"] >= first and wanted(x["title"])]
    return sorted(keep, key=lambda x: (x["date"], x["id"]), reverse=True)
