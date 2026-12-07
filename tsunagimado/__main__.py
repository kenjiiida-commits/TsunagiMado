import sys

if "--record" in sys.argv:
    # 自動記録（画面なし）。PySide6 は読み込まない
    from .record import run_once
    sys.exit(run_once())

from .app import main

sys.exit(main())
