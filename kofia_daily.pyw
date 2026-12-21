"""윈도우 예약 작업이 매일 부르는 은행채 5년 받기 → bond-data 브랜치에 올리기.

깃허브(미국) 서버에서는 채권정보센터가 막혀 있어서, 내 PC가 대신 받아 올린다.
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
    try:
        sys.path.insert(0, str(ROOT))
        import kofia
        kofia.main(["--push"])
    except Exception:  # noqa: BLE001 — 무슨 오류든 기록만 남기고 끝낸다 (다음 날 다시)
        traceback.print_exc()
    print(f"=== {datetime.now():%Y-%m-%d %H:%M} 끝 ===", flush=True)
