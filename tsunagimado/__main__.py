import sys

if "--record" in sys.argv:
    # 回線の自動記録（画面なし）。PySide6 は読み込まない
    from .record import run_once
    sys.exit(run_once())

if "--watch" in sys.argv:
    # 見張り（画面なし）
    from .watch import run_once as watch_once
    sys.exit(watch_once())

if "--check" in sys.argv:
    # 画面なしのチェック（診断ファイルを作る）
    from .report import run_check
    sys.exit(run_check())

from .app import main

sys.exit(main())
