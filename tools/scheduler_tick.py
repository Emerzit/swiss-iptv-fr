"""One quick native scheduler tick; exits immediately when there is nothing due."""
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from swiss_iptv.scheduling import tick

if __name__ == '__main__':
    try:
        tick(ROOT)
    except Exception:
        path = ROOT / 'data/logs/scheduler.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as log:
            traceback.print_exc(file=log)
        sys.exit(1)
