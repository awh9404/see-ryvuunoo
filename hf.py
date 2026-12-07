"""한국주택금융공사 주택금융통계시스템(houstat.hf.go.kr): 주택구입부담지수(K-HAI), 분기.

공식 오픈API가 없어서, 통계 사이트 화면이 쓰는 자료 주소(themeStatPage.do)를 그대로 부른다 (키 필요 없음).
- 통계표 T186503126543136 '지역별 주택구입부담지수', 원자료(OD)만
- 전국 + 17개 시·도, 2004년 1분기~ (세종 2020년 4분기~)

결과 키는 KB 부동산 탭의 시·도 이름(예: '서울특별시'). 값은 분기 마지막 달에 둔다 (2026년 2분기 → 2026.06).
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from sources import NET_TRIES, SourceError, net_reason

URL = "https://houstat.hf.go.kr/research/portal/theme/themeStatPage.do"
STATBL = "T186503126543136"
ITEMS = [f"100{i:02d}" for i in range(1, 19)]   # 10001 전국 ~ 10018 세종
NAMES = {"전국": "전국", "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시",
         "광주": "광주광역시", "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도",
         "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도", "전남": "전라남도",
         "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도"}


def _post(params: list) -> dict:
    req = urllib.request.Request(URL, data=urllib.parse.urlencode(params).encode(), headers={
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest", "User-Agent": "Mozilla/5.0"})
    for i in range(NET_TRIES):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001 — 접속 실패는 잠깐 쉬었다가 다시
            if i == NET_TRIES - 1:
                raise SourceError(f"주택금융통계 접속 실패({NET_TRIES}번 시도): {net_reason(e)}") from None
            time.sleep(5 * (i + 1))


def parse(rows: list) -> dict:
    """CHART_DATA 행들 → {'서울특별시': [시작월번호, [값...]]} (월번호: 1986.01=0, 분기 사이 달은 None)."""
    out: dict[str, dict[int, float]] = {}
    for r in rows:
        if r.get("DTADVS_CD") != "OD":   # 전기대비증감률(PR) 등은 뺀다
            continue
        name = NAMES.get(str(r.get("ITM_ITM_NM", "")).strip())
        prd = str(r.get("WRTTIME_IDTFR_ID", ""))   # '202602' = 2026년 2분기
        try:
            v = float(str(r.get("DTA_VAL")).replace(",", ""))
        except ValueError:
            continue
        if not name or len(prd) != 6:
            continue
        y, q = int(prd[:4]), int(prd[4:])
        out.setdefault(name, {})[(y - 1986) * 12 + q * 3 - 1] = v
    return {k: [min(d), [d.get(m) for m in range(min(d), max(d) + 1)]] for k, d in out.items() if d}


def fetch_khai(today_year: int) -> dict:
    params = [("statblId", STATBL), ("dtadvsVal", "OD"), ("indexCall", "Y")] + \
        [("chkItms", i) for i in ITEMS] + \
        [("wrttimeType", "B"), ("dtacycleCd", "QY"), ("wrttimeStartYear", "2000"),
         ("wrttimeEndYear", str(today_year)), ("wrttimeStartQt", "01"), ("wrttimeEndQt", "04"),
         ("wrttimeOrder", "A"), ("isSumavgYn", "true")]
    res = _post(params)
    data = parse(((res or {}).get("data") or {}).get("CHART_DATA") or [])
    if "서울특별시" not in data:
        raise SourceError("주택구입부담지수: 자료가 비어 있음")
    return data
