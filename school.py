"""학군: 법정동 이름표, 학원 주소 → 법정동 묶기, 학교알리미·나이스 받기와 상태 쌓기.

- 동 = 법정동. 읍·면은 읍·면까지 (리 코드는 끝 2자리를 00으로 올림)
- 국영수 학원 = 학원·교습소 + 개원 + 분야 '입시.검정 및 보습' (교습소는 2026-12-09부터 넣음. 예능·국제화 등 다른 분야는 뺌)
- 학교알리미 openApi.do (2026-12-08 확인): 2026년에 받은 키는 시·도 통째로 못 부른다 → sggCode(시군구 5자리) 필수.
  sidoCode = 시군구 앞 2자리 (광주·전남 합친 12도 그대로 통함), ADRCD_CD 앞 5자리 = 시군구 (어긋남 없음).
  apiType 0 = 학교 기본(종류 02 초·03 중·04 고), 09 = 학년별 학생·학급 수. 폐교는 09에 없어서 뺀다 —
  폐교 표시는 ABSCH_YN=Y (2026-12-09 은평구 확인: 폐교한 은혜초도 CLOSE_YN은 N, ABSCH_YN은 Y·ABSCH_YMD는 폐교일).
  pbanYr는 올해 → 아직 공시 전이면("공시되지 않은 항목") 작년.
  공개 API는 최근 3년치만 준다(2026-12-09 확인: 2023을 부르면 "최근 3년동안의 데이터를 제공합니다").
- 증감수 = 올해 6학년 − 3년 전 3학년 (같은 아이들, 2026-12-09 사용자 결정). 3년 전 3학년은 API에 없어서
  시군구를 받을 때마다 API의 가장 옛 해(올해−2) 3학년을 state["g3"]에 쌓아 두고(1년 뒤 '3년 전'이 된다),
  그보다 옛 해(처음 시작한 2023)는 공개용데이터 파일 → tools/make_grade3.py → data/grade3.csv.
  기준 해(3년 전)에 개교 3년이 안 된 학교는 학생이 차는 중이라 증감수를 비운다 (2026-12-09, 2023년 개교한 부산 명문초가
  2023년 3학년 0명 → 전국 4위로 올라와서). 개교일 = 개교기념일(FOAS_MEMRD), 없으면 설립일(FOND_YMD).
  전교생(1~6학년)이 기준 해의 2배 이상인 학교도 비운다 — 옛 학교 옆 새 아파트 입주(의정부 고산초 117→1,303명 등)라
  학군 신호가 아니어서 (2026-12-09 사용자 결정). 그래서 3년 전 자료는 [3학년, 1~6학년 합]으로 둔다.
- 나이스 acaInsTiInfo: 시·도교육청 17곳(광주 F10, 전남 Q10은 통합 뒤에도 따로) 코드로, 1000건씩.
"""
from __future__ import annotations

import csv
import http.client
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

import molit

ROOT = Path(__file__).resolve().parent
NAMES = ROOT / "data" / "bjdong_names.csv"
CACHE = ROOT / "cache" / "school.json"
CAREER = ROOT / "data" / "career.csv"
SNU_MED = ROOT / "data" / "snu_med.csv"
GRADE3 = ROOT / "data" / "grade3.csv"
ACHIEVE = ROOT / "data" / "achieve.csv"   # 중학교 국영수 평균점수 (tools/make_achieve.py)
SI_URL = "https://www.schoolinfo.go.kr/openApi.do"
NEIS_URL = "https://open.neis.go.kr/hub/acaInsTiInfo"
STATE_URL = "https://raw.githubusercontent.com/awh9404/see-ryvuunoo/school-data/school_state.json"
VERSION = 2
UNKNOWN = "?"
NEW_SCHOOL_YEARS = 3    # 증감수 기준 해에 개교한 지 이만큼이 안 됐으면 학생이 차는 중 → 증감수 비움
ACHIEVE_MIN_STUDENTS = 90   # 전교생이 이보다 적은 중학교는 학업성취 '-' (몇 명만 잘해도 평균이 튀어서, 2026-12-10 사용자 결정)
GROW_TIMES = 2          # 전교생이 기준 해의 이만큼 배 이상이면 새 아파트 입주 등 → 증감수 비움
REFRESH_DAYS = 30       # 시군구마다 이만큼 지나면 학교·학년을 다시 받는다
ACADEMY_DAYS = 6        # 학원은 이만큼 지나면 17곳 전부 다시 (at은 받기가 끝날 때 찍혀서, 7이면 매주 실행이 한 주씩 건너뜀)
KINDS = {"02": "초", "03": "중", "04": "고"}
# 시군구 앞 2자리 → 시·도교육청 (광주·전남은 합친 12가 두 교육청에 걸침)
OFFICES = {"11": ["B10"], "26": ["C10"], "27": ["D10"], "28": ["E10"], "12": ["F10", "Q10"], "30": ["G10"],
           "31": ["H10"], "36": ["I10"], "41": ["J10"], "51": ["K10"], "43": ["M10"], "44": ["N10"],
           "52": ["P10"], "46": ["Q10"], "47": ["R10"], "48": ["S10"], "50": ["T10"], "29": ["F10"]}
