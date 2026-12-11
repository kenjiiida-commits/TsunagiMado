"""つなぎ窓（TsunagiMado）の画面。"""

import os
import re
import shlex
import shutil
import sys
import time

from PySide6.QtCore import QObject, QProcess, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from . import __version__, detect, offline
from . import history, netcheck
from .demo import DemoSession
from .dialogs import (AdapterGuideDialog, CarryInDialog, ConnectDialog, DropHistoryDialog,
                      FamilyDialog, FiberCheckDialog, MonthlyDialog, OfflineGuideDialog, ReportViewDialog, QRDialog, RadioDialog, RecordDialog, RouterDialog,
                      ScenarioDialog, SpeedDialog, WatchDialog)

AUTOSTART_FILE = os.path.join(os.path.expanduser("~"), ".config", "autostart", "tsunagimado-after-reboot.desktop")
TAZUNE_QUESTION = os.path.join(os.path.expanduser("~"), ".cache", "tsunagimado", "tazunemado-question.txt")
TAZUNE_URL = "https://github.com/kenjiiida-commits/TazuneMado/releases"

APP_NAME = "つなぎ窓"

STATUS_LOOK = {
    detect.OK: ("#1b7f3b", "#e6f4ea", "✔ 動いています"),
    detect.RADIO_OFF: ("#a15c00", "#fff4e0", "⚠ 電波がオフになっています"),
    detect.NEED_FIRMWARE: ("#a15c00", "#fff4e0", "⚠ ドライバーはあるが動いていません"),
    detect.NEED_DRIVER: ("#b3261e", "#fdecea", "✖ ドライバーが入っていません"),
    detect.UNKNOWN: ("#555555", "#f1f1f1", "？ ドライバーが見つかりません"),
}
NEEDS = (detect.NEED_DRIVER, detect.NEED_FIRMWARE, detect.UNKNOWN)

PKG_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]*$")


def friendly_error(log):
    """apt のエラーをやさしい言葉に。"""
    checks = [
        ("Could not resolve", "インターネットにつながっていないため、ダウンロードできませんでした。"
                              "「ネットがないときは」の方法を試してください。"),
        ("Temporary failure resolving", "インターネットにつながっていないため、ダウンロードできませんでした。"
                                        "「ネットがないときは」の方法を試してください。"),
        ("Could not get lock", "ほかのソフトがインストール中です。終わるまで待ってからもう一度押してください。"),
        ("Unable to locate package", "そのパッケージが見つかりませんでした。「しらべる」をもう一度押してください。"),
        ("dpkg was interrupted", "前のインストールが途中で止まっています。端末で「sudo dpkg --configure -a」を実行してください。"),
        ("Bad return status for module build", "ドライバーの組み立て（ビルド）に失敗しました。今のカーネルにはまだ対応していない可能性があります。"),
        ("unmet dependencies", "足りないファイルがあります。USB メモリで持ち込んだときは、ダウンロード表のファイルが全部そろっているか確かめてください。"),
    ]
    for key, msg in checks:
        if key in log:
            return msg
    return "うまくいきませんでした。下の記録を「診断結果をコピー」と一緒に人に見せると原因がわかりやすいです。"


def find_terminal():
    for term, args in (("ptyxis", ["--"]), ("gnome-terminal", ["--"]),
                       ("konsole", ["-e"]), ("xfce4-terminal", ["-x"]),
                       ("x-terminal-emulator", ["-e"])):
        if shutil.which(term):
            return term, args
    return None, None


def _button(text, bold=False, height=38):
    b = QPushButton(text)
    b.setMinimumHeight(height)
    if bold:
        f = b.font()
        f.setBold(True)
        b.setFont(f)
    return b


class DiagnoseWorker(QObject):
    finished = Signal(dict)

    def __init__(self, demo):
        super().__init__()
        self.demo = demo

    def run(self):
        try:
            if self.demo:
                time.sleep(1.2)  # 調べている感じを出す
                result = self.demo.result()
            else:
                result = detect.diagnose()
        except Exception as e:  # 調べる途中の思わぬ失敗
            result = {"error": str(e), "devices": []}
        self.finished.emit(result)


