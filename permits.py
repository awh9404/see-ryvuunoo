"""세움터(건축HUB) 인허가 자료로 시·군·구별 아파트 인허가 물량(세대 수, 연도별)을 센다.

- 주택인허가(사업계획승인)  HsPmsHubService/getHpBasisOulnInfo
- 건축인허가(건축허가)      ArchPmsHubService/getApBasisOulnInfo  (주상복합 등 사업계획승인 없이 허가받은 아파트)
세는 규칙 (대구 중구로 손품왕 '인허가(세움터)'와 맞춰 봄, 2026-12-03):
  · 공동주택, 30세대 이상만 (사실상 아파트·주상복합). 건축인허가는 '신축'만
  · 주택인허가: 같은 (승인일, 법정동, 블록)은 한 단지 (변경으로 두 번 잡힌 것) → 세대 수는 큰 값
  · 건축인허가: 같은 (허가일, 법정동, 대지)는 한 건. 주택인허가에 같은 (날짜, 법정동)이 있으면 뺀다 (같은 단지)
  · 승인일·허가일의 연도로 묶는다

API는 '시군구 + 법정동' 하나씩만 주고(한 번에 100건) 하루 호출 수가 정해져 있어서,
GitHub Actions(permits.yml)가 1시간마다 한도 안에서 받는다. 동마다 30일이 지나면 다시 받는다 (오래된 것부터).
코드 목록: data/lawd_bjdong.csv (행정표준코드관리시스템 법정동코드, 2026 개편 반영된 현재 코드)
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "permits.json"
BJDONG = ROOT / "data" / "lawd_bjdong.csv"
SGG = ROOT / "data" / "lawd_sgg.csv"
URL = "https://apis.data.go.kr/1613000/{svc}/{op}"
SERVICES = {"h": ("HsPmsHubService", "getHpBasisOulnInfo"), "a": ("ArchPmsHubService", "getApBasisOulnInfo")}
STATE_URL = "https://raw.githubusercontent.com/awh9404/see-ryvuunoo/permits-data/permits_state.json"
VERSION = 1
MIN_HHLD = 30
REFRESH_DAYS = 30       # 동마다 이만큼 지나면 다시 받는다
FROM_YEAR = 2013        # 화면은 2013년부터 (공급물량 탭과 같게)
RATE_PER_SEC = 5        # 모든 작업자를 합친 초당 요청 수 (작업자 8개: 느린 응답을 기다리는 동안 다른 동을 받는다)
_lock = threading.Lock()
_rate_lock = threading.Lock()
_next_slot = [0.0]


class LimitReached(Exception):
    """하루 호출 한도 초과·키 문제 → 이 API는 이번 실행에서 그만."""


class Transient(Exception):
    """빈 응답 등 일시 오류 → 그 동만 다음에 다시."""


def _throttle():
    with _rate_lock:
        now = time.time()
        wait = _next_slot[0] - now
        _next_slot[0] = max(now, _next_slot[0]) + 1 / RATE_PER_SEC
    if wait > 0:
        time.sleep(wait)


LIMIT_WORDS = (b"LIMITED_NUMBER_OF_SERVICE_REQUESTS", b"SERVICE_KEY_IS_NOT_REGISTERED", b"SERVICE_ACCESS_DENIED")
FAIL_STREAK = 20        # 한 API가 이만큼 연달아 실패하면(서버 점검·먹통) 이번 실행은 그 API를 그만 — 헛돌지 않게


def _open(url: str) -> bytes:
    too_many = 0
    for i in range(3):
        _throttle()
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
            except Exception:  # noqa: BLE001
                body = b""
            if any(w in body for w in LIMIT_WORDS):   # 하루 한도 초과도 429로 온다 → 본문을 보고 바로 그만
                raise LimitReached("하루 호출 한도 초과") from None
            if e.code == 429:
                # 본문에 한도 문구가 없는 429 = 잠깐 너무 빨리 부름 → 쉬었다가 다시. 계속되면 이번 실행은 그만
                too_many += 1
                if too_many >= 3:
                    raise LimitReached("429 요청이 너무 잦음") from None
                time.sleep(10 * too_many)
                continue
            if e.code not in (500, 502, 503, 504):
                raise Transient(f"HTTP {e.code}") from None
        except OSError as e:
            if i == 2:
                raise Transient(f"응답 없음 ({type(e).__name__})") from None
        time.sleep(3 * (i + 1))
    raise Transient("응답 없음")


# ── 코드 목록 ────────────────────────────────────────────────────────
def load_codes() -> dict[str, list[str]]:
    """{시군구코드: [법정동코드, ...]}"""
    out = {}
    for line in BJDONG.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            s, codes = line.split(",", 1)
            out[s] = codes.split()
    return out


def load_names() -> dict[str, str]:
    import molit   # 같은 지역 이름 규칙(region_path)을 쓰려고
    return molit.load_codes()


# ── 고르기·세기 ──────────────────────────────────────────────────────
def _num(v) -> int:
    try:
        return int(float(str(v).strip() or 0))
    except ValueError:
        return 0


def _day(v) -> str | None:
    s = str(v or "").strip()
    return s if len(s) == 8 and s.isdigit() else None


def pick_hs(items: list[dict]) -> list[list]:
    """주택인허가 → [승인일, 블록, 세대수] (공동주택·30세대 이상)."""
    out = []
    for r in items:
        d, h = _day(r.get("apprvDay")), _num(r.get("totHhldCnt"))
        if d and h >= MIN_HHLD and str(r.get("purpsCdNm", "")).strip() == "공동주택":
            out.append([d, str(r.get("block") or "").strip(), h])
    return out


def pick_ap(items: list[dict]) -> list[list]:
    """건축인허가 → [허가일, 대지(구분-번-지), 세대수] (공동주택 신축·30세대 이상)."""
    out = []
    for r in items:
        d, h = _day(r.get("archPmsDay")), _num(r.get("hhldCnt"))
        if (d and h >= MIN_HHLD and str(r.get("mainPurpsCdNm", "")).strip() == "공동주택"
                and str(r.get("archGbCdNm", "")).strip() == "신축"):
            out.append([d, f"{r.get('platGbCd', '')}-{r.get('bun', '')}-{r.get('ji', '')}", h])
    return out


def yearly(recs: dict[str, dict]) -> dict[int, int]:
    """한 시군구의 {법정동: {"h": [...], "a": [...]}} → {연도: 세대 수} (중복 제거)."""
    units: dict[tuple, int] = {}
    hs_days = set()
    for bjd, r in recs.items():
        for d, block, h in r.get("h", []):
            k = ("h", d, bjd, block)
            units[k] = max(units.get(k, 0), h)
            hs_days.add((d, bjd))
    for bjd, r in recs.items():
        for d, plat, h in r.get("a", []):
            if (d, bjd) in hs_days:
                continue
            k = ("a", d, bjd, plat)
            units[k] = max(units.get(k, 0), h)
    out: dict[int, int] = {}
    for k, h in units.items():
        y = int(k[1][:4])
        out[y] = out.get(y, 0) + h
    return out


# ── 한 동 받기 ───────────────────────────────────────────────────────
def _parse(raw: bytes) -> tuple[int, list[dict]]:
    text = raw.decode("utf-8", "replace").strip()
    if text.startswith("<"):   # 오류는 XML로 온다 (22: 하루 한도 초과, 20·30·31·32: 키·신청 문제)
        code = (re.search(r"<(?:returnReasonCode|resultCode)>\s*(\d+)", text) or [None, "?"])[1]
        msg = (re.search(r"<(?:returnAuthMsg|resultMsg)>([^<]*)", text) or [None, ""])[1]
        if code in ("20", "22", "30", "31", "32", "33"):
            raise LimitReached(f"{code} {msg.strip()}")
        raise Transient(f"{code} {msg.strip()}")
    try:
        d = json.loads(text)["response"]
    except (ValueError, KeyError, TypeError) as e:
        raise Transient("JSON 아님") from e
    rc = str(d.get("header", {}).get("resultCode", "")).strip()
    if rc not in ("00", "000"):
        if rc in ("20", "22", "30", "31", "32", "33"):
            raise LimitReached(f"{rc} {d.get('header', {}).get('resultMsg', '')}")
        raise Transient(f"코드 {rc}")
    body = d.get("body") or {}
    items = (body.get("items") or {})
    items = items.get("item", []) if isinstance(items, dict) else []
    if isinstance(items, dict):
        items = [items]
    return _num(body.get("totalCount")), items


def fetch_dong(svc: str, key: str, sgg: str, bjd: str) -> list[list]:
    name, op = SERVICES[svc]
    pick = pick_hs if svc == "h" else pick_ap
    out, page = [], 1
    while True:
        q = urllib.parse.urlencode({"serviceKey": key, "sigunguCd": sgg, "bjdongCd": bjd,
                                    "pageNo": page, "numOfRows": 100, "_type": "json"})
        for i in range(3):   # 빈 응답이 가끔 섞여 와서 몇 번 다시
            raw = _open(URL.format(svc=name, op=op) + "?" + q)   # 응답이 아예 없으면 _open이 이미 3번 해 봤으므로 바로 넘긴다
            try:
                total, items = _parse(raw)
                break
            except Transient:
                if i == 2:
                    raise
                time.sleep(2 * (i + 1))
        if not items and (page - 1) * 100 < total:
            # 아직 남았다는데 빈 쪽이 옴 → 일부만 저장되지 않게 이 동은 다음에 다시
            raise Transient(f"빈 쪽 {page} (전체 {total}건)")
        out += pick(items)
        if page * 100 >= total:
            return out
        page += 1


# ── 상태 갱신 ────────────────────────────────────────────────────────
def empty_state() -> dict:
    return {"version": VERSION, "recs": {}, "done": {"h": {}, "a": {}}, "updated_at": None, "errors": []}


def update(key: str, state: dict | None, max_calls: int = 20000, deadline_s: float = 1500,
           workers: int = 8, only: set[str] | None = None, log=print) -> dict:
    """30일 넘게 안 받은 동(처음이면 전부)을 오래된 순서로, 한도·시간 안에서 받는다."""
    state = state if state and state.get("version") == VERSION else empty_state()
    state["errors"] = []
    codes = load_codes()
    now = time.time()
    tasks = []
    for svc in SERVICES:
        done = state["done"][svc]
        due = [(done.get(f"{s}-{b}", 0), s, b) for s, bs in codes.items() if (not only or s in only) for b in bs]
        due = sorted(t for t in due if now - t[0] > REFRESH_DAYS * 86400)
        tasks += [(svc, s, b) for _, s, b in due[:max_calls]]
    # 두 API를 번갈아 (한도는 API마다 따로)
    h =[t for t in tasks if t[0] == "h"]
    a = [t for t in tasks if t[0] == "a"]
    tasks = [t for pair in zip(h, a) for t in pair] + h[len(a):] + a[len(h):]
    stops = {svc: threading.Event() for svc in SERVICES}
    stop_at = time.time() + deadline_s
    got: dict[tuple, list] = {}
    fails = [0]
    streak = {svc: 0 for svc in SERVICES}
    first_err: list[str] = []
    lk = threading.Lock()
    label = {"h": "주택인허가", "a": "건축인허가"}

    def work(t):
        svc, s, b = t
        if stops[svc].is_set() or time.time() > stop_at:
            return
        try:
            got[t] = fetch_dong(svc, key, s, b)
            with lk:
                streak[svc] = 0
        except LimitReached as e:
            with lk:
                if not stops[svc].is_set():
                    stops[svc].set()
                    state["errors"].append(f"{label[svc]}: {e}")
        except Exception as e:  # noqa: BLE001 — 그 동만 다음에 다시
            with lk:
                fails[0] += 1
                streak[svc] += 1
                first_err[:] = first_err or [f"{type(e).__name__} {str(e)[:80]}"]
                if streak[svc] >= FAIL_STREAK and not stops[svc].is_set():
                    # 연달아 실패 = 서버 점검·먹통 → 25분 내내 헛돌지 않고 다음 실행에 다시
                    stops[svc].set()
                    state["errors"].append(f"{label[svc]}: {streak[svc]}동 연달아 실패해서 멈춤 (서버 점검?) {first_err[0]}")

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(work, tasks))
    stamp = int(time.time())
    for (svc, s, b), recs in got.items():
        state["recs"].setdefault(f"{s}-{b}", {"h": [], "a": []})[svc] = recs
        state["done"][svc][f"{s}-{b}"] = stamp
    state["recs"] = {k: v for k, v in state["recs"].items() if v["h"] or v["a"]}   # 빈 동은 저장하지 않음
    log(f"  세움터 인허가: {len(got)}/{len(tasks)}동 받음, 일시 오류 {fails[0]} ({time.time() - t0:.0f}초)"
        + (f" 예: {first_err[0]}" if first_err else "")
        + (f", 멈춤: {'; '.join(state['errors'])}" if state["errors"] else ""))
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return state


# ── 화면용 ───────────────────────────────────────────────────────────
def progress(state: dict) -> dict:
    codes = load_codes()
    total = sum(map(len, codes.values()))
    have = sum(1 for svc in SERVICES for s, bs in codes.items() for b in bs if f"{s}-{b}" in state["done"][svc])
    sgg_done = sum(1 for s, bs in codes.items()
                   if all(f"{s}-{b}" in state["done"][svc] for svc in SERVICES for b in bs))
    return {"pct": round(have / (2 * total) * 100, 1) if total else 0, "sgg_done": sgg_done, "sgg_total": len(codes)}


def output(state: dict, year: int | None = None) -> dict:
    """{'series': {지역 경로: [2013, [세대 수, ...]]}} — 다 받은 시군구만, 시(구 위)는 아래 구가 다 받아졌을 때 합계."""
    import molit
    year = year or date.today().year
    codes, names = load_codes(), load_names()
    complete = {s for s, bs in codes.items()
                if all(f"{s}-{b}" in state["done"][svc] for svc in SERVICES for b in bs)}
    by_sgg: dict[str, dict] = {}
    for k, v in state["recs"].items():
        s, b = k.split("-")
        by_sgg.setdefault(s, {})[b] = v
    sums: dict[str, dict[int, int]] = {}
    members: dict[str, set] = {}
    for s in codes:
        if s not in names:
            continue
        path = molit.region_path(names[s])
        ys = yearly(by_sgg.get(s, {})) if s in complete else {}
        for i in range(2, len(path) + 1):   # 시·도(경로 1칸)는 국토부 공식 통계를 쓰므로 뺀다
            p = "/".join(path[:i])
            members.setdefault(p, set()).add(s)
            d = sums.setdefault(p, {})
            for y, v in ys.items():
                d[y] = d.get(y, 0) + v
    series = {p: [FROM_YEAR, [d.get(y, 0) for y in range(FROM_YEAR, year + 1)]]
              for p, d in sums.items() if members[p] <= complete}
    return {"series": series, "updated_at": state.get("updated_at"), "progress": progress(state),
            "errors": state.get("errors", [])}


# ── 내 PC 서버용 (캐시 + GitHub에서 복사) ───────────────────────────────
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


def mirror() -> dict | None:
    """GitHub(permits-data 브랜치)에 쌓인 상태를 받아 온다. 실패하면 None."""
    try:
        with urllib.request.urlopen(STATE_URL, timeout=60) as r:
            st = json.loads(r.read().decode("utf-8"))
        return st if st.get("version") == VERSION else None
    except Exception:  # noqa: BLE001
        return None


_running = threading.Event()


def refresh_in_background(hours: float = 6) -> None:
    """오래됐으면 뒤에서 GitHub에 쌓인 자료를 복사해 온다. 내 PC는 API를 직접 부르지 않는다 (호출 한도를 나눠 쓰지 않게)."""
    st = load_cache()
    if (st and st.get("checked_at") and time.time() - st["checked_at"] < hours * 3600) or _running.is_set():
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
    # GitHub Actions(permits.yml)가 1시간마다, 또는 내 PC에서 (python permits.py)
    # 키: 환경변수 DATAGOKR_TRADE_KEY → 없으면 config.json. PERMITS_ONLY=27110,27260 이면 그 시군구만
    import os
    cfg_path = ROOT / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.exists() else {}
    k = os.environ.get("DATAGOKR_TRADE_KEY") or cfg.get("datagokr_trade_key", "")
    only = {x.strip() for x in os.environ.get("PERMITS_ONLY", "").split(",") if x.strip()} or None
    s = update(k, load_cache(), max_calls=int(os.environ.get("PERMITS_MAX_CALLS", 20000)),
               deadline_s=float(os.environ.get("PERMITS_DEADLINE_S", 1500)), only=only)
    s["checked_at"] = time.time()
    save_cache(s)
    print(json.dumps(progress(s), ensure_ascii=False))
