"""윈도우 예약 작업이 매일 부른다: 깃허브(해외) 서버에서 접속이 안 되는 자료를 내 PC가 대신 받아 올린다.

- 은행채 5년 → bond-data 브랜치
- 미분양 단지 목록의 경기·부산·대구 → unsold-data 브랜치 (2026-12-23 사용자 승인)
pythonw로 돌아서 창이 뜨지 않고, 진행 기록은 cache/kofia.log에 남는다.
"""
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "cache" / "kofia.log"

LOG.parent.mkdir(exist_ok=True)
if LOG.exists() and LOG.stat().st_size > 200_000:   # 기록이 너무 커지면 뒤쪽만 남긴다
    LOG.write_text(LOG.read_text(encoding="utf-8", errors="replace")[-50_000:], encoding="utf-8")
with LOG.open("a", encoding="utf-8") as f:
    sys.stdout = sys.stderr = f
    print(f"\n=== {datetime.now():%Y-%m-%d %H:%M} 시작 ===", flush=True)
    sys.path.insert(0, str(ROOT))
    for name, args in (("kofia", ["--push"]), ("unsold", ["--push"])):   # 하나가 실패해도 다른 하나는 한다
        try:
            __import__(name).main(args)
        except Exception:  # noqa: BLE001 — 무슨 오류든 기록만 남기고 끝낸다 (다음 날 다시)
            traceback.print_exc()
    print(f"=== {datetime.now():%Y-%m-%d %H:%M} 끝 ===", flush=True)
