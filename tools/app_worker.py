"""Windowless persistent queue worker; not a permanent service."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from swiss_iptv.jobs import worker

if __name__ == '__main__':
    worker(ROOT)
