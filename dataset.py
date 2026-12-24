"""원자료 수집(+캐시) → 화면용 데이터 만들기."""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import bis
import calc
import hf
import kfb
import kofia
import kosis
import policy
import recent
import sample
from indicators import FULL_START, RAW, START, SURVEY_GROUPS, UNSOLD_REGIONS
from sources import SourceError, fetch_ecos, fetch_ecos_regions, fetch_fred, fetch_yahoo_monthly

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "data.json"
_lock = threading.Lock()
VERBOSE = bool(os.environ.get("GITHUB_ACTIONS"))  # GitHub에서는 지표별 진행 상황을 기록
CACHE_VERSION = 20  # 지표 구성이 바뀌면 올려서 예전 캐시를 버린다 (20: 금속·미국 경기선행지수·실질금리)


# ── 수집 ────────────────────────────────────────────────────────────
def _timed(name: str, fn, *args):
    """GitHub 기록에 단계별 걸린 시간을 남긴다 (사이트 작업이 멈출 때 어디서 느린지 보려고)."""
    t0 = time.time()
    try:
        return fn(*args)
    finally:
        if VERBOSE:
            print(f"  {name}: {time.time() - t0:.1f}초", flush=True)


def _fetch_one(spec: dict, keys: dict, today: date, tries: int = 3):
    """ECOS가 가끔 일시적으로 빈 응답을 주므로 몇 번 다시 시도한다."""
    for i in range(tries):
        try:
            return _fetch_once(spec, keys, today)
        except SourceError:
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def _fetch_once(spec: dict, keys: dict, today: date):
    start = FULL_START if spec.get("full") else spec.get("start", START)
    if spec["source"] == "ecos":
        pts = fetch_ecos(keys["ecos"], spec["stat"], spec["freq"], spec["item"], start, today)
    elif spec["source"] == "yahoo":
        pts = fetch_yahoo_monthly(spec["symbol"], start, today)
    else:
        pts = fetch_fred(keys["fred"], spec["series_id"], start)
    if spec.get("factor"):
        pts = calc.scale(pts, spec["factor"])
    if not pts:
        raise SourceError("데이터가 비어 있음")
    return pts


