"""공공데이터포털 '파일'로만 나오는 두 자료를 매주 확인해서, 새 판이 나왔을 때만 바꿔 넣는다 (사용자 요청 2026-12-17).

- plan  입주예정 단지 (data.go.kr 15111714, 반기마다)   → ipju_plan.csv  멀티차트 옅은 막대, 급지 분양권
- area  공동주택 공시가격 (data.go.kr 3073746, 매년 10월) → apt_area.csv   급지 평형 분포 (gongsi.py가 짝을 맞춘다)

세는 규칙은 여기 없다. 파일만 바꾸고, 세는 일은 그대로 kapt.py·stock.py·gongsi.py가 한다.
새 파일이 이상하면(칸 이름이 바뀜, 단지 수가 크게 다름, 지역을 못 찾음) 쓰던 파일을 그대로 둔다.

받기는 GitHub Actions(files.yml, 매주 월요일)가 하고 files-data 브랜치에 저장한다.
사이트 갱신(build.py)·입주물량 받기(kapt.py)·내 PC 서버는 거기서 복사해 온다 (mirror).
data/에 든 파일은 처음 값이자 비상용이다. 손으로 바꿀 때는 data/files.json의 판도 같이 고친다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
GOT = ROOT / "cache" / "files"
BRANCH_URL = "https://raw.githubusercontent.com/awh9404/see-ryvuunoo/files-data/"
SITE = "https://www.data.go.kr"
SETS = {"plan": ("15111714", "ipju_plan.csv"), "area": ("3073746", "apt_area.csv")}
PLAN_COLS = ("입주예정월", "사업유형", "주소", "아파트명", "세대수")
TRIES = 3
WAIT_S = 20


class Bad(Exception):
    """새 파일을 쓰면 안 되는 까닭."""


# ── 지금 쓸 파일 고르기 ─────────────────────────────────────────────
def _versions(folder: Path) -> dict:
    try:
        d = json.loads((folder / "files.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ver(v: dict | None) -> tuple[str, str]:
    """판 순서: 기준일이 먼저, 같으면 파일 번호 (같은 기준일로 고쳐 올리기도 한다)."""
    return ((v or {}).get("date", ""), (v or {}).get("file", ""))


def current(kind: str) -> tuple[Path, dict]:
    """(쓸 파일, 판). 받아 둔 것이 data/보다 새 판일 때만 받아 둔 것을 쓴다."""
    name, base, got = SETS[kind][1], _versions(DATA).get(kind, {}), _versions(GOT).get(kind, {})
    if _ver(got) > _ver(base) and (GOT / name).exists():
        return GOT / name, got
    return DATA / name, base


def path(kind: str) -> Path:
    return current(kind)[0]


def _write(p: Path, body: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(body)
    tmp.replace(p)


def _put(kind: str, body: bytes, ver: dict) -> None:
    _write(GOT / SETS[kind][1], body)      # 파일 먼저, 판 기록은 나중에
    _write(GOT / "files.json", json.dumps({**_versions(GOT), kind: ver}, ensure_ascii=False, indent=1).encode("utf-8"))


def mirror() -> bool:
    """files-data 브랜치에 더 새 판이 있으면 복사해 온다. 실패하면 쓰던 것을 그대로 쓴다."""
    try:
        with urllib.request.urlopen(BRANCH_URL + "files.json", timeout=60) as r:
            remote = json.loads(r.read().decode("utf-8"))
        for kind, (_, name) in SETS.items():
            v = remote.get(kind) or {}
            if _ver(v) <= _ver(current(kind)[1]):
                continue
            with urllib.request.urlopen(BRANCH_URL + name, timeout=60) as r:
                body = r.read()
            if hashlib.sha256(body).hexdigest() == v.get("sha256"):   # 판 기록과 파일이 어긋나면(막 바뀌는 중) 다음에
                _put(kind, body, v)
        return True
    except Exception:  # noqa: BLE001
        return False


# ── 포털에서 받기 ──────────────────────────────────────────────────
def _open(url: str, data: dict | None = None, referer: str = ""):
    head = {"User-Agent": "Mozilla/5.0", **({"Referer": referer, "X-Requested-With": "XMLHttpRequest"} if referer else {})}
    body = urllib.parse.urlencode(data).encode() if data else None
    return urllib.request.urlopen(urllib.request.Request(url, data=body, headers=head), timeout=120)


def latest(pk: str) -> dict:
    """포털에 올라와 있는 최신 판 {date 기준일, file 파일 번호, sn}."""
    page = f"{SITE}/data/{pk}/fileData.do"
    with _open(page) as r:
        m = re.search(rf"fn_fileDataDown\('{pk}',\s*'(uddi:[0-9a-f-]+)',\s*'[^']*',\s*'(\d+)'", r.read().decode("utf-8", "replace"))
    if not m:
        raise Bad("포털 페이지에서 파일을 못 찾음")
    with _open(f"{SITE}/tcs/dss/selectFileDataDownload.do", {"publicDataDetailPk": m[1], "publicDataPk": pk, "atchFileId": "",
                                                               "fileDetailSn": m[2], "publicDataTyCode": "PR0051"}, page) as r:
        d = json.loads(r.read().decode("utf-8"))
    day = re.search(r"_(\d{8})$", ((d.get("fileDataRegistVO") or {}).get("dataNm") or "").strip())
    file = str(d.get("atchFileId") or "")
    if not day or not re.fullmatch(r"FILE_\d+", file):
        raise Bad("포털이 알려 준 파일 정보가 예전과 다름")
    return {"date": day[1], "file": file, "sn": str(d.get("fileDetailSn") or m[2])}


def download(pk: str, ver: dict, to: Path) -> None:
    q = urllib.parse.urlencode({"atchFileId": ver["file"], "fileDetailSn": ver["sn"], "insertDataPrcus": "N"})
    with _open(f"{SITE}/cmm/cmm/fileDownload.do?{q}", referer=f"{SITE}/data/{pk}/fileData.do") as r, to.open("wb") as f:
        size = int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(1 << 20):
            f.write(chunk)
    if not to.stat().st_size or (size and to.stat().st_size != size):
        raise OSError("파일이 끝까지 안 받아짐")


# ── 새 파일 검사 ───────────────────────────────────────────────────
def check_plan(new: Path, old: Path, today: date) -> bytes:
    """입주예정 파일이 쓸 만하면 저장할 내용을, 아니면 Bad. 세는 규칙은 kapt.load_plan 그대로 쓴다."""
    import csv
    import io

    import kapt
    raw = new.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp949")
        except UnicodeDecodeError:
            raise Bad("글자를 읽을 수 없음") from None
    rd = csv.DictReader(io.StringIO(text, newline=""))
    if lack := [c for c in PLAN_COLS if c not in (rd.fieldnames or [])]:
        raise Bad(f"칸이 없음: {', '.join(lack)}")
    rows = list(rd)
    body = text.encode("utf-8-sig")
    new.write_bytes(body)
    names = kapt.load_names()
    lost = [r["주소"] for r in rows if not any(kapt.now_address(r["주소"] or "").startswith(v + " ") for v in names.values())]
    if len(lost) > len(rows) * 0.01:
        raise Bad(f"지역을 못 찾은 단지 {len(lost)}곳: {lost[:3]}")
    if lost:
        print(f"  지역을 못 찾아 빠지는 단지 {len(lost)}곳: {lost}")
    if not any("분양" in (r["사업유형"] or "") for r in rows):
        raise Bad("사업유형에 '분양'이 하나도 없음")
    a, b = kapt.load_plan(names, new), kapt.load_plan(names, old)
    if len(a) < len(rows) * 0.9:
        raise Bad(f"{len(rows)}줄 중 {len(a)}줄만 읽힘 (월·세대수 적는 방식이 바뀐 듯)")
    na, nb = sum(p["n"] for p in a), sum(p["n"] for p in b)
    if not nb * 0.5 <= na <= nb * 2:
        raise Bad(f"세대수가 너무 다름: {nb:,} → {na:,}")
    if max(p["ym"] for p in a) <= today.strftime("%Y-%m"):
        raise Bad("앞으로 입주할 단지가 없음")
    print(f"  단지 {len(b)} → {len(a)}곳, 세대수 {nb:,} → {na:,}")
    return body


def check_area(new: Path, state: dict | None) -> bytes:
    """공시가격 zip을 K-apt 단지와 짝지어, 쓸 만하면 저장할 내용을, 아니면 Bad."""
    import gongsi
    if not state or not state.get("info"):
        raise OSError("K-apt 단지 자료를 못 가져옴")
    try:
        found = gongsi.match(state["codes"], state["info"], gongsi.read(str(new)))
    except (ValueError, KeyError, StopIteration, gongsi.zipfile.BadZipFile) as e:
        raise Bad(f"공시가격 파일을 읽을 수 없음 ({type(e).__name__})") from None
    old = {c: v for c, v in gongsi.load().items() if c in state["info"]}
    if len(found) < len(old) * 0.9:
        raise Bad(f"짝을 맞춘 단지가 너무 적음: {len(old):,} → {len(found):,}곳")
    both = [c for c in old if c in found]
    same = sum(old[c] == found[c] for c in both)
    if same < len(both) * 0.9:
        raise Bad(f"평형이 그대로인 단지가 {same:,}/{len(both):,}곳뿐")
    count: dict[str, list[int]] = {}
    for i, group in enumerate((old, found)):
        for c in group:
            count.setdefault(str(state["codes"].get(c) or state["info"][c].get("bjd") or "")[:5], [0, 0])[i] += 1
    if gone := [s for s, (a, b) in count.items() if a >= 10 and b < a * 0.5]:
        raise Bad(f"단지가 절반 넘게 사라진 시군구: {gone[:5]}")
    print(f"  짝을 맞춘 단지 {len(old):,} → {len(found):,}곳, 평형 같은 단지 {same:,}/{len(both):,}곳")
    return gongsi.to_csv(found).encode("utf-8")


def update(today: date | None = None, force: bool = False) -> list[str]:
    """두 자료를 확인한다. 돌려주는 값은 실패한 까닭들 (하나가 실패해도 다른 하나는 한다)."""
    import kapt
    today, errors = today or date.today(), []
    for kind, (pk, name) in SETS.items():
        old, used = current(kind)
        for n in range(TRIES):
            try:
                v = latest(pk)
                print(f"{name}: 쓰는 판 {used.get('date')}, 포털 {v['date']}")
                if not force and _ver(v) <= _ver(used):
                    break
                with tempfile.TemporaryDirectory() as d:
                    f = Path(d) / "new"
                    download(pk, v, f)
                    print(f"  새 파일 {f.stat().st_size:,}바이트")
                    body = check_plan(f, old, today) if kind == "plan" else check_area(f, kapt.mirror())
                _put(kind, body, {"date": v["date"], "file": v["file"], "sha256": hashlib.sha256(body).hexdigest(), "got": today.isoformat()})
                print("  바꿔 넣음")
                break
            except Bad as e:              # 파일 자체가 이상하면 다시 받아도 같다
                errors.append(f"{name}: {e}")
                break
            except Exception as e:  # noqa: BLE001  연결 문제는 잠깐 쉬고 다시
                if n == TRIES - 1:
                    errors.append(f"{name}: {type(e).__name__} {e}")
                else:
                    time.sleep(WAIT_S)
    state = {**_versions(GOT), "checked": today.isoformat(), "errors": errors}
    _write(GOT / "files.json", json.dumps(state, ensure_ascii=False, indent=1).encode("utf-8"))
    return errors


if __name__ == "__main__":
    # GitHub Actions(files.yml)가 매주. FORCE=1: 새 판이 아니어도 받아서 검사까지 해 본다 (시험용)
    bad = update(force=os.environ.get("FORCE") == "1")
    for e in bad:
        print(f"[쓰던 파일을 그대로 둠] {e}", file=sys.stderr)
    sys.exit(1 if bad else 0)        # 실패로 끝나야 GitHub가 메일로 알려 준다
