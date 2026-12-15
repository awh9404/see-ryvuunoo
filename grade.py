"""동 단위 급지표: 국토교통부 아파트 매매 실거래가로 동마다 '84㎡ 이상 중 비싼 쪽 아파트가 얼마인지'를 구한다.

사용자가 정한 것 (2026-12-15): 보정하지 않은 실제 가격을 쓴다 ("지금 가격이 그냥 그 가격 아닐까").
  · 최근 12개월 84㎡ 이상 거래만 보고, 비싼 쪽 20%의 가운데 값(평당가)을 그 동의 값으로 쓴다 (5건 미만이면 24개월)
    84㎡만 보면 대전 둔산동처럼 대장 아파트가 큰 평수인 동네가 낮게 나와서 '이상'으로 넓혔다
  · 84㎡ 이상 거래가 그래도 5건 미만인 동만 모든 평수로 채우고 화면에 * 를 붙인다. 그것도 부족하면 '자료 부족'
연식 보정(1년 4% 등)은 해 봤다가 뺐다 — 서울·분당·인천처럼 오래돼도 안 깎이는 곳마다 예외가 필요했다.

거래량(molit.py)과 같은 API를 쓰지만 상태 파일은 따로 둔다 (cache/grade.json) — 내 PC의 molit.json은
GitHub 것으로 덮어써지기 때문.
받기는 GitHub Actions(grade.yml)가 매일 하고(python grade.py), 내 PC 서버는 복사만 해 온다 (mirror).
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
KB_URL = "https://awh9404.github.io/see-ryvuunoo/kb.json"   # 홈페이지 지역 목록 (내 PC에는 cache/kb.json)
VERSION = 2   # 2: 거래마다 전용면적(84㎡ 안팎은 단지 이름도) 저장
TOP, TOP_MIN = 0.2, 3        # 비싼 쪽 20%, 적어도 3건 (비싼 거래 하나에 끌려가지 않게)
MONTHS, MIN_DEALS = (12, 24), 5
SUPPLY = 1.33                # 공급면적 ÷ 전용면적 (84㎡ ≈ 34평)
PYEONG = 3.3058
AREA = (80, 85)              # 전용 80~85㎡ = 흔히 말하는 84㎡(34평). 이 크기는 단지 이름도 저장한다
MIN_AREA = AREA[0]           # 급지 값에 쓰는 크기: 84㎡ 이상
PASSES = 4                   # 서버가 자주 끊기는 날에도 빠진 칸이 없게 실패한 칸만 다시 도는 횟수
RECENT_MONTHS, RECENT_DAYS = 3, 7   # 최근 3개월은 신고가 더 들어오므로 7일마다 다시 받는다


# ── 계산 ─────────────────────────────────────────────────────────────
def top_price(pps: list[float]) -> int:
    """비싼 쪽 20% 거래의 가운데 평당가."""
    return round(statistics.median(sorted(pps, reverse=True)[:max(TOP_MIN, round(len(pps) * TOP))]))


def deal_of(item) -> tuple[str, list] | None:
    """거래 항목(XML) → (동, [공급 평당가 만원, 연차, 전용㎡, 84㎡면 단지 이름]). 값이 빠진 거래는 None."""
    def num(tag):
        try:
            return float((item.findtext(tag) or "").replace(",", "").strip())
        except ValueError:
            return 0.0
    dong = (item.findtext("umdNm") or "").strip().split(" ")[0]   # '다사읍 세천리' → '다사읍' (동과 같은 크기로)
    amount, area, built, year = num("dealAmount"), num("excluUseAr"), num("buildYear"), num("dealYear")
    if not dong or amount <= 0 or area <= 0 or built < 1900 or year < built - 3:
        return None
    deal = [round(amount / (area * SUPPLY / PYEONG)), max(0, int(year - built)), int(area)]
    if AREA[0] <= deal[2] <= AREA[1]:
        deal.append((item.findtext("aptNm") or "").strip())
    return dong, deal


def dong_values(months: dict[str, dict], today: date) -> dict[str, list]:
    """한 시군구의 {연월: {동: [거래(deal_of), ...]}} → {동: [비싼 쪽 평당가 또는 None, 건수, 개월]}.
    84㎡ 이상 거래가 부족해 모든 평수로 채운 동은 끝에 1이 붙는다: [평당가, 건수, 개월, 1]."""
    now = today.strftime("%Y%m")
    out = {}
    for d in sorted({d for m in months.values() for d in m}):
        for lo, mark in ((MIN_AREA, []), (0, [1])):
            for n in MONTHS:
                first = molit._ym_add(now, 1 - n)
                xs = [x[0] for ym, m in months.items() if first <= ym <= now for x in m.get(d, []) if x[2] >= lo]
                if len(xs) >= MIN_DEALS:
                    break
            if len(xs) >= MIN_DEALS:
                out[d] = [top_price(xs), len(xs), n, *mark]
                break
        else:
            if xs:
                out[d] = [None, len(xs), n]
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
        for d, v in dong_values(months, today).items():
            # 제주처럼 두 시가 한 경로로 합쳐지는 곳에서 같은 동 이름이 겹치면 84㎡ 이상으로 낸 값, 그다음 거래가 많은 쪽을 쓴다
            rank = lambda x: (x[0] is not None, len(x) == 3, x[1])  # noqa: E731
            old = regions.setdefault(path, {}).get(d)
            if not old or rank(v) > rank(old):
                regions[path][d] = v
        regions.setdefault(path, {})
    return {"regions": regions, "pending": sorted(pending), "updated_at": (state or {}).get("updated_at")}


# ── 받을 지역 ─────────────────────────────────────────────────────────
def wanted_codes(codes: dict[str, str], kb_keys) -> list[str]:
    """홈페이지 지역 목록에 있는 시군구만 (사용자 결정 2026-12-10).
    KB '경상남도/양산' ↔ 실거래 '양산시', '서울특별시/강남11개구/강남구' ↔ '서울특별시/강남구'를 맞추고,
    구가 있는 시(수원시)가 목록에 있으면 그 아래 구도 넣는다."""
    listed = {"/".join(x for x in k.split("/") if not x.endswith("개구")) for k in kb_keys}
    listed |= {k + "시" for k in listed}
    out = []
    for c, name in codes.items():
        p = molit.region_path(name)
        if "/".join(p) in listed or any("/".join(p[:i]) in listed for i in range(2, len(p))):
            out.append(c)
    return out


def kb_region_keys() -> list[str]:
    """홈페이지 지역 키. 못 구하면 빈 목록."""
    try:
        kb = json.loads((ROOT / "cache" / "kb.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        try:
            with urllib.request.urlopen(KB_URL, timeout=60) as r:
                kb = json.loads(r.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return []
    return [r["key"] for r in kb.get("regions", [])]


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
            got.setdefault(d[0], []).append(d[1])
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


def newer(remote: dict | None, local: dict | None) -> bool:
    """GitHub 상태로 바꿔도 되나: 받아 둔 칸이 내 PC보다 적지 않을 때만 (내 PC에서 먼저 넓힌 지역이 지워지지 않게)."""
    cells = lambda s: sum(len(m) for m in (s or {}).get("prices", {}).values())  # noqa: E731
    return bool(remote) and cells(remote) >= cells(local)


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
            remote = mirror()
            s = remote if newer(remote, st) else st
            if s:
                s["checked_at"] = time.time()
                save_cache(s)
        finally:
            _running.clear()
    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    # python grade.py → 홈페이지 지역 전체 / python grade.py 대구광역시 → 그 시·도만
    cfg_path = ROOT / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.exists() else {}
    api_key = (os.environ.get("DATAGOKR_TRADE_KEY") or cfg.get("datagokr_trade_key") or "").strip()
    if not api_key:
        sys.exit("매매 실거래가 키가 없습니다")
    all_codes = molit.load_codes()
    if len(sys.argv) > 1:
        want = [c for c, name in all_codes.items() if molit.region_path(name)[0] in sys.argv[1:]]
    else:
        want = wanted_codes(all_codes, kb_region_keys())
        if not want:
            sys.exit("홈페이지 지역 목록을 구하지 못해 멈춥니다")
    print(f"시군구 {len(want)}곳", flush=True)
    save_cache(update(api_key, load_cache(), want, deadline_s=float(os.environ.get("GRADE_DEADLINE_S", 1500))))
