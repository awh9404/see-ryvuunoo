"""윈도우 예약 작업이 매일 부르는 입주물량(K-apt) 받기.

pythonw로 돌아서 창이 뜨지 않고, 진행 기록은 cache/kapt.log에 남는다.
오늘 한도(하루 5,000번)에 닿으면 멈추고, 다음 날 남은 단지부터 이어 받는다.
"""
import runpy
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "cache" / "kapt.log"

LOG.parent.mkdir(exist_ok=True)
if LOG.exists() and LOG.stat().st_size > 1_000_000:   # 기록이 너무 커지면 뒤쪽만 남긴다
    LOG.write_text(LOG.read_text(encoding="utf-8", errors="replace")[-200_000:], encoding="utf-8")
with LOG.open("a", encoding="utf-8") as f:
    sys.stdout = sys.stderr = f
    print(f"\n=== {datetime.now():%Y-%m-%d %H:%M} 시작 ===", flush=True)
    try:
        sys.path.insert(0, str(ROOT))
        runpy.run_path(str(ROOT / "kapt.py"), run_name="__main__")
    except SystemExit as e:
        print(f"멈춤: {e}", flush=True)
    except Exception:  # noqa: BLE001 — 무슨 오류든 기록만 남기고 끝낸다 (다음 날 다시)
        traceback.print_exc()
    print(f"=== {datetime.now():%Y-%m-%d %H:%M} 끝 ===", flush=True)
