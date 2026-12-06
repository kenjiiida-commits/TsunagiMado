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
from .demo import DemoSession, NETWORK_NAME
from .dialogs import CarryInDialog, OfflineGuideDialog, ScenarioDialog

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
        if result.get("demo_connected"):
            status_text = f"✔ 動いています（「{NETWORK_NAME}」に接続中）"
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
            states = ", ".join(f"{n}（{'接続中' if s == 'up' else '未接続'}）"
                               for n, s in dev["iface_states"].items())
            info.append(f"Wi-Fi の窓口：{states}")
        detail = QLabel("<br>".join(info))
        detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(detail)

        lay.addWidget(self._explain(dev, result))

        buttons = QHBoxLayout()
        for b in self._buttons(dev, result):
            buttons.addWidget(b)
        buttons.addStretch()
        lay.addLayout(buttons)

    def _explain(self, dev, result):
        st = dev["status"]
        rule = dev["rule"]
        if st == detect.OK:
            text = "この Wi-Fi は正しく動いています。画面右上のメニューから Wi-Fi を選んでつなげます。"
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
    def __init__(self, demo=None):
        """demo に DemoSession を渡すとお試しモード。"""
        super().__init__()
        self.demo = demo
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
            "　<span style='font-size:11pt'>Wi-Fi のドライバーを調べて、ボタン1つで入れます</span>"))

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

        if demo:
            root.addWidget(NoticeBox(
                "demo",
                f"<b>お試しモード：{demo.s['title']}</b><br>"
                "画面の流れだけを再現しています。本物のドライバーは入れず、パソコンの設定も変えません。"))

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
        self.cards_lay.addWidget(QLabel("<span style='font-size:13pt'>🔍 Wi-Fi の機器を調べています。少し待ってください…</span>"))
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

        if result.get("demo_connected"):
            self.notices.addWidget(NoticeBox(
                "good", f"<span style='font-size:14pt'><b>🎉 Wi-Fi につながりました！</b></span><br>"
                        f"「{NETWORK_NAME}」に接続しています。スマホのテザリングや LAN ケーブルは外してかまいません。"))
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

        if not result["devices"]:
            lb = QLabel(
                "<b style='font-size:14pt'>Wi-Fi の機器が見つかりませんでした。</b><br><br>"
                "考えられること：<br>"
                "・このパソコンにはもともと Wi-Fi が付いていない（デスクトップに多い）<br>"
                "・BIOS（UEFI）の設定で Wi-Fi が無効になっている<br>"
                "・USB 子機がしっかり挿さっていない、またはつなぎ窓がまだ知らない子機<br><br>"
                "USB 子機を使っているときは、挿し直してから「もう一度しらべる」を押してください。")
            lb.setWordWrap(True)
            self.cards_lay.addWidget(lb)
        for dev in result["devices"]:
            self.cards_lay.addWidget(DeviceCard(dev, result, self))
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
        # まず NetworkManager に頼む（パスワード不要）。だめなら管理者権限で rfkill。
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

    def _run_root(self, cmd, title, after_install=False):
        if not shutil.which("pkexec"):
            QMessageBox.warning(self, APP_NAME, "pkexec が見つかりません。「sudo apt install pkexec」で入れてください。")
            return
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
        self.proc.finished.connect(lambda code, _s: self._proc_done(code, after_install))
        self.proc.start("pkexec", cmd)

    def _read_proc(self):
        text = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        self.log.appendPlainText(text.rstrip())
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _proc_done(self, code, after_install):
        self.check_btn.setEnabled(True)
        self.progress.hide()
        if code == 0:
            self.log.appendPlainText("✔ 終わりました。")
            if after_install:
                QMessageBox.information(self, APP_NAME, "インストールが終わりました。\n\n"
                                        "パソコンを再起動すると Wi-Fi が使えるようになることが多いです。"
                                        "再起動したら、もう一度つなぎ窓で調べてみてください。")
            self.start_diagnose()
        elif code in (126, 127):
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
    for a in sys.argv[1:]:
        if a == "--demo":
            demo_key = "ask"
        elif a.startswith("--demo="):
            demo_key = a.split("=", 1)[1]
    app = QApplication([a for a in sys.argv if not a.startswith("--demo")])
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
    w = MainWindow(demo=DemoSession(demo_key) if demo_key else None)
    w.show()
    return app.exec()
