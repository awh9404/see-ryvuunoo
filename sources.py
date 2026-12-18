"""한국은행 ECOS / 미국 FRED / 야후 파이낸스(유가) 호출."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

from calc import Series

TIMEOUT = 30          # 연결·한 번 읽기 제한(초)
REQUEST_DEADLINE = 60  # 요청 하나 전체 제한(초): 서버가 응답을 아주 느리게 흘려보내도 여기서 끊는다
UA = "econ-dashboard/1.0 (personal use)"


class SourceError(Exception):
    pass


def net_reason(e: Exception) -> str:
    """접속 오류의 실제 이유 (예: 'URLError: timed out'). 'URLError'만 나오면 뭐가 문제였는지 알 수 없어서."""
    detail = getattr(e, "reason", None) or str(e)
    return f"{type(e).__name__}: {str(detail)[:120]}" if detail else type(e).__name__


NET_TRIES = 3   # 한국 사이트는 GitHub(미국) 서버에서 가끔 접속이 끊기므로 몇 번 다시 시도


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        deadline = time.monotonic() + REQUEST_DEADLINE
        chunks = []
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            while chunk := r.read(65536):
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    raise SourceError(f"응답이 너무 느림({REQUEST_DEADLINE}초 초과)")
        return json.loads(b"".join(chunks).decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body).get("error_message", body)
        except ValueError:
            msg = body
        raise SourceError(f"HTTP {e.code}: {msg[:200]}") from None
    except urllib.error.URLError as e:
        raise SourceError(f"접속 실패: {e.reason}") from None
    except TimeoutError:
        raise SourceError("응답 시간 초과") from None


# ── ECOS ────────────────────────────────────────────────────────────
ECOS_BASE = "https://ecos.bok.or.kr/api"
ECOS_PAGE = 10_000


def _ecos_period(freq: str, d: date) -> str:
    if freq == "D":
        return d.strftime("%Y%m%d")
    if freq == "M":
        return d.strftime("%Y%m")
    if freq == "Q":
        return f"{d.year}Q{(d.month - 1) // 3 + 1}"
    raise ValueError(freq)


def _ecos_date(freq: str, t: str) -> str:
    if freq == "D":
        return f"{t[:4]}-{t[4:6]}-{t[6:8]}"
    if freq == "M":
        return f"{t[:4]}-{t[4:6]}-01"
    if freq == "Q":
        q = int(t[5])
        return f"{t[:4]}-{(q - 1) * 3 + 1:02d}-01"
    raise ValueError(freq)


def _ecos_rows(key: str, stat: str, freq: str, item: str, start: date, end: date) -> list[dict]:
    out: list[dict] = []
    s = 1
    while True:
        parts = ["StatisticSearch", key, "json", "kr", s, s + ECOS_PAGE - 1, stat, freq,
                 _ecos_period(freq, start), _ecos_period(freq, end), *item.split("/")]
        url = ECOS_BASE + "/" + "/".join(urllib.parse.quote(str(p), safe="") for p in parts)
        data = _get_json(url)
        if "StatisticSearch" not in data:
            res = data.get("RESULT", {})
            if res.get("CODE") == "INFO-200":  # 데이터 없음
                break
            raise SourceError(f"ECOS {res.get('CODE')}: {res.get('MESSAGE', '')[:200]}")
        body = data["StatisticSearch"]
        out += body["row"]
        if s + ECOS_PAGE - 1 >= body["list_total_count"]:
            break
        s += ECOS_PAGE
    return out


def _ecos_value(r: dict) -> float | None:
    v = (r.get("DATA_VALUE") or "").replace(",", "").strip()
    return float(v) if v and v not in ("-", ".") else None


def fetch_ecos(key: str, stat: str, freq: str, item: str, start: date, end: date) -> Series:
    return sorted((_ecos_date(freq, r["TIME"]), v) for r in _ecos_rows(key, stat, freq, item, start, end)
                  if (v := _ecos_value(r)) is not None)


def fetch_ecos_regions(key: str, stat: str, freq: str, item: str, start: date, end: date) -> dict[str, Series]:
    """두 번째 분류가 지역인 통계표를 한 번에: {'서울': [(날짜, 값), ...], ...}"""
    out: dict[str, Series] = {}
    for r in _ecos_rows(key, stat, freq, item, start, end):
        if (v := _ecos_value(r)) is not None:
            out.setdefault((r.get("ITEM_NAME2") or "").strip(), []).append((_ecos_date(freq, r["TIME"]), v))
    return {k: sorted(v) for k, v in out.items()}


# ── FRED ────────────────────────────────────────────────────────────
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


def fetch_fred(key: str, series_id: str, start: date) -> Series:
    q = urllib.parse.urlencode({
        "series_id": series_id, "api_key": key, "file_type": "json",
        "observation_start": start.isoformat(),
    })
    data = _get_json(f"{FRED_URL}?{q}")
    out: Series = []
    for o in data.get("observations", []):
        if o["value"] not in (".", ""):
            out.append((o["date"], float(o["value"])))
    return out


# ── 야후 파이낸스 (국제유가 선물, 키 필요 없음) ──────────────────────
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"


def fetch_yahoo_monthly(symbol: str, start: date, end: date) -> Series:
    """일별 종가를 받아 달마다 평균 → [(YYYY-MM-01, 월평균)]. 이번 달은 지금까지의 평균."""
    p1 = int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp())
    p2 = int(datetime(end.year, end.month, end.day, tzinfo=timezone.utc).timestamp()) + 86400
    q = urllib.parse.urlencode({"period1": p1, "period2": p2, "interval": "1d"})
    data = _get_json(f"{YAHOO_URL}{urllib.parse.quote(symbol)}?{q}")
    res = (data.get("chart") or {}).get("result") or []
    if not res:
        err = (data.get("chart") or {}).get("error") or {}
        raise SourceError(f"야후 {err.get('code', '')}: {str(err.get('description', '결과 없음'))[:200]}")
    r = res[0]
    off = timedelta(seconds=r.get("meta", {}).get("gmtoffset") or 0)   # 거래소(뉴욕) 날짜 기준
    closes = ((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    months: dict[str, list[float]] = {}
    for t, v in zip(r.get("timestamp") or [], closes):
        if v is None:
            continue
        d = datetime.fromtimestamp(t, timezone.utc) + off
        months.setdefault(d.strftime("%Y-%m-01"), []).append(v)
    return [(m, round(sum(vs) / len(vs), 4)) for m, vs in sorted(months.items())]
