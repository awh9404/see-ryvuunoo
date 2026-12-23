"""모아 둔 자료의 주간 백업 (사용자 요청 2026-12-23).

자료 브랜치(*-data)는 받을 때마다 덮어써서 최신본 하나만 있다. 일주일에 한 번, 그 순간의 커밋에
'backup/2026-12-28/molit-data' 같은 이름표(git 태그)를 붙여 두면 덮어써도 옛 자료가 지워지지 않는다.

- python backup.py                                 → 백업 (backup.yml이 매주 부름)
- python backup.py --list                          → 보관 중인 백업 보기
- python backup.py --restore 2026-12-28 molit-data → 되돌리기 (사용자가 말할 때만)
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BRANCHES = ("molit-data", "permits-data", "kapt-data", "grade-data", "school-data", "files-data", "bond-data", "unsold-data")
KEEP = 4          # 자료마다 최근 몇 번을 보관하나
SHRINK = 0.7      # 보관 중인 가장 큰 백업의 70% 아래로 줄었으면 자료가 잘못된 것으로 보고 옛 백업을 지우지 않는다 (몇 주가 지나도)
PREFIX = "backup/"


def _git(*args: str, cwd: Path = ROOT) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]} 실패: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout.decode("utf-8").strip()


def _remote(remote: str) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """({브랜치: 커밋}, {브랜치: {날짜: 커밋}}) 저장소에 지금 있는 자료와 백업."""
    for i in range(4):
        try:
            text = _git("ls-remote", remote, "refs/heads/*", f"refs/tags/{PREFIX}*")
            break
        except RuntimeError:
            if i == 3:
                raise
            time.sleep(10)
    heads: dict[str, str] = {}
    saved: dict[str, dict[str, str]] = {}
    for line in text.splitlines():
        sha, ref = line.split("\t")
        if ref.startswith("refs/heads/"):
            heads[ref[11:]] = sha
        else:
            day, _, branch = ref[len("refs/tags/" + PREFIX):].partition("/")
            if branch in BRANCHES:
                saved.setdefault(branch, {})[day] = sha
    return heads, saved


def _size(sha: str, remote: str, tmp: Path) -> int:
    """그 커밋에 든 파일 크기의 합."""
    _git("fetch", "-q", "--no-tags", "--depth=1", remote, sha, cwd=tmp)
    return sum(int(x.split()[3]) for x in _git("ls-tree", "-r", "-l", "FETCH_HEAD", cwd=tmp).splitlines())


def _url(remote: str) -> str:
    """임시 폴더에서도 통하는 저장소 주소."""
    try:
        return _git("remote", "get-url", remote)
    except RuntimeError:
        return remote


def run(remote: str = "origin", day: str | None = None) -> list[str]:
    """백업하고 문제 목록을 돌려준다 (빈 목록이면 모두 잘됨)."""
    day = day or datetime.now().strftime("%Y-%m-%d")
    heads, saved = _remote(remote)
    problems: list[str] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        tmp = Path(t)
        _git("init", "-q", cwd=tmp)
        url = _url(remote)
        for b in BRANCHES:
            try:
                sha = heads.get(b)
                if not sha:
                    problems.append(f"{b}: 자료가 없어졌음 (옛 백업은 그대로 둠)")
                    continue
                old = {d: s for d, s in saved.get(b, {}).items() if d != day}
                size = _size(sha, url, tmp)
                before = max((_size(s, url, tmp) for s in set(old.values())), default=0)
                if saved.get(b, {}).get(day) != sha:
                    _git("push", "-q", "-f", url, f"{sha}:refs/tags/{PREFIX}{day}/{b}", cwd=tmp)
                print(f"{b}: 백업함 ({size / 1e6:.1f}MB)", flush=True)
                if size < before * SHRINK:
                    problems.append(f"{b}: 옛 백업보다 크게 줄었음 ({before / 1e6:.1f}MB → {size / 1e6:.1f}MB). 옛 백업은 지우지 않음")
                    continue
                for d in sorted(old, reverse=True)[KEEP - 1:]:
                    _git("push", "-q", url, f":refs/tags/{PREFIX}{d}/{b}", cwd=tmp)
                    print(f"{b}: {d} 백업 지움", flush=True)
            except (RuntimeError, subprocess.TimeoutExpired) as e:   # 한 자료가 실패해도 나머지는 한다
                problems.append(f"{b}: {str(e).replace(url, remote)}")
    return problems


def restore(day: str, branch: str, remote: str = "origin") -> None:
    """그날 백업을 자료 브랜치에 되돌린다."""
    _, saved = _remote(remote)
    sha = saved.get(branch, {}).get(day)
    if not sha:
        raise SystemExit(f"{day} {branch} 백업이 없습니다")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        tmp, url = Path(t), _url(remote)
        _git("init", "-q", cwd=tmp)
        _git("fetch", "-q", "--no-tags", "--depth=1", url, sha, cwd=tmp)
        _git("push", "-q", "-f", url, f"{sha}:refs/heads/{branch}", cwd=tmp)
    print(f"{branch}: {day} 자료로 되돌림")


def days(remote: str = "origin") -> dict[str, str]:
    """{브랜치: 마지막 백업 날짜} — 멈췄는지 볼 때 쓴다 (stale.py). 백업이 하나도 없는 자료는 빈 글자."""
    _, saved = _remote(remote)
    return {b: max(saved.get(b, {}), default="") for b in BRANCHES}


def main(argv: list[str]) -> None:
    if argv[:1] == ["--restore"] and len(argv) == 3:
        return restore(argv[1], argv[2])
    if argv == ["--list"]:
        for b, d in _remote("origin")[1].items():
            print(b, *sorted(d, reverse=True))
        return None
    if argv:
        raise SystemExit(__doc__)
    problems = run()
    for p in problems:
        print(f"::error::{p}")   # 깃허브가 빨간 줄로 보여 주고 실패 메일을 보낸다
    if problems:
        raise SystemExit(1)
    return None


if __name__ == "__main__":
    main(sys.argv[1:])
