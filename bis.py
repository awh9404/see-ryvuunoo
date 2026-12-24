"""국제결제은행(BIS): 한국 신용갭(민간신용/GDP 비율이 장기 추세보다 얼마나 높은지), 분기.

민간신용 = 가계 + 기업(금융회사 제외), 모든 곳에서 빌린 돈. 신용갭 = 실제 비율 − 추세(한쪽 HP 필터), 단위 %p.
- 키 필요 없음. 조회용 API(stats.bis.org)는 2026-12-24에 503으로 멈춰 있어서, 매일 새로 올라오는 전체 파일(255KB)을 읽는다.
- 발표: 3·6·9월 중순과 12월 초, 두 분기 전 자료(2026년 2분기 → 2026-12-07). 새 자료가 나오면 과거 값도 조금 바뀔 수 있어 매번 전체를 받는다.
- 이용 조건: 출처(BIS)를 적고, 번역이 BIS 공식 번역이 아니라고 적으면 자유롭게 쓸 수 있다 (bis.org/terms_statistics.htm).
"""
from __future__ import annotations

import csv
import io
import time
import urllib.request
import zipfile

from sources import NET_TRIES, UA, SourceError, net_reason

URL = "https://data.bis.org/static/bulk/WS_CREDIT_GAP_csv_flat.zip"
# 한국 / 민간 비금융 / 모든 대출자 / C = 갭(실제 − 추세)
PICK = {"BORROWERS_CTY": "KR", "TC_BORROWERS": "P", "TC_LENDERS": "A", "CG_DTYPE": "C"}


def parse(body: bytes) -> list[tuple[str, float]]:
    """전체 파일(zip) → [('YYYY-MM-01'(분기 첫 달), 신용갭)]. 칸 이름·값은 'KR: Korea'처럼 코드가 앞에 온다."""
    out: dict[str, float] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z, z.open(z.namelist()[0]) as f:
            rows = csv.reader(io.TextIOWrapper(f, "utf-8-sig"))
            col = {h.split(":")[0]: i for i, h in enumerate(next(rows))}
            pick = [(col[k], v) for k, v in PICK.items()]
            t, o = col["TIME_PERIOD"], col["OBS_VALUE"]
            for r in rows:
                if all(r[i].split(":")[0] == v for i, v in pick) and r[o] not in ("", "NaN"):
                    y, q = r[t].split("-Q")
                    out[f"{y}-{int(q) * 3 - 2:02d}-01"] = round(float(r[o]), 4)
    except (zipfile.BadZipFile, KeyError, IndexError, ValueError, StopIteration) as e:
        raise SourceError(f"BIS 파일을 읽지 못함(모양이 바뀌었을 수 있음): {type(e).__name__}") from None
    return sorted(out.items())


def _get() -> bytes:
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    for i in range(NET_TRIES):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 — 접속 실패는 잠깐 쉬었다가 다시
            if i == NET_TRIES - 1:
                raise SourceError(f"BIS 접속 실패({NET_TRIES}번 시도): {net_reason(e)}") from None
            time.sleep(5 * (i + 1))


def fetch_gap() -> list[tuple[str, float]]:
    out = parse(_get())
    if len(out) < 200:
        raise SourceError(f"BIS 신용갭을 제대로 읽지 못함({len(out)}개)")
    return out
