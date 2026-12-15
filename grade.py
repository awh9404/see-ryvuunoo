"""동 단위 급지표: 국토교통부 아파트 매매 실거래가로 동마다 '연식을 맞춘 평당가'를 구한다.

아파트 값은 연식 영향이 커서, 신축만 있는 동이 부풀려 보이지 않게 모두 10년차로 맞춘 뒤 비교한다.
사용자가 정한 것 (2026-12-10): 1년에 4% 고정 (정확한 값이 아니라 급지를 나누려는 것이라 단순하게).
기본값: 10년차 기준, 30년 넘으면 30년으로(재건축 기대감이 값에 섞이지 않게), 최근 12개월 중간값,
       5건 미만이면 24개월로 늘려 보고 그래도 5건 미만이면 '자료 부족'.

거래량(molit.py)과 같은 API를 쓰지만 상태 파일은 따로 둔다 (cache/grade.json) — 내 PC의 molit.json은
GitHub 것으로 덮어써지기 때문.
받기는 GitHub Actions(grade.yml)가 매일 하고(python grade.py 대구광역시), 내 PC 서버는 복사만 해 온다 (mirror).
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import molit

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "grade.json"
STATE_URL = "https://raw.githubusercontent.com/awh9404/see-ryvuunoo/grade-data/grade_state.json"
VERSION = 1
RATE, REF_AGE, MAX_AGE = 0.04, 10, 30
MONTHS, MIN_DEALS = (12, 24), 5
SUPPLY = 1.33                # 공급면적 ÷ 전용면적 (84㎡ ≈ 34평)
PYEONG = 3.3058
PASSES = 4                   # 서버가 자주 끊기는 날에도 빠진 칸이 없게 실패한 칸만 다시 도는 횟수
RECENT_MONTHS, RECENT_DAYS = 3, 7   # 최근 3개월은 신고가 더 들어오므로 7일마다 다시 받는다


# ── 계산 ─────────────────────────────────────────────────────────────
def adjust(pp: float, age: int) -> float:
    """평당가를 10년차였다면의 값으로. 3년차 4,000 → 4,000 ÷ 1.28, 20년차 2,000 → 2,000 × 1.4."""
    d = min(max(age, 0), MAX_AGE) - REF_AGE
    return pp * (1 + RATE * d) if d >= 0 else pp / (1 + RATE * -d)


def deal_of(item) -> tuple[str, int, int] | None:
    """거래 항목(XML) → (동, 공급 평당가 만원, 연차). 값이 빠진 거래는 None."""
    def num(tag):
        try:
            return float((item.findtext(tag) or "").replace(",", "").strip())
        except ValueError:
            return 0.0
    dong = (item.findtext("umdNm") or "").strip().split(" ")[0]   # '다사읍 세천리' → '다사읍' (동과 같은 크기로)
    amount, area, built, year = num("dealAmount"), num("excluUseAr"), num("buildYear"), num("dealYear")
    if not dong or amount <= 0 or area <= 0 or built < 1900 or year < built - 3:
        return None
    return dong, round(amount / (area * SUPPLY / PYEONG)), max(0, int(year - built))


def dong_values(months: dict[str, dict], today: date) -> dict[str, list]:
    """한 시군구의 {연월: {동: [[평당가, 연차], ...]}} → {동: [맞춘 평당가 중간값 또는 None, 건수, 개월]}."""
    now = today.strftime("%Y%m")
    out = {}
    for d in sorted({d for m in months.values() for d in m}):
        for n in MONTHS:
            first = molit._ym_add(now, 1 - n)
            xs = [adjust(pp, age) for ym, m in months.items() if first <= ym <= now for pp, age in m.get(d, [])]
            if len(xs) >= MIN_DEALS:
                break
        if xs:
            out[d] = [round(statistics.median(xs)) if len(xs) >= MIN_DEALS else None, len(xs), n]
    return out


def output(state: dict | None, today: date | None = None) -> dict:
    """화면용: {지역경로: {동: [평당가, 건수, 개월]}}. 24개월을 다 받은 시군구만 내보낸다."""
    today = today or date.today()
    codes, regions, pending = molit.load_codes(), {}, []
    need = window(today)[1:]   # 이번 달은 아직 안 받았어도 괜찮다 (달이 바뀐 직후)
    for c, months in (state or {}).get("prices", {}).items():
        if c not in codes:
            continue
        path = "/".join(molit.region_path(codes[c]))
        if any(ym not in months for ym in need):
            pending.append(path)
            continue
        for d, (pp, n, m) in dong_values(months, today).items():
            # 제주처럼 두 시가 한 경로로 합쳐지는 곳에서 같은 동 이름이 겹치면 거래가 많은 쪽을 쓴다
            old = regions.setdefault(path, {}).get(d)
            if not old or n > old[1]:
                regions[path][d] = [pp, n, m]
        regions.setdefault(path, {})
    return {"regions": regions, "pending": sorted(pending), "updated_at": (state or {}).get("updated_at")}


# ── 받기 ─────────────────────────────────────────────────────────────
def window(today: date) -> list[str]:
    """받을 24개월 (최근 → 과거)."""
    now = today.strftime("%Y%m")
    return [molit._ym_add(now, -i) for i in range(MONTHS[-1])]


def fetch_prices(key: str, code: str, ym: str) -> dict[str, list]:
    got: dict[str, list] = {}

    def add(item):
        d = deal_of(item)
        if d:
            got.setdefault(d[0], []).append([d[1], d[2]])
    molit.fetch_month("trade", key, code, ym, on_trade=add)
    return got


def update(key: str, state: dict | None, codes: list[str], deadline_s: float = 1500, workers: int = 4,
           today: date | None = None, log=print) -> dict:
    """codes의 24개월 중 없는 달 + 오래된 최근 3개월을 받아 state에 채운다. 실패한 칸은 이번 실행에서 최대 PASSES번 돌고, 그래도 안 되면 다음에 다시."""
    today = today or date.today()
    if not state or state.get("version") != VERSION:
        state = {"version": VERSION, "prices": {}, "got": {}}
    yms, old = window(today), time.time() - RECENT_DAYS * 86400
    tasks = [(c, ym) for i, ym in enumerate(yms) for c in codes
             if ym not in state["prices"].get(c, {}) or (i < RECENT_MONTHS and state["got"].get(f"{c}-{ym}", 0) < old)]
    stop_at, stop, errors, done = time.time() + deadline_s, threading.Event(), [], {}
    streak = [0]

    def work(t):
        if stop.is_set() or time.time() > stop_at:
            return
        try:
            done[t] = fetch_prices(key, *t)
            streak[0] = 0
        except molit.LimitReached as e:
            stop.set()
            errors.append(f"멈춤: {e}")
        except Exception as e:  # noqa: BLE001 — 한 칸 실패는 다음에 다시
            errors.append(f"{type(e).__name__} {t[0]} {t[1]}")
            streak[0] += 1
            if streak[0] >= molit.FAIL_STREAK:   # 연달아 실패 = 서버 먹통
                stop.set()

    for _ in range(PASSES):
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(work, [t for t in tasks if t not in done]))
    for (c, ym), got in done.items():
        state["prices"].setdefault(c, {})[ym] = got
        state["got"][f"{c}-{ym}"] = time.time()
    keep = set(yms)   # 24개월이 지난 달은 버린다
    for c, months in state["prices"].items():
        state["prices"][c] = {ym: v for ym, v in months.items() if ym in keep}
    state["got"] = {k: v for k, v in state["got"].items() if k.split("-")[1] in keep}
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    log(f"  급지 가격: {len(done)}/{len(tasks)}칸 받음, 실패 {len(errors)}" + (f" 예: {errors[0]}" if errors else ""))
    return state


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
    """GitHub(grade-data 브랜치)에 쌓인 가격 상태. 실패하면 None."""
    try:
        with urllib.request.urlopen(STATE_URL, timeout=60) as r:
            st = json.loads(r.read().decode("utf-8"))
        return st if st.get("version") == VERSION and st.get("prices") else None
    except Exception:  # noqa: BLE001
        return None


_running = threading.Event()


def refresh_in_background(hours: float = 6) -> None:
    """오래됐으면 뒤에서 GitHub 상태를 복사해 온다 (화면은 기다리지 않게). 못 받으면 있던 것을 그대로 쓴다."""
    st = load_cache()
    if (st and time.time() - st.get("checked_at", 0) < hours * 3600) or _running.is_set():
        return
    _running.set()

    def run():
        try:
            s = mirror() or st
            if s:
                s["checked_at"] = time.time()
                save_cache(s)
        finally:
            _running.clear()
    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("받을 시·도를 적어 주세요. 예: python grade.py 대구광역시")
    cfg_path = ROOT / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.exists() else {}
    api_key = (os.environ.get("DATAGOKR_TRADE_KEY") or cfg.get("datagokr_trade_key") or "").strip()
    if not api_key:
        sys.exit("매매 실거래가 키가 없습니다")
    want = [c for c, name in molit.load_codes().items() if molit.region_path(name)[0] in sys.argv[1:]]
    save_cache(update(api_key, load_cache(), want))