def collect(config: dict, prev: dict | None, today: date | None = None) -> dict:
    """모든 원자료를 받아 캐시 구조로 반환. 실패한 항목은 이전 캐시 → 샘플 순으로 대체."""
    today = today or date.today()
    keys = {"ecos": (config.get("ecos_api_key") or "").strip(),
            "fred": (config.get("fred_api_key") or "").strip()}
    # 야후(유가)는 키가 필요 없지만, 미국 자료(FRED 키)를 받을 때만 함께 받는다 (키가 없으면 전부 샘플)
    keys["yahoo"] = "no-key" if keys["fred"] else ""
    # 지표 구성(CACHE_VERSION)이 바뀌었으면 이전 지표 값은 쓰지 않는다.
    # KOSIS·주택금융공사 자료는 지표 구성과 상관없으므로 그대로 이어 쓴다
    # (처음부터 다시 받으면 GitHub에서 10분 넘게 걸려 사이트 갱신이 시간 초과로 멈춘다).
    same = (prev or {}).get("version") == CACHE_VERSION
    prev_raw = (prev or {}).get("raw", {}) if same else {}
    prev_sample = set((prev or {}).get("sample_ids", [])) if same else set()
    fake = sample.generate(today)

    raw, sample_ids, errors = {}, [], []
    jobs = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for sid, spec in RAW.items():
            if keys[spec["source"]]:
                jobs[sid] = ex.submit(_fetch_one, spec, keys, today)
        for sid, spec in RAW.items():
            if sid not in jobs:
                raw[sid] = fake[sid]
                sample_ids.append(sid)
                continue
            t0 = time.time()
            try:
                raw[sid] = jobs[sid].result()
                if VERBOSE:
                    print(f"  받음 {sid}: {len(raw[sid])}개 ({time.time() - t0:.1f}초 대기)", flush=True)
            except Exception as e:  # noqa: BLE001 — 어떤 실패든 화면은 계속 보여준다
                msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
                errors.append({"id": sid, "name": spec["name"], "message": msg})
                if sid in prev_raw and sid not in prev_sample:
                    raw[sid] = prev_raw[sid]
                else:
                    raw[sid] = fake[sid]
                    sample_ids.append(sid)
    # KOSIS 미분양(시·군·구): 키가 있으면 받고, 실패하면 이전 값을 유지
    kosis_data = (prev or {}).get("kosis")
    kkey = (config.get("kosis_api_key") or "").strip()
    if kkey:
        try:
            kosis_data = _timed("kosis.fetch_unsold", kosis.fetch_unsold, kkey, kosis_data, today)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kosis_unsold", "name": "미분양(KOSIS)", "message": msg})
    # 한국부동산원 전월세전환율(아파트, 시·군·구, KOSIS): 실패하면 이전 값을 유지
    conv_data = (prev or {}).get("conv")
    if kkey:
        try:
            conv_data = _timed("kosis.fetch_conv", kosis.fetch_conv, kkey, today)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kosis_conv", "name": "전월세전환율(부동산원)", "message": msg})
    # 국토교통부 아파트 인허가·착공, 공동주택 분양 (시·도, 월별, KOSIS): 실패하면 이전 값을 유지
    supply_data = (prev or {}).get("supply")
    if kkey:
        try:
            supply_data = _timed("kosis.fetch_supply", kosis.fetch_supply, kkey, today)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kosis_supply", "name": "공급물량(국토교통부)", "message": msg})
    # 국토교통부 주택규모(평형)별 인허가 (시·도, 연도별, KOSIS): 실패하면 이전 값을 유지
    size_data = (prev or {}).get("supply_size")
    if kkey:
        try:
            size_data = _timed("kosis.fetch_supply_size", kosis.fetch_supply_size, kkey, today)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kosis_size", "name": "평형별 인허가(국토교통부)", "message": msg})
    # 주민등록인구(시·군·구, 최신 달): 지역 목록 정렬용. 실패하면 이전 값을 유지
    pop_data = (prev or {}).get("population")
    if kkey:
        try:
            pop_data = _timed("kosis.fetch_population", kosis.fetch_population, kkey)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kosis_pop", "name": "주민등록인구(행정안전부)", "message": msg})
    # 통계청 시·군·구끼리 오간 사람 수(최신 연도, 인구이동 탭): 새 연도가 나왔을 때만 다시 받는다. 실패하면 이전 값을 유지
    mig_data = (prev or {}).get("migration")
    if kkey:
        try:
            mig_data = _timed("kosis.fetch_migration", kosis.fetch_migration, kkey, mig_data)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kosis_migration", "name": "인구이동(통계청)", "message": msg})
    # 한국은행 예금은행 지역별 가계대출 잔액(시·도, 월별, 십억원): 실패하면 이전 값을 유지
    loan_data = (prev or {}).get("hh_loan")
    if keys["ecos"]:
        try:
            loan_data = _timed("fetch_loans", fetch_loans, keys["ecos"], today)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "ecos_loan", "name": "시·도별 가계대출(한국은행)", "message": msg})
    # 새로 나온 부동산 정책 발표 목록(정책브리핑, 최근 60일): 키 필요 없음. 실패하면 이전 목록을 유지
    news = (prev or {}).get("policy_news")
    if keys["ecos"] or keys["fred"]:   # 키가 없는 테스트·샘플 화면에서는 인터넷에 나가지 않는다
        try:
            news = _timed("policy.fetch_news", policy.fetch_news, today, news)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "policy_news", "name": "새 정책 발표 목록(정책브리핑)", "message": msg})
    # 주택금융공사 주택구입부담지수(K-HAI, 시·도, 분기): 키 필요 없음. 실패하면 이전 값을 유지
    # 키가 하나도 없을 때(샘플 화면·테스트)는 받지 않는다 (테스트가 인터넷에 나가 느려지지 않게)
    hf_data = (prev or {}).get("hf")
    if keys["ecos"] or keys["fred"]:
        try:
            hf_data = {"khai": _timed("hf.fetch_khai", hf.fetch_khai, today.year)}
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "hf_khai", "name": "주택구입부담지수(주택금융공사)", "message": msg})
    # 금융투자협회 은행채 5년(산금채 AAA, 민평, 매일, 2000.11~): 키 필요 없음. 깃허브에서는 내 PC가 올린 파일을 읽음. 실패하면 이전 값을 유지
    bond_data = (prev or {}).get("bank_bond")
    if keys["ecos"] or keys["fred"]:
        try:
            bond_data = _timed("kofia.fetch", kofia.fetch, today)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kofia_bond", "name": "은행채 5년(금융투자협회)", "message": msg})
    # 은행연합회 코픽스(신규취급액 기준, 매달, 2010.01~): 키 필요 없음. 실패하면 이전 값을 유지
    cofix_data = (prev or {}).get("cofix")
    if keys["ecos"] or keys["fred"]:
        try:
            cofix_data = _timed("kfb.fetch_cofix", kfb.fetch_cofix, today)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "kfb_cofix", "name": "코픽스(은행연합회)", "message": msg})
    # 국제결제은행 한국 신용갭(분기, 1972~): 키 필요 없음. 실패하면 이전 값을 유지
    gap_data = (prev or {}).get("credit_gap")
    if keys["ecos"] or keys["fred"]:
        try:
            gap_data = _timed("bis.fetch_gap", bis.fetch_gap)
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, SourceError) else f"{type(e).__name__}: {e}"
            errors.append({"id": "bis_gap", "name": "신용갭(국제결제은행)", "message": msg})
    return {"fetched_at": time.time(), "raw": raw, "bank_bond": bond_data, "cofix": cofix_data, "credit_gap": gap_data, "sample_ids": sample_ids, "errors": errors,
            "kosis": kosis_data, "hf": hf_data, "conv": conv_data,
            "supply": supply_data, "supply_size": size_data, "population": pop_data, "hh_loan": loan_data, "migration": mig_data,
            "policy_news": news}