_lock = threading.Lock()
# 학원 주소에 옛 이름으로 남아 있는 시·도 → molit.load_codes()의 현재 이름
SIDO_ALIAS = {
    "강원도": "강원특별자치도",
    "전라북도": "전북특별자치도",
    "전북도": "전북특별자치도",
    "광주광역시": "전남광주통합특별시",
    "전라남도": "전남광주통합특별시",
    "전남도": "전남광주통합특별시",
}
_PAREN = re.compile(r"\(([^)]*)\)")


def dong_code(code10: str) -> str:
    """리 코드면 끝 2자리를 00으로 (읍·면 코드). 동 코드는 그대로."""
    return code10[:8] + "00"


def load_dong_index() -> tuple[dict[tuple[str, str], str], dict[str, str]]:
    """({(시군구5, 이름): code10}, {code10: 이름})"""
    by_name, by_code = {}, {}
    for line in NAMES.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or line.startswith("code10"):
            continue
        code, name = line.split(",", 1)
        by_name[(code[:5], name)] = code
        by_code[code] = name
    return by_name, by_code


def _dong_candidates(rdnma: str, rdnda: str) -> list[str]:
    """상세주소 괄호 안 동·가·읍·면 이름들(두 글자 이상), 그다음 도로명주소의 읍·면 단어."""
    out = []
    for group in _PAREN.findall(rdnda or ""):
        for name in group.split(","):
            name = name.strip()
            if len(name) > 1 and name.endswith(("동", "가", "읍", "면")):
                out.append(name)
    out += [w for w in (rdnma or "").split() if len(w) > 1 and w.endswith(("읍", "면"))]
    return out


def dong_of_academy(rdnma: str, rdnda: str) -> str | None:
    """첫 후보(괄호 안 이름 → 도로명주소 읍·면). 이름표로 가려내기는 academy_counts가 한다."""
    c = _dong_candidates(rdnma, rdnda)
    return c[0] if c else None


