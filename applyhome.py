"""청약홈 분양 공고(한국부동산원, data.go.kr 15098547)의 입주예정월로 먼 미래 입주물량을 채운다.

한국부동산원 입주예정 파일(data.go.kr 15111714)은 앞으로 2년치만 있어서, 그 파일이 끝난 다음 달부터만
이 자료를 쓴다 (같은 기간을 두 자료로 세지 않게. 경계는 kapt.output이 정한다).

- 공급규모(TOT_SUPLY_HSHLDCO)는 청약으로 파는 세대(일반+특별공급)라 재건축 조합원 몫·임대는 빠진다
  → 화면에 '분양 공고 기준'으로 따로 표시하고 부풀리는 보정은 하지 않는다 (사용자와 정함, 2026-12-19)
- 같은 세대를 다시 공고한 것(잔여·무순위·추가모집 등)과 민간사전청약은 뺀다 (본공고와 두 번 세지 않게)
- 같은 지역·같은 이름의 공고가 여러 번이면 가장 먼저 낸 공고 하나만 센다

키: 환경변수 DATAGOKR_TRADE_KEY → 없으면 config.json의 datagokr_trade_key (K-apt와 같은 키, 활용신청 필요).
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "applyhome.json"
URL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail"
PER_PAGE = 1000
TRIES = 3
TIMEOUT = 60
# 이름에 이 말이 있으면 이미 센 세대를 다시 파는 공고 (첫 공고의 공급규모에 이미 들어 있음)
# - '1회차·2회차'는 큰 단지를 나눠 파는 것이라 둘 다 센다 (예: 대전 하늘채 루시에르 657 + 341 = 998세대)
# - '조합원 취소분·자격상실'은 처음 공고에 없던 조합원 몫을 새로 파는 것이라 센다
# - '공가세대'는 다 지은 옛 단지의 빈집이라 뺀다
RESALE = re.compile(r"공가|잔여|무순위|임의공급|계약취소|재공급|추가모집|추가입주자|미계약")
SKIP_KINDS = {"민간사전청약"}   # 본청약 공고가 따로 나오므로 뺀다


def _get(params: dict) -> dict:
    url = f"{URL}?{urllib.parse.urlencode(params)}"
    for i in range(TRIES):
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            if i == TRIES - 1:
                raise
            time.sleep(2 * (i + 1))
    return {}


def slim(r: dict) -> dict | None:
    """API 한 줄 → {name, addr, ym 'YYYY-MM', n, date, kind}. 입주예정월이나 세대수가 없으면 None."""
    ym = str(r.get("MVN_PREARNGE_YM") or "").strip()
    try:
        n = int(r.get("TOT_SUPLY_HSHLDCO") or 0)
    except (TypeError, ValueError):
        n = 0
    if len(ym) != 6 or not ym.isdigit() or not n:
        return None
    return {"name": str(r.get("HOUSE_NM") or "").strip(), "addr": str(r.get("HSSPLY_ADRES") or "").strip(),
            "ym": f"{ym[:4]}-{ym[4:]}", "n": n, "date": str(r.get("RCRIT_PBLANC_DE") or ""),
            "kind": str(r.get("HOUSE_SECD_NM") or "")}


def fetch(key: str) -> dict:
    """청약홈 APT 분양 공고 전부 → {'rows': [...], 'fetched_at': 시각}. 비었으면 실패로 친다."""
    rows, page, total = [], 1, None
    while True:
        d = _get({"page": page, "perPage": PER_PAGE, "serviceKey": key})
        data = d.get("data") or []
        total = d.get("totalCount", total)
        rows += [s for s in map(slim, data) if s]
        if not data or page * PER_PAGE >= (total or 0):
            break
        page += 1
    if not rows:
        raise RuntimeError("청약홈 분양 공고가 비어 있음")
    return {"rows": rows, "fetched_at": time.time()}


# 공고 주소에 남은 옛 이름 → 지금 이름 (시군구 목록 molit.load_codes와 맞춘다)
OLD_NAMES = {"전라북도": "전북특별자치도", "강원도": "강원특별자치도", "제주도": "제주특별자치도"}
_dongs: dict[str, set] | None = None


def dong_sgg() -> dict[str, set]:
    """읍·면·동 이름 → 그 이름이 있는 시군구 코드들 (data/bjdong_names.csv)."""
    global _dongs
    if _dongs is None:
        _dongs = {}
        try:
            for line in (ROOT / "data" / "bjdong_names.csv").read_text(encoding="utf-8").splitlines():
                if line[:1].isdigit():
                    code, name = line.split(",", 1)
                    _dongs.setdefault(name.strip(), set()).add(code[:5])
        except OSError:
            pass
    return _dongs


def locate(addr: str, names: dict[str, str], now_address=lambda a: a) -> str | None:
    """공고 주소 → 시군구 코드. 못 찾으면 None.
    - '김포 풍무역세권 B4블록 (경기도 김포시 …)'처럼 괄호 안에 주소가 있으면 그것도 본다
    - '전라북도', '강원도', '화성특례시' 같은 옛·다른 이름을 지금 이름으로
    - '경기도 화성시 반송동'처럼 구가 빠진 주소는 읍·면·동 이름으로 구를 찾는다"""
    by_name = sorted(((v, k) for k, v in names.items()), key=lambda x: -len(x[0]))
    cities = {" ".join(v.split()[:2]) for v in names.values() if len(v.split()) == 3}   # 구가 있는 시
    for part in [addr] + [x for x in re.split(r"[(\[]", addr)[1:]]:
        w = part.replace("특례시", "시").split()
        if not w:
            continue
        w[0] = OLD_NAMES.get(w[0], w[0])
        a = now_address(" ".join(w)) + " "
        sgg = next((k for v, k in by_name if a.startswith(v + " ")), None)
        if sgg:
            return sgg
        city = next((c for c in cities if a.startswith(c + " ")), None)
        if city:
            dong = re.sub(r"[,\d].*$", "", a[len(city):].split()[0])
            hit = [k for k, v in names.items() if v.startswith(city + " ") and k in dong_sgg().get(dong, ())]
            if len(hit) == 1:
                return hit[0]
    return None


def pick(rows: list[dict], names: dict[str, str], now_address=lambda a: a) -> list[dict]:
    """공고 → [{sgg, ym, n, name}] (재공고·사전청약 빼고, 같은 지역·같은 이름은 가장 먼저 낸 공고만)."""
    first: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda x: x.get("date") or ""):
        if r.get("kind") in SKIP_KINDS or RESALE.search(r.get("name") or ""):
            continue
        sgg = locate(r.get("addr") or "", names, now_address)
        if not sgg:
            continue
        key = (sgg, re.sub(r"\s", "", r.get("name") or ""))   # 괄호 안(1단지·블록 등)은 다른 단지일 수 있어 그대로 둔다
        first.setdefault(key, {"sgg": sgg, "ym": r["ym"], "n": r["n"], "name": r.get("name") or ""})
    return list(first.values())


def load_cache() -> dict | None:
    try:
        d = json.loads(CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d.get("rows"), list) else None
    except (OSError, ValueError, AttributeError):
        return None


def save_cache(d: dict) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(CACHE)


def get_key() -> str:
    import os
    key = os.environ.get("DATAGOKR_TRADE_KEY", "")
    if not key:
        try:
            key = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig")).get("datagokr_trade_key", "")
        except (OSError, ValueError):
            key = ""
    return key.strip()


# ── 내 PC 서버용: 하루 한 번 뒤에서 새로 받는다 (요청 3번이라 직접 받아도 부담 없음) ──
_running = threading.Event()


def refresh_in_background(hours: float = 24) -> None:
    d = load_cache()
    if (d and time.time() - d.get("fetched_at", 0) < hours * 3600) or _running.is_set():
        return
    key = get_key()
    if not key:
        return
    _running.set()

    def run():
        try:
            save_cache(fetch(key))
        except Exception:  # noqa: BLE001 — 못 받으면 지난번 것을 그대로 쓴다
            pass
        finally:
            _running.clear()
    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    d = fetch(get_key())
    save_cache(d)
    print(f"청약홈 분양 공고 {len(d['rows'])}건 저장")
