"""금융투자협회 채권정보센터(kofiabond.or.kr): 은행채 5년 금리(산금채 AAA, 무보증, 민평), 매일.

공식 오픈API가 없어서, 채권정보센터 화면(시가평가 > 채권시가평가수익률 > 기간별)이 쓰는
자료 주소(proframeWeb/XMLSERVICES)를 그대로 부른다 (키 필요 없음).
- 종류 5010110 = 금융채 I(은행채) / 무보증 / AAA(산금채), 만기 0500 = 5년
- 민평 = 채권평가회사들이 매긴 값의 평균 (화면의 '평가사 평균')
  · 2023.01.09~: '평가사 평균(`23.1.9~)' — 나이스피앤아이·한국자산평가·KIS자산평가·에프앤자산평가 4곳 평균
  · ~2023.01.06: '평가사 평균(~`23.1.8)' — 예전 방식 평균 (2000.11.01부터 있음)
- 값은 평가회사가 그날 18시 이후에 내므로, 그 전에는 전날 값까지 나온다.

깃허브(미국) 서버에서는 채권정보센터 접속이 막혀 있다 (2026-12-21~22 매번 시간 초과).
그래서 내 PC가 매일(윈도우 예약 작업, kofia_daily.pyw) 받아서 bond-data 브랜치에
bank_bond.json으로 올리고, 깃허브의 사이트 만들기는 그 파일을 가져다 쓴다 (fetch).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

from sources import SourceError, net_reason

# 깃허브(미국) 서버에서는 채권정보센터가 막혀 있어(응답 없음) 오래 기다리지 않는다
TRIES, TIMEOUT = 2, 25

URL = "https://www.kofiabond.or.kr/proframeWeb/XMLSERVICES/"
BOND = "5010110"        # 금융채 I(은행채) / 무보증 / AAA(산금채)
TERM = "0500"           # 5년
NEW_FROM = "20230109"   # 이 날부터 새 평균(4곳)
NEW_ORG, NEW_COMPS = "A20000", ["A10002", "A10003", "A10004", "A10005"]
OLD_ORG = "A10000"      # 예전 평균 (평가회사를 고르지 않으면 이 평균이 나온다)
START = "20000101"


def _body(org: str, d1: str, d2: str, comps: list[str]) -> bytes:
    vals = "".join(f"<val{i + 1}>{c}</val{i + 1}>" for i, c in enumerate((comps + [""] * 5)[:5]))
    return ('<?xml version="1.0" encoding="utf-8"?><message><proframeHeader>'
            "<pfmAppName>BIS-KOFIABOND</pfmAppName><pfmSvcName>BISBndSrtPrcSrchSO</pfmSvcName>"
            "<pfmFnName>selectTrm</pfmFnName></proframeHeader><systemHeader></systemHeader>"
            f"<BISBndSrtPrcTrmDTO><val31>{BOND}</val31><val32>{TERM}</val32><creditEstOrgCd>{org}</creditEstOrgCd>"
            f"<standardDt1>{d1}</standardDt1><standardDt2>{d2}</standardDt2>{vals}</BISBndSrtPrcTrmDTO></message>"
            ).encode("utf-8")


def _post(body: bytes) -> str:
    req = urllib.request.Request(URL, data=body, headers={
        "Content-Type": "application/xml; charset=UTF-8", "User-Agent": "Mozilla/5.0"})
    for i in range(TRIES):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read().decode("utf-8")
        except Exception as e:  # noqa: BLE001 — 접속 실패는 잠깐 쉬었다가 다시
            if i == TRIES - 1:
                raise SourceError(f"채권정보센터 접속 실패({TRIES}번 시도): {net_reason(e)}") from None
            time.sleep(3)


def parse(xml: str) -> dict[str, float]:
    """응답 XML → {'YYYY-MM-DD': 평균 금리}. 평균은 각 행의 val6."""
    out = {}
    for blk in re.findall(r"<BISBndSrtPrcTrmDTO>(.*?)</BISBndSrtPrcTrmDTO>", xml, re.S):
        d = re.search(r"<standardDt>(\d{8})</standardDt>", blk)
        v = re.search(r"<val6>([-\d.]+)</val6>", blk)
        if d and v:
            s = d.group(1)
            out[f"{s[:4]}-{s[4:6]}-{s[6:]}"] = float(v.group(1))
    return out


def join(old: dict[str, float], new: dict[str, float]) -> list[tuple[str, float]]:
    """예전 평균(새 평균 시작일 전까지) + 새 평균을 날짜순으로 잇는다."""
    cut = f"{NEW_FROM[:4]}-{NEW_FROM[4:6]}-{NEW_FROM[6:]}"
    pts = {d: v for d, v in old.items() if d < cut}
    pts.update({d: v for d, v in new.items() if d >= cut})
    return sorted(pts.items())


def fetch_bank_bond(today: date) -> list[tuple[str, float]]:
    end = today.strftime("%Y%m%d")
    old = parse(_post(_body(OLD_ORG, START, "20230108", [])))
    new = parse(_post(_body(NEW_ORG, NEW_FROM, end, NEW_COMPS)))
    pts = join(old, new)
    if len(pts) < 1000 or not new:
        raise SourceError(f"은행채 금리가 너무 적음({len(pts)}개)")
    return pts


# ── 내 PC가 받아 올린 파일 (bond-data 브랜치) ─────────────────────────
BRANCH, FILE = "bond-data", "bank_bond.json"
MIRROR_URL = f"https://raw.githubusercontent.com/awh9404/see-ryvuunoo/{BRANCH}/{FILE}"
ROOT = Path(__file__).resolve().parent


def fetch_mirror() -> list[tuple[str, float]]:
    """bond-data 브랜치의 은행채 금리 (내 PC가 올린 것)."""
    req = urllib.request.Request(MIRROR_URL, headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"내 PC가 올린 은행채 파일을 못 읽음: {net_reason(e)}") from None
    pts = [(d, float(v)) for d, v in data.get("points", [])]
    if len(pts) < 1000:
        raise SourceError(f"내 PC가 올린 은행채 금리가 너무 적음({len(pts)}개)")
    return pts


def fetch(today: date) -> list[tuple[str, float]]:
    """깃허브 서버에서는 내 PC가 올린 파일만 읽는다 (직접 접속은 막혀서 1분씩 기다리기만 함).
    내 PC에서는 직접 받고, 안 되면 올려 둔 파일을 읽는다."""
    if os.environ.get("GITHUB_ACTIONS"):
        return fetch_mirror()
    try:
        return fetch_bank_bond(today)
    except SourceError as e:
        try:
            return fetch_mirror()
        except SourceError:
            raise e from None


def _git(*args: str, data: bytes | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, input=data, capture_output=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]} 실패: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout.decode("utf-8").strip()


def push_file(branch: str, name: str, data: dict, message: str) -> str:
    """파일 하나만 든 커밋을 만들어 그 브랜치에 덮어 올린다 (unsold.py도 같이 쓴다).
    지금 작업 중인 파일·브랜치는 건드리지 않는다 (git 내부 명령만 씀)."""
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    blob = _git("hash-object", "-w", "--stdin", data=body)
    tree = _git("mktree", data=f"100644 blob {blob}\t{name}\n".encode())
    commit = _git("commit-tree", tree, "-m", message)
    try:
        _git("push", "-f", "origin", f"{commit}:refs/heads/{branch}")
    except RuntimeError:
        # 창 없이 돌 때 올라갔는데도 실패로 끝난 적이 있다 (2026-12-22 19:30) → 깃허브에 가 보고 판단
        if not _git("ls-remote", "origin", f"refs/heads/{branch}").startswith(commit):
            raise
    return commit


def push(pts: list[tuple[str, float]]) -> str:
    return push_file(BRANCH, FILE, {"fetched_at": time.time(), "points": [list(p) for p in pts]}, f"은행채 5년 금리 ({pts[-1][0]}까지)")


def main(argv: list[str]) -> None:
    """python kofia.py        → 받아서 마지막 값만 보여 줌
       python kofia.py --push → 받아서 bond-data 브랜치에 올림 (예약 작업이 부름)"""
    pts = fetch_bank_bond(date.today())
    print(f"은행채 5년: {len(pts)}개, 마지막 {pts[-1][0]} {pts[-1][1]}%", flush=True)
    if "--push" in argv:
        print(f"bond-data 브랜치에 올림: {push(pts)[:7]}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