def _sgg_lookup(codes: dict[str, str]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """(전체 이름 → 코드, 시·도를 뺀 이름 → 코드들)"""
    tails: dict[str, list[str]] = {}
    for code, name in codes.items():
        tails.setdefault(name.split(" ", 1)[-1], []).append(code)
    return {name: code for code, name in codes.items()}, tails


def _sgg_of(rdnma: str, lookup) -> str | None:
    by_name, tails = lookup
    t = (rdnma or "").split()
    if not t:
        return None
    t[0] = SIDO_ALIAS.get(t[0], t[0])
    for n in (3, 2, 1):   # 시+구 → 시·군·구 → 세종처럼 시·도 하나
        code = by_name.get(" ".join(t[:n]))
        if code:
            return code
    for n in (2, 1):   # 시·도가 달라진 곳(경북 군위군 → 대구): 시군구 이름이 전국에서 하나뿐일 때만
        found = tails.get(" ".join(t[1:1 + n]), [])
        if len(found) == 1:
            return found[0]
    return None


def academy_counts(rows: list[dict], index) -> dict[str, dict[str, int]]:
    """국영수 학원·교습소 수 → {시군구5: {code10 또는 "?": 수}}. 시군구를 못 찾은 곳은 세지 않고, 동을 못 찾으면 "?"."""
    by_name, _ = index
    sgg_by_name = _sgg_lookup(molit.load_codes())
    out: dict[str, dict[str, int]] = {}
    for r in rows:
        if (r.get("ACA_INSTI_SC_NM") not in ("학원", "교습소") or r.get("REG_STTUS_NM") != "개원"
                or r.get("REALM_SC_NM") != "입시.검정 및 보습"):
            continue
        sgg = _sgg_of(r.get("FA_RDNMA", ""), sgg_by_name)
        if not sgg:
            continue
        code = UNKNOWN
        for dong in _dong_candidates(r.get("FA_RDNMA", ""), r.get("FA_RDNDA", "")):
            code = by_name.get((sgg, dong)) or by_name.get((sgg, re.sub(r"\d+", "", dong)))
            if code:
                break
        code = code or UNKNOWN
        out.setdefault(sgg, {})
        out[sgg][code] = out[sgg].get(code, 0) + 1
    return out


# ── 받기 ─────────────────────────────────────────────────────────────
class Transient(Exception):
    """빈 응답 등 일시 오류 → 그 시군구(교육청)만 다음에 다시. 메시지에 키·주소를 넣지 않는다."""


class OutOfTime(Exception):
    """deadline_s가 다 됨 → 하던 시군구·교육청은 없던 일로 (오류로 기록하지 않음)."""


class NotPublished(Transient):
    """그 연도에는 아직 공시 전."""


class TooOld(Transient):
    """공개 API가 주지 않는 옛 연도 (최근 3년만 준다)."""


def _open(url: str) -> bytes:
    """주소(키 포함)가 예외에 딸려 나가지 않게, 예외 블록 밖에서 새 Transient를 던진다."""
    fail = "응답 없음"
    for i in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (500, 502, 503, 504):
                fail = f"HTTP {e.code}"
                break
        except (OSError, http.client.HTTPException) as e:   # HTTPException: IncompleteRead·BadStatusLine 등 (OSError 아님)
            fail = f"응답 없음 ({type(e).__name__})"
        if i < 2:
            time.sleep(3 * (i + 1))
    raise Transient(fail)


def _json(raw: bytes) -> dict:
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise Transient("JSON 아님") from None
    if not isinstance(d, dict):
        raise Transient("JSON 아님")
    return d


def si_call(key: str, api_type: str, sgg5: str, knd: str, year: int | None = None) -> list[dict]:
    """학교알리미 한 시군구·한 종류. year를 안 주면 올해, 아직 공시 전이면 작년. 데이터 없음은 []."""
    if year is None:
        try:
            return si_call(key, api_type, sgg5, knd, date.today().year)
        except NotPublished:
            return si_call(key, api_type, sgg5, knd, date.today().year - 1)
    y = year
    q = urllib.parse.urlencode({"apiKey": key, "apiType": api_type, "pbanYr": y, "sidoCode": sgg5[:2],
                                "sggCode": sgg5, "schulKndCode": knd})
    d = _json(_open(SI_URL + "?" + q))
    if d.get("resultCode") == "success":
        return d.get("list") or []
    msg = str(d.get("resultMsg", ""))
    if key:
        msg = msg.replace(key, "")   # 응답이 키를 되돌려 주더라도 오류 메시지에 남지 않게
    if "데이터가 존재하지 않습니다" in msg:
        return []
    if "공시되지 않은" in msg:
        raise NotPublished(f"학교알리미: {y}년은 공시 전")
    if "최근 3년" in msg:
        raise TooOld(f"학교알리미: {y}년은 API로 못 받음 (최근 3년만)")
    raise Transient(f"학교알리미: {msg[:60]}")


def neis_call(key: str, atpt: str, stop_at: float = float("inf")) -> list[dict]:
    """한 시·도교육청의 학원·교습소 전부 (1000건씩)."""
    out, page = [], 1
    while True:
        if time.time() > stop_at:
            raise OutOfTime()
        q = urllib.parse.urlencode({"KEY": key, "Type": "json", "pIndex": page, "pSize": 1000,
                                    "ATPT_OFCDC_SC_CODE": atpt})
        d = _json(_open(NEIS_URL + "?" + q))
        code, bad = None, None
        try:   # 모양이 이상한 응답 → 이 교육청만 Transient (예외 이름만, 블록 밖에서 던진다)
            if "acaInsTiInfo" not in d:
                code = str((d.get("RESULT") or {}).get("CODE", "?"))
            else:
                parts = d["acaInsTiInfo"]
                total = int(parts[0]["head"][0]["list_total_count"])
                rows = parts[1].get("row", []) if len(parts) > 1 else []
                got = [{k: r.get(k) for k in ("ACA_INSTI_SC_NM", "REG_STTUS_NM", "REALM_SC_NM", "FA_RDNMA", "FA_RDNDA")}
                       for r in rows]
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
            bad = type(e).__name__
        if bad:
            raise Transient(f"나이스 {atpt}: 응답 모양 이상 ({bad})")
        if code is not None:
            if code == "INFO-200":
                return out
            raise Transient(f"나이스 {atpt}: {code.replace(key, '') if key else code}")
        if not got and len(out) < total:
            raise Transient(f"나이스 {atpt}: 빈 쪽 {page}")
        out += got
        if len(out) >= total:
            return out
        page += 1


# ── 졸업생 진로 (학교알리미 공개용데이터 엑셀 → tools/make_career.py → data/career.csv) ──
def _opt_int(v: str):
    v = v.strip()
    return int(v) if v else None


def load_career(path: Path | None = None) -> dict[str, dict]:
    """{"학교코드-종류": {"code", "y", "grad", "sci", "flang", "auto"}}. 고등학교는 sci·flang·auto가 None. 졸업자 0명도 그대로.
    키는 "학교코드-종류"(03 중, 04 고) — 중·고 병설은 학교코드가 같아도 따로 둔다."""
    out = {}
    for line in (path or CAREER).read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or line.startswith("code,"):
            continue
        code, y, knd, grad, sci, flang, auto = line.split(",")
        out[f"{code}-{knd}"] = {"code": code, "y": int(y), "grad": int(grad), "sci": _opt_int(sci), "flang": _opt_int(flang),
                     "auto": _opt_int(auto)}
    return out


def load_achieve(path: Path | None = None) -> dict[str, dict]:
    """data/achieve.csv → {"학교코드-03": {"y": 연도, "avg": 국영수 평균}}. 파일이 없거나 이상한 줄은 건너뜀."""
    try:
        text = (path or ACHIEVE).read_text(encoding="utf-8")
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or line.startswith("code,"):
            continue
        parts = line.split(",")
        try:
            out[f"{parts[0].strip()}-03"] = {"y": int(parts[1]), "avg": float(parts[5])}
        except (IndexError, ValueError):
            continue
    return out


def load_grade3(path: Path | None = None) -> dict[int, dict[str, list[int]]]:
    """data/grade3.csv (API가 주지 않는 옛 해) → {연도: {"학교코드-02": [3학년 수, 1~6학년 합]}}. 파일이 없으면 {}.
    합 칸이 없는 옛 모양 줄은 합을 None으로, 모양이 이상한 줄은 건너뛴다 (학군 화면이 통째로 멈추지 않게)."""
    try:
        text = (path or GRADE3).read_text(encoding="utf-8")
    except OSError:
        return {}
    out: dict[int, dict[str, list[int]]] = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or line.startswith("year,"):
            continue
        parts = line.split(",")
        try:
            y, code, n3 = int(parts[0]), parts[1].strip(), int(parts[2])
            total = int(parts[3]) if len(parts) > 3 and parts[3].strip() else None
        except (IndexError, ValueError):
            continue
        out.setdefault(y, {})[f"{code}-02"] = [n3, total]
    return out


# ── 상태 ─────────────────────────────────────────────────────────────
def empty_state() -> dict:
    """schools·grades·career의 키는 "학교코드-종류"(02 초·03 중·04 고) — 중·고 병설은 학교코드가 같다.
    모든 항목에 "code"(학교코드)가 들어 있다. schools: code, name, knd(초·중·고), sgg, dong, fond, coedu, lat, lng,
    opened(개교일 YYYYMMDD 또는 None).
    grades: code, y, s[6], per_class. career: code, y, grad, sci, flang, auto.
    g3: {"연도": {학교키: [3학년 학생 수, 1~6학년 합]}} — 증감수(3년 뒤 6학년 − 이 3학년)용, 최근 4개 해만."""
    return {"version": VERSION, "schools": {}, "grades": {}, "career": {}, "academy": {}, "achieve": {}, "g3": {},
            "sgg_done": {}, "errors": [], "updated_at": None}


def _sgg_codes() -> list[str]:
    return sorted(molit.load_codes())


def _num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _ymd(*vals) -> str | None:
    """처음으로 8자리 숫자인 날짜 (YYYYMMDD). 없으면 None."""
    for v in vals:
        v = str(v or "").strip()
        if len(v) == 8 and v.isdigit():
            return v
    return None


def _parse_sgg(sgg5: str, by_kind: dict[str, list], grade_rows: list, y: int) -> tuple[dict, dict]:
    schools, grades = {}, {}
    for knd, label in KINDS.items():
        for r in by_kind[knd]:
            if r.get("CLOSE_YN") == "Y" or r.get("ABSCH_YN") == "Y" or not r.get("SCHUL_CODE"):   # ABSCH_YN = 폐교
                continue
            adr = str(r.get("ADRCD_CD") or "")
            schools[f"{r['SCHUL_CODE']}-{knd}"] = {   # 중·고 병설은 SCHUL_CODE가 같아서 종류를 붙인다
                "code": r["SCHUL_CODE"], "name": r.get("SCHUL_NM"), "knd": label, "sgg": sgg5,
                "dong": dong_code(adr) if len(adr) == 10 else None,
                "fond": r.get("FOND_SC_CODE"), "coedu": r.get("COEDU_SC_CODE"),
                "lat": r.get("LTTUD"), "lng": r.get("LGTUD"), "opened": _ymd(r.get("FOAS_MEMRD"), r.get("FOND_YMD"))}
    for r in grade_rows:
        skey = f"{r.get('SCHUL_CODE')}-02"
        if skey in schools:
            per = r.get("COL_SUM")
            grades[skey] = {"y": y, "code": r["SCHUL_CODE"], "s": [_num(r.get(f"COL_S{i}")) for i in range(1, 7)],
                            "per_class": per if isinstance(per, (int, float)) else None}
    return schools, grades


def _fetch_sgg(key: str, sgg5: str, stop_at: float = float("inf")) -> tuple[dict, dict, tuple[int, dict]]:
    """한 시군구의 (학교, 학년별 — 연도 y 포함, (y−2, {학교키: 그해 3학년 수})). 하나라도 실패하면 Transient — 일부만 저장하지 않게.
    y−2가 API 범위 밖이라는 답(TooOld)만은 실패가 아니라 빈 자료로 본다.
    응답 모양이 이상해도(칸 없음·목록 아님 등) Transient — 그 시군구만 오류로 남고 나머지는 계속 받는다."""
    by_kind = {}
    for knd in KINDS:
        if time.time() > stop_at:
            raise OutOfTime()
        by_kind[knd] = si_call(key, "0", sgg5, knd)
    y = date.today().year
    if time.time() > stop_at:
        raise OutOfTime()
    try:
        rows = si_call(key, "09", sgg5, "02", y)
    except NotPublished:
        y -= 1
        if time.time() > stop_at:
            raise OutOfTime() from None
        rows = si_call(key, "09", sgg5, "02", y)
    old_y = y - 2   # API가 주는 가장 옛 해 — 쌓아 두면 내년에 '3년 전 3학년'이 된다
    if time.time() > stop_at:
        raise OutOfTime()
    try:
        old_rows = si_call(key, "09", sgg5, "02", old_y)
    except TooOld:
        old_rows = []
    bad = None
    try:
        schools, grades = _parse_sgg(sgg5, by_kind, rows, y)
        third = {k: [_num(r.get("COL_S3")), sum(_num(r.get(f"COL_S{i}")) for i in range(1, 7))]
                 for r in old_rows if (k := f"{r.get('SCHUL_CODE')}-02") in schools}
        return schools, grades, (old_y, third)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
        bad = type(e).__name__
    raise Transient(f"학교알리미 응답 모양 이상 ({bad})")


def _fetch_academy(key: str, only: list[str] | None, state: dict, stop_at: float) -> bool:
    """교육청마다 학원을 받아 학원 수를 고친다. 모든 교육청을 다 받았으면 True (하나라도 실패·시간 끝이면 False)."""
    offices = sorted({o for p in ({s[:2] for s in only} if only else OFFICES) for o in OFFICES.get(p, [])})
    rows, failed = [], False
    for atpt in offices:
        if time.time() > stop_at:
            failed = True
            state["errors"].append("학원: 시간이 모자라 일부 교육청은 다음에")
            break
        try:
            rows += neis_call(key, atpt, stop_at)
        except OutOfTime:   # 쪽 받는 도중에 시간 끝 → 옛 학원 수를 그대로 둔다
            state["errors"].append("학원: 시간이 모자라 다음에")
            return False
        except Transient as e:
            failed = True
            state["errors"].append(f"학원 {atpt}: {e}")
    if not rows and failed:
        return False
    ac = state["academy"] if isinstance(state.get("academy"), dict) else {}
    by_sgg = dict(ac.get("by_sgg") or {})
    by_sgg.update(academy_counts(rows, load_dong_index()))
    state["academy"] = {"at": ac.get("at", 0), "by_sgg": by_sgg}
    if not failed and not only:
        state["academy"]["at"] = time.time()
    return not failed


def update(keys: dict, state: dict | None, deadline_s: float = 1500, only: list[str] | None = None) -> dict:
    """학교·학년별은 30일 넘은 시군구(처음이면 전부)를 오래된 순서로, 학원은 6일 넘으면(매주 실행마다) 17곳 전부 받는다.

    keys: config.json과 같은 이름 {"schoolinfo_api_key", "neis_api_key"} (호출하는 쪽이 환경변수 SCHOOLINFO_API_KEY·
          NEIS_API_KEY를 먼저 보고 없으면 config.json). 키는 출력·로그·오류 메시지에 절대 넣지 않는다.
    only: 시군구 코드 목록이면 그 시군구만, 학원도 그 시·도 교육청만 (확인용).
    진로(career)는 data/career.csv를 매번 읽는다(받지 않음). 시군구는 학교·학년별을 다 받았을 때만 sgg_done에 넣는다.
    받은 state를 그 자리에서 고친다 (버전이 맞을 때) — 중간에 멈춰도 그때까지 받은 시군구는 남는다.
    last_run: 이번 실행 기록 (main이 실패 판정에 씀) — sgg_tried·sgg_ok: 받으려 한·다 받은 시군구 수,
              academy_tried·academy_ok: 학원을 받으려 했는지·교육청을 하나도 빠짐없이 다 받았는지.
    """
    state = state if state and state.get("version") == VERSION else empty_state()
    state.setdefault("g3", {})
    state["errors"] = []
    run = state["last_run"] = {"sgg_tried": 0, "sgg_ok": 0, "academy_tried": False, "academy_ok": False}
    stop_at = time.time() + deadline_s
    try:
        state["career"] = load_career()
    except (OSError, ValueError):
        state["errors"].append("진로 파일 없음")
    si_key, neis_key = keys.get("schoolinfo_api_key", ""), keys.get("neis_api_key", "")
    ac = state.get("academy") or {}
    if not neis_key:
        state["errors"].append("나이스 키 없음")
    elif only or time.time() - ac.get("at", 0) > ACADEMY_DAYS * 86400:
        run["academy_tried"] = True
        run["academy_ok"] = _fetch_academy(neis_key, only, state, stop_at)
    if not si_key:
        state["errors"].append("학교알리미 키 없음")
    else:
        due = sorted((state["sgg_done"].get(s, 0), s) for s in _sgg_codes() if not only or s in only)
        for at, sgg5 in due:
            if time.time() - at <= REFRESH_DAYS * 86400:
                continue
            if time.time() > stop_at:
                state["errors"].append("학교: 시간이 모자라 남은 시군구는 다음에")
                break
            run["sgg_tried"] += 1
            try:
                schools, grades, (old_y, third) = _fetch_sgg(si_key, sgg5, stop_at)
            except OutOfTime:   # 이 시군구는 없던 일 (옛 자료 그대로, sgg_done 안 올림)
                break
            except Transient as e:
                state["errors"].append(f"{sgg5}: {e}")
                continue
            old = [c for c, v in state["schools"].items() if v.get("sgg") == sgg5]
            if old and not schools:   # 있던 시군구가 초·중·고 모두 0곳 → 일시 오류로 보고 옛 자료를 둔다
                state["errors"].append(f"{sgg5}: 학교알리미가 학교 0곳으로 답함 (옛 자료 그대로, 다음에 다시)")
                continue
            for c in old:
                state["schools"].pop(c)
                state["grades"].pop(c, None)
            state["schools"].update(schools)
            state["grades"].update(grades)
            g3 = state.setdefault("g3", {})
            if third:
                g3.setdefault(str(old_y), {}).update(third)
            for yr in [k for k in g3 if int(k) < old_y - 2]:   # 최근 4개 해만 (아직 옛 해 자료인 시군구 몫까지)
                g3.pop(yr)
            state["sgg_done"][sgg5] = int(time.time())
            run["sgg_ok"] += 1
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return state


# ── 서울대·의대 (data/snu_med.csv, 사람이 입력) ───────────────────────────
_SIDO_SHORT = {"서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시",
               "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도",
               "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도",
               "전남": "전라남도", "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도",
               "강원도": "강원특별자치도", "전라북도": "전북특별자치도", "전북도": "전북특별자치도",
               "전남도": "전라남도"}


def _sido_key(name: str) -> str:
    name = (name or "").strip()
    return _SIDO_SHORT.get(name, name)


SNU_FORMAT_ERROR = "snu_med.csv 글자 형식 오류 (UTF-8로 저장해 주세요)"


def load_snu_med(path: Path | None = None) -> list[dict]:
    """[{"year", "sido", "school", "school_code", "snu", "med"}]. 머리줄·# 주석줄·빈 줄은 건너뜀. 파일이 없으면 [].
    UTF-8로 못 읽으면 엑셀 저장 형식(cp949)으로. 둘 다 안 되면 자료 줄 없이 [{"error": 안내}] (unmatched에 나옴)."""
    try:
        raw = (path or SNU_MED).read_bytes()
    except OSError:
        return []
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            pass
    else:
        return [{"error": SNU_FORMAT_ERROR}]
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    out = []
    for r in csv.DictReader(lines):
        try:
            out.append({"year": int(r["year"]), "sido": (r.get("sido") or "").strip(),
                        "school": (r.get("school") or "").strip(), "school_code": (r.get("school_code") or "").strip(),
                        "snu": _opt_int(r.get("snu") or ""), "med": _opt_int(r.get("med") or "")})
        except (KeyError, ValueError, TypeError):
            out.append({"bad": (r.get("school") or "").strip() if isinstance(r, dict) else ""})
    return out


def _sido_of(sgg5: str, names: dict[str, str]) -> str:
    """시군구 → 시·도 (molit.region_path 규칙: 전남광주통합은 광주광역시 / 전라남도로 갈라짐)."""
    name = names.get(sgg5)
    return molit.region_path(name)[0] if name else ""


def snu_newest_year(rows: list[dict]) -> int | None:
    """snu_med.csv에서 가장 최근 연도 (형식 오류 줄 빼고). 이 연도 줄만 쓴다."""
    return max((r["year"] for r in rows if "year" in r), default=None)


def match_snu_med(rows: list[dict], schools: dict[str, dict]) -> tuple[dict[str, dict], list[str]]:
    """고등학교(-04)에만. school_code가 있으면 그 학교코드로, 없으면 (시·도, 학교 이름) 정확히 일치로.
    {학교키: {"snu", "med", "year"}}, 못 맞춘 "시·도 학교이름" 목록.
    가장 최근 연도의 줄만 쓴다 (여러 해가 섞이지 않게) — 옛 연도 줄은 통째로 무시, 최근 연도에 없는 학교는 숫자 없음."""
    names = molit.load_codes()
    newest = snu_newest_year(rows)
    by_code, by_name = {}, {}
    for key, s in schools.items():
        if s.get("knd") != "고":
            continue
        by_code[s["code"]] = key
        by_name.setdefault((_sido_key(_sido_of(s.get("sgg"), names)), s.get("name")), []).append(key)
    found: dict[str, dict] = {}
    unmatched: list[str] = []
    for r in (r for r in rows if "year" in r and r["year"] == newest):
        keys = [by_code[r["school_code"]]] if r.get("school_code") in by_code else []
        if not keys and not r.get("school_code"):
            keys = by_name.get((_sido_key(r["sido"]), r["school"]), [])
        if len(keys) > 1:   # 같은 시·도에 같은 이름이 여럿 → 어느 학교인지 몰라 넣지 않음
            label = f"{r['sido']} {r['school']} (같은 이름 {len(keys)}곳, school_code 필요)"
            if label not in unmatched:
                unmatched.append(label)
            continue
        if not keys:
            label = f"{r['sido']} {r['school']}".strip() if r.get("school") else r.get("school_code", "")
            if label not in unmatched:
                unmatched.append(label)
            continue
        for k in keys:
            found[k] = {"snu": r["snu"], "med": r["med"], "year": r["year"]}
    for r in rows:
        if "bad" in r:
            unmatched.append(f"{r['bad']} (줄 형식 오류)")
        elif "error" in r:
            unmatched.append(r["error"])
    return found, unmatched


# ── 화면용 ───────────────────────────────────────────────────────────
def _max_year(d: dict) -> int | None:
    ys = [v["y"] for v in d.values() if v.get("y") is not None]
    return max(ys) if ys else None


def output(state: dict) -> dict:
    """화면에 줄 자료. 다 못 받은 시군구(sgg_done에 없음)의 학교·학원은 빼고 pending에 경로만."""
    names = molit.load_codes()
    done = state.get("sgg_done") or {}
    paths = {s: "/".join(molit.region_path(n)) for s, n in names.items()}
    dong_names = load_dong_index()[1]
    ach = state.get("achieve") or {}
    score = ach.get("score") or {}
    ach_file = {} if score else load_achieve()   # 받은 학교알리미 점수(state)가 없으면 파일의 평균점수
    schools_all = state.get("schools") or {}
    rows = load_snu_med()
    snu, unmatched = match_snu_med(rows, schools_all)
    grades, career = state.get("grades") or {}, state.get("career") or {}
    third = load_grade3()   # {연도: {학교키: [3학년 수, 1~6학년 합]}} — 파일(옛 해) + 쌓아 둔 API 자료
    for yr, by in (state.get("g3") or {}).items():
        third.setdefault(int(yr), {}).update(by)
    grade_year = _max_year(grades)
    out = []
    for key, s in schools_all.items():
        if s.get("sgg") not in done or s.get("sgg") not in paths:
            continue
        g, c = grades.get(key), career.get(key) or {}
        gs = list(g["s"]) if g and g.get("s") else None
        base = (third.get(g["y"] - 3) or {}).get(key) if gs and g.get("y") else None
        n3, base_total = (base[0], base[1]) if isinstance(base, list) else (base, None)   # 3년 전 3학년 = 올해 6학년과 같은 아이들
        if n3 is not None and s.get("opened") and int(s["opened"][:4]) > g["y"] - 3 - NEW_SCHOOL_YEARS:
            n3 = None   # 기준 해에 개교 3년이 안 된 학교 (학생이 차는 중)
        if n3 is not None and base_total is not None and sum(gs) >= GROW_TIMES * base_total:
            n3 = None   # 전교생이 2배 넘게 늘었음 (새 아파트 입주 등)
        grad, sci, fl, au = (c.get(k) for k in ("grad", "sci", "flang", "auto"))
        # 작은 학교: 전교생 90명 미만. 중학교는 학년별 학생 수가 없어 졸업생(한 학년) 30명 미만으로 본다. 둘 다 모르면 작다고 보지 않음
        small = (sum(gs) < ACHIEVE_MIN_STUDENTS) if gs else (grad is not None and grad < ACHIEVE_MIN_STUDENTS // 3)
        tm = sci + fl + au if s["knd"] == "중" and None not in (sci, fl, au) else None
        hs = snu.get(key) if s["knd"] == "고" else None
        out.append({
            "code": s["code"], "name": s["name"], "knd": s["knd"], "path": paths[s["sgg"]],
            "dong": dong_names.get(s.get("dong"), UNKNOWN), "fond": s.get("fond"), "coedu": s.get("coedu"),
            "g": gs, "grow": gs[5] - n3 if n3 is not None else None, "students": sum(gs) if gs else None,
            "per_class": g.get("per_class") if g else None,
            "grad": grad, "sci": sci, "flang": fl, "auto": au,
            "tm": tm, "tm_rate": round(tm / grad * 100, 1) if tm is not None and grad else None,
            "achieve": score.get(key) if score else (None if key not in ach_file or small else ach_file[key]["avg"]),
            "snu": hs["snu"] if hs else None, "med": hs["med"] if hs else None})
    academy: dict[str, dict] = {}
    for sgg, by in ((state.get("academy") or {}).get("by_sgg") or {}).items():
        if sgg not in done or sgg not in paths:
            continue
        d = academy.setdefault(paths[sgg], {})
        for code, n in by.items():
            nm = dong_names.get(code, UNKNOWN)
            d[nm] = d.get(nm, 0) + n
    return {"schools": out, "academy": academy,
            "meta": {"academy_at": (state.get("academy") or {}).get("at"), "grade_year": grade_year,
                     "grow_from": grade_year - 3 if grade_year and third.get(grade_year - 3) else None,
                     "grow_new_from": grade_year - 2 - NEW_SCHOOL_YEARS if grade_year else None, "grow_times": GROW_TIMES,
                     "career_year": _max_year(career), "achieve_term": ach.get("term") or (str(max(v["y"] for v in ach_file.values())) if ach_file else None),
                     "achieve_avg": bool(ach_file), "achieve_min": ACHIEVE_MIN_STUDENTS,
                     "snu_year": snu_newest_year(rows), "unmatched": unmatched},
            "pending": [paths[s] for s in sorted(paths) if s not in done],
            "updated_at": state.get("updated_at"), "errors": state.get("errors", [])}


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
    """GitHub(school-data 브랜치)에 쌓인 상태를 받아 온다. 실패하면 None."""
    try:
        with urllib.request.urlopen(STATE_URL, timeout=60) as r:
            st = json.loads(r.read().decode("utf-8"))
        return st if st.get("version") == VERSION else None
    except Exception:  # noqa: BLE001
        return None


_running = threading.Event()


def refresh_in_background(hours: float = 6) -> None:
    """오래됐으면 뒤에서 GitHub에 쌓인 자료를 복사해 온다. 내 PC는 API를 직접 부르지 않는다."""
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


def progress(state: dict) -> str:
    """진행 상황 한 줄: 시군구 N/전체, 학교 M곳, 학원 K곳."""
    ac = (state.get("academy") or {}).get("by_sgg") or {}
    n_ac = sum(n for by in ac.values() for n in by.values())
    return (f"시군구 {len(state.get('sgg_done') or {})}/{len(_sgg_codes())}, "
            f"학교 {len(state.get('schools') or {})}곳, 학원 {n_ac}곳")


def load_config_keys() -> dict:
    p = ROOT / "config.json"
    cfg = json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}
    return {k: cfg.get(k, "") for k in ("schoolinfo_api_key", "neis_api_key")}


def main() -> int:
    # GitHub Actions(school.yml)가 매주, 또는 내 PC에서 (python school.py)
    # 키: 환경변수 SCHOOLINFO_API_KEY·NEIS_API_KEY → 없으면 config.json. SCHOOL_ONLY=27260,12330 이면 그 시군구만.
    # 키는 출력하지 않는다.
    import os
    cfg = load_config_keys()
    keys = {"schoolinfo_api_key": os.environ.get("SCHOOLINFO_API_KEY") or cfg.get("schoolinfo_api_key", ""),
            "neis_api_key": os.environ.get("NEIS_API_KEY") or cfg.get("neis_api_key", "")}
    missing = [n for n, k in (("SCHOOLINFO_API_KEY", keys["schoolinfo_api_key"]),
                              ("NEIS_API_KEY", keys["neis_api_key"])) if not k]
    if missing:
        print(f"키가 없습니다: {', '.join(missing)} (환경변수 또는 config.json)", file=sys.stderr)
        return 1
    only = [x.strip() for x in os.environ.get("SCHOOL_ONLY", "").split(",") if x.strip()] or None
    # 상태를 여기서 쥐고 update가 그 자리에서 고치게 한다 → 중간에 멈춰도 그때까지 받은 시군구는 저장
    s = load_cache()
    if not (isinstance(s, dict) and s.get("version") == VERSION):
        s = empty_state()
    crashed = None
    try:
        s = update(keys, s, deadline_s=float(os.environ.get("SCHOOL_DEADLINE_S", 1500)), only=only)
    except Exception as e:  # noqa: BLE001 — 메시지·추적에 주소(키)가 딸려 있을 수 있어 예외 이름만 남긴다
        crashed = type(e).__name__
    finally:
        if crashed:
            s.setdefault("errors", []).append(f"받기가 중간에 멈춤 ({crashed})")
        s["checked_at"] = time.time()
        save_cache(s)
    print(progress(s))
    errors = s.get("errors") or []
    if errors:
        print(f"오류 {len(errors)}건" + (" (처음 20건만)" if len(errors) > 20 else "") + ":")
        for e in errors[:20]:
            print(f"  - {e}")
    # 실패(1) = 중간에 멈춤, 또는 오류가 있고 (학교 시군구를 받으려 했는데 하나도 못 받음 / 학원을 다 받지 못함)
    # → 한쪽 자료만 막혀도 GitHub가 메일로 알린다. 받을 차례가 없어 아무것도 안 한 실행은 0.
    run = s.get("last_run") or {}
    why = []
    if crashed:
        why.append("중간에 멈췄습니다")
    elif errors:
        if run.get("sgg_tried") and not run.get("sgg_ok"):
            why.append("학교알리미에서 시군구를 하나도 받지 못했습니다")
        if run.get("academy_tried") and not run.get("academy_ok"):
            why.append("나이스 학원을 다 받지 못했습니다")
    if why:
        print("이번 실행은 실패입니다: " + ", ".join(why) + ".", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
