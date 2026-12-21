from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from swiss_iptv.jobs import execute

if __name__ == '__main__':
    try:
        execute(ROOT, sys.argv[1])
    except Exception:
        traceback.print_exc()
        sys.exit(1)
