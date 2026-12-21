"""Double-click launcher: open the existing local UI or start it without a console."""
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if __name__ == '__main__':
    try:
        from swiss_iptv.web import serve
        serve(ROOT, open_browser='--no-browser' not in sys.argv)
    except Exception:
        path = ROOT / 'data/logs/interface.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as log:
            traceback.print_exc(file=log)
        try:
            import tkinter.messagebox
            tkinter.messagebox.showerror('Swiss IPTV FR', 'L’interface n’a pas pu démarrer.\nConsulter data/logs/interface.log.\nInstaller les dépendances avec : python -m pip install .')
        except Exception:
            pass
        sys.exit(1)