class DeviceCard(QFrame):
    def __init__(self, dev, result, window):
        super().__init__()
        self.window = window
        fg, bg, status_text = STATUS_LOOK[dev["status"]]
        checks = dev.get("checks") or {}
        if dev["status"] == detect.OK and str(checks.get("state", "")).startswith("connected"):
            status_text = f"✔ 動いています（「{checks.get('ssid') or checks.get('connection')}」に接続中）"
        self.setObjectName("card")
        self.setStyleSheet(f"""
            #card {{ background: {bg}; border: 2px solid {fg}; border-radius: 10px; }}
            QLabel {{ background: transparent; }}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)

        kind = "内蔵 Wi-Fi" if dev["bus"] == "pci" else "USB 子機"
        title = QLabel(f"<b style='font-size:15pt'>{kind}：{dev['name']}</b>")
        title.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(QLabel(f"<b style='color:{fg}; font-size:14pt'>{status_text}</b>"))

        rule = dev["rule"]
        info = [
            f"チップの種類：{rule['family']}",
            f"ID：{dev['vendor']}:{dev['device']}",
            f"今使っているドライバー：{dev['driver'] or 'なし'}",
        ]
        if dev["interfaces"]:
            conn_now = str((dev.get("checks") or {}).get("state", "")).startswith("connected")
            states = ", ".join(f"{n}（{'接続中' if s == 'up' or conn_now else '未接続'}）"
                               for n, s in dev["iface_states"].items())
            info.append(f"Wi-Fi の窓口：{states}")
        detail = QLabel("<br>".join(info))
        detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(detail)

        lay.addWidget(self._explain(dev, result))
        if dev["status"] in (detect.NEED_DRIVER, detect.UNKNOWN) and dev["bus"] == "usb":
            guide = _button("Ubuntu で動きやすい USB 子機の選び方")
            guide.clicked.connect(window.open_adapter_guide)
            lay.addWidget(guide, 0, Qt.AlignLeft)
        if checks.get("items"):
            lay.addWidget(ChecksBox(dev, checks, window))

        buttons = QHBoxLayout()
        for b in self._buttons(dev, result):
            buttons.addWidget(b)
        buttons.addStretch()
        lay.addLayout(buttons)

    def _explain(self, dev, result):
        st = dev["status"]
        rule = dev["rule"]
        if st == detect.OK:
            text = "この Wi-Fi のドライバーは正しく動いています。"
            if dev.get("checks"):
                text += "下は「つながり具合」を調べた結果です。"
        elif st == detect.RADIO_OFF:
            rf = dev.get("rfkill") or {}
            if rf.get("hard"):
                text = ("パソコン本体のスイッチやキー（Fn ＋ 電波マークのキーなど）で、電波が切られています。"
                        "スイッチやキーで電波をオンにしてから「しらべる」を押してください。")
            else:
                text = ("Wi-Fi が設定でオフになっています（画面右上のメニューの Wi-Fi ボタンがオフ）。"
                        "「電波をオンにする」を押すと使えるようになります。<br>"
                        "<small>LAN ケーブルでネットを使っていて、わざと Wi-Fi をオフにしているなら、このままで大丈夫です。</small>")
        elif st == detect.NEED_FIRMWARE:
            text = ("ドライバーは読み込まれていますが、Wi-Fi として動いていません。"
                    "ファームウェア（チップを動かすための小さなデータ）が足りないことが多いです。<br>" + rule["note"])
            if result.get("firmware_errors"):
                text += "<br><small>起動時の記録：" + "<br>".join(
                    e.replace("<", "&lt;") for e in result["firmware_errors"][:3]) + "</small>"
        else:
            text = rule["note"]

        if dev["ubuntu_suggest"] and st != detect.OK:
            names = "、".join(p + ("（おすすめ）" if rec else "") for p, rec in dev["ubuntu_suggest"])
            text += f"<br><b>Ubuntu のおすすめ：</b>{names}"
        if st in NEEDS:
            installed = [p for p in dev["packages"] if p["installed"]]
            if installed and result.get("demo"):
                text += ("<br><b>ドライバーは入りました。パソコンを再起動すると動き始めます。</b>")
            elif not result["internet"] and (dev["packages"] or rule["packages"]):
                text += ("<br><b>ネットにつながっていないので、このままでは入れられません。</b>"
                         "スマホなどで一時的につなぐか、USB メモリで持ち込んでください。")
            elif not dev["packages"] and rule["packages"]:
                text += ("<br>※ 入れる候補のパッケージが、今の Ubuntu の一覧に見つかりませんでした。"
                         "インターネットにつないでから「しらべる」を押すと見つかることがあります。")
        lb = QLabel(text)
        lb.setWordWrap(True)
        return lb

    def _buttons(self, dev, result):
        btns = []
        st = dev["status"]
        w = self.window
        if st == detect.RADIO_OFF and not (dev.get("rfkill") or {}).get("hard"):
            b = _button("電波をオンにする", bold=True)
            b.clicked.connect(w.unblock_radio)
            btns.append(b)
        if st in NEEDS:
            installed = any(p["installed"] for p in dev["packages"])
            if installed and w.demo:
                b = _button("再起動する（お試し）", bold=True)
                b.clicked.connect(w.demo_reboot)
                btns.append(b)
            elif result["internet"]:
                for p in dev["packages"]:
                    reinstall = bool(p["installed"])
                    b = _button(f"{p['name']} を{'入れ直す' if reinstall else '入れる'}",
                                bold=not btns)
                    b.setToolTip(f"版：{p['candidate'] or p['installed']}")
                    b.clicked.connect(lambda _=False, n=p["name"], r=reinstall: w.install_package(n, r))
                    btns.append(b)
            else:
                names = [p["name"] for p in dev["packages"]] or dev["rule"]["packages"]
                if names:
                    b = _button("スマホなどで一時的につなぐ", bold=True)
                    b.clicked.connect(lambda: w.open_offline_guide(0))
                    btns.append(b)
                    b = _button("USB メモリで持ち込んで入れる")
                    b.clicked.connect(lambda _=False, n=names[0]: w.open_carry_in(n))
                    btns.append(b)
        return btns


LEVEL_LOOK = {
    netcheck.OK: ("✔", "#1b7f3b"),
    netcheck.WARN: ("⚠", "#a15c00"),
    netcheck.NG: ("✖", "#b3261e"),
    netcheck.INFO: ("ℹ", "#3b5ea8"),
}

ACTION_TEXT = {
    "connect": "Wi-Fi につなぐ",
    "reconnect": "つなぎ直す",
    "dns_change": "DNS を変える",
    "dns_revert": "DNS を元に戻す",
    "powersave_off": "省電力を切る（切れにくくする）",
    "powersave_revert": "省電力を元に戻す",
    "realtek_fix": "Realtek 向けの対策をする",
    "realtek_revert": "Realtek 向けの対策をやめる",
}


class ChecksBox(QFrame):
    """Wi-Fi の「つながり具合」の一覧と、直すボタン。"""

    def __init__(self, dev, checks, window):
        super().__init__()
        self.setObjectName("checks")
        self.setStyleSheet("#checks { background: rgba(255,255,255,0.75); border: 1px solid #b9cbbf;"
                           " border-radius: 8px; } QLabel { background: transparent; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 10)
        lay.addWidget(QLabel("<b>つながり具合</b>"))
        actions = []
        for it in checks["items"]:
            icon, color = LEVEL_LOOK.get(it["level"], ("・", "#333"))
            lb = QLabel(f"<span style='color:{color}; font-weight:bold'>{icon}</span>　{it['text']}")
            lb.setWordWrap(True)
            lay.addWidget(lb)
            if it.get("action") and it["action"] not in actions:
                actions.append(it["action"])
        row = QHBoxLayout()
        connected = str(checks.get("state", "")).startswith("connected")
        for i, a in enumerate(actions):
            text = ACTION_TEXT.get(a, a)
            if a == "connect" and connected:
                text = "別の Wi-Fi につなぐ"
            b = _button(text, bold=(i == 0 and not connected) or a != "connect")
            b.clicked.connect(lambda _=False, act=a: window.wifi_action(act, dev, checks))
            row.addWidget(b)
        row.addStretch()
        if actions:
            lay.addLayout(row)


BT_LOOK = {
    detect.OK: ("#1b7f3b", "#e6f4ea", "✔ 動いています"),
    detect.RADIO_OFF: ("#a15c00", "#fff4e0", "⚠ Bluetooth がオフになっています"),
    detect.NEED_FIRMWARE: ("#a15c00", "#fff4e0", "⚠ ドライバーはあるが動いていません"),
    detect.UNKNOWN: ("#555555", "#f1f1f1", "？ ドライバーが見つかりません"),
}


class BtCard(QFrame):
    def __init__(self, b, service, result, window):
        super().__init__()
        status = b["status"]
        if status == detect.OK and service in ("inactive", "missing"):
            status = detect.NEED_FIRMWARE  # 色だけ注意にする
        fg, bg, status_text = BT_LOOK[status]
        if b["status"] == detect.OK and service == "inactive":
            status_text = "⚠ Bluetooth の仕組みが止まっています"
        elif b["status"] == detect.OK and service == "missing":
            status_text = "⚠ Bluetooth を使うためのソフトが入っていません"
        self.setObjectName("card")
        self.setStyleSheet(f"#card {{ background: {bg}; border: 2px solid {fg}; border-radius: 10px; }}"
                           " QLabel { background: transparent; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)
        kind = "内蔵 Bluetooth" if b["internal"] else "Bluetooth 子機"
        title = QLabel(f"<b style='font-size:15pt'>{kind}：{b['name']}</b>")
        title.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(QLabel(f"<b style='color:{fg}; font-size:14pt'>{status_text}</b>"))
        info = [f"チップの種類：{b['family']}", f"ID：{b['vendor']}:{b['device']}",
                f"今使っているドライバー：{b['driver'] or 'なし'}"]
        if b["hcis"]:
            mark = ""
            if b.get("is_default") is True:
                mark = "　← Ubuntu がふだん使うのはこちら"
            elif b.get("is_default") is False:
                mark = "　（ふだんは使われていません）"
            info.append(f"Bluetooth の窓口：{', '.join(b['hcis'])}{mark}")
        detail = QLabel("<br>".join(info))
        detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(detail)

        st = b["status"]
        buttons = []
        if st == detect.RADIO_OFF:
            if b["rfkill"].get("hard"):
                text = "パソコン本体のスイッチやキーで、電波が切られています。スイッチやキーでオンにしてください。"
            else:
                text = "Bluetooth が設定でオフになっています。「Bluetooth をオンにする」を押すと使えます。"
                buttons.append(("Bluetooth をオンにする", window.bt_power_on))
        elif st == detect.NEED_FIRMWARE:
            text = ("ドライバーは読み込まれていますが、Bluetooth として動いていません。"
                    "ファームウェア（チップを動かすための小さなデータ）が足りないことが多いです。<br>" + b["note"])
            if b.get("firmware_errors"):
                text += "<br><small>起動時の記録：" + "<br>".join(
                    e.replace("<", "&lt;") for e in b["firmware_errors"][:3]) + "</small>"
            if result["internet"]:
                buttons.append(("linux-firmware を入れ直す",
                                lambda: window.install_package("linux-firmware", True)))
            else:
                buttons.append(("ネットがないときは", lambda: window.open_offline_guide(0)))
        elif st == detect.UNKNOWN:
            text = ("Bluetooth の機器は見つかりましたが、ドライバーが動いていません。" + b["note"]
                    + "<br>Ubuntu を最新にする（ソフトウェアの更新）と動くようになることがあります。")
        else:
            text = "この Bluetooth は正しく動いています。画面右上のメニューから Bluetooth の機器とつなげます。"
            if b.get("is_default") is False:
                text = ("この Bluetooth も正しく動いていますが、Ubuntu はふだん、もう一方の Bluetooth を使います。"
                        "こちらだけを使いたいときは、上のお知らせを見てください。")
            if b["vendor"] == "0a12":
                text += "<br>" + b["note"]
        if st == detect.OK and service == "inactive":
            text = ("Bluetooth のドライバーは動いていますが、Bluetooth の仕組み（bluetooth サービス）が止まっています。"
                    "「Bluetooth の仕組みを動かす」を押してください。")
            buttons.append(("Bluetooth の仕組みを動かす", window.bt_start_service))
        elif st == detect.OK and service == "missing":
            text = ("Bluetooth のドライバーは動いていますが、Bluetooth を使うためのソフト（bluez）が入っていません。")
            if result["internet"]:
                buttons.append(("bluez を入れる", lambda: window.install_package("bluez", False)))
        lb = QLabel(text)
        lb.setWordWrap(True)
        lay.addWidget(lb)
        row = QHBoxLayout()
        for i, (t, slot) in enumerate(buttons):
            btn = _button(t, bold=(i == 0))
            btn.clicked.connect(slot)
            row.addWidget(btn)
        row.addStretch()
        lay.addLayout(row)


class WiredCard(QFrame):
    def __init__(self, w, window):
        super().__init__()
        checks = w.get("checks") or {}
        connected = str(checks.get("state", "")).startswith("connected")
        if w["status"] != detect.OK:
            fg, bg, status_text = STATUS_LOOK[detect.NEED_DRIVER]
        elif connected:
            fg, bg, status_text = STATUS_LOOK[detect.OK]
            status_text = "✔ つながっています"
        else:
            fg, bg, status_text = "#555555", "#f1f1f1", "－ つながっていません"
        self.setObjectName("card")
        self.setStyleSheet(f"#card {{ background: {bg}; border: 2px solid {fg}; border-radius: 10px; }}"
                           " QLabel { background: transparent; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)
        if w.get("tether"):
            kind = "USB テザリング"
        else:
            kind = "有線 LAN" if w["bus"] == "pci" else "USB LAN アダプター"
        title = QLabel(f"<b style='font-size:15pt'>{kind}：{w['name']}</b>")
        title.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(QLabel(f"<b style='color:{fg}; font-size:14pt'>{status_text}</b>"))
        info = [f"ID：{w['vendor']}:{w['device']}", f"今使っているドライバー：{w['driver'] or 'なし'}"]
        if w["interfaces"]:
            info.append(f"LAN の窓口：{', '.join(w['interfaces'])}")
        detail = QLabel("<br>".join(info))
        detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(detail)
        if w["status"] != detect.OK and w.get("note"):
            lb = QLabel(w["note"])
            lb.setWordWrap(True)
            lay.addWidget(lb)
        if checks.get("items"):
            lay.addWidget(ChecksBox(w, checks, window))


class NoticeBox(QFrame):
    """上に出すお知らせ（文と、いくつかのボタン）。"""

    STYLES = {
        "warn": ("#fff8d6", "#d9b400"),
        "info": ("#e8f0fe", "#4a7bd0"),
        "good": ("#e6f4ea", "#1b7f3b"),
        "demo": ("#fde8dd", "#e95420"),
    }

    def __init__(self, kind, html, buttons=()):
        super().__init__()
        bg, border = self.STYLES[kind]
        self.setObjectName("notice")
        self.setStyleSheet(f"#notice {{ background:{bg}; border:1px solid {border}; border-radius:8px; }}"
                           "QLabel { background: transparent; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lb = QLabel(html)
        lb.setWordWrap(True)
        lay.addWidget(lb)
        if buttons:
            row = QHBoxLayout()
            for text, slot in buttons:
                b = _button(text, height=34)
                b.clicked.connect(slot)
                row.addWidget(b)
            row.addStretch()
            lay.addLayout(row)


class MainWindow(QMainWindow):
    def __init__(self, demo=None, after_reboot=False):
        """demo に DemoSession を渡すとお試しモード。after_reboot は再起動のあとの自動確認。"""
        super().__init__()
        self.demo = demo
        self.after_reboot = after_reboot
        self.result = None
        self.proc = None
        self.thread = None
        self.fake_timer = None
        self.children_windows = []
        title = f"{APP_NAME} v{__version__}"
        if demo:
            title += "（お試しモード）"
        self.setWindowTitle(title)
        self.resize(860, 800)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 14)

        root.addWidget(QLabel(
            f"<span style='font-size:20pt; font-weight:bold'>{APP_NAME}</span>"
            "　<span style='font-size:11pt'>Wi-Fi と Bluetooth を調べて、つながるまで手伝います</span>"))

        bar = QHBoxLayout()
        self.check_btn = _button("しらべる", bold=True, height=42)
        f = self.check_btn.font()
        f.setPointSize(f.pointSize() + 2)
        self.check_btn.setFont(f)
        self.check_btn.clicked.connect(self.start_diagnose)
        self.copy_btn = _button("診断結果をコピー", height=42)
        self.copy_btn.clicked.connect(self.copy_report)
        self.copy_btn.setEnabled(False)
        self.offline_btn = _button("ネットがないときは", height=42)
        self.offline_btn.clicked.connect(lambda: self.open_offline_guide(0))
        bar.addWidget(self.check_btn)
        bar.addWidget(self.copy_btn)
        bar.addWidget(self.offline_btn)
        bar.addStretch()
        if demo:
            again = _button("最初からやり直す", height=42)
            again.clicked.connect(self.demo_restart)
            bar.addWidget(again)
        else:
            trial = _button("お試しモード", height=42)
            trial.setToolTip("Wi-Fi がつながらないパソコンを再現して、流れを最後まで見られます")
            trial.clicked.connect(self.open_demo)
            bar.addWidget(trial)
        root.addLayout(bar)

        rows = (
            (("📶 速さを測る", "インターネットの速さ（下り・上り・応答）を測ります", self.open_speed),
             ("📈 回線の記録", "応答と速さを自動で記録して、時間帯ごとのグラフで見ます", self.open_record),
             ("🔔 見張り", "インターネットが止まったら知らせて、止まった時間を記録します", self.open_watch),
             ("📋 切れた記録", "何日分かの「勝手に切れた」記録をグラフで見ます", self.open_drop_history),
             ("🗓 月まとめ", "ひと月分の記録を 1 枚にまとめます（回線会社への相談用）", self.open_monthly),
             ("✅ 光回線チェック", "光回線の工事のあとに、速さ・応答・IPv6 などを確かめます", self.open_fiber)),
            (("📡 電波さがし", "部屋ごとの電波の強さと、近所の Wi-Fi のチャンネルの混み具合を調べます", self.open_radio),
             ("🌐 ルーターの設定", "ルーターの設定画面を開き、よく見るところを案内します", self.open_router),
             ("📱 Wi-Fi の QR", "スマホのカメラで読むだけで Wi-Fi につながる QR コードを出します", self.open_qr),
             ("🩺 診断ファイル", "家族のパソコンの診断を開く・このパソコンの結果を保存・Live USB 用のチェック道具を作る",
              self.open_family),
             ("💬 たずね窓に相談", "診断結果を、たずね窓（AI の相談役）に渡して相談します", self.ask_tazune),
             ("🛒 USB 子機の選び方", "Ubuntu で動きやすい Wi-Fi・Bluetooth 子機の選び方", self.open_adapter_guide)))
        for items in rows:
            bar2 = QHBoxLayout()
            for text, tip, slot in items:
                b = _button(text, height=32)
                b.setToolTip(tip)
                b.clicked.connect(slot)
                bar2.addWidget(b)
            bar2.addStretch()
            root.addLayout(bar2)

        if demo:
            root.addWidget(NoticeBox(
                "demo",
                f"<b>お試しモード：{demo.s['title']}</b><br>"
                "画面の流れだけを再現しています。本物のドライバーは入れず、パソコンの設定も変えません。"))

        if not demo:
            from . import report as _report
            if _report.is_live_session():
                root.addWidget(NoticeBox(
                    "info",
                    "<b>Live USB（お試し起動）で動いています。</b><br>"
                    "下の結果で、このパソコンに Ubuntu を入れたら Wi-Fi などが動くかが分かります。"
                    "「🩺 診断ファイル」で結果を USB メモリに保存しておくと、あとで見直せます。"))

        self.notices = QVBoxLayout()
        self.notices.setSpacing(8)
        root.addLayout(self.notices)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.cards = QWidget()
        self.cards_lay = QVBoxLayout(self.cards)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.cards_lay.setSpacing(12)
        self.scroll.setWidget(self.cards)
        root.addWidget(self.scroll, 1)

        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.hide()
        root.addWidget(self.progress)
        self.log_title = QLabel("<b>作業の記録</b>")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(170)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.Monospace)
        self.log.setFont(mono)
        self.log_title.hide()
        self.log.hide()
        root.addWidget(self.log_title)
        root.addWidget(self.log)

        self.start_diagnose()

    # ------------------------------------------------------------ 調べる
    def start_diagnose(self):
        if self.thread and self.thread.isRunning():
            return
        self.check_btn.setEnabled(False)
        self.check_btn.setText("しらべています…")
        self._clear(self.notices)
        self._clear(self.cards_lay)
        self.cards_lay.addWidget(QLabel("<span style='font-size:13pt'>🔍 Wi-Fi・有線 LAN・Bluetooth を調べています。少し待ってください…</span>"))
        self.cards_lay.addStretch()
        self.thread = QThread()
        self.worker = DiagnoseWorker(self.demo)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.show_result)
        self.worker.finished.connect(self.thread.quit)
        self.thread.start()

    @staticmethod
    def _clear(layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def show_result(self, result):
        self.result = result
        self.check_btn.setEnabled(True)
        self.check_btn.setText("もう一度しらべる")
        self.copy_btn.setEnabled("error" not in result)
        self._clear(self.cards_lay)

        if "error" in result:
            self.cards_lay.addWidget(QLabel(f"調べる途中でエラーが出ました：{result['error']}"))
            return

        if self.after_reboot:
            self.after_reboot = False
            ok = any(d["status"] == detect.OK for d in result["devices"])
            if ok:
                self.notices.addWidget(NoticeBox(
                    "good", "🔄 <b>再起動のあとの確認です。</b>Wi-Fi のドライバーが動き始めました。"
                            "下の「つながり具合」や「Wi-Fi につなぐ」で、家の Wi-Fi につないでください。"))
            else:
                self.notices.addWidget(NoticeBox(
                    "warn", "🔄 <b>再起動のあとの確認です。</b>まだ Wi-Fi が動いていません。"
                            "下の案内を見るか、「たずね窓に相談」「診断結果をコピー」で人に相談してください。"))
        if result.get("demo_connected"):
            self.notices.addWidget(NoticeBox(
                "good", f"<span style='font-size:14pt'><b>🎉 Wi-Fi につながりました！</b></span><br>"
                        f"「{self.demo.connected_ssid}」に接続しています。スマホのテザリングや LAN ケーブルは外してかまいません。"))
        needs = any(d["status"] in NEEDS for d in result["devices"])
        if not result["internet"]:
            btns = [("スマホなどで一時的につなぐ", lambda: self.open_offline_guide(0)),
                    ("USB メモリで持ち込む", lambda: self.open_offline_guide(2))]
            if self.demo:
                btns.append(("（お試し）テザリングでつないだことにする", lambda: self.demo_set_internet(True)))
            self.notices.addWidget(NoticeBox(
                "warn",
                "⚠ <b>インターネットにつながっていません。</b>"
                + ("ドライバーをダウンロードできないので、ほかの方法で一時的にネットにつなぐか、"
                   "別のパソコンで用意して USB メモリで持ち込んでください。" if needs else
                   "Wi-Fi のドライバーが必要になったときは、ほかの方法でネットにつないでください。"),
                btns))
        elif self.demo and self.demo.internet and not result.get("demo_connected"):
            self.notices.addWidget(NoticeBox(
                "info", "📱 スマホの USB テザリングで、一時的にインターネットにつながっています。"))
        if result.get("secure_boot") and needs:
            self.notices.addWidget(NoticeBox(
                "info",
                "ℹ セキュアブートが有効です。ドライバーによっては、入れたあと再起動の途中で"
                "<b>青い画面（MOK の登録）</b>が出ます。そのときは「Enroll MOK」を選び、"
                "入れるときに決めたパスワードを入力してください。"))

        if result.get("bluetooth") is not None:
            self.cards_lay.addWidget(QLabel("<span style='font-size:15pt; font-weight:bold'>Wi-Fi</span>"))
        working = [d for d in result["devices"] if d["status"] == detect.OK]
        if len(working) >= 2:
            used = [d for d in working
                    if str((d.get("checks") or {}).get("state", "")).startswith("connected")]
            kind = lambda d: "内蔵 Wi-Fi" if d["bus"] == "pci" else "USB 子機"
            if used:
                now = "、".join(f"{kind(d)}（{d['interfaces'][0]}）" for d in used)
                rest = [d for d in working if d not in used]
                text = (f"ℹ <b>Wi-Fi が {len(working)} つあります。</b>今つながっているのは{now}です。"
                        + ("ほかの Wi-Fi は使われていません。" if rest else ""))
            else:
                text = f"ℹ <b>Wi-Fi が {len(working)} つあります。</b>今はどちらも Wi-Fi にはつながっていません。"
            text += ("<br><small>ふだんは1つで十分です。内蔵 Wi-Fi で電波が強ければ USB 子機は抜いてかまいません。"
                     "内蔵 Wi-Fi の電波が弱い部屋では、USB 子機を延長ケーブルで机の上や窓ぎわに出して使うと強くなります。"
                     "2つとも同じ Wi-Fi につないでも、速くはなりません。</small>")
            self.cards_lay.addWidget(NoticeBox("info", text))
        if not result["devices"]:
            lb = QLabel(
                "<b style='font-size:14pt'>Wi-Fi の機器が見つかりませんでした。</b><br><br>"
                "考えられること：<br>"
                "・このパソコンにはもともと Wi-Fi が付いていない（デスクトップに多い）<br>"
                "・BIOS（UEFI）の設定で Wi-Fi が無効になっている<br>"
                "・USB 子機がしっかり挿さっていない、またはつなぎ窓がまだ知らない子機<br><br>"
                "USB 子機を使っているときは、挿し直してから「もう一度しらべる」を押してください。<br>"
                "Wi-Fi の付いていないパソコンなら、USB 子機を買えば Wi-Fi が使えるようになります。")
            lb.setWordWrap(True)
            self.cards_lay.addWidget(lb)
            guide = _button("Ubuntu で動きやすい USB 子機の選び方")
            guide.clicked.connect(self.open_adapter_guide)
            self.cards_lay.addWidget(guide, 0, Qt.AlignLeft)
        for dev in result["devices"]:
            self.cards_lay.addWidget(DeviceCard(dev, result, self))

        wr = result.get("wired")
        if wr and wr.get("devices"):
            self.cards_lay.addWidget(QLabel("<span style='font-size:15pt; font-weight:bold'>有線 LAN</span>"))
            for w in wr["devices"]:
                self.cards_lay.addWidget(WiredCard(w, self))

        btr = result.get("bluetooth")
        if btr is not None:
            self.cards_lay.addWidget(QLabel("<span style='font-size:15pt; font-weight:bold'>Bluetooth</span>"))
            if not btr["devices"]:
                gray = QLabel("<span style='color:#666'>Bluetooth の機器は見つかりませんでした。</span>")
                self.cards_lay.addWidget(gray)
            if btr.get("multiple"):
                default = next((b for b in btr["devices"] if b.get("is_default")), None)
                others = [b for b in btr["devices"] if b.get("is_default") is False]
                name_d = default["name"] if default else "hci0"
                name_o = "、".join(b["name"] for b in others)
                self.cards_lay.addWidget(NoticeBox(
                    "info",
                    f"ℹ <b>Bluetooth が {len(others) + 1} つあります。</b>"
                    f"Ubuntu の設定画面は、ふつう1つだけ（「{name_d}」）を使います。"
                    f"「{name_o}」をつないでいても、そちらは使われないことがあります。<br>"
                    "<small>片方だけ使いたいときは、使わない USB 子機を抜くか、"
                    "内蔵の方を使わないなら UEFI（BIOS）の設定で内蔵 Bluetooth を「無効」にすると、"
                    "迷わずにすみます。</small>"))
            for b in btr["devices"]:
                self.cards_lay.addWidget(BtCard(b, btr.get("service"), result, self))
        self.cards_lay.addStretch()

    def copy_report(self):
        if self.result:
            text = detect.report_text(self.result)
            if self.demo:
                text = "（お試しモードの結果です）\n" + text
            QGuiApplication.clipboard().setText(text)
            self.statusBar().showMessage("診断結果をコピーしました。メールや掲示板に貼り付けられます。", 5000)

    # ------------------------------------------------------------ ネットがないとき
    def carry_in_packages(self):
        """USB メモリで持ち込む候補のパッケージ名（足りない機器があるときだけ）。"""
        if not self.result:
            return []
        names = []
        for d in self.result["devices"]:
            if d["status"] in NEEDS:
                names += [p["name"] for p in d["packages"]] or d["rule"]["packages"]
        return list(dict.fromkeys(names))

    def open_offline_guide(self, tab=0):
        OfflineGuideDialog(self, tab).exec()

    def open_carry_in(self, pkg=None):
        pkgs = self.carry_in_packages()
        pkg = pkg or (pkgs[0] if pkgs else None)
        if not pkg:
            QMessageBox.information(self, APP_NAME, "今は、ドライバーが必要な Wi-Fi の機器が見つかっていません。")
            return
        if not PKG_RE.match(pkg):
            return
        CarryInDialog(self, pkg).exec()

    # ------------------------------------------------------------ 道具
    def open_speed(self):
        if self.result and not self.result.get("internet") and not self.demo:
            QMessageBox.information(self, APP_NAME, "インターネットにつながっていないので、速さは測れません。")
            return
        SpeedDialog(self).exec()

    def open_record(self):
        RecordDialog(self).exec()

    def open_drop_history(self):
        DropHistoryDialog(self).exec()

    def open_adapter_guide(self):
        AdapterGuideDialog(self).exec()

    def open_watch(self):
        WatchDialog(self).exec()

    def open_qr(self):
        QRDialog(self).exec()

    def open_fiber(self):
        FiberCheckDialog(self).exec()

    def open_monthly(self):
        MonthlyDialog(self).exec()

    def open_family(self):
        FamilyDialog(self).exec()

    def open_report_file(self, path):
        from . import report
        try:
            rep = report.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"診断ファイルを開けませんでした。\n{e}")
            return
        ReportViewDialog(self, rep).exec()

    def open_radio(self):
        RadioDialog(self).exec()

    def open_router(self):
        RouterDialog(self).exec()

    def ask_tazune(self):
        """診断結果を、たずね窓（AI の相談役）に渡す。"""
        if not self.result:
            return
        report = detect.report_text(self.result)
        if self.demo:
            report = "（お試しモードの結果です）\n" + report
        self.ask_tazune_text("つなぎ窓で Wi-Fi・有線 LAN・Bluetooth を調べた結果です。"
                             "困っていること：（ここに書いてください）\n\n" + report)

    def ask_tazune_text(self, question):
        QGuiApplication.clipboard().setText(question)
        exe = shutil.which("tazunemado")
        if not exe:
            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText("診断結果をコピーしました。\n\n"
                        "たずね窓（Ubuntu の困りごとをローカル AI に聞ける窓シリーズのソフト）が、"
                        "このパソコンに入っていません。入れると、この結果をそのまま相談できます。")
            get = box.addButton("たずね窓のページを開く", QMessageBox.AcceptRole)
            box.addButton("閉じる", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is get:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl(TAZUNE_URL))
            return
        try:
            os.makedirs(os.path.dirname(TAZUNE_QUESTION), exist_ok=True)
            with open(TAZUNE_QUESTION, "w", encoding="utf-8") as f:
                f.write(question)
        except OSError:
            pass
        # --ask-file はたずね窓が対応していれば、質問を入力欄に入れてくれる（対応前のたずね窓は無視する）
        QProcess.startDetached(exe, ["--ask-file", TAZUNE_QUESTION])
        QMessageBox.information(
            self, APP_NAME,
            "たずね窓を開きました。診断結果はコピーしてあります。\n\n"
            "たずね窓の入力欄に Ctrl+V で貼り付け、「困っていること：」のところに"
            "困っていることを書き足して送ってください。")

    def set_after_reboot_check(self):
        """次に起動したとき、1回だけつなぎ窓を開いて確かめる（自動起動の設定）。"""
        if self.demo or not shutil.which("tsunagimado"):
            return
        try:
            os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
            with open(AUTOSTART_FILE, "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\nType=Application\nName=TsunagiMado check after reboot\n"
                        "Name[ja]=つなぎ窓（再起動のあとの確認）\nExec=tsunagimado --after-reboot\n"
                        "Icon=tsunagimado\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n"
                        "X-GNOME-Autostart-Delay=8\n")
        except OSError:
            pass

    # ------------------------------------------------------------ お試しモード
    def open_demo(self):
        dlg = ScenarioDialog(self)
        if dlg.exec() != QDialog.Accepted or not dlg.choice:
            return
        w = MainWindow(demo=DemoSession(dlg.choice))
        w.show()
        self.children_windows.append(w)

    def demo_restart(self):
        if self._busy():
            return
        dlg = ScenarioDialog(self)
        if dlg.exec() != QDialog.Accepted or not dlg.choice:
            return
        w = MainWindow(demo=DemoSession(dlg.choice))
        w.move(self.pos())
        w.resize(self.size())
        w.show()
        # 新しい窓を残して、この窓は閉じる
        app = QApplication.instance()
        app.tsunagimado_windows = getattr(app, "tsunagimado_windows", []) + [w]
        self.close()

    def demo_set_internet(self, on):
        if self.demo:
            self.demo.internet = on
            self.demo.tethering = on
            self.start_diagnose()

    def demo_reboot(self):
        if not self.demo:
            return
        self._clear(self.notices)
        self._clear(self.cards_lay)
        self.log.hide()
        self.log_title.hide()
        self.progress.hide()
        self.cards_lay.addWidget(QLabel(
            "<div style='font-size:16pt'>🔄 再起動しています…（お試し）</div>"))
        self.cards_lay.addStretch()
        self.demo.rebooted = True
        self.after_reboot = True

        def done():
            self.check_btn.setEnabled(True)
            self.start_diagnose()
        self.check_btn.setEnabled(False)
        QTimer.singleShot(2200, done)

    # ------------------------------------------------------------ 直す
    def _busy(self):
        if (self.proc and self.proc.state() != QProcess.NotRunning) or \
                (self.fake_timer and self.fake_timer.isActive()):
            QMessageBox.information(self, APP_NAME, "いま作業中です。終わるまで待ってください。")
            return True
        return False

    def unblock_radio(self):
        if self._busy():
            return
        if self.demo:
            QMessageBox.information(self, APP_NAME, "お試しモードなので、実際には何もしません。")
            return
        # まず NetworkManager に頼む（パスワード不要）。次に rfkill、だめなら管理者権限で rfkill。
        if self._quiet(["rfkill", "unblock", "wifi"]) and shutil.which("nmcli"):
            self._quiet(["nmcli", "radio", "wifi", "on"])
            self.start_diagnose()
            return
        if shutil.which("nmcli"):
            self._show_log()
            self.log.clear()
            self.log.appendPlainText("▶ Wi-Fi をオンにしています…")
            r = QProcess()
            r.start("nmcli", ["radio", "wifi", "on"])
            r.waitForFinished(10000)
            if r.exitCode() == 0:
                self.log.appendPlainText("✔ Wi-Fi をオンにしました。")
                self.start_diagnose()
                return
        self._run_root(["rfkill", "unblock", "wifi"], "電波をオンにしています")

    @staticmethod
    def _quiet(cmd, timeout=10000):
        """パスワードのいらない短いコマンドを、その場で実行する。成功したら True。"""
        if not shutil.which(cmd[0]):
            return False
        p = QProcess()
        p.start(cmd[0], cmd[1:])
        if not p.waitForFinished(timeout):
            p.kill()
            return False
        return p.exitStatus() == QProcess.NormalExit and p.exitCode() == 0

    def wifi_action(self, action, dev, checks):
        if self._busy():
            return
        iface = checks.get("iface") or (dev["interfaces"] or [None])[0]
        conn = checks.get("connection") or ""
        if action == "connect":
            ConnectDialog(self, iface).exec()
            return
        if self.demo:
            QMessageBox.information(self, APP_NAME, "お試しモードなので、実際には何もしません。\n\n"
                                    f"本物では「{ACTION_TEXT.get(action, action)}」を実行します。")
            return
        q = shlex.quote
        if action == "reconnect":
            args = ["connection", "up", "id", conn] if conn else ["device", "connect", iface]
            self._start("nmcli", args, "つなぎ直しています", done_msg="つなぎ直しました。")
        elif action in ("dns_change", "dns_revert"):
            if not conn:
                return
            if action == "dns_change":
                if QMessageBox.question(
                        self, APP_NAME,
                        f"この Wi-Fi（{conn}）で使う DNS を、{netcheck.DNS_SERVERS}"
                        "（Cloudflare と Google の無料 DNS）に変えます。\n"
                        "あとで「DNS を元に戻す」で戻せます。よろしいですか？") != QMessageBox.Yes:
                    return
                mod = f"ipv4.dns {q(netcheck.DNS_SERVERS)} ipv4.ignore-auto-dns yes"
            else:
                mod = "ipv4.dns '' ipv4.ignore-auto-dns no"
            script = f"nmcli connection modify id {q(conn)} {mod} && nmcli connection up id {q(conn)}"
            self._start("/bin/sh", ["-c", script], "DNS の設定を変えています",
                        done_msg="DNS の設定を変えました。", record=action)
        elif action == "powersave_off":
            if QMessageBox.question(
                    self, APP_NAME,
                    "Wi-Fi の省電力を切って、切れにくくします。\n\n"
                    "設定を変えるとき、ネットが数秒切れます。パスワードを聞かれたら、"
                    "ログインのパスワードを入れてください。\nあとで「省電力を元に戻す」で戻せます。") != QMessageBox.Yes:
                return
            script = (f"printf '[connection]\\nwifi.powersave = 2\\n' > {q(netcheck.POWERSAVE_FILE)}"
                      " && systemctl restart NetworkManager")
            self._run_root(["/bin/sh", "-c", script], "省電力を切っています",
                           done_msg="省電力を切りました。しばらく使ってみて、「切れた記録」で切れなくなったか確かめてください。",
                           record=action)
        elif action == "powersave_revert":
            script = f"rm -f {q(netcheck.POWERSAVE_FILE)} && systemctl restart NetworkManager"
            self._run_root(["/bin/sh", "-c", script], "省電力を元に戻しています",
                           done_msg="省電力の設定を元に戻しました。", record=action)
        elif action == "realtek_fix":
            if QMessageBox.question(
                    self, APP_NAME,
                    "Realtek の Wi-Fi ドライバーの省電力を弱めて、切れにくくします。\n"
                    "パソコンを再起動すると効きます。あとで「やめる」ボタンで元に戻せます。\n\nよろしいですか？") \
                    != QMessageBox.Yes:
                return
            script = f"printf '%s' {q(netcheck.REALTEK_OPTIONS)} > {q(netcheck.REALTEK_FILE)}"
            self._run_root(["/bin/sh", "-c", script], "Realtek 向けの対策を書き込んでいます",
                           done_msg="書き込みました。パソコンを再起動すると効きます。", record=action)
        elif action == "realtek_revert":
            self._run_root(["rm", "-f", netcheck.REALTEK_FILE], "Realtek 向けの対策を消しています",
                           done_msg="消しました。パソコンを再起動すると元に戻ります。", record=action)

    def bt_power_on(self):
        if self._busy():
            return
        if self.demo:
            QMessageBox.information(self, APP_NAME, "お試しモードなので、実際には何もしません。")
            return
        if self._quiet(["rfkill", "unblock", "bluetooth"]):
            self._quiet(["bluetoothctl", "power", "on"])
            self.start_diagnose()
            return
        self._run_root(["rfkill", "unblock", "bluetooth"], "Bluetooth をオンにしています")

    def bt_start_service(self):
        if self._busy():
            return
        self._run_root(["systemctl", "enable", "--now", "bluetooth"], "Bluetooth の仕組みを動かしています",
                       done_msg="Bluetooth の仕組みを動かしました。")

    def _confirm_install(self, name, reinstall, from_usb, dkms_terminal):
        verb = "入れ直し" if reinstall else "インストールし"
        src = "USB メモリのファイルで" if from_usb else "インターネットから取ってきて"
        msg = (f"{name} を{src}{verb}ます。よろしいですか？\n\n"
               "パスワードを聞かれたら、パソコンにログインするときのパスワードを入れてください。")
        if dkms_terminal:
            msg = (f"{name} を入れます。\n\nセキュアブートが有効なので、端末（黒い画面）を開いて入れます。"
                   "途中で「MOK のパスワード」を決めるよう聞かれたら、8文字以上のパスワードを2回入れてください。"
                   "再起動したときの青い画面で、そのパスワードを使います。")
        return QMessageBox.question(self, APP_NAME, msg) == QMessageBox.Yes

    def install_package(self, name, reinstall, from_usb=False):
        if self._busy() or not PKG_RE.match(name):
            return
        if self.demo:
            if from_usb or self._confirm_install(name, reinstall, False, False):
                self._fake_install(from_usb)
            return
        if self.result and not self.result["internet"]:
            QMessageBox.warning(self, APP_NAME, "インターネットにつながっていないので入れられません。\n"
                                "「ネットがないときは」の方法を試してください。")
            return

        pkgs = offline.packages_for(name)
        flag = "--reinstall " if reinstall else ""
        script = f"apt-get update && apt-get install -y {flag}{' '.join(pkgs)}"
        terminal = offline.needs_build(name) and self.result and self.result.get("secure_boot")
        if not self._confirm_install(name, reinstall, False, terminal):
            return
        if terminal:
            self._run_in_terminal(f"sudo sh -c '{script}'")
            return
        self._run_root(["/bin/sh", "-c", "DEBIAN_FRONTEND=noninteractive " + script],
                       f"{name} を入れています", after_install=True)

    def install_local_debs(self, paths, name):
        """USB メモリに持ち込んだ .deb をまとめて入れる（ネットは使わない）。"""
        if self._busy() or not paths:
            return
        paths = [os.path.abspath(p) for p in paths]
        terminal = offline.needs_build(name) and self.result and self.result.get("secure_boot")
        if terminal:
            if self._confirm_install(name, False, True, True):
                self._run_in_terminal("sudo apt-get install -y " + " ".join(shlex.quote(p) for p in paths))
            return
        if not self._confirm_install(name, False, True, False):
            return
        self._run_root(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y"] + paths,
                       f"USB メモリから {name} を入れています", after_install=True)

    def _fake_install(self, from_usb):
        """お試しモードのインストール（記録を流すだけ）。"""
        lines = self.demo.install_log(from_usb)
        self._show_log()
        self.log.clear()
        self.log.appendPlainText(f"▶ {self.demo.s['package']} を入れています…（お試し）")
        self.progress.setRange(0, len(lines))
        self.progress.setValue(0)
        self.progress.setFormat("インストール中… %p%")
        self.progress.show()
        self.check_btn.setEnabled(False)
        state = {"i": 0}

        def step():
            i = state["i"]
            if i < len(lines):
                self.log.appendPlainText(lines[i])
                self.progress.setValue(i + 1)
                state["i"] += 1
                return
            self.fake_timer.stop()
            self.progress.setFormat("終わりました")
            self.log.appendPlainText("✔ 終わりました。")
            self.check_btn.setEnabled(True)
            self.demo.installed = True
            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText("インストールが終わりました。\n\n"
                        "パソコンを再起動すると、Wi-Fi が使えるようになります。")
            now = box.addButton("今すぐ再起動する（お試し）", QMessageBox.AcceptRole)
            box.addButton("あとで", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is now:
                self.demo_reboot()
            else:
                self.start_diagnose()

        self.fake_timer = QTimer(self)
        self.fake_timer.timeout.connect(step)
        self.fake_timer.start(260)

    def _run_in_terminal(self, command):
        term, args = find_terminal()
        if not term:
            QMessageBox.warning(self, APP_NAME, "端末が見つかりませんでした。次のコマンドを端末で実行してください。\n\n" + command)
            return
        full = f"{command}; echo; echo '終わりました。Enter キーで閉じます。終わったらパソコンを再起動してください。'; read _"
        QProcess.startDetached(term, args + ["bash", "-c", full])
        self._show_log()
        self.log.appendPlainText(f"端末で実行しました：{command}")

    def _show_log(self):
        self.log_title.show()
        self.log.show()

    def _run_root(self, cmd, title, after_install=False, done_msg=None, record=None):
        if not shutil.which("pkexec"):
            QMessageBox.warning(self, APP_NAME, "pkexec が見つかりません。「sudo apt install pkexec」で入れてください。")
            return
        self._start("pkexec", cmd, title, after_install, done_msg, record)

    def _start(self, program, args, title, after_install=False, done_msg=None, record=None):
        self._show_log()
        self.log.clear()
        self.log.appendPlainText(f"▶ {title}…")
        self.progress.setRange(0, 0)
        self.progress.setFormat("作業中…")
        self.progress.show()
        self.check_btn.setEnabled(False)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read_proc)
        self.proc.finished.connect(lambda code, _s: self._proc_done(code, after_install, done_msg,
                                                                    program == "pkexec", record))
        self.proc.start(program, args)

    def _read_proc(self):
        text = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        self.log.appendPlainText(text.rstrip())
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _proc_done(self, code, after_install, done_msg=None, root=True, record=None):
        self.check_btn.setEnabled(True)
        self.progress.hide()
        if code == 0:
            self.log.appendPlainText("✔ 終わりました。")
            if record:
                history.add_action(record)
            if after_install:
                history.add_action("install")
            if after_install or record == "realtek_fix":
                self.set_after_reboot_check()
            if after_install:
                QMessageBox.information(self, APP_NAME, "インストールが終わりました。\n\n"
                                        "パソコンを再起動すると Wi-Fi が使えるようになることが多いです。"
                                        "再起動すると、つなぎ窓が1回だけ自動で開いて、Wi-Fi が動いたかを確かめます。")
            elif done_msg:
                QMessageBox.information(self, APP_NAME, done_msg)
            self.start_diagnose()
        elif root and code in (126, 127):
            self.log.appendPlainText("パスワードの入力がキャンセルされたので、何もしませんでした。")
        else:
            msg = friendly_error(self.log.toPlainText())
            self.log.appendPlainText("✖ " + msg)
            QMessageBox.warning(self, APP_NAME, msg)


def main():
    if "--version" in sys.argv:
        print(f"tsunagimado {__version__}")
        return 0
    demo_key = None
    after_reboot = "--after-reboot" in sys.argv
    if after_reboot:
        try:
            os.remove(AUTOSTART_FILE)  # 1回だけ
        except OSError:
            pass
    for a in sys.argv[1:]:
        if a == "--demo":
            demo_key = "ask"
        elif a.startswith("--demo="):
            demo_key = a.split("=", 1)[1]
    app = QApplication([a for a in sys.argv if not a.startswith("--demo") and a != "--after-reboot"])
    app.setApplicationName("tsunagimado")
    app.setDesktopFileName("tsunagimado")
    app.setWindowIcon(QIcon.fromTheme("tsunagimado", QIcon(
        os.path.join(os.path.dirname(__file__), "tsunagimado.svg"))))
    from .demo import SCENARIOS
    if demo_key == "ask":
        dlg = ScenarioDialog()
        if dlg.exec() != QDialog.Accepted or not dlg.choice:
            return 0
        demo_key = dlg.choice
    if demo_key and demo_key not in SCENARIOS:
        print("--demo= には pci か usb を指定してください", file=sys.stderr)
        return 2
    w = MainWindow(demo=DemoSession(demo_key) if demo_key else None, after_reboot=after_reboot)
    w.show()
    files = [a for a in sys.argv[1:] if a.endswith(".tsunagi") and os.path.exists(a)]
    if files:
        QTimer.singleShot(300, lambda: w.open_report_file(files[0]))
    return app.exec()
