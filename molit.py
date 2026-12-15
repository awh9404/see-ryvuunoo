"""국토교통부 실거래가 공개 자료(공공데이터포털)로 아파트 매매·전세·월세 거래량(계약월 기준)을 센다.

- 매매: 국토교통부_아파트 매매 실거래가 자료 (2006.01~), 계약 해제(cdealType 표시)된 거래는 뺀다
- 전월세: 국토교통부_아파트 전월세 실거래가 자료 (2011.01~), 월세 0원 = 전세, 그 외 = 월세.
  다른 거래량 사이트(손품왕 등)와 비슷하게 맞추려고 (사용자 선택, 2026-12-03)
    · 같은 단지·같은 층·같은 계약일의 전세(또는 월세)는 한 건으로 친다 (중복 신고로 보고)
    · 보증금 500만 원 미만 월세는 뺀다
  → 대구 2026.10·부산 2026.11에서 그 사이트와 차이 1% 안팎 (정확한 규칙은 공개되어 있지 않음)

API는 '시·군·구 하나 × 한 달'씩만 주고 하루 호출 수가 정해져 있어서,
  1) 최근 3개월은 24시간마다 다시 받고 (늦게 신고된 계약 반영)
  2) 과거는 최근 달부터 거꾸로, 전국을 고르게 조금씩 채운다 (받은 만큼 저장, 다음에 이어서).
코드 목록: data/lawd_sgg.csv (행정표준코드관리시스템 법정동코드, 2026 개편 반영된 현재 코드.
국토부가 과거 거래도 새 코드로 옮겨 두어서 현재 코드만으로 과거까지 받을 수 있음)
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import defusedxml.ElementTree as SafeET  # 외부 응답 XML을 안전하게 읽기

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "molit.json"
CODES = ROOT / "data" / "lawd_sgg.csv"
URL = "https://apis.data.go.kr/1613000/{svc}/get{svc}"
SERVICES = {  # 이름: (서비스, 시작 연월, config 키)
    "trade": ("RTMSDataSvcAptTrade", "200601", "datagokr_trade_key"),
    "rent": ("RTMSDataSvcAptRent", "201101", "datagokr_rent_key"),
}
RECENT_MONTHS = 3
RECENT_HOURS = 24        # 최근 3개월을 다시 받는 간격 (하루 한 번: 아낀 호출은 과거 채우기에)
# GitHub Actions(molit.yml)가 1시간마다 받아 두는 곳. 내 PC 서버는 여기서 복사만 해 온다 (호출 한도를 같이 쓰지 않게)
STATE_URL = "https://raw.githubusercontent.com/awh9404/see-ryvuunoo/molit-data/molit_state.json"
VERSION = 2   # 2: 전월세 중복·소액 보증금 월세 제외 규칙
MIN_WOLSE_DEPOSIT = 500   # 만 원. 이보다 보증금이 적은 월세는 세지 않는다
GWANGJU_GU = {"동구", "서구", "남구", "북구", "광산구"}
_lock = threading.Lock()


RATE_PER_SEC = 5          # 초당 요청 수 (넘으면 공공데이터포털이 429로 잠깐 막는다)
_rate_lock = threading.Lock()
_next_slot = [0.0]


def _throttle():
    """모든 스레드를 합쳐 초당 RATE_PER_SEC 번만 요청하게 줄 세운다."""
    with _rate_lock:
        now = time.time()
        wait = _next_slot[0] - now
        _next_slot[0] = max(now, _next_slot[0]) + 1 / RATE_PER_SEC
    if wait > 0:
        time.sleep(wait)


LIMIT_WORDS = (b"LIMITED_NUMBER_OF_SERVICE_REQUESTS", b"SERVICE_KEY_IS_NOT_REGISTERED", b"SERVICE_ACCESS_DENIED")
FAIL_STREAK = 30          # 받기가 이만큼 연달아 실패하면(서버 점검·먹통) 이번 실행은 그만 — 헛돌지 않게


def _open(url: str) -> bytes:
    """429(너무 잦은 요청)이면 쉬었다가 다시 (최대 5번).
    하루 한도 초과도 429로 오므로 본문을 보고 바로 멈춘다 (예전엔 기다렸다 다시 부르며 80초씩 헛돌았다)."""
    import urllib.error
    for i in range(5):
        _throttle()
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
            except Exception:  # noqa: BLE001
                body = b""
            if any(w in body for w in LIMIT_WORDS):
                raise LimitReached("하루 호출 한도 초과") from None
            if e.code != 429:
                raise
            time.sleep(5 * (i + 1))
    raise LimitReached("429 요청이 너무 잦음 (잠시 후 다시)")


class LimitReached(Exception):
    """하루 호출 한도 초과 등으로 이번 실행에서 더 부르면 안 될 때."""


# ── 코드 → 화면 지역 경로 ────────────────────────────────────────────
def load_codes() -> dict[str, str]:
    out = {}
    for line in CODES.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or line.startswith("lawd_cd"):
            continue
        code, name = line.split(",", 1)
        out[code.strip()] = name.strip()
    return out


def region_path(name: str) -> list[str]:
    """'경기도 수원시 장안구' → ['경기도', '수원시', '장안구'] (KB 부동산 탭 지역 이름에 맞춤)."""
    t = name.split()
    sido, rest = t[0], t[1:]
    if sido == "전남광주통합특별시":  # 2026 통합: 광주 5개 구 / 전남 시·군으로 나눠 보여준다
        sido = "광주광역시" if len(rest) == 1 and rest[0] in GWANGJU_GU else "전라남도"
    if sido == "세종특별자치시":
        return ["세종특별자치시"]
    if sido == "제주특별자치도":  # KB는 제주시·서귀포시를 '제주·서귀포' 하나로 둔다
        return ["제주특별자치도", "제주·서귀포"]
    return [sido] + rest


# ── 한 지역 × 한 달 받기 ─────────────────────────────────────────────
def _ym_add(ym: str, n: int) -> str:
    t = int(ym[:4]) * 12 + int(ym[4:]) - 1 + n
    return f"{t // 12}{t % 12 + 1:02d}"


def fetch_month(svc: str, key: str, code: str, ym: str, on_trade=None) -> dict[str, int]:
    """그 달 계약 건수. 매매 {'trade': n}, 전월세 {'jeonse': n, 'wolse': n}.
    on_trade: 해제되지 않은 매매마다 거래 항목(XML)을 넘겨받을 함수 (급지표가 가격을 모을 때 씀, grade.py)."""
    counts = {"trade": 0} if svc == "trade" else {"jeonse": 0, "wolse": 0}
    seen = set()   # 전월세 중복 확인용 (단지, 층, 계약일, 전세/월세)
    page = 1
    while True:
        q = urllib.parse.urlencode({"serviceKey": key, "LAWD_CD": code, "DEAL_YMD": ym,
                                    "pageNo": page, "numOfRows": 1000})
        raw = _open(URL.format(svc=SERVICES[svc][0]) + "?" + q)
        if any(w in raw for w in LIMIT_WORDS):
            raise LimitReached(raw[:120].decode("utf-8", "replace"))
        if not raw.lstrip().startswith(b"<"):
            # 빈 응답 등은 가끔 섞여 온다 → 이 칸만 다음에 다시 (예전엔 이것 하나로 그 시간 받기를 통째로 멈췄다)
            raise ValueError(f"XML 아님: {raw[:60]!r}")
        root = SafeET.fromstring(raw)
        rc = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
        if rc not in ("000", "00"):
            msg = f"{rc} {(root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg') or '').strip()}"
            if rc in ("20", "22", "30", "31", "32", "33"):   # 22: 하루 호출 한도 초과, 20·30~33: 키·신청 문제
                raise LimitReached(msg)
            raise ValueError(msg)   # 04(서버 일시 오류) 등 → 이 칸만 다음에 다시
        items = root.findall(".//item")
        total = int(root.findtext(".//totalCount") or 0)
        if not items and (page - 1) * 1000 < total:
            # 아직 남았다는데 빈 쪽이 옴 → 일부만 센 값이 저장되지 않게 이 칸은 다음에 다시
            raise ValueError(f"빈 쪽 {page} (전체 {total}건)")
        for it in items:
            if svc == "trade":
                if not (it.findtext("cdealType") or "").strip():   # 해제된 거래 제외
                    counts["trade"] += 1
                    if on_trade:
                        on_trade(it)
            else:
                num = lambda tag: float((it.findtext(tag) or "0").replace(",", "").strip() or 0)  # noqa: E731
                kind = "jeonse" if num("monthlyRent") == 0 else "wolse"
                if kind == "wolse" and num("deposit") < MIN_WOLSE_DEPOSIT:
                    continue
                apt = (it.findtext("aptSeq") or "").strip() or                     f"{(it.findtext('aptNm') or '').strip()}|{(it.findtext('jibun') or '').strip()}"
                k = (apt, (it.findtext("floor") or "").strip(), (it.findtext("dealDay") or "").strip(), kind)
                if k in seen:
                    continue
                seen.add(k)
                counts[kind] += 1
        if page * 1000 >= total:
            return counts
        page += 1


# ── 상태(받은 건수) 갱신 ──────────────────────────────────────────────
def empty_state() -> dict:
    return {"version": VERSION, "counts": {"trade": {}, "jeonse": {}, "wolse": {}},
            "oldest": {"trade": {}, "rent": {}}, "updated_at": None, "errors": []}


def update(config: dict, state: dict | None, max_calls: int = 4000, deadline_s: float = 480,
           workers: int = 4, today: date | None = None, log=print) -> dict:
    """키가 있는 서비스마다 '최근 3개월 다시(24시간마다) + 과거 조금 더' 받아 state를 고친다."""
    today = today or date.today()
    state = state if state and state.get("version") == VERSION else empty_state()
    state["errors"] = []
    state.pop("recent_at", None)   # 예전 방식(서비스 전체를 한 번에): 한 칸만 실패해도 매번 768칸을 다시 받았다
    state.setdefault("recent_cells", {})
    codes = load_codes()
    now = today.strftime("%Y%m")
    active = [s for s, (_, _, k) in SERVICES.items() if (config.get(k) or "").strip()]
    for svc, (_, start, cfg_key) in SERVICES.items():
        key = (config.get(cfg_key) or "").strip()
        if not key:
            continue
        stop_at = time.time() + deadline_s / max(1, len(active))   # 매매·전월세가 시간을 나눠 쓴다
        oldest = state["oldest"][svc]
        # 1) 최근 3개월 (모든 지역, 칸마다 24시간이 지난 것만)  2) 과거: 달마다 모든 지역을 한 번씩, 최근 → 과거 순서
        recent = {f"{c}-{_ym_add(now, -i)}" for i in range(RECENT_MONTHS) for c in codes}
        cells = {k: v for k, v in state["recent_cells"].get(svc, {}).items() if k in recent}   # 지난 달 것은 버림
        state["recent_cells"][svc] = cells
        fresh_after = time.time() - RECENT_HOURS * 3600
        tasks = [(c, _ym_add(now, -i)) for i in range(RECENT_MONTHS) for c in codes
                 if cells.get(f"{c}-{_ym_add(now, -i)}", 0) < fresh_after]
        have = state["counts"]["trade" if svc == "trade" else "jeonse"]
        ym = _ym_add(now, -RECENT_MONTHS)
        while ym >= start and len(tasks) < max_calls:
            for c in codes:
                # 아직 이 달까지 못 받은 지역. 중간에 한 칸이 빠져 멈춰 있어도 이미 받은 달은 건너뛴다
                if (oldest.get(c) or "999999") > ym and ym not in have.get(c, {}):
                    tasks.append((c, ym))
            ym = _ym_add(ym, -1)
        tasks = tasks[:max_calls]
        done: dict[tuple[str, str], dict] = {}
        stop = threading.Event()
        streak, fails, first_err = [0], [0], []
        lk = threading.Lock()

        def work(t):
            if stop.is_set() or time.time() > stop_at:
                return
            try:
                done[t] = fetch_month(svc, key, *t)
                with lk:
                    streak[0] = 0
            except LimitReached as e:
                if not stop.is_set():
                    stop.set()
                    state["errors"].append(f"{svc}: {e}")
            except Exception as e:  # noqa: BLE001 — 한 칸 실패는 다음에 다시
                with lk:
                    fails[0] += 1
                    streak[0] += 1
                    first_err[:] = first_err or [f"{type(e).__name__} {str(e)[:80]}"]
                    if streak[0] >= FAIL_STREAK and not stop.is_set():
                        # 연달아 실패 = 서버 점검·먹통 → 남은 시간 동안 헛돌지 않고 다음 실행에 다시
                        stop.set()
                        state["errors"].append(f"{svc}: {streak[0]}칸 연달아 실패해서 멈춤 (서버 점검?) {first_err[0]}")

        t0 = time.time()
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(work, tasks))
        # 결과 반영
        for (c, ym), cnt in done.items():
            for k, v in cnt.items():
                state["counts"][k].setdefault(c, {})[ym] = v
        got_at = time.time()
        for c, ym in done:
            if f"{c}-{ym}" in recent:   # 받은 칸만 '받음'으로 적는다. 실패한 칸은 다음 실행에서 그 칸만 다시
                cells[f"{c}-{ym}"] = got_at
        # 과거 채우기 진행: 지역마다 '최근 3개월 바로 전 달부터 거꾸로 빠짐없이 받은 가장 오래된 달'
        for c in codes:
            months = have.get(c, {})
            ym, first = _ym_add(now, -RECENT_MONTHS), None
            while ym >= start and ym in months:
                first, ym = ym, _ym_add(ym, -1)
            if first:
                oldest[c] = first
        log(f"  실거래가 {svc}: {len(done)}/{len(tasks)}칸 받음, 일시 오류 {fails[0]} ({time.time() - t0:.0f}초)"
            + (f" 예: {first_err[0]}" if first_err else "")
            + (f", 멈춤: {state['errors'][-1]}" if state["errors"] and stop.is_set() else ""))
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return state


# ── 화면용: 지역 경로별 월 시계열 (상위 지역은 합계) ─────────────────────
def progress(state: dict, today: date | None = None) -> dict:
    today = today or date.today()
    out = {}
    for svc, (_, start, _) in SERVICES.items():
        olds = list(state["oldest"][svc].values())
        if not olds:
            continue
        need = (int(today.strftime("%Y%m")[:4]) * 12 + today.month) - (int(start[:4]) * 12 + int(start[4:]))
        got = sum((int(today.strftime("%Y%m")[:4]) * 12 + today.month) - (int(o[:4]) * 12 + int(o[4:])) for o in olds)
        out[svc] = {"pct": round(min(100, got / (need * len(load_codes())) * 100), 1),
                    "oldest": min(olds), "start": start}
    return out


def output(state: dict, today: date | None = None) -> dict:
    codes = load_codes()
    series = {}
    for k in ("trade", "jeonse", "wolse"):
        sums: dict[str, dict[int, int]] = {}
        for c, months in state["counts"][k].items():
            if c not in codes:
                continue
            path = region_path(codes[c])
            for ym, v in months.items():
                m = (int(ym[:4]) - 1986) * 12 + int(ym[4:]) - 1
                for i in range(1, len(path) + 1):   # 구 → 시 → 시도 모두에 더함
                    p = "/".join(path[:i])
                    sums.setdefault(p, {})
                    sums[p][m] = sums[p].get(m, 0) + v
        packed = {}
        for p, d in sums.items():
            lo, hi = min(d), max(d)
            packed[p] = [lo, [d.get(m) for m in range(lo, hi + 1)]]
        series[k] = packed
    today = today or date.today()
    return {"series": series, "updated_at": state.get("updated_at"), "progress": progress(state, today),
            "provisional_from": f"{_ym_add(today.strftime('%Y%m'), -1)[:4]}-{_ym_add(today.strftime('%Y%m'), -1)[4:]}",
            "errors": state.get("errors", [])}


# ── 내 PC 서버용 (캐시 + 뒤에서 갱신) ──────────────────────────────────
def load_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_cache(state: dict) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(CACHE)


_running = threading.Event()


def mirror() -> dict | None:
    """GitHub(molit-data 브랜치)에 쌓인 거래량 상태를 받아 온다. 실패하면 None."""
    try:
        with urllib.request.urlopen(STATE_URL, timeout=60) as r:
            st = json.loads(r.read().decode("utf-8"))
        return st if st.get("version") == VERSION else None
    except Exception:  # noqa: BLE001
        return None


def refresh_in_background(config: dict, hours: float = 6) -> None:
    """오래됐으면 뒤에서 GitHub에 쌓인 자료를 복사해 온다 (화면은 기다리지 않게).
    내 PC는 API를 직접 부르지 않는다 — GitHub(molit.yml)와 하루 호출 한도를 나눠 쓰지 않게.
    (내 PC에서 직접 받고 싶으면: python molit.py)"""
    st = load_cache()
    age_ok = st and st.get("checked_at") and time.time() - st["checked_at"] < hours * 3600
    if age_ok or _running.is_set():
        return
    _running.set()

    def run():
        try:
            with _lock:
                s = mirror()
                if s:
                    s["checked_at"] = time.time()
                    save_cache(s)
        finally:
            _running.clear()
    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    # 직접 실행: GitHub Actions(molit.yml)가 1시간마다, 또는 내 PC에서 (python molit.py)
    # 키는 환경변수(DATAGOKR_TRADE_KEY / DATAGOKR_RENT_KEY) → 없으면 config.json. 상태는 cache/molit.json
    import os
    cfg_path = ROOT / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.exists() else {}
    keys = {"datagokr_trade_key": os.environ.get("DATAGOKR_TRADE_KEY") or cfg.get("datagokr_trade_key", ""),
            "datagokr_rent_key": os.environ.get("DATAGOKR_RENT_KEY") or cfg.get("datagokr_rent_key", "")}
    s = update(keys, load_cache(), max_calls=int(os.environ.get("MOLIT_MAX_CALLS", 20000)),
               deadline_s=float(os.environ.get("MOLIT_DEADLINE_S", 1800)))
    s["checked_at"] = time.time()
    save_cache(s)
    print(json.dumps(progress(s), ensure_ascii=False))