def load_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_cache(c: dict) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE)


def get(config: dict, force: bool = False) -> dict:
    """캐시가 오래됐거나(force 포함) 키 상태가 바뀌었으면 새로 받는다."""
    with _lock:
        cache = load_cache()
        hours = float(config.get("cache_hours", 6))
        has_keys = tuple(bool((config.get(f"{n}_api_key") or "").strip()) for n in ("ecos", "fred", "kosis"))
        stale = (cache is None or force
                 or time.time() - cache.get("fetched_at", 0) > hours * 3600
                 or tuple(cache.get("has_keys", ())) != has_keys
                 or cache.get("version") != CACHE_VERSION)
        if stale:
            cache = collect(config, cache)   # 버전이 다르면 collect가 지표 값은 버리고 KOSIS 등만 이어 쓴다
            cache["has_keys"] = has_keys
            cache["version"] = CACHE_VERSION
            save_cache(cache)
        return build(cache)


def load_patch(path: Path) -> dict[str, float]:
    """'YYYY-MM,값' 형식 CSV(# 주석 허용) → {'YYYY-MM-01': 값}. 파일이 없으면 빈 dict."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    out = {}
    for ln in lines:
        if not ln.strip() or ln.startswith("#") or ln.startswith("month"):
            continue
        m, v = ln.split(",")
        out[m.strip() + "-01"] = float(v)
    return out


# ── 화면용 데이터 ────────────────────────────────────────────────────
def _meta(sid: str) -> dict:
    s = RAW[sid]
    return {"name": s["name"], "unit": s["unit"], "freq": s["freq"],
            "source": {"ecos": "한국은행 ECOS", "fred": "FRED", "yahoo": "야후 파이낸스"}[s["source"]]}


# 마지막 자료가 이만큼(일) 지나면 출처가 조용히 멈춘 것으로 보고 화면에 알린다 (사용자 요청 2026-12-22:
# 참고하던 사이트의 금·은·구리가 멈춘 채 방치된 것을 보고). 제때 나오는 자료의 가장 늦은 간격보다 넉넉히 잡았다.
STOP_DAYS = {"D": 21, "W": 28, "M": 150, "Q": 290}
STOP_LATE = {"kr_credit_gap": 385}   # 신용갭은 두 분기 전 자료가 나온다: 다음 발표 직전에 350일쯤 (2026년 2분기 → 다음 발표 2027-03-15)


def stopped(series: dict, realestate: dict, today: date) -> list[dict]:
    """받기는 되는데 새 값이 오래 안 나오는 지표 → [{id, name, message}]."""
    last = {k: (s["name"], s["freq"], s["points"][-1][0]) for k, s in series.items() if s.get("points") and not s.get("sample")}
    for k, r in realestate.items():
        ends = [recent._last_ym(p) for p in (r.get("data") or {}).values() if isinstance(p, list)] if isinstance(r, dict) else []
        if any(ends) and k not in last:
            last[k] = (r["meta"]["name"], r["meta"].get("freq", "M"), max(e for e in ends if e) + "-01")
    out = []
    for k, (name, freq, day) in last.items():
        if (today - date.fromisoformat(day)).days > STOP_LATE.get(k, STOP_DAYS.get(freq, 10 ** 6)):
            out.append({"id": f"stopped_{k}", "name": name,
                        "message": f"{day[:7].replace('-', '.')} 뒤로 새 자료가 안 나옵니다. 출처가 멈췄거나 바뀌었는지 확인이 필요합니다"})
    return out


def build(cache: dict, today: date | None = None) -> dict:
    today = today or date.today()
    raw, sample_ids = cache["raw"], set(cache.get("sample_ids", []))
    out: dict[str, dict] = {}

    def put(sid, points, meta, deps):
        out[sid] = {**meta, "sample": any(d in sample_ids for d in deps),
                    "points": [[d, v] for d, v in points]}

    for sid in ("kr_base_rate", "kr_usdkrw", "kr_ktb10", "kr_fx_reserves", "kr_mortgage",
                "kr_usdkrw_m_long", "kr_fx_reserves_long",
                "us_fed_upper", "us_fed_lower", "us_ust10"):
        put(sid, raw[sid], _meta(sid), [sid])

    # ── 은행채 5년과 주담대 차트: 고정형 주담대(월), 은행채 5년(일), 스프레드 = 고정형 주담대 − 은행채 월평균
    put("kr_mortgage_fixed", raw["kr_mortgage_fixed"], _meta("kr_mortgage_fixed"), ["kr_mortgage_fixed"])
    if cache.get("bank_bond"):
        bond = [tuple(p) for p in cache["bank_bond"]]
        put("kr_bank_bond5", bond, {"name": "은행채 5년(산금채 AAA, 민평)", "unit": "%", "freq": "D",
                                     "source": "금융투자협회 채권정보센터 (채권평가사 평균)"}, [])
        put("kr_fixed_spread", calc.diff(raw["kr_mortgage_fixed"], calc.monthly_mean(bond)),
            {"name": "금리 스프레드(고정형 주담대 − 은행채 5년)", "unit": "%p", "freq": "M",
             "source": "한국은행 ECOS·금융투자협회 (계산)"}, ["kr_mortgage_fixed"])

    if cache.get("cofix"):
        put("kr_cofix", [tuple(p) for p in cache["cofix"]],
            {"name": "코픽스(신규취급액 기준)", "unit": "%", "freq": "M", "source": "은행연합회 소비자포털"}, [])
    if cache.get("credit_gap"):
        put("kr_credit_gap", [tuple(p) for p in cache["credit_gap"]],
            {"name": "신용갭(민간신용/GDP)", "unit": "%p", "freq": "Q", "source": "국제결제은행(BIS)"}, [])

    base_m = calc.monthly_average_step(raw["kr_base_rate_long"])
    put("kr_base_rate_m", base_m, {**_meta("kr_base_rate"), "name": "기준금리(월평균)", "freq": "M"},
        ["kr_base_rate_long"])
    # ── 경제성장률·기준금리·물가 장기 차트 (2000~)
    put("kr_gdp_yoy", raw["kr_gdp_yoy"], _meta("kr_gdp_yoy"), ["kr_gdp_yoy"])
    for sid in ("kr_dd_consume", "kr_dd_construct", "kr_dd_equip", "kr_dd_domestic"):   # 내수경기 차트
        put(sid, raw[sid], _meta(sid), [sid])
    put("kr_cpi_yoy", [p for p in calc.yoy(raw["kr_cpi"]) if p[0] >= "2000-01-01"],
        {"name": "소비자물가 상승률(전년동월비)", "unit": "%", "freq": "M", "source": "한국은행 ECOS (계산)"}, ["kr_cpi"])
    us_daily = sorted([p for p in raw["us_fed_target_old"] if p[0] < "2008-12-16"] + raw["us_fed_upper_long"])
    put("us_fed_m", calc.monthly_average_step(us_daily),
        {"name": "미국 기준금리(월평균)", "unit": "%", "freq": "M", "source": "FRED"},
        ["us_fed_target_old", "us_fed_upper_long"])
    put("kr_mortgage_spread", calc.diff(raw["kr_mortgage"], base_m),
        {"name": "주담대 가산금리", "unit": "%p", "freq": "M", "source": "한국은행 ECOS (계산)"},
        ["kr_mortgage", "kr_base_rate_long"])

    calc_src = "한국은행 ECOS (계산)"
    put("m1_yoy", calc.yoy(raw["m1_nsa"]),
        {"name": "M1 전년동월비(원계열)", "unit": "%", "freq": "M", "source": calc_src}, ["m1_nsa"])
    put("m1_mom", calc.mom(raw["m1_sa"]),
        {"name": "M1 전월비(계절조정)", "unit": "%", "freq": "M", "source": calc_src}, ["m1_sa"])
    for basis, label in (("new", "신 M2"), ("old", "구 M2")):
        nsa, sa = f"m2_nsa_{basis}", f"m2_sa_{basis}"
        put(f"m2_yoy_{basis}", calc.yoy(raw[nsa]),
            {"name": f"{label} 전년동월비(원계열)", "unit": "%", "freq": "M", "source": calc_src}, [nsa])
        put(f"m2_mom_{basis}", calc.mom(raw[sa]),
            {"name": f"{label} 전월비(계절조정)", "unit": "%", "freq": "M", "source": calc_src}, [sa])

    # ── 미국 M1·M2 (FRED): 한국과 같은 기준 (YoY 원계열, MoM 계절조정)
    put("us_m1_yoy", calc.yoy(raw["us_m1_nsa"]),
        {"name": "미국 M1 YoY(원계열)", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_m1_nsa"])
    put("us_m1_mom", calc.mom(raw["us_m1_sa"]),
        {"name": "미국 M1 MoM(계절조정)", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_m1_sa"])
    put("us_m2_yoy", calc.yoy(raw["us_m2_nsa"]),
        {"name": "미국 M2 YoY(원계열)", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_m2_nsa"])
    put("us_m2_mom", calc.mom(raw["us_m2_sa"]),
        {"name": "미국 M2 MoM(계절조정)", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_m2_sa"])

    # ── 미국 CPI·근원CPI (식료품·에너지 제외) 전년동월비
    put("us_cpi_yoy", calc.yoy(raw["us_cpi_sa"]),
        {"name": "미국 CPI YoY(계절조정)", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_cpi_sa"])
    put("us_core_cpi_yoy", calc.yoy(raw["us_core_cpi_sa"]),
        {"name": "미국 근원CPI YoY(계절조정)", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_core_cpi_sa"])
    # ── 미국 PCE·근원PCE 물가 전년동월비
    put("us_pce_yoy", calc.yoy(raw["us_pce"]),
        {"name": "미국 PCE YoY", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_pce"])
    put("us_core_pce_yoy", calc.yoy(raw["us_core_pce"]),
        {"name": "미국 근원PCE YoY", "unit": "%", "freq": "M", "source": "FRED (계산)"}, ["us_core_pce"])

    # ── 미국 실업률(월)·신규 실업수당청구(주간), 국제유가 월평균(달러/배럴), 금속, 미국 경기선행지수·실질금리
    for sid in ("us_unrate", "us_icsa", "oil_wti", "oil_brent", "gold", "silver", "copper", "us_cli", "us_real10"):
        put(sid, raw[sid], _meta(sid), [sid])

    # ── M1/M2 비율 (평잔 원계열)
    put("m1m2_new", calc.ratio_pct(raw["m1_nsa"], raw["m2_nsa_new"]),
        {"name": "M1/신 M2 비율", "unit": "%", "freq": "M", "source": calc_src}, ["m1_nsa", "m2_nsa_new"])
    # 장기(구 M2): 1986.01~2004.09 과거 통계 + 2004.10~ 현재 통계(M1/구 M2). 보정 없이 그대로 잇는다.
    hist = calc.ratio_pct(raw["m1_nsa_hist"], raw["m2_nsa_hist"])
    cur = calc.ratio_pct(raw["m1_nsa"], raw["m2_nsa_old"])
    break_at = calc.shift_month(calc.month_key(hist[-1][0]), 1) + "-01" if hist else None
    long_ = [p for p in hist] + [p for p in cur if break_at is None or p[0] >= break_at]
    # 2004.10~2007.03: 예전 기준 M1(MMF 일부 포함)이 ECOS에 없어 참고 그래프에서 읽은 값으로 채운다
    patch = load_patch(ROOT / "data" / "m1m2_old_2004_2007.csv")
    patched = None
    if patch:
        long_ = [(d, patch.get(d, v)) for d, v in long_]
        patched = [min(patch), max(patch)]
        break_at = calc.shift_month(calc.month_key(patched[1]), 1) + "-01"
    put("m1m2_long", long_,
        {"name": "M1/구 M2 비율", "unit": "%", "freq": "M", "source": calc_src, "break_at": break_at,
         "patched": patched},
        ["m1_nsa", "m2_nsa_old", "m1_nsa_hist", "m2_nsa_hist"])
    # 장기(신 M2): 신 M2는 2003.10부터만 있으므로 그 전은 같은 과거 통계(1986.01~2003.09)로 잇는다.
    new = calc.ratio_pct(raw["m1_nsa"], raw["m2_nsa_new"])
    nb = new[0][0] if new else None
    put("m1m2_long_new", [p for p in hist if nb is None or p[0] < nb] + new,
        {"name": "M1/신 M2 비율", "unit": "%", "freq": "M", "source": calc_src, "break_at": nb},
        ["m1_nsa", "m2_nsa_new", "m1_nsa_hist", "m2_nsa_hist"])
    put("kr_house_seoul_apt", raw["kr_house_seoul_apt"],
        {**_meta("kr_house_seoul_apt"), "source": "한국은행 ECOS (KB국민은행)"}, ["kr_house_seoul_apt"])

    for g in SURVEY_GROUPS:
        for kind in ("attitude", "risk", "demand"):
            sid = f"svy_{kind}_{g}"
            meta = _meta(sid)
            # 분기 말일이 오늘 이후인 분기 = 아직 끝나지 않은 분기 → 전망치
            fc = next((d for d, _ in raw[sid] if _q_last_day(d) > today), None)
            put(sid, raw[sid], {**meta, "forecast_from": fc}, [sid])

    realestate = build_unsold(raw, sample_ids, cache.get("kosis"))
    if raw.get("kr_ktb10_m") and "kr_ktb10_m" not in sample_ids:
        # 전국 공통 값 (지역과 상관없이 같은 선) — 화면에서 모든 지역에 같은 값을 쓴다
        realestate["ktb10"] = {"meta": {"name": "장기채금리", "unit": "%", "national": True,
                                        "source": "한국은행 ECOS 국고채 10년 금리(월평균)"},
                               "data": {"전국": _pack(raw["kr_ktb10_m"])}}
    if (cache.get("hf") or {}).get("khai"):
        realestate["khai"] = {"meta": {"name": "주택구입부담지수", "unit": "", "freq": "Q",
                                       "source": "한국주택금융공사 주택구입부담지수(K-HAI)"},
                              "data": cache["hf"]["khai"]}

    # 가계대출: 예금은행 잔액의 전년 같은 달 대비 (사용자 요청 2026-12-17). 비은행(새마을금고·상호금융 등)은 넣지 않는다
    loans = {k: _pack(y) for k, s in (cache.get("hh_loan") or {}).items() if (y := calc.yoy(s))}
    if loans:
        realestate["hh_loan"] = {"meta": {"name": "가계대출", "unit": "%",
                                          "source": "한국은행 ECOS 예금은행 지역별 가계대출(말잔)의 전년 같은 달 대비"},
                                 "data": loans}

    if cache.get("migration"):   # 인구이동 탭 (시·군·구끼리 오간 사람 수, 최신 연도)
        realestate["migration"] = cache["migration"]
    if cache.get("population"):   # 지역 목록 정렬용 (차트에는 안 그림)
        realestate["population"] = cache["population"]
    if cache.get("conv"):
        realestate["conv"] = {"meta": {"name": "전월세전환율", "unit": "%",
                                       "source": "한국부동산원 전월세전환율(아파트)"},
                              "data": cache["conv"]}
    # 공급물량: 아파트 인허가(당월)·착공, 공동주택 분양 — 시·도 단위, 단위 호
    for sid, name, src in (("supply_permit", "인허가", "국토교통부 주택건설 인허가실적(아파트, 월별 누계에서 당월 계산)"),
                           ("supply_start", "착공", "국토교통부 주택건설 착공실적(아파트)"),
                           ("supply_sale", "분양", "국토교통부 공동주택 분양실적(분양+임대+조합)")):
        d = (cache.get("supply") or {}).get(sid.split("_")[1])
        if d:
            realestate[sid] = {"meta": {"name": name, "unit": "호", "source": src}, "data": d}
    if cache.get("supply_size"):   # 평형별 인허가 (연도별, 전체 주택)
        realestate["supply_size"] = {"meta": {"name": "평형별 인허가", "unit": "호", "source": "국토교통부 주택규모별 주택건설 인허가실적"},
                                     "data": cache["supply_size"]}
    # 대출 금리 두 개는 전국 공통 값 (전월세전환율 차트에서 함께 봄)
    for sid, rid, name in (("mort_rate", "kr_mortgage", "주택담보대출"), ("jeonse_rate", "kr_jeonse_loan", "전세자금대출")):
        if raw.get(rid) and rid not in sample_ids:
            realestate[sid] = {"meta": {"name": name, "unit": "%", "national": True,
                                        "source": f"한국은행 ECOS 예금은행 {name} 금리(신규취급액)"},
                               "data": {"전국": _pack(raw[rid])}}

    errors = [*cache.get("errors", []), *stopped(out, realestate, today)]
    n_sample = sum(1 for v in out.values() if v["sample"])
    mode = "sample" if n_sample == len(out) else ("mixed" if n_sample else "live")
    return {
        "updated_at": datetime.fromtimestamp(cache["fetched_at"]).strftime("%Y-%m-%d %H:%M"),
        "mode": mode,
        "errors": errors,
        "series": out,
        "realestate": realestate,
        "policy_news": cache.get("policy_news") or [],
    }


def fetch_loans(key: str, today: date) -> dict:
    """{'대구광역시': [('2003-10-01', 잔액 십억원), ...], ...} 예금은행 가계대출 (151Y003, 시·도).
    2026.07부터 '전남광주'도 나오지만 광주·전남이 따로도 계속 나와서 묶음은 뺀다."""
    rows = fetch_ecos_regions(key, "151Y003", "M", "1111000", date(2003, 10, 1), today)
    out = {kosis.SIDO[n]: s for n, s in rows.items() if n in kosis.SIDO and n != "전남광주"}
    if "부산광역시" not in out:
        raise SourceError("ECOS 151Y003: 지역별 가계대출 자료가 비어 있음")
    return out


def _pack(points) -> list:
    """[(YYYY-MM-01, 값)] → [1986.01 기준 시작월번호, [값...]] (KB 부동산 자료와 같은 모양)."""
    idx = {(int(d[:4]) - 1986) * 12 + int(d[5:7]) - 1: v for d, v in points}
    lo, hi = min(idx), max(idx)
    return [lo, [idx.get(m) for m in range(lo, hi + 1)]]


def build_unsold(raw: dict, sample_ids: set, kosis_data: dict | None = None) -> dict:
    """미분양 (부동산 탭용).

    KOSIS 자료가 있으면 그것(2000~, 시·군·구, 준공 후 미분양 포함)을 쓰고,
    없으면 ECOS(2007~, 시·도)로 대신한다. ECOS 쪽 광주는 '전남광주'(2026.07~)를 이어 붙인다.
    """
    if kosis_data and kosis_data.get("unsold"):
        src = "국토교통부 미분양주택현황 (통계청 KOSIS)"
        return {
            "unsold": {"meta": {"name": "미분양", "unit": "호", "source": src}, "data": kosis_data["unsold"],
                       "annual_until": "2006-12"},   # 2000~2006은 매년 12월 값만, 2007~ 매달
            "unsold_done": {"meta": {"name": "준공후미분양", "unit": "호", "source": src},
                            "data": kosis_data.get("unsold_done", {})},
        }
    data, joined = {}, None
    for code, key in UNSOLD_REGIONS.items():
        pts = raw.get(f"unsold_{code}") or []
        if key == "전남광주" or not pts:
            continue
        pts = list(pts)
        if key == "광주광역시":
            extra = [p for p in raw.get("unsold_I410T") or [] if p[0] > pts[-1][0]]
            if extra:
                joined = extra[0][0][:7]
                pts += extra
        data[key] = _pack(pts)
    return {"unsold": {
        "meta": {"name": "미분양", "unit": "호", "source": "국토교통부 미분양주택현황 (한국은행 ECOS)"},
        "data": data,
        "sample": any(f"unsold_{c}" in sample_ids for c in UNSOLD_REGIONS),
        "joined": {"광주광역시": {"from": "전남광주(광주+전남)", "since": joined}} if joined else {},
        "ended": {"전라남도": "2026.06 이후로는 광주와 합친 '전남광주'로만 발표되어 전라남도 단독 값이 없습니다."},
    }}


def _q_last_day(d: str) -> date:
    y, m = int(d[:4]), int(d[5:7]) + 3  # 분기 시작월 + 3 = 다음 분기 시작월
    if m > 12:
        y, m = y + 1, m - 12
    return date(y, m, 1) - timedelta(days=1)
