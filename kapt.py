"""공동주택관리정보(K-apt) 단지 자료로 시·군·구별 아파트 입주물량(사용승인 기준)을 센다.

- 단지 목록   AptListService4/getTotalAptList4        (전국 약 2.2만 단지, 한 번에 1,000개)
- 단지 정보   AptBasisInfoServiceV5/getAphusBassInfoV5 (단지마다 한 번: 사용승인일·세대수·종류)

세는 규칙 (사용자와 정함, 2026-12-07 · 부산을 참고 사이트 단지 목록과 맞춰 봄):
  · 아파트·주상복합만 센다. 도시형생활주택·연립주택은 뺀다
  · 임대는 공공·민간 모두 넣는다
  · 자료에 잡히는 단지는 작아도 넣고, 자료에 없는 단지를 따로 채우지는 않는다
  · 세대수는 '세대수(kaptdaCnt)'를 먼저 쓰고, 0이면 '호수(hoCnt)'를 쓴다
    (최근 대단지는 세대수 칸이 비어 있는 곳이 많다. 호수에는 상가·오피스텔이 섞일 수 있어 두 번째로만 쓴다)
    원본이 같은 세대를 두 번 더한 단지는 호수로 바로잡는다 (households 참고)
  · 사용승인일의 달로 묶는다 (실제 입주보다 0~2달 이를 수 있다)

단지 정보 API는 하루 5,000번까지라 처음 전국을 받는 데 며칠 걸린다.
받은 단지는 cache/kapt.json에 남기고, 다음에는 아직 안 받은 단지만 이어서 받는다.

2026-12-14부터 받기는 GitHub Actions(kapt.yml, 매일 00:10)가 맡는다 (PC를 꺼 두면 못 받아서 옮김).
결과는 kapt-data 브랜치에 저장되고, 내 PC 서버는 거기서 복사만 해 온다 (mirror).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

import portal

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "kapt.json"
# GitHub Actions(kapt.yml)가 매일 받아 두는 곳. 내 PC 서버는 여기서 복사만 해 온다 (하루 한도를 같이 쓰지 않게)
STATE_URL = "https://raw.githubusercontent.com/awh9404/see-ryvuunoo/kapt-data/kapt_state.json"
LIST_URL = "https://apis.data.go.kr/1613000/AptListService4/getTotalAptList4"
INFO_URL = "https://apis.data.go.kr/1613000/AptBasisInfoServiceV5/getAphusBassInfoV5"
VERSION = 1
LIST_DAYS = 7           # 단지 목록은 이만큼 지나면 다시 받는다 (새 단지 찾기)
GAP_S = 0.5             # 단지 정보 요청 사이 간격 (빨리 부르면 429로 거절된다)
KINDS = ("아파트", "주상복합")
MAX_STREAK = 10         # 이만큼 연달아 실패하면(서버 점검·먹통) 그날은 멈춘다
GIVE_UP = 5             # 한 단지가 이만큼(서로 다른 날) 실패하면 포기 — 그 단지 하나 때문에 구 전체가 안 나오는 걸 막는다
AREAS = ("kaptMparea60", "kaptMparea85", "kaptMparea135", "kaptMparea136")   # 전용 ~60 / ~85 / ~135 / 135㎡ 초과 세대수
AREA_FIRST = ("27",)    # 급지 탭 평형 분포용: 면적 없이 받아 둔 단지를 가장 먼저 다시 받을 시·도 (대구, 사용자 요청 2026-12-15)
LIMIT_WORDS = ("LIMITED_NUMBER_OF_SERVICE_REQUESTS", "SERVICE_KEY_IS_NOT_REGISTERED", "SERVICE_ACCESS_DENIED")


class LimitReached(Exception):
    """하루 호출 한도 초과·키 문제 → 오늘은 그만."""


class Transient(Exception):
    """서버 일시 오류 → 그 단지는 다음에 다시."""


def _get(url: str, params: dict, key: str) -> dict:
    q = urllib.parse.urlencode({"serviceKey": key, "_type": "json", **params})
    for i in range(4):
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
                return parse(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            # 하루 한도 초과도 429로 온다 (본문에 LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR).
            # 이걸 '너무 빨리 부름'으로 알고 기다렸다 다시 부르면 헛돌기만 하므로 본문을 보고 바로 멈춘다
            try:
                text = e.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                text = ""
            if any(w in text for w in LIMIT_WORDS):
                raise LimitReached(text[:120]) from None
            if e.code == 429:            # 너무 빨리 불렀다 → 쉬었다가 다시
                time.sleep(10 * (i + 1))
                continue
            if e.code not in (500, 502, 503, 504):
                raise Transient(f"HTTP {e.code}") from e
        except Transient:
            pass                         # HTTP_ERROR(04) 같은 일시 오류는 다시 부르면 대개 받아진다
        except OSError:
            pass
        time.sleep(3 * (i + 1))
    raise Transient("여러 번 다시 시도해도 실패")


def parse(body: str) -> dict:
    """응답 본문 → body 부분. 한도·키 문제면 LimitReached, 일시 오류면 Transient."""
    try:
        d = json.loads(body)
    except ValueError:
        d = None
    if isinstance(d, dict) and "response" in d:
        head = d["response"].get("header") or {}
        if str(head.get("resultCode", "00")) not in ("00", "000"):
            raise Transient(f"{head.get('resultCode')} {head.get('resultMsg')}")
        return d["response"].get("body") or {}
    text = body if isinstance(body, str) else ""
    if any(w in text for w in LIMIT_WORDS):
        raise LimitReached(text[:120])
    raise Transient(text[:120] or "빈 응답")


def _num(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def households(rec: dict) -> int:
    """세대수 칸을 먼저, 0이면 호수 칸.
    2026-12-16 무렵부터 K-apt가 같은 세대를 평형 칸 두 곳에 넣고 그 합을 세대수로 주는 단지가 많다
    (예: 1,120세대 → [0, 1120, 1120, 0] = 2,240). 그런 단지는 호수로 바로잡는다.
    호수가 제일 큰 평형 칸보다 훨씬 적으면 호수 쪽이 틀린 것이라 쓰지 않는다."""
    da, ho = _num(rec.get("da")), _num(rec.get("ho"))
    area = rec.get("area") or []
    top = max(area, default=0)
    if da > ho > 0 and da == sum(area) and sum(x > 0 for x in area) >= 2 and ho >= top * 0.9:
        return max(ho, top)
    return da or ho or sum(area)


def areas(rec: dict) -> list[int] | None:
    """평형별 세대수 [~60, ~85, ~135, 135㎡ 초과]. 합이 세대수와 안 맞으면 바로잡고, 못 바로잡으면 None.
    원본이 두 번 넣은 세대는 늘 뒤쪽(큰 평형) 칸에 붙는다 → 작은 평형부터 더해 세대수가 되는 데까지만 쓴다.
    (2026-12-17 확인: 84㎡ 실거래가 있는 단지 370곳 중 368곳, 전용면적 합계로 본 90곳 모두와 맞음)"""
    area, n = rec.get("area") or [], households(rec)
    near = lambda s: abs(s - n) <= max(3, n * 0.03)
    if not any(area) or near(sum(area)):
        return list(area) if any(area) else None
    for i in range(1, len(area)):
        if near(sum(area[:i])):
            return area[:i] + [0] * (len(area) - i)
    return None


def pick(item: dict) -> dict:
    """단지 정보에서 필요한 것만."""
    return {"name": (item.get("kaptName") or "").strip(), "bjd": str(item.get("bjdCode") or ""),
            "use": str(item.get("kaptUsedate") or "").strip(), "da": _num(item.get("kaptdaCnt")),
            "ho": _num(item.get("hoCnt")), "kind": (item.get("codeAptNm") or "").strip(),
            "sale": (item.get("codeSaleNm") or "").strip(), "area": [_num(item.get(k)) for k in AREAS]}


def empty_state() -> dict:
    return {"version": VERSION, "list_at": None, "codes": {}, "info": {}, "fail": {}}


def fetch_list(key: str) -> dict[str, str]:
    """전국 단지 목록 → {단지코드: 법정동코드}."""
    out, page = {}, 1
    while True:
        b = _get(LIST_URL, {"pageNo": page, "numOfRows": 1000}, key)
        items = b.get("items") or []
        if isinstance(items, dict):
            items = items.get("item") or []
        if isinstance(items, dict):
            items = [items]
        total = _num(b.get("totalCount"))
        if not items and (page - 1) * 1000 < total:
            raise Transient(f"빈 쪽 {page} (전체 {total}개)")
        for it in items:
            if it.get("kaptCode"):
                out[it["kaptCode"]] = str(it.get("bjdCode") or "")
        if page * 1000 >= total or not items:
            return out
        page += 1


def gave_up(state: dict) -> set[str]:
    """여러 날 계속 실패해서 포기한 단지 (목록에는 있는데 정보가 안 나오는 단지)."""
    return {c for c, n in (state.get("fail") or {}).items() if n >= GIVE_UP and c not in state.get("info", {})}


def todo(state: dict) -> list[str]:
    """받을 단지: ① AREA_FIRST 시·도(안 받은 곳 + 면적 없이 받은 곳) ② 나머지 안 받은 단지 (입주물량)
    ③ 면적 없이 받은 아파트 중 공시가격 자료(apt_area.csv)에도 없는 곳 (급지 탭 평형 분포에 꼭 필요)
    ④ 나머지 면적 없이 받은 단지. 각각 실패가 적은 것부터, 포기한 단지는 뺌."""
    import gongsi   # gongsi가 kapt를 쓰므로 여기서 부른다
    have = gongsi.load()
    skip, info = gave_up(state), state["info"]
    left = [c for c in state["codes"] if "area" not in info.get(c, {}) and c not in skip]
    rank = lambda c: 0 if str(state["codes"][c]).startswith(AREA_FIRST) else 1 if c not in info \
        else 2 if c not in have and info[c].get("kind") in KINDS else 3  # noqa: E731
    return sorted(left, key=lambda c: (rank(c), state["fail"].get(c, 0)))


def update(key: str, state: dict | None, max_calls: int = 20000, deadline_s: float = 6 * 3600,
           save=None, log=print, today: date | None = None) -> dict:
    """목록이 오래됐으면 다시 받고, 정보 없는 단지를 한도 안에서 받는다.
    하루 한도(5,000번)에 닿으면 서버가 알려 주므로 바로 멈춘다 → 한도를 남김없이 쓴다 (max_calls는 안전장치)."""
    state = state if state and state.get("version") == VERSION else empty_state()
    today = today or date.today()
    listed = state.get("list_at")
    if not listed or (today - date.fromisoformat(listed)).days >= LIST_DAYS:
        try:
            codes = fetch_list(key)
        except (Transient, LimitReached) as e:
            codes = None
            log(f"단지 목록을 못 받아 이전 목록으로 계속: {e}")
        old = len(state.get("codes") or {})
        if codes is not None and len(codes) < old * 0.9:
            # 목록이 갑자기 크게 줄면 서버가 덜 준 것 → 이전 목록 유지 (줄어든 만큼 구가 '다 받음'으로 잘못 나오는 걸 막음)
            log(f"단지 목록이 {old:,} → {len(codes):,}개로 크게 줄어 이전 목록을 그대로 씀")
            codes = None
        if codes is not None:
            state["codes"] = codes
            state["list_at"] = today.isoformat()
            log(f"단지 목록 {len(codes):,}개")
        elif not state.get("codes"):
            state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            if save:
                save(state)
            return state                 # 받은 목록이 아예 없으면 오늘은 할 일이 없다
    start, calls, streak = time.time(), 0, []
    for code in todo(state):
        if calls >= max_calls or time.time() - start > deadline_s:
            break
        calls += 1
        try:
            item = (_get(INFO_URL, {"kaptCode": code}, key).get("item")) or {}
            if not item:
                raise Transient("빈 단지 정보")
            state["info"][code] = pick(item)
            state["fail"].pop(code, None)
            streak = []
        except Transient as e:
            if code not in state["info"]:     # 면적만 다시 받는 단지는 이미 받은 정보가 있으니 실패로 세지 않는다
                state["fail"][code] = state["fail"].get(code, 0) + 1
            streak.append(code)
            if len(streak) >= MAX_STREAK:     # 연달아 실패 = 서버가 멈춤 → 오늘은 그만
                # 단지 탓이 아니므로 이번에 센 실패는 되돌린다 (안 그러면 멀쩡한 단지가 포기 쪽으로 밀린다)
                for c in streak:
                    if c not in state["fail"]:
                        continue
                    state["fail"][c] -= 1
                    if state["fail"][c] <= 0:
                        del state["fail"][c]
                log(f"{len(streak)}개 연달아 실패해서 멈춤: {e}")
                break
        except LimitReached as e:
            log(f"오늘 한도에 닿아 멈춤: {e}")
            break
        if save and calls % 200 == 0:
            save(state)
            log(f"진행 {len(state['info']):,} / {len(state['codes']):,}")
        time.sleep(GAP_S)
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")   # 작업이 돈 시각 (멈췄는지는 stale.py가 본다)
    if save:
        save(state)
    return state


def progress(state: dict) -> dict:
    n = len(state.get("codes") or {})
    got = sum(1 for c in (state.get("codes") or {}) if c in state.get("info", {}))
    skip = len(gave_up(state) & set(state.get("codes") or {}))
    return {"단지": n, "받음": got, "남음": n - got - skip, "실패중": len(state.get("fail") or {}) - skip, "포기": skip}


def monthly(state: dict) -> dict[str, dict[str, int]]:
    """시군구코드(5자리) → {'YYYY-MM': 입주 세대수}. 세는 규칙은 맨 위 설명 참고."""
    out: dict[str, dict[str, int]] = {}
    for code, rec in (state.get("info") or {}).items():
        if rec.get("kind") not in KINDS:
            continue
        use = rec.get("use") or ""
        n = households(rec)
        sgg = (rec.get("bjd") or state.get("codes", {}).get(code) or "")[:5]
        if len(use) < 6 or not use[:6].isdigit() or not n or len(sgg) != 5:
            continue
        ym = f"{use[:4]}-{use[4:6]}"
        out.setdefault(sgg, {})
        out[sgg][ym] = out[sgg].get(ym, 0) + n
    return out


# ── 화면용: 실적(K-apt) + 앞으로 2년 예정(한국부동산원·R114 입주예정물량) ─────────────
FROM_YEAR = 2005        # 그 전은 고정해 둔 옛날 숫자(data/ipju_old.json)로 보여준다 (load_old)
PLAN_LAG = 3            # 예정 자료는 이번 달 3달 전부터 (그 전 달은 K-apt 실적이 채운다)


def load_old(names: dict[str, str], path: Path | None = None) -> dict[str, dict]:
    """2004년까지의 옛날 입주물량 → {지역 경로: {'from': 1986, 'n': [...], 'census_until': 1994}}.
    1986~1994년은 통계청 주택총조사(시·도만), 1995~2004년은 K-apt 단지 합을 2026-12-31 값으로 고정한 것
    (재건축으로 단지가 목록에서 빠져도 옛날 숫자가 줄지 않게). 통계청 값이 없는 지역은 1995년부터.
    울산·세종은 그때 경상남도·충청남도 안에 있어서, 지금 그 땅에 있는 K-apt 단지 수(split)를 떼어 준다 (더하면 통계청 합계 그대로)."""
    import molit
    try:
        f = json.loads((path or ROOT / "data" / "ipju_old.json").read_text(encoding="utf-8"))
        size = FROM_YEAR - f["kapt_from"]
        sums: dict[str, list[int]] = {}
        for s, nm in names.items():
            v = f["kapt"].get(s) or [0] * size
            p = molit.region_path(nm)
            for i in range(1, len(p) + 1):
                k = "/".join(p[:i])
                sums[k] = [a + b for a, b in zip(sums.get(k) or [0] * size, v)]
        census = dict(f["census"])
        split = f.get("split") or {}
        for s in split.values():
            census[s["in"]] = [a - b for a, b in zip(census[s["in"]], s["n"])]
        out = {}
        for k, v in sums.items():
            if k in split:
                out[k] = {"from": f["census_from"], "n": split[k]["n"] + v}
                continue
            c = census.get(k)
            out[k] = {"from": f["census_from"], "n": c + v, "census_until": f["kapt_from"] - 1} if c else {"from": f["kapt_from"], "n": v}
        return out
    except (OSError, ValueError, KeyError) as e:
        print(f"옛날 입주물량을 못 읽음 (2005년부터만 보여줌): {type(e).__name__}")
        return {}


def load_names() -> dict[str, str]:
    """{시군구코드: '부산광역시 해운대구'} (거래량·인허가와 같은 코드 목록)."""
    import molit
    return molit.load_codes()


# 2026 행정구역 개편: 예정 자료는 옛 이름으로 적혀 있다 → 새 이름으로 바꿔서 지역을 찾는다
YEONGJONG = {"중산동", "운남동", "운서동", "운북동", "을왕동", "남북동", "덕교동", "무의동"}                # 옛 인천 중구 → 영종구 (나머지는 제물포구)
GEOMDAN = {"금곡동", "당하동", "대곡동", "마전동", "백석동", "불로동", "오류동", "왕길동", "원당동"}        # 옛 인천 서구 → 검단구 (나머지는 서해구)


def now_address(addr: str) -> str:
    w = addr.split()
    if len(w) < 2:
        return addr
    if w[0] in ("광주광역시", "전라남도"):
        w[0] = "전남광주통합특별시"
    elif w[0] == "인천광역시":
        dong = w[2] if len(w) > 2 else ""
        if w[1] == "동구":
            w[1] = "제물포구"
        elif w[1] == "중구":
            w[1] = "영종구" if dong in YEONGJONG else "제물포구"
        elif w[1] == "서구":
            w[1] = "검단구" if dong in GEOMDAN else "서해구"
    return " ".join(w)


def load_plan(names: dict[str, str], path: Path | None = None) -> list[dict]:
    """입주예정 CSV → [{sgg, ym, n, name}] (도시형생활주택·입주월 미정은 뺀다)."""
    import csv
    try:
        f = (path or portal.path("plan")).open(encoding="utf-8-sig")   # data.go.kr 15111714 (반기마다 새 파일, portal.py)
    except OSError:
        return []
    by_name = sorted(((v, k) for k, v in names.items()), key=lambda x: -len(x[0]))
    out = []
    with f:
        for r in csv.DictReader(f):
            ym, name, addr = (r.get("입주예정월") or "").strip(), (r.get("아파트명") or "").strip(), now_address(r.get("주소") or "")
            n = _num(r.get("세대수"))
            if "도시형" in name or len(ym) != 7 or ym.endswith("-00") or not n:
                continue
            sgg = next((k for v, k in by_name if addr.startswith(v + " ")), None)
            if sgg:
                out.append({"sgg": sgg, "ym": ym, "n": n, "name": name})
    return out


def _bigrams(s: str) -> set:
    import re
    s = re.sub(r"\(.*?\)|[\s·.,\-]|아파트|부산|단지", "", s or "").lower()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def same_name(a: set, b: set) -> bool:
    """이름이 같은 단지인지: 두 글자 조각이 3개 이상 겹치고, 짧은 쪽 이름의 60% 이상이 겹쳐야 한다.
    (3개만 보면 '힐스테이트 DMC'↔'힐스테이트메디알레', '평택화양 신영지웰'↔'평택화양동문'처럼
    지역·브랜드만 같은 다른 단지를 같은 단지로 봐서 예정 물량이 빠졌다. 2026-12-19 점검에서 찾음)"""
    k = len(a & b)
    return k >= 3 and k >= 0.6 * min(len(a), len(b))


def _months(ym: str) -> int:
    return int(ym[:4]) * 12 + int(ym[5:7]) - 1


def complete_sgg(state: dict) -> set[str]:
    """단지 정보를 다 받은 시군구 (하나라도 안 받았으면 합계가 모자라므로 화면에 안 낸다).
    여러 날 실패해서 포기한 단지는 받은 것으로 친다 (그 단지 하나 때문에 구 전체가 영영 안 나오지 않게)."""
    have, total = {}, {}
    skip = gave_up(state)
    for code, bjd in (state.get("codes") or {}).items():
        s = str(bjd)[:5]
        total[s] = total.get(s, 0) + 1
        if code in state.get("info", {}) or code in skip:
            have[s] = have.get(s, 0) + 1
    return {s for s in total if have.get(s, 0) == total[s]}


def output(state: dict, plan: list[dict] | None = None, today: date | None = None, sale_rows: list[dict] | None = None) -> dict:
    """{'series': {지역 경로: {'from': 2005, 'actual': [...], 'plan': [...], 'sale': [...]}}} — 연도별 세대수.
    다 받은 시군구만 내고, 위 지역(시·도, 구가 있는 시)은 아래 시군구가 다 받아졌을 때 합계.
    sale_rows: 청약홈 분양 공고(applyhome.py). 입주예정 파일(plan)이 끝난 다음 달부터만 'sale'로 센다."""
    import applyhome
    import molit
    today = today or date.today()
    names = load_names()
    plan = load_plan(names) if plan is None else plan
    listed = {str(b)[:5] for b in (state.get("codes") or {}).values()}
    done = complete_sgg(state) | ({s for s in names if s not in listed} if listed else set())   # 단지가 하나도 없는 곳은 0
    # 실적: 시군구 × 연도. 예정과 겹치는지 보려고 단지별로도 남긴다
    actual: dict[str, dict[int, int]] = {}
    units: dict[str, list[tuple[int, int, set]]] = {}
    codes = state.get("codes") or {}
    for code, rec in (state.get("info") or {}).items():
        if rec.get("kind") not in KINDS or (codes and code not in codes):   # 목록에서 빠진 단지(코드 바뀜 등)는 두 번 세지 않게 뺌
            continue
        use, n = rec.get("use") or "", households(rec)
        sgg = (rec.get("bjd") or str(state.get("codes", {}).get(code, "")))[:5]
        if len(use) < 6 or not use[:6].isdigit() or not n or sgg not in done:
            continue
        y = int(use[:4])
        actual.setdefault(sgg, {})
        actual[sgg][y] = actual[sgg].get(y, 0) + n
        units.setdefault(sgg, []).append((_months(f"{use[:4]}-{use[4:6]}"), n, _bigrams(rec.get("name"))))
    # 예정: 같은 시군구에 사용승인이 ±6달 안이고 세대수가 같거나 이름이 비슷한 K-apt 단지가 있으면 이미 실적 (두 번 안 셈)
    cut = today.year * 12 + today.month - 1 - PLAN_LAG
    planned: dict[str, dict[int, int]] = {}
    for p in plan:
        if p["sgg"] not in done or _months(p["ym"]) < cut:
            continue
        pm, pb = _months(p["ym"]), _bigrams(p["name"])
        if any(abs(m - pm) <= 6 and (n == p["n"] or same_name(b, pb)) for m, n, b in units.get(p["sgg"], [])):
            continue
        y = int(p["ym"][:4])
        planned.setdefault(p["sgg"], {})
        planned[p["sgg"]][y] = planned[p["sgg"]].get(y, 0) + p["n"]
    # 분양 공고: 입주예정 파일이 끝난 다음 달부터 (같은 기간을 두 자료로 세지 않게)
    plan_until = max((p["ym"] for p in plan), default=None)
    sale_after = plan_until or f"{today.year}-{today.month:02d}"
    sold: dict[str, dict[int, int]] = {}
    plans: dict[str, list] = {}
    for p in plan:
        plans.setdefault(p["sgg"], []).append((_months(p["ym"]), p["n"], _bigrams(p["name"])))
    for p in applyhome.pick(sale_rows or [], names, now_address):
        if p["sgg"] not in done or p["ym"] <= sale_after:
            continue
        # 입주예정 파일에 이미 있는 단지(입주가 밀려 공고의 입주월이 파일 끝을 넘은 것)는 두 번 안 셈:
        # 같은 시군구, 입주월 1년 안, 세대수가 같거나 / 이름이 거의 같고(90%) 세대수 차이 10% 안
        sm, sb = _months(p["ym"]), _bigrams(p["name"])
        if any(abs(m - sm) <= 12 and (n == p["n"] or (len(b & sb) >= 0.9 * max(1, min(len(b), len(sb)))
                                                          and abs(n - p["n"]) <= 0.1 * max(n, p["n"])))
               for m, n, b in plans.get(p["sgg"], [])):
            continue
        y = int(p["ym"][:4])
        sold.setdefault(p["sgg"], {})
        sold[p["sgg"]][y] = sold[p["sgg"]].get(y, 0) + p["n"]
    last = max([today.year] + [y for d in planned.values() for y in d] + [y for d in sold.values() for y in d])
    sums: dict[str, list[dict]] = {}
    members: dict[str, set] = {}
    for s, nm in names.items():
        path = molit.region_path(nm)
        for i in range(1, len(path) + 1):
            p = "/".join(path[:i])
            members.setdefault(p, set()).add(s)
            a, b, c = sums.setdefault(p, [{}, {}, {}])
            for y, v in actual.get(s, {}).items():
                a[y] = a.get(y, 0) + v
            for y, v in planned.get(s, {}).items():
                b[y] = b.get(y, 0) + v
            for y, v in sold.get(s, {}).items():
                c[y] = c.get(y, 0) + v
    years = range(FROM_YEAR, last + 1)
    series = {p: {"from": FROM_YEAR, "actual": [a.get(y, 0) for y in years], "plan": [b.get(y, 0) for y in years],
                  "sale": [c.get(y, 0) for y in years]}
              for p, (a, b, c) in sums.items() if members[p] <= done}
    for p, o in load_old(names).items():
        if p in series:
            series[p]["old"] = o
    return {"series": series, "progress": progress(state), "plan_file": portal.path("plan").name if plan else None,
            "plan_until": plan_until, "sale_after": sale_after if sold else None}


def load_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_cache(state: dict) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for i in range(5):
        try:
            tmp.replace(CACHE)
            return
        except PermissionError:          # 윈도우: 서버가 그 순간 파일을 읽고 있으면 바꿔치기가 막힌다 → 잠깐 뒤 다시
            time.sleep(1 + i)
    tmp.replace(CACHE)


# ── 내 PC 서버용: GitHub에 쌓인 상태를 복사해 온다 ────────────────────────
_running = threading.Event()


def newer(remote: dict | None, local: dict | None) -> bool:
    """GitHub 상태로 바꿔도 되나: 형식이 맞고, 받은 단지가 내 PC보다 적지 않을 때만 (뒤로 가지 않게)."""
    if not remote or remote.get("version") != VERSION or not isinstance(remote.get("info"), dict):
        return False
    return len(remote["info"]) >= len((local or {}).get("info") or {})


def mirror() -> dict | None:
    """GitHub(kapt-data 브랜치)의 입주물량 상태. 실패하면 None."""
    try:
        with urllib.request.urlopen(STATE_URL, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def refresh_in_background(hours: float = 6) -> None:
    """오래됐으면 뒤에서 GitHub 상태를 복사해 온다 (화면은 기다리지 않게). 내 PC는 API를 직접 부르지 않는다."""
    st = load_cache()
    if (st and st.get("checked_at") and time.time() - st["checked_at"] < hours * 3600) or _running.is_set():
        return
    _running.set()

    def run():
        try:
            portal.mirror()          # 입주예정·공시가격 파일 새 판
            local = load_cache()
            remote = mirror()
            s = remote if newer(remote, local) else local
            if s:
                s["checked_at"] = time.time()
                save_cache(s)
        finally:
            _running.clear()
    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    # 직접 실행: GitHub Actions(kapt.yml)가 매일, 또는 내 PC에서 (python kapt.py)
    # 키: 환경변수 DATAGOKR_TRADE_KEY → 없으면 config.json. KAPT_DEADLINE_S: 이 시간(초)이 지나면 저장하고 멈춤
    import os
    key = os.environ.get("DATAGOKR_TRADE_KEY")
    if not key:
        key = json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("datagokr_trade_key", "")
    if not key:
        raise SystemExit("data.go.kr 키가 없습니다")
    portal.mirror()   # 공시가격에 있는 단지는 면적을 급히 안 받아도 되므로 최신 판을 먼저
    s = update(key, load_cache(), save=save_cache, deadline_s=float(os.environ.get("KAPT_DEADLINE_S", 6 * 3600)),
               log=lambda m: print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True))
    print(json.dumps(progress(s), ensure_ascii=False))
