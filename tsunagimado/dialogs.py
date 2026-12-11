"""つなぎ窓の小窓（ダイアログ）たち。"""

import os
import shutil
import re

from PySide6.QtCore import QObject, QProcess, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from PySide6.QtGui import QGuiApplication

from . import offline
from .demo import SCENARIOS

APP_NAME = "つなぎ窓"


def _label(html, selectable=False):
    lb = QLabel(html)
    lb.setWordWrap(True)
    lb.setTextFormat(Qt.RichText)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def _big_button(text, bold=True):
    b = QPushButton(text)
    b.setMinimumHeight(44)
    f = b.font()
    f.setBold(bold)
    f.setPointSize(f.pointSize() + 1)
    b.setFont(f)
    return b


def _scrolled(widget):
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setWidget(widget)
    return sc


def _usb_start_dir():
    user = os.environ.get("USER", "")
    for d in (f"/media/{user}", "/media", f"/run/media/{user}"):
        if os.path.isdir(d) and os.listdir(d):
            return d
    return os.path.expanduser("~")


# ====================================================================== お試しの場面えらび
class ScenarioDialog(QDialog):
    """お試しモードで再現する場面を選ぶ。self.choice に 'pci' か 'usb'。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.choice = None
        self.setWindowTitle(f"{APP_NAME}：お試しモード")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.addWidget(_label(
            "<span style='font-size:16pt; font-weight:bold'>お試しモード</span><br>"
            "Wi-Fi がつながらないパソコンを再現して、調べる → 案内 → インストール → つながる、"
            "までの流れを最後まで見られます。<br>"
            "<b>本物のドライバーは入れず、パソコンの設定も変えません。</b><br><br>"
            "どの場面を再現しますか？"))
        for key, s in SCENARIOS.items():
            b = _big_button(f"{s['title']}\n（{s['short']}）")
            b.setMinimumHeight(64)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            lay.addWidget(b)
        cancel = QPushButton("やめる")
        cancel.clicked.connect(self.reject)
        lay.addWidget(cancel, 0, Qt.AlignRight)

    def _pick(self, key):
        self.choice = key
        self.accept()


# ====================================================================== ネットがないとき
class OfflineGuideDialog(QDialog):
    """ネットがないときに、一時的につなぐ方法と、USB メモリで持ち込む方法を案内する。"""

    def __init__(self, window, start_tab=0):
        super().__init__(window)
        self.window = window
        self.setWindowTitle(f"{APP_NAME}：ネットがないときは")
        self.resize(700, 600)
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>ネットがないときの3つの方法</span><br>"
            "ドライバーはインターネットから取ってきます。Wi-Fi が使えないときは、"
            "<b>ほかの方法で一時的にネットにつなぐ</b>か、<b>USB メモリで持ち込み</b>ます。"))
        tabs = QTabWidget()
        tabs.addTab(_scrolled(self._phone_tab()), "① スマホでつなぐ")
        tabs.addTab(_scrolled(self._lan_tab()), "② LAN ケーブル")
        tabs.addTab(_scrolled(self._usb_tab()), "③ USB メモリで持ち込む")
        tabs.setCurrentIndex(start_tab)
        lay.addWidget(tabs, 1)

        row = QHBoxLayout()
        if getattr(window, "demo", None):
            fake = QPushButton("（お試し）スマホのテザリングでつないだことにする")
            fake.clicked.connect(self._fake_tether)
            row.addWidget(fake)
        row.addStretch()
        again = _big_button("つないだので、もう一度しらべる")
        again.clicked.connect(self._recheck)
        close = QPushButton("閉じる")
        close.setMinimumHeight(44)
        close.clicked.connect(self.reject)
        row.addWidget(again)
        row.addWidget(close)
        lay.addLayout(row)

    def _page(self, html, extra=None):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(_label(html))
        if extra:
            v.addWidget(extra)
        v.addStretch()
        return w

    def _phone_tab(self):
        return self._page(
            "<h3>スマホの「USB テザリング」でつなぐ（いちばん手軽）</h3>"
            "スマホの電波（モバイルデータ通信）を、USB ケーブルでパソコンに分けてもらう方法です。"
            "Ubuntu はたいてい<b>何も入れなくても</b>そのまま使えます。"
            "<h4>Android の場合</h4><ol>"
            "<li>スマホとパソコンを、充電用の USB ケーブルでつなぎます。</li>"
            "<li>スマホの「設定」→「ネットワークとインターネット」→「アクセスポイントとテザリング」を開きます"
            "（機種により「テザリング」「インターネット共有」などの名前です）。</li>"
            "<li>「<b>USB テザリング</b>」をオンにします。</li>"
            "<li>パソコンの画面右上に、有線でつながったような印が出たら成功です。</li></ol>"
            "<h4>iPhone の場合</h4><ol>"
            "<li>iPhone の「設定」→「インターネット共有」→「ほかの人の接続を許可」をオンにします。</li>"
            "<li>USB ケーブルでパソコンにつなぎ、iPhone に「このコンピュータを信頼しますか？」と出たら「信頼」を押します。</li>"
            "<li>パソコンが自動でつながります。つながらないときはケーブルを挿し直してください。</li></ol>"
            "<p><b>通信量の目安：</b>ドライバーを入れるのに、だいたい 30〜100 MB ほど使います。"
            "スマホの料金プランの残りに気をつけてください。</p>"
            "<p>つながったら「つないだので、もう一度しらべる」を押してください。</p>")

    def _lan_tab(self):
        return self._page(
            "<h3>LAN ケーブル（有線）でつなぐ</h3>"
            "<ol><li>家のルーター（Wi-Fi の親機）の後ろにある LAN の差し込み口と、パソコンの LAN 端子を、"
            "LAN ケーブルでつなぎます。</li>"
            "<li>Ubuntu は自動でつながります。画面右上に有線の印が出たら成功です。</li></ol>"
            "<p><b>パソコンに LAN 端子がないとき：</b>"
            "「USB LAN アダプター」（USB に挿す LAN 端子）を使います。"
            "家電量販店で千円〜2千円ほどで売っていて、ほとんどの物は Ubuntu で挿すだけで動きます。</p>"
            "<p>ルーターが遠いときは、①のスマホのテザリングが手軽です。</p>")

    def _usb_tab(self):
        btn = _big_button("USB メモリで持ち込む手順を始める")
        btn.clicked.connect(self._open_carry_in)
        has = bool(self.window.carry_in_packages())
        if not has:
            btn.setEnabled(False)
            btn.setToolTip("ドライバーが必要な機器が見つかったときに使えます")
        return self._page(
            "<h3>別のパソコンでダウンロードして、USB メモリで持ち込む</h3>"
            "スマホも LAN ケーブルも使えないときの方法です。家族や友だちのパソコン、"
            "ネットカフェのパソコンなど、<b>ネットにつながるパソコンなら何でも</b>（Windows でも Mac でも）かまいません。"
            "<ol>"
            "<li><b>このパソコンで：</b>つなぎ窓が、必要なファイルの「ダウンロード表」を USB メモリに書き出します。</li>"
            "<li><b>別のパソコンで：</b>USB メモリの「tsunagimado-download.html」を開き、"
            "リンクを順番にクリックしてダウンロードし、USB メモリの「tsunagimado-files」フォルダに入れます。</li>"
            "<li><b>このパソコンに戻って：</b>USB メモリを挿し、つなぎ窓の「USB メモリから入れる」を押します。"
            "ファイルがそろっているかを確かめてから入れます。</li>"
            "</ol>"
            "<p>必要なファイルは、このパソコンの Ubuntu とカーネルの版に合わせて選びます。"
            "ほかのパソコン用のダウンロード表は使えないので注意してください。</p>", btn)

    def _open_carry_in(self):
        self.accept()
        self.window.open_carry_in()

    def _fake_tether(self):
        self.window.demo_set_internet(True)
        self.accept()

    def _recheck(self):
        self.accept()
        self.window.start_diagnose()


# ====================================================================== USB メモリで持ち込む
class CarryInDialog(QDialog):
    def __init__(self, window, pkg):
        super().__init__(window)
        self.window = window
        self.pkg = pkg
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：USB メモリで持ち込む")
        self.resize(720, 640)

        if self.demo:
            self.pkgs = offline.packages_for(pkg)
            self.files, err = self.demo.files(), None
        else:
            self.pkgs = offline.packages_for(pkg)
            self.files, err = offline.download_list(self.pkgs)

        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            f"<span style='font-size:15pt; font-weight:bold'>{pkg} を USB メモリで持ち込む</span>"))

        # ---- ①
        lay.addWidget(_label("<h3 style='margin-bottom:0'>① ダウンロード表を USB メモリに書き出す（このパソコンで）</h3>"))
        if self.files:
            total = offline.human_size(sum(f["size"] for f in self.files))
            names = "<br>".join(f"・{f['filename']}（{offline.human_size(f['size'])}）" for f in self.files)
            lay.addWidget(_label(f"必要なファイルは <b>{len(self.files)} 個</b>、合計 <b>{total}</b> です。"
                                 "USB メモリの空きが足りるか確かめてください。"))
            box = _label(f"<small>{names}</small>", selectable=True)
            box.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            lay.addWidget(_scrolled(box), 1)
        else:
            msg = ("このパソコンでは、必要なファイルの一覧を自動で作れませんでした"
                   "（Ubuntu をネットなしで入れた直後などに起こります）。"
                   "ダウンロード表には、Ubuntu のパッケージのページへのリンクを書き出すので、"
                   "そこから手で探してください。")
            if err:
                msg += f"<br><small>理由：{err[:200]}</small>"
            lay.addWidget(_label(msg))
        export = _big_button("① ダウンロード表を USB メモリに書き出す")
        export.clicked.connect(self._export)
        lay.addWidget(export)

        # ---- ②
        lay.addWidget(_label(
            "<h3 style='margin-bottom:0'>② 別のパソコンでダウンロードする</h3>"
            "USB メモリを、ネットにつながる別のパソコンに挿して「tsunagimado-download.html」を開きます。"
            "リンクを<b>全部</b>クリックしてダウンロードし、USB メモリの「tsunagimado-files」フォルダに入れます。"))

        # ---- ③
        lay.addWidget(_label("<h3 style='margin-bottom:0'>③ USB メモリから入れる（このパソコンで）</h3>"
                             "USB メモリをこのパソコンに戻して、下のボタンを押します。"
                             "USB メモリのいちばん上のフォルダを選んでください。"))
        install = _big_button("③ USB メモリから入れる")
        install.clicked.connect(self._install)
        lay.addWidget(install)

        close = QPushButton("閉じる")
        close.clicked.connect(self.reject)
        lay.addWidget(close, 0, Qt.AlignRight)

    def _pick_folder(self, title):
        return QFileDialog.getExistingDirectory(self, title, _usb_start_dir())

    def _export(self):
        if self.demo:
            QMessageBox.information(
                self, APP_NAME,
                "（お試しモードなので、実際には書き出しません）\n\n"
                "本物では、選んだ USB メモリに次のものを作ります。\n"
                f"・{offline.HTML_NAME}（ダウンロード表。別のパソコンで開きます）\n"
                f"・{offline.LIST_NAME}（ファイルを確かめるための一覧）\n"
                f"・{offline.FILES_DIR} フォルダ（ダウンロードしたファイルを入れる場所）")
            return
        folder = self._pick_folder("ダウンロード表を書き出す USB メモリを選んでください")
        if not folder:
            return
        try:
            path = offline.write_kit(folder, self.pkgs, self.files)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"書き出せませんでした。\n{e}")
            return
        QMessageBox.information(
            self, APP_NAME,
            f"書き出しました。\n\n{path}\n\n"
            "USB メモリを取り外して、ネットにつながる別のパソコンでこのファイルを開いてください。")

    def _install(self):
        if self.demo:
            n = len(self.files)
            QMessageBox.information(
                self, APP_NAME,
                f"（お試しモード）USB メモリの中身を確かめました。\n\n必要なファイル {n} 個が全部そろっていました。")
            self.accept()
            self.window.install_package(self.pkg, False, from_usb=True)
            return
        folder = self._pick_folder("ダウンロードしたファイルが入った USB メモリを選んでください")
        if not folder:
            return
        res = offline.check_kit(folder)
        if not res["ok"]:
            text = res["message"]
            if res["missing"]:
                text += "\n\n足りないファイル：\n" + "\n".join("・" + m for m in res["missing"][:15])
                text += "\n\nもう一度、別のパソコンでダウンロード表を開き、足りないものをダウンロードしてください。"
            QMessageBox.warning(self, APP_NAME, text)
            return
        if QMessageBox.question(self, APP_NAME, res["message"] + "\n\nこのファイルで入れますか？") \
                != QMessageBox.Yes:
            return
        self.accept()
        self.window.install_local_debs(res["found"], self.pkg)


# ====================================================================== Wi-Fi につなぐ
class _Job(QObject):
    done = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:  # 調べる途中の思わぬ失敗
            self.done.emit(e)


def run_later(owner, fn, callback):
    """fn を別のスレッドで動かし、終わったら callback(結果) を画面側で呼ぶ。"""
    th = QThread(owner)
    job = _Job(fn)
    job.moveToThread(th)
    th.started.connect(job.run)
    job.done.connect(callback)
    job.done.connect(th.quit)
    owner._jobs = getattr(owner, "_jobs", []) + [(th, job)]
    th.start()


def bars(signal):
    n = 4 if signal >= 75 else 3 if signal >= 50 else 2 if signal >= 25 else 1
    return "■" * n + "□" * (4 - n)


def connect_error_text(out):
    low = out.lower()
    if "secrets were required" in low or "psk: property is invalid" in low or "no-secrets" in low:
        return "パスワードが違うようです。大文字・小文字も確かめて、もう一度入れてください。"
    if "no network with ssid" in low:
        return "その Wi-Fi が見つかりませんでした。「探し直す」を押してください。"
    if "timeout" in low or "timed out" in low:
        return "時間内につながりませんでした。ルーターに近づいてもう一度試してください。"
    if "not authorized" in low:
        return "Wi-Fi の設定を変える許可がありませんでした。"
    return "つながりませんでした。\n" + out.strip()[-300:]


class ConnectDialog(QDialog):
    def __init__(self, window, iface):
        super().__init__(window)
        self.window = window
        self.iface = iface
        self.demo = window.demo
        self.networks = []
        self.proc = None
        self.setWindowTitle(f"{APP_NAME}：Wi-Fi につなぐ")
        self.resize(560, 560)

        lay = QVBoxLayout(self)
        lay.addWidget(_label("<span style='font-size:15pt; font-weight:bold'>Wi-Fi につなぐ</span><br>"
                             "つなぎたい Wi-Fi を選んで、パスワードを入れてください。"
                             "家の Wi-Fi の名前とパスワードは、たいていルーターのシールに書いてあります。"))
        self.listw = QListWidget()
        f = self.listw.font()
        f.setPointSize(f.pointSize() + 2)
        self.listw.setFont(f)
        self.listw.currentRowChanged.connect(self._selected)
        self.listw.itemDoubleClicked.connect(lambda _i: self._connect())
        lay.addWidget(self.listw, 1)

        self.rescan_btn = QPushButton("探し直す")
        self.rescan_btn.clicked.connect(lambda: self.scan(True))
        lay.addWidget(self.rescan_btn, 0, Qt.AlignLeft)

        self.pw_label = QLabel("パスワード：")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setMinimumHeight(36)
        self.pw.returnPressed.connect(self._connect)
        self.show_pw = QCheckBox("パスワードを表示する")
        self.show_pw.toggled.connect(
            lambda on: self.pw.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        row = QHBoxLayout()
        row.addWidget(self.pw_label)
        row.addWidget(self.pw, 1)
        lay.addLayout(row)
        lay.addWidget(self.show_pw)

        self.status = _label("")
        lay.addWidget(self.status)

        btns = QHBoxLayout()
        btns.addStretch()
        self.go = _big_button("つなぐ")
        self.go.clicked.connect(self._connect)
        close = QPushButton("閉じる")
        close.setMinimumHeight(44)
        close.clicked.connect(self.reject)
        btns.addWidget(self.go)
        btns.addWidget(close)
        lay.addLayout(btns)
        self._selected(-1)
        self.scan(False)

    # ---------------------------------------------------- 一覧
    def scan(self, force):
        self.listw.clear()
        self.status.setText("近くの Wi-Fi を探しています…")
        self.rescan_btn.setEnabled(False)
        if self.demo:
            QTimer.singleShot(900, lambda: self._show_list(self.demo.networks()))
            return
        from . import netcheck
        run_later(self, lambda: netcheck.wifi_list(self.iface, "yes" if force else "auto"), self._show_list)

    def _show_list(self, nets):
        self.rescan_btn.setEnabled(True)
        if isinstance(nets, Exception) or not nets:
            self.networks = []
            self.status.setText("Wi-Fi が見つかりませんでした。ルーターの電源を確かめて「探し直す」を押してください。")
            return
        self.networks = nets
        for n in nets:
            from .netcheck import band
            lock = "🔒" if n["security"] else "　"
            cur = "　（接続中）" if n["in_use"] else ""
            self.listw.addItem(QListWidgetItem(
                f"{bars(n['signal'])}  {lock} {n['ssid']}　{band(n['freq'])}{cur}"))
        self.status.setText(f"{len(nets)} 個の Wi-Fi が見つかりました。電波の強い順に並んでいます。")
        self.listw.setCurrentRow(0)

    def _current(self):
        i = self.listw.currentRow()
        return self.networks[i] if 0 <= i < len(self.networks) else None

    def _selected(self, _row):
        n = self._current()
        secured = bool(n and n["security"])
        for w in (self.pw_label, self.pw, self.show_pw):
            w.setVisible(secured)
        self.go.setEnabled(n is not None)
        if n and "802.1X" in n["security"]:
            self.status.setText("この Wi-Fi は会社や学校向けの方式（エンタープライズ）です。"
                                "「つなぐ」を押すと、Ubuntu の設定画面を開きます。")
        elif n and not n["security"]:
            self.status.setText("この Wi-Fi はパスワードなしです。だれでも中身を見られることがあるので、"
                                "大事な情報のやりとりには気をつけてください。")

    # ---------------------------------------------------- つなぐ
    def _connect(self):
        n = self._current()
        if not n or (self.proc and self.proc.state() != QProcess.NotRunning):
            return
        if "802.1X" in n["security"]:
            QProcess.startDetached("gnome-control-center", ["wifi"])
            return
        pw = self.pw.text()
        if n["security"] and not pw and not n["in_use"]:
            self.status.setText("パスワードを入れてください。")
            self.pw.setFocus()
            return
        self.go.setEnabled(False)
        self.status.setText(f"「{n['ssid']}」につないでいます…")
        if self.demo:
            QTimer.singleShot(1600, lambda: self._demo_done(n, pw))
            return
        args = ["device", "wifi", "connect", n["ssid"]]
        if n["security"] and pw:
            args += ["password", pw]
        args += ["ifname", self.iface]
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        env = self.proc.processEnvironment()
        env.insert("LANG", "C")
        env.insert("LC_ALL", "C")
        self.proc.setProcessEnvironment(env)
        self.proc.finished.connect(lambda code, _s: self._done(n, code))
        self.proc.start("nmcli", args)

    def _done(self, n, code):
        out = bytes(self.proc.readAll()).decode(errors="replace")
        self.go.setEnabled(True)
        if code == 0:
            self._success(n)
        else:
            self.status.setText("✖ " + connect_error_text(out))

    def _demo_done(self, n, pw):
        self.go.setEnabled(True)
        if n["security"] and len(pw) < 8:
            self.status.setText("✖ " + connect_error_text("Secrets were required"))
            return
        self.demo.connected_ssid = n["ssid"]
        self._success(n)

    def _success(self, n):
        self.pw.clear()
        QMessageBox.information(self, APP_NAME, f"「{n['ssid']}」につながりました！")
        self.accept()
        self.window.start_diagnose()


# ====================================================================== 速さを測る
class SpeedDialog(QDialog):
    progress_sig = Signal(str, float, float)

    def __init__(self, window):
        super().__init__(window)
        from . import speed
        self.speed = speed
        self.window = window
        self.demo = window.demo
        self.stop = False
        self.running = False
        self.setWindowTitle(f"{APP_NAME}：速さを測る")
        self.resize(560, 470)
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>インターネットの速さを測る</span><br>"
            "10〜20 秒ほどかかります。<b>最大で約 60 MB</b> の通信を使うので、"
            "スマホのテザリング中は通信量に気をつけてください。"))
        self.big = QLabel("—")
        self.big.setAlignment(Qt.AlignCenter)
        self.big.setStyleSheet("font-size: 34pt; font-weight: bold; color: #c34113;")
        lay.addWidget(self.big)
        self.what = QLabel("")
        self.what.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.what)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.result = _label("")
        lay.addWidget(self.result, 1)
        row = QHBoxLayout()
        row.addStretch()
        self.go = _big_button("測る")
        self.go.clicked.connect(self.start)
        close = QPushButton("閉じる")
        close.setMinimumHeight(44)
        close.clicked.connect(self.close)
        row.addWidget(self.go)
        row.addWidget(close)
        lay.addLayout(row)
        self.progress_sig.connect(self._progress)
        self._show_last()

    def _show_last(self):
        from . import history
        past = history.speeds() if not self.demo else []
        if past:
            p = past[-1]
            t = (history.parse_time(p.get("time")) or None)
            when = t.strftime("%m月%d日 %H:%M") if t else ""
            self.result.setText(f"<small>前回（{when}）：下り {p.get('down') or 0:.0f} Mbps"
                                + (f"、上り {p['up']:.0f} Mbps" if p.get("up") else "")
                                + (f"、応答 {p['ping']} ms" if p.get("ping") else "") + "</small>")

    def start(self):
        if self.running:
            self.stop = True
            return
        self.running, self.stop = True, False
        self.go.setText("やめる")
        self.big.setText("…")
        self.result.setText("")
        if self.demo:
            self._demo_run()
            return
        run_later(self, lambda: self.speed.run(
            lambda k, m, f: self.progress_sig.emit(k, m, f), lambda: self.stop), self._done)

    def _progress(self, kind, mbps, frac):
        names = {"ping": "応答の速さを測っています…", "down": "下り（ダウンロード）を測っています…",
                 "up": "上り（アップロード）を測っています…"}
        self.what.setText(names.get(kind, ""))
        if kind != "ping":
            self.big.setText(f"{mbps:.0f} Mbps")
        self.bar.setValue(int(min(frac, 1) * 100))

    def _done(self, r):
        self.running = False
        self.go.setText("もう一度測る")
        self.bar.setValue(100)
        self.what.setText("")
        if isinstance(r, Exception):
            r = {"error": str(r), "down": None, "up": None, "ping": None}
        if r.get("error") and r.get("down") is None:
            self.big.setText("—")
            self.result.setText("✖ " + r["error"])
            return
        sp = self.speed
        self.big.setText(f"{r['down']:.0f} Mbps")
        lines = [f"<b>下り（ダウンロード）：{r['down']:.1f} Mbps</b>　{sp.judge(r['down'])}"]
        if r.get("up") is not None:
            lines.append(f"<b>上り（アップロード）：{r['up']:.1f} Mbps</b>")
        if r.get("ping") is not None:
            host = f"（いちばん速かった相手：{r['ping_host']}）" if r.get("ping_host") else ""
            lines.append(f"<b>応答の速さ（IPv4 でインターネットまで）：{r['ping']} ms</b>　{sp.judge_ping(r['ping'])}"
                         f"<small>{host}</small>")
        if r.get("ping6") is not None:
            lines.append(f"<b>応答の速さ（IPv6 でインターネットまで）：{r['ping6']} ms</b>　{sp.judge_ping(r['ping6'])}"
                         f"<small>（相手：{r['ping6_host']}）</small>")
        elif r.get("ipv6") is False:
            lines.append("応答の速さ（IPv6）：このパソコンは IPv6 でインターネットにつながっていません。")
        if r.get("ping_router") is not None:
            lines.append(f"<b>応答の速さ（ルーターまで）：{r['ping_router']} ms</b>"
                         + ("　ふつうです。" if r["ping_router"] < 30 else "　遅めです。"))
        cause = sp.ping_cause(r.get("ping_router"), r.get("ping"), r.get("ping6"), r.get("ipv6"))
        if cause:
            lines.append(cause)
        if r.get("source"):
            lines.append(f"<small>下りを測った相手：{r['source']}。時間帯や混み具合で毎回少し変わります。"
                         "上り（アップロード）は、無料で使える測定先がないため測っていません。</small>")
        self.result.setText("<br>".join(lines))
        if not self.demo:
            from . import history, record
            try:  # 手で測った結果も「回線の記録」に入れる
                record.add_record({"time": history.now_text(), "ping": r.get("ping"),
                                   "ping_router": r.get("ping_router"), "ping6": r.get("ping6"),
                                   "down": round(r["down"], 1), "online": True}, source="manual")
            except OSError:
                pass
            history.add_speed({"down": round(r["down"], 1), "up": round(r["up"], 1) if r.get("up") else None,
                               "ping": r.get("ping"), "ping_router": r.get("ping_router"),
                               "ping_host": r.get("ping_host"), "ping6": r.get("ping6"),
                               "source": r.get("source", "")})

    def _demo_run(self):
        steps = [("ping", 0, 0.05)] * 4 + [("down", v, i / 30) for i, v in
                                           enumerate([40, 95, 140, 168, 175, 181, 184, 186] + [186] * 22, 1)]
        state = {"i": 0}

        def tick():
            if self.stop or state["i"] >= len(steps):
                timer.stop()
                self._done({"down": 186.4, "up": None, "ping": 12, "ping_router": 3, "ping_host": "8.8.8.8",
                            "ping6": 10, "ping6_host": "2001:4860:4860::8888", "ipv6": True,
                            "source": "Ubuntu の配布サーバー（お試し）"}
                           if not self.stop else {"error": "とちゅうでやめました。", "down": None})
                return
            self._progress(*steps[state["i"]])
            state["i"] += 1
        timer = QTimer(self)
        timer.timeout.connect(tick)
        timer.start(250)

    def closeEvent(self, e):
        self.stop = True
        super().closeEvent(e)


# ====================================================================== 切れた記録
class DropChart(QWidget):
    """日ごとの「切れた回数」の棒グラフ（対策した日に印）。"""

    def __init__(self, table, marks):
        super().__init__()
        self.table, self.marks = table, marks
        self.setMinimumHeight(230)

    def paintEvent(self, _e):
        from PySide6.QtGui import QColor, QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 34, 10, 26, 40
        n = len(self.table)
        top_val = max([sum(c.values()) for _, c in self.table] + [4])
        cw = (w - left - right) / max(n, 1)
        p.setPen(QPen(QColor("#999")))
        p.drawLine(left, h - bottom, w - right, h - bottom)
        for v in (0, top_val // 2, top_val):
            y = h - bottom - (h - top - bottom) * v / top_val
            p.drawText(0, int(y) - 8, left - 6, 16, Qt.AlignRight | Qt.AlignVCenter, str(v))
        for i, (day, counts) in enumerate(self.table):
            x = left + i * cw
            total = sum(counts.values())
            bh = (h - top - bottom) * total / top_val
            if day in self.marks:
                p.fillRect(int(x), top - 18, int(cw), h - top - bottom + 18, QColor("#e6f4ea"))
                p.setPen(QPen(QColor("#1b7f3b")))
                p.drawText(int(x) - 20, top - 22, int(cw) + 40, 18, Qt.AlignCenter, "対策")
            color = QColor("#b3261e") if total >= 3 else QColor("#e95420") if total else QColor("#ccc")
            p.fillRect(int(x + cw * 0.18), int(h - bottom - bh), int(cw * 0.64), int(bh), color)
            if total:
                p.setPen(QPen(QColor("#333")))
                p.drawText(int(x), int(h - bottom - bh) - 18, int(cw), 16, Qt.AlignCenter, str(total))
            p.setPen(QPen(QColor("#555")))
            p.drawText(int(x) - 4, h - bottom + 4, int(cw) + 8, 16, Qt.AlignCenter, f"{day.day}")
            if i == 0 or day.day == 1:
                p.drawText(int(x) - 8, h - bottom + 20, int(cw) + 30, 16, Qt.AlignLeft, f"{day.month}月")
        p.end()


class DropHistoryDialog(QDialog):
    def __init__(self, window, days=14):
        super().__init__(window)
        from . import history
        from .netcheck import drop_reason_text
        self.setWindowTitle(f"{APP_NAME}：切れた記録")
        self.resize(720, 640)
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            f"<span style='font-size:15pt; font-weight:bold'>Wi-Fi・LAN が勝手に切れた記録（{days} 日分）</span><br>"
            "Ubuntu が残している記録から集めました。自分で切ったときやスリープのときは数えていません。"
            "緑の「対策」は、つなぎ窓で対策をした日です。対策のあとで棒が低くなっていれば効いています。"))
        if window.demo:
            events, readable, acts = window.demo.drop_history(days)
        else:
            events, readable = history.drop_events(days)
            acts = history.actions()
        marks = {}
        for a in acts:
            t = history.parse_time(a.get("time"))
            if t:
                marks.setdefault(t.astimezone().date(), []).append(history.ACTION_TEXT.get(a["action"], a["action"]))
        table = history.per_day(events, days)
        lay.addWidget(DropChart(table, set(marks)))
        if not readable:
            lay.addWidget(_label("⚠ Ubuntu の記録を読めませんでした（記録を読む許可がないユーザーの場合があります）。"))
        total = len(events)
        recent = [e for e in events if (table[-1][0] - e["time"].astimezone().date()).days < 7]
        summary = f"この {days} 日で <b>{total} 回</b>切れています（ここ 7 日は {len(recent)} 回）。"
        if total == 0 and readable:
            summary = f"この {days} 日、勝手に切れたことはありませんでした。👍"
        if readable:
            lay.addWidget(_label(summary))
        rows = [(e["time"].astimezone(),
                 f"{e['time'].astimezone().strftime('%m/%d %H:%M')}　{e['iface']}　{drop_reason_text(e['reason'])}")
                for e in events[-40:]]
        for a in acts:
            t = history.parse_time(a.get("time"))
            if t:
                t = t.astimezone()
                rows.append((t, f"<b style='color:#1b7f3b'>{t.strftime('%m/%d %H:%M')}　🛠 "
                                f"{history.ACTION_TEXT.get(a['action'], a['action'])}</b>"))
        lines = [text for _t, text in sorted(rows, key=lambda r: r[0], reverse=True)[:50]]
        box = _label("<small>" + "<br>".join(lines) + "</small>" if lines else "", selectable=True)
        box.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(_scrolled(box), 1)
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)


# ====================================================================== USB 子機の選び方
class AdapterGuideDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle(f"{APP_NAME}：USB 子機の選び方")
        self.resize(700, 620)
        lay = QVBoxLayout(self)
        lay.addWidget(_scrolled(_label(
            "<span style='font-size:15pt; font-weight:bold'>Ubuntu で動きやすい USB 子機の選び方</span>"
            "<p>Wi-Fi の USB 子機は、<b>中に入っている「チップ」</b>で Ubuntu との相性が決まります。"
            "箱に「Linux 対応」と書いていないことも多いので、チップの型番で選ぶのが確実です。"
            "チップの型番は、商品名に「Linux」や型番を足してネットで調べると見つかります。</p>"
            "<h3>◎ 挿すだけで動きやすいチップ</h3><ul>"
            "<li><b>MediaTek</b>（MT7921AU、MT7612U、MT7610U など）：Linux に昔からドライバーが入っていて、"
            "とても安定しています。いちばんのおすすめです。</li>"
            "<li><b>Realtek RTL8821CU / RTL8811CU / RTL8812BU / RTL8822BU</b>：新しめの Ubuntu"
            "（カーネル 6.2 以降）なら最初から動きます。安くて手に入りやすいチップです。</li>"
            "<li><b>Realtek RTL8812AU / RTL8821AU</b>：とても新しいカーネルなら最初から動き、"
            "そうでなくても追加のドライバー（つなぎ窓で入れられます）で動きます。</li></ul>"
            "<h3>△ 気をつけたいもの</h3><ul>"
            "<li>とても新しい規格（Wi-Fi 7 など）の子機：Linux の対応が追いついていないことがあります。</li>"
            "<li>同じ商品名でも「版（v1・v2・v3）」でチップが違うことがあります。型番の後ろの版も確かめてください。</li>"
            "<li>Windows 用のドライバー CD だけが付いている、とても安い無名の子機。</li></ul>"
            "<h3>Bluetooth の子機は</h3>"
            "<p><b>Realtek RTL8761B</b> のチップを使ったもの（TP-Link UB500 など）が、Linux でもよく動きます。"
            "とても安い「CSR」のドングルは、ニセモノのチップでうまく動かないことがあります。</p>"
            "<h3>ほかのポイント</h3><ul>"
            "<li>5GHz に対応したもの（「11ac」「デュアルバンド」）を選ぶと、速くて混みにくくなります。</li>"
            "<li>パソコンの後ろに挿すと電波が弱くなりやすいので、USB 延長ケーブルで机の上に出すと安定します。</li>"
            "<li>買ったら、つなぎ窓の「しらべる」でチップの種類と状態を確かめられます。</li></ul>")), 1)
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)


# ====================================================================== 回線の記録
LABEL_COLORS = ["#e95420", "#2f6fb3", "#1b7f3b", "#8e44ad"]


class HourChart(QWidget):
    """時間帯ごとの平均（ラベルごとに色分けした棒）。"""

    def __init__(self, data, unit="ms"):
        super().__init__()
        self.data, self.unit = data, unit
        self.setMinimumHeight(220)

    def paintEvent(self, _e):
        from PySide6.QtGui import QColor, QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 44, 10, 28, 34
        labels = list(self.data)
        vals = [v for vs in self.data.values() for v in vs if v is not None]
        top_val = max(vals + [10]) * 1.1
        p.setPen(QPen(QColor("#999")))
        p.drawLine(left, h - bottom, w - right, h - bottom)
        for frac in (0, 0.5, 1):
            v = top_val * frac
            y = h - bottom - (h - top - bottom) * frac
            p.drawText(0, int(y) - 8, left - 6, 16, Qt.AlignRight | Qt.AlignVCenter, f"{v:.0f}")
        p.drawText(0, 2, left + 60, 16, Qt.AlignLeft, self.unit)
        cw = (w - left - right) / 24
        n = max(len(labels), 1)
        for hour in range(24):
            x0 = left + hour * cw
            for i, label in enumerate(labels):
                v = self.data[label][hour]
                if v is None:
                    continue
                bw = cw * 0.8 / n
                bh = (h - top - bottom) * v / top_val
                p.fillRect(int(x0 + cw * 0.1 + i * bw), int(h - bottom - bh), max(int(bw) - 1, 1), int(bh),
                           QColor(LABEL_COLORS[i % len(LABEL_COLORS)]))
            if hour % 3 == 0:
                p.setPen(QPen(QColor("#555")))
                p.drawText(int(x0) - 6, h - bottom + 4, int(cw) + 20, 16, Qt.AlignLeft, f"{hour}時")
        # 凡例
        x = left + 10
        for i, label in enumerate(labels):
            p.fillRect(x, 8, 12, 12, QColor(LABEL_COLORS[i % len(LABEL_COLORS)]))
            p.setPen(QPen(QColor("#333")))
            p.drawText(x + 16, 4, 220, 18, Qt.AlignLeft | Qt.AlignVCenter, label)
            x += 30 + p.fontMetrics().horizontalAdvance(label)
        p.end()


class DayChart(QWidget):
    """日ごとの平均（ラベルごとの折れ線）。"""

    def __init__(self, table, unit):
        super().__init__()
        self.table, self.unit = table, unit
        self.setMinimumHeight(180)

    def paintEvent(self, _e):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 44, 10, 20, 34
        labels = []
        for _d, vals in self.table:
            for k in vals:
                if k not in labels:
                    labels.append(k)
        allv = [v for _d, vals in self.table for v in vals.values() if v is not None]
        top_val = max(allv + [10]) * 1.1
        n = len(self.table)
        cw = (w - left - right) / max(n - 1, 1)
        p.setPen(QPen(QColor("#999")))
        p.drawLine(left, h - bottom, w - right, h - bottom)
        for frac in (0, 0.5, 1):
            y = h - bottom - (h - top - bottom) * frac
            p.drawText(0, int(y) - 8, left - 6, 16, Qt.AlignRight | Qt.AlignVCenter, f"{top_val * frac:.0f}")
        p.drawText(0, 0, left + 60, 16, Qt.AlignLeft, self.unit)
        step = max(1, n // 10)
        for i, (d, _v) in enumerate(self.table):
            if i % step == 0:
                p.setPen(QPen(QColor("#555")))
                p.drawText(int(left + i * cw) - 14, h - bottom + 4, 40, 16, Qt.AlignLeft, f"{d.month}/{d.day}")
        for li, label in enumerate(labels):
            pen = QPen(QColor(LABEL_COLORS[li % len(LABEL_COLORS)]))
            pen.setWidth(2)
            p.setPen(pen)
            prev = None
            for i, (_d, vals) in enumerate(self.table):
                v = vals.get(label)
                if v is None:
                    prev = None
                    continue
                pt = QPointF(left + i * cw, h - bottom - (h - top - bottom) * v / top_val)
                if prev is not None:
                    p.drawLine(prev, pt)
                p.drawEllipse(pt, 2.5, 2.5)
                prev = pt
        p.end()


class RecordDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        from . import record
        self.record = record
        self.window = window
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：回線の記録")
        self.resize(860, 820)
        self.lay = QVBoxLayout(self)
        self.lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>回線の記録</span><br>"
            "決まった時間ごとに、応答の速さと下りの速さを自動で測って記録します。"
            "つなぎ窓を開いていなくても、パソコンがついている間は記録が続きます。"
            "回線に名前を付けておくと、回線を替えたあとに時間帯ごとに比べられます。"))

        # ---- 設定
        box = QFrame()
        box.setObjectName("setbox")
        box.setStyleSheet("#setbox { background:#f6f6f6; border:1px solid #ddd; border-radius:8px; }"
                          " QLabel { background: transparent; }")
        bl = QVBoxLayout(box)
        self.state = _label("")
        bl.addWidget(self.state)
        row = QHBoxLayout()
        row.addWidget(QLabel("間隔："))
        self.interval = QComboBox()
        for key, (name, _cal) in record.INTERVALS.items():
            self.interval.addItem(name, key)
        row.addWidget(self.interval)
        self.with_speed = QCheckBox("下りの速さも測る（1回 最大 約10MB）")
        row.addWidget(self.with_speed)
        row.addStretch()
        bl.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("いまの回線の名前："))
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("例：ソフトバンクエアー")
        self.label_edit.setMaximumWidth(280)
        row2.addWidget(self.label_edit)
        save = QPushButton("名前を保存")
        save.clicked.connect(self._save_label)
        row2.addWidget(save)
        row2.addStretch()
        bl.addLayout(row2)
        row3 = QHBoxLayout()
        self.toggle = _big_button("記録を始める")
        self.toggle.clicked.connect(self._toggle)
        now = QPushButton("今すぐ1回測る")
        now.setMinimumHeight(44)
        now.clicked.connect(self._measure_now)
        row3.addWidget(self.toggle)
        row3.addWidget(now)
        row3.addStretch()
        bl.addLayout(row3)
        self.lay.addWidget(box)

        # ---- 期間とグラフ
        prow = QHBoxLayout()
        prow.addWidget(QLabel("<b>表示する期間：</b>"))
        self.period = QComboBox()
        for name, days in (("7日", 7), ("30日", 30), ("90日", 90), ("全部", None)):
            self.period.addItem(name, days)
        self.period.setCurrentIndex(1)
        self.period.currentIndexChanged.connect(self.refresh)
        prow.addWidget(self.period)
        prow.addStretch()
        csv_btn = QPushButton("CSV に書き出す")
        csv_btn.setToolTip("表計算ソフトで開いたり、回線の会社に見せたりできます")
        csv_btn.clicked.connect(self._export_csv)
        prow.addWidget(csv_btn)
        self.lay.addLayout(prow)

        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 0)
        self.lay.addWidget(_scrolled(self.body), 1)

        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        self.lay.addWidget(close, 0, Qt.AlignRight)
        self._load_settings()
        self.refresh()

    # ------------------------------------------------------------ 設定
    def _load_settings(self):
        s = self.demo.record_settings() if self.demo else self.record.settings()
        self.interval.setCurrentIndex(max(0, self.interval.findData(s["interval"])))
        self.with_speed.setChecked(bool(s.get("speed", True)))
        self.label_edit.setText(s.get("label", ""))
        self._update_state()

    def _enabled(self):
        if self.demo:
            return self.demo.record_on
        return self.record.is_enabled()

    def _update_state(self):
        if self._enabled():
            nxt = "" if self.demo else self.record.next_run()
            m = re.search(r"(\d{1,2}:\d\d)", nxt or "")
            nxt = m.group(1) if m else ""
            name = self.interval.currentText()
            self.state.setText(f"<b style='color:#1b7f3b'>● 記録しています</b>（{name}"
                               + (f"・次は {nxt}" if nxt else "") + "）")
            self.toggle.setText("記録を止める")
        else:
            self.state.setText("<b style='color:#777'>○ 記録していません</b>")
            self.toggle.setText("記録を始める")

    def _save_label(self):
        label = self.label_edit.text().strip() or "いまの回線"
        if self.demo:
            self.demo.record_label = label
        else:
            self.record.save_settings(label=label)
        QMessageBox.information(self, APP_NAME, f"これからの記録は「{label}」として残します。\n"
                                "これまでの記録の名前は変わりません。")

    def _toggle(self):
        key = self.interval.currentData()
        speed = self.with_speed.isChecked()
        if self.demo:
            self.demo.record_on = not self.demo.record_on
            self._update_state()
            return
        self.record.save_settings(speed=speed, label=self.label_edit.text().strip() or "いまの回線")
        if self._enabled():
            ok, out = self.record.disable()
        else:
            ok, out = self.record.enable(key)
            if ok:
                QMessageBox.information(
                    self, APP_NAME,
                    f"記録を始めました（{self.interval.currentText()}）。\n\n"
                    "パソコンがついていてログインしている間、自動で測って記録します。"
                    "グラフは記録がたまるほど詳しくなります。")
        if not ok:
            QMessageBox.warning(self, APP_NAME, "設定できませんでした。\n" + out[-300:])
        self._update_state()

    def _measure_now(self):
        if self.demo:
            QMessageBox.information(self, APP_NAME, "お試しモードなので、実際には測りません。")
            return
        self.state.setText("測っています…（10 秒ほど）")
        speed = self.with_speed.isChecked()
        label = self.label_edit.text().strip() or "いまの回線"

        def job():
            rec = self.record.measure(with_speed=speed)
            self.record.add_record(rec, label, source="manual")
            return rec
        run_later(self, job, self._measured)

    def _measured(self, rec):
        self._update_state()
        if isinstance(rec, Exception):
            QMessageBox.warning(self, APP_NAME, f"測れませんでした。\n{rec}")
            return
        self.refresh()

    # ------------------------------------------------------------ 表示
    def _records(self):
        days = self.period.currentData()
        if self.demo:
            return self.demo.record_data(days)
        return self.record.records(days)

    def refresh(self):
        while self.body_lay.count():
            it = self.body_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        recs = self._records()
        rec = self.record
        if not recs:
            self.body_lay.addWidget(_label(
                "まだ記録がありません。「記録を始める」を押すと、自動で記録がたまっていきます。"
                "「今すぐ1回測る」で、すぐに1つ記録することもできます。"))
            self.body_lay.addStretch()
            return
        first, last = recs[0]["_t"], recs[-1]["_t"]
        self.body_lay.addWidget(_label(
            f"記録 <b>{len(recs)} 回</b>（{first.strftime('%m/%d %H:%M')} 〜 {last.strftime('%m/%d %H:%M')}）"))
        for line in rec.summary(recs):
            self.body_lay.addWidget(_label("・" + line))
        self.body_lay.addWidget(_label("<h3 style='margin-bottom:0'>時間帯ごとの応答の速さ（インターネットまで・平均）</h3>"
                                       "<small>棒が高いほど遅い時間帯です。</small>"))
        self.body_lay.addWidget(HourChart(rec.by_hour(recs, "ping"), "ms"))
        if any(r.get("down") is not None for r in recs):
            self.body_lay.addWidget(_label("<h3 style='margin-bottom:0'>時間帯ごとの下りの速さ（平均）</h3>"
                                           "<small>棒が高いほど速い時間帯です。</small>"))
            self.body_lay.addWidget(HourChart(rec.by_hour(recs, "down"), "Mbps"))
        days = self.period.currentData() or max(7, (last.date() - first.date()).days + 1)
        self.body_lay.addWidget(_label("<h3 style='margin-bottom:0'>日ごとの応答の速さ（平均）</h3>"))
        self.body_lay.addWidget(DayChart(rec.by_day(recs, min(days, 120), "ping", today=last.date()), "ms"))
        self.body_lay.addStretch()

    def _export_csv(self):
        recs = self._records()
        if not recs:
            return
        path, _ = QFileDialog.getSaveFileName(self, "CSV に書き出す",
                                              os.path.expanduser("~/つなぎ窓_回線の記録.csv"), "CSV (*.csv)")
        if not path:
            return
        try:
            self.record.to_csv(path, recs)
            QMessageBox.information(self, APP_NAME, f"書き出しました。\n{path}")
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"書き出せませんでした。\n{e}")


# ====================================================================== 見張り
class WatchDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        from . import watch
        self.watch = watch
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：見張り")
        self.resize(760, 680)
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>🔔 見張り（止まったら知らせる）</span><br>"
            "数分ごとにインターネットに届くかを軽く確かめます（通信量はほぼありません）。"
            f"{watch.FAILS_TO_ALERT} 回続けて届かなかったら、画面の右上に通知を出します。"
            "戻ったら「何分止まっていたか」を知らせて、下の「止まった記録」に残します。"
            "つなぎ窓を閉じていても、パソコンがついている間は見張りが続きます。"))
        box = QFrame()
        box.setObjectName("setbox")
        box.setStyleSheet("#setbox { background:#f6f6f6; border:1px solid #ddd; border-radius:8px; }"
                          " QLabel { background: transparent; }")
        bl = QVBoxLayout(box)
        self.state = _label("")
        bl.addWidget(self.state)
        row = QHBoxLayout()
        row.addWidget(QLabel("確かめる間隔："))
        self.interval = QComboBox()
        for key, (name, _v) in watch.INTERVALS.items():
            self.interval.addItem(name, key)
        s = {"interval": "2min"} if self.demo else watch.settings()
        self.interval.setCurrentIndex(max(0, self.interval.findData(s["interval"])))
        row.addWidget(self.interval)
        row.addStretch()
        bl.addLayout(row)
        row2 = QHBoxLayout()
        self.toggle = _big_button("見張りを始める")
        self.toggle.clicked.connect(self._toggle)
        test = QPushButton("通知を試す")
        test.setMinimumHeight(44)
        test.clicked.connect(self._test)
        row2.addWidget(self.toggle)
        row2.addWidget(test)
        row2.addStretch()
        bl.addLayout(row2)
        lay.addWidget(box)
        lay.addWidget(_label("<h3 style='margin-bottom:0'>止まった記録</h3>"))
        self.summary = _label("")
        lay.addWidget(self.summary)
        self.listw = QListWidget()
        lay.addWidget(self.listw, 1)
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)
        self._refresh()

    def _on(self):
        return self.demo.watch_on if self.demo else self.watch.is_enabled()

    def _refresh(self):
        if self._on():
            cur = {} if self.demo else self.watch.current_state()
            now = "（いまは止まっています）" if cur.get("state") == "down" else "（いまはつながっています）"
            self.state.setText(f"<b style='color:#1b7f3b'>● 見張っています</b>　{self.interval.currentText()}{now}")
            self.toggle.setText("見張りを止める")
        else:
            self.state.setText("<b style='color:#777'>○ 見張っていません</b>")
            self.toggle.setText("見張りを始める")
        outs = self.demo.outages() if self.demo else self.watch.outages()
        self.listw.clear()
        if not outs:
            self.summary.setText("まだ止まったことはありません。")
            return
        import datetime as dt
        month_ago = dt.datetime.now().astimezone() - dt.timedelta(days=30)
        recent = [o for o in outs if o["_s"] >= month_ago]
        self.summary.setText(f"この30日で <b>{len(recent)} 回</b>、合計 <b>{sum(o['minutes'] for o in recent)} 分</b>止まりました。"
                             f"（全部で {len(outs)} 回）")
        cause = {"line": "回線側", "home": "家の中", "nolink": "つながっていない"}
        for o in reversed(outs):
            self.listw.addItem(f"{o['_s'].strftime('%m/%d %H:%M')} 〜 {o['_e'].strftime('%H:%M')}　"
                               f"{o['minutes']} 分　（原因：{cause.get(o.get('cause'), '不明')}）")

    def _toggle(self):
        if self.demo:
            self.demo.watch_on = not self.demo.watch_on
            self._refresh()
            return
        if self._on():
            ok, out = self.watch.disable()
        else:
            ok, out = self.watch.enable(self.interval.currentData())
            if ok:
                QMessageBox.information(self, APP_NAME, "見張りを始めました。\n\nインターネットが止まると、"
                                        "画面の右上に通知が出ます。「通知を試す」で、通知の見え方を確かめられます。")
        if not ok:
            QMessageBox.warning(self, APP_NAME, "設定できませんでした。\n" + out[-300:])
        self._refresh()

    def _test(self):
        if self.demo:
            QMessageBox.information(self, APP_NAME, "（お試し）本物では、画面の右上に\n"
                                    "「インターネットが止まっています」と通知が出ます。")
            return
        if not shutil.which("notify-send"):
            QMessageBox.warning(self, APP_NAME, "通知を出す仕組み（notify-send）が入っていません。\n"
                                "端末で「sudo apt install libnotify-bin」を実行してください。")
            return
        QProcess.startDetached("notify-send", ["-a", "つなぎ窓", "-i", "tsunagimado",
                                               "つなぎ窓：通知のテスト", "止まったときは、このように知らせます。"])


# ====================================================================== Wi-Fi の QR コード
class QRView(QWidget):
    def __init__(self):
        super().__init__()
        self.matrix = None
        self.setMinimumSize(300, 300)

    def set_matrix(self, m):
        self.matrix = m
        self.update()

    def paintEvent(self, _e):
        from PySide6.QtGui import QColor, QPainter
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        if self.matrix:
            n = len(self.matrix)
            size = min(self.width(), self.height())
            cell = size // n
            ox = (self.width() - cell * n) // 2
            oy = (self.height() - cell * n) // 2
            for y, row in enumerate(self.matrix):
                for x, v in enumerate(row):
                    if v:
                        p.fillRect(ox + x * cell, oy + y * cell, cell, cell, QColor("black"))
        p.end()

    def image(self, size=600):
        from PySide6.QtGui import QColor, QImage, QPainter
        img = QImage(size, size, QImage.Format_RGB32)
        img.fill(QColor("white"))
        if self.matrix:
            n = len(self.matrix)
            cell = size // n
            off = (size - cell * n) // 2
            p = QPainter(img)
            for y, row in enumerate(self.matrix):
                for x, v in enumerate(row):
                    if v:
                        p.fillRect(off + x * cell, off + y * cell, cell, cell, QColor("black"))
            p.end()
        return img


class QRDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        from . import extras
        self.extras = extras
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：Wi-Fi の QR コード")
        self.resize(560, 760)
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>📱 Wi-Fi の QR コード</span><br>"
            "スマホのカメラでこの QR コードを読むと、パスワードを打たずに Wi-Fi につながります。"
            "家族やお客さんのスマホをつなぐときに便利です。"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Wi-Fi："))
        self.combo = QComboBox()
        self.combo.setMinimumWidth(260)
        row.addWidget(self.combo, 1)
        lay.addLayout(row)
        prow = QHBoxLayout()
        prow.addWidget(QLabel("パスワード："))
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("読めなかったときは、ここに入れてください")
        self.pw.textChanged.connect(self._draw)
        prow.addWidget(self.pw, 1)
        show = QCheckBox("表示")
        show.toggled.connect(lambda on: self.pw.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        prow.addWidget(show)
        lay.addLayout(prow)
        self.note = _label("")
        lay.addWidget(self.note)
        self.view = QRView()
        lay.addWidget(self.view, 1)
        self.ssid_label = QLabel("")
        self.ssid_label.setAlignment(Qt.AlignCenter)
        self.ssid_label.setStyleSheet("font-size: 15pt; font-weight: bold;")
        lay.addWidget(self.ssid_label)
        brow = QHBoxLayout()
        save = QPushButton("画像として保存")
        save.setMinimumHeight(40)
        save.clicked.connect(self._save)
        brow.addWidget(save)
        brow.addStretch()
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        brow.addWidget(close)
        lay.addLayout(brow)
        self.ssid = ""
        if self.demo:
            names, active = ["Home-WiFi-5G", "Home-WiFi-2G"], {"Home-WiFi-5G"}
        else:
            names, active = extras.saved_wifi()
        for n in names:
            self.combo.addItem(n + ("（使用中）" if n in active else ""), n)
        self.combo.currentIndexChanged.connect(self._load)
        if not names:
            self.note.setText("保存してある Wi-Fi が見つかりませんでした。一度つないだことのある Wi-Fi が、ここに出ます。")
        else:
            self._load()

    def _load(self):
        name = self.combo.currentData()
        if not name:
            return
        if self.demo:
            ssid, psk = name, "demo-password-2026"
        else:
            ssid, _mgmt, psk = self.extras.wifi_secret(name)
        self.ssid = ssid
        self.pw.blockSignals(True)
        self.pw.setText(psk)
        self.pw.blockSignals(False)
        self.note.setText("" if psk else "パスワードを読み取れませんでした。ルーターのシールに書いてある"
                                         "「暗号化キー」「パスワード」を上の欄に入れてください。")
        self._draw()

    def _draw(self):
        payload = self.extras.qr_payload(self.ssid, self.pw.text())
        m = self.extras.qr_matrix(payload)
        if m is None:
            self.note.setText("QR コードを作る部品（python3-qrcode）が入っていません。"
                              "端末で「sudo apt install python3-qrcode」を実行してください。")
        self.view.set_matrix(m)
        self.ssid_label.setText(self.ssid)

    def _save(self):
        if not self.view.matrix:
            return
        path, _ = QFileDialog.getSaveFileName(self, "QR コードを保存", os.path.expanduser(f"~/WiFi_{self.ssid}.png"),
                                              "PNG (*.png)")
        if path:
            self.view.image().save(path)
            QMessageBox.information(self, APP_NAME, f"保存しました。\n{path}\n\n"
                                    "パスワードが入っているので、知らない人に見せないよう気をつけてください。")


# ====================================================================== 光回線の開通チェック
class FiberCheckDialog(QDialog):
    progress_sig = Signal(str, float, float)

    def __init__(self, window):
        super().__init__(window)
        from . import extras
        self.extras = extras
        self.window = window
        self.demo = window.demo
        self.result = None
        self.setWindowTitle(f"{APP_NAME}：光回線の開通チェック")
        self.resize(760, 700)
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>✅ 光回線の開通チェック</span><br>"
            "光回線の工事が終わったら、ここで確かめましょう。速さ・応答・IPv6・DNS などを、"
            "光回線の目安で採点します。せっかく光にしたのに設定のせいで遅い、という失敗を防げます。"
            "<br><small>20〜30 秒ほどかかり、最大で約 60 MB の通信を使います。LAN ケーブルでつないで測るのがおすすめです。</small>"))
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.body = _label("")
        self.body.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(_scrolled(self.body), 1)
        brow = QHBoxLayout()
        self.go = _big_button("チェックする")
        self.go.clicked.connect(self.start)
        brow.addWidget(self.go)
        self.copy = QPushButton("結果をコピー")
        self.copy.setMinimumHeight(44)
        self.copy.setEnabled(False)
        self.copy.clicked.connect(self._copy)
        brow.addWidget(self.copy)
        self.rename = QPushButton("回線の記録の名前を変える")
        self.rename.setMinimumHeight(44)
        self.rename.setToolTip("回線の記録に、新しい回線の名前で残すようにします")
        self.rename.clicked.connect(self._rename)
        brow.addWidget(self.rename)
        brow.addStretch()
        close = QPushButton("閉じる")
        close.setMinimumHeight(44)
        close.clicked.connect(self.accept)
        brow.addWidget(close)
        lay.addLayout(brow)
        self.progress_sig.connect(lambda k, m, f: self.bar.setValue(int(min(f, 1) * 100)))

    def start(self):
        self.go.setEnabled(False)
        self.body.setText("チェックしています…")
        self.bar.setValue(0)
        if self.demo:
            QTimer.singleShot(2500, lambda: self._done(self.demo.fiber_result()))
            return
        run_later(self, lambda: self.extras.fiber_check(lambda k, m, f: self.progress_sig.emit(k, m, f)),
                  self._done)

    def _done(self, res):
        self.go.setEnabled(True)
        self.go.setText("もう一度チェックする")
        self.bar.setValue(100)
        if isinstance(res, Exception):
            self.body.setText(f"チェックできませんでした：{res}")
            return
        self.result = res
        self.copy.setEnabled(True)
        icons = {"ok": ("✔", "#1b7f3b"), "info": ("ℹ", "#3b5ea8"), "warn": ("⚠", "#a15c00"), "ng": ("✖", "#b3261e")}
        lines = []
        for it in res["items"]:
            icon, color = icons.get(it["level"], ("・", "#333"))
            lines.append(f"<p><span style='color:{color}; font-weight:bold'>{icon}</span>　{it['text']}</p>")
        bad = sum(1 for it in res["items"] if it["level"] in ("warn", "ng"))
        head = ("<p style='font-size:15pt'><b>🎉 光回線は、ちゃんと速さを出せています。</b></p>" if bad == 0 else
                f"<p style='font-size:15pt'><b>確かめたいところが {bad} つあります。</b></p>")
        self.body.setText(head + "".join(lines))

    def _copy(self):
        if self.result:
            QGuiApplication.clipboard().setText(self.extras.fiber_report(self.result))

    def _rename(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, APP_NAME, "新しい回線の名前（回線の記録で使います）：",
                                        text="ソフトバンク光")
        if not ok or not name.strip():
            return
        if self.demo:
            self.demo.record_label = name.strip()
        else:
            from . import record
            record.save_settings(label=name.strip())
        QMessageBox.information(self, APP_NAME, f"これからの回線の記録は「{name.strip()}」として残します。\n"
                                "前の回線の記録と、時間帯ごとに比べられます。")


# ====================================================================== 電波さがし（部屋ごと・チャンネル混雑）
_LEVEL_ICON = {"ok": ("✔", "#1b7f3b"), "info": ("ℹ", "#3b5ea8"), "warn": ("⚠", "#a15c00"), "ng": ("✖", "#b3261e")}


def _advice_html(lines):
    out = []
    for level, text in lines:
        icon, color = _LEVEL_ICON.get(level, ("・", "#333"))
        out.append(f"<p style='margin:4px 0'><span style='color:{color}; font-weight:bold'>{icon}</span>　{text}</p>")
    return "".join(out)


class SpotChart(QWidget):
    """場所ごとの電波の強さ（横棒）。"""

    def __init__(self):
        super().__init__()
        self.items = []
        self.setMinimumHeight(120)

    def set_items(self, items):
        latest = {}
        for x in items:
            latest[x["place"]] = x
        self.items = list(latest.values())
        self.setMinimumHeight(max(120, 34 * len(self.items) + 30))
        self.update()

    def paintEvent(self, _e):
        from PySide6.QtGui import QColor, QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.items:
            p.setPen(QPen(QColor("#777")))
            p.drawText(self.rect(), Qt.AlignCenter, "まだ測っていません。場所の名前を入れて「この場所で測る」を押してください。")
            p.end()
            return
        left, right = 130, 150
        w = self.width() - left - right
        for i, x in enumerate(self.items):
            y = 10 + i * 34
            p.setPen(QPen(QColor("#333")))
            p.drawText(0, y, left - 10, 24, Qt.AlignRight | Qt.AlignVCenter, x["place"])
            p.fillRect(left, y + 3, w, 18, QColor("#eee"))
            s = x.get("signal", 0)
            color = QColor("#1b7f3b") if s >= 70 else QColor("#e9a100") if s >= 45 else QColor("#b3261e")
            p.fillRect(left, y + 3, int(w * s / 100), 18, color)
            r = x.get("router_ms")
            p.drawText(left + w + 8, y, right, 24, Qt.AlignLeft | Qt.AlignVCenter,
                       f"{s}%  {x.get('band', '')}" + (f"  {r}ms" if r is not None else ""))
        p.end()


class ChannelChart(QWidget):
    """チャンネルごとの混み具合（棒グラフ）。自分のチャンネルに印。"""

    def __init__(self):
        super().__init__()
        self.load, self.mine, self.title = {}, None, ""
        self.setMinimumHeight(190)

    def set_data(self, load, mine, title):
        self.load, self.mine, self.title = load, mine, title
        self.update()

    def paintEvent(self, _e):
        from PySide6.QtGui import QColor, QPainter, QPen
        p = QPainter(self)
        w, h = self.width(), self.height()
        left, right, top, bottom = 10, 10, 24, 34
        p.setPen(QPen(QColor("#333")))
        p.drawText(left, 0, w, 20, Qt.AlignLeft | Qt.AlignVCenter, self.title)
        chans = sorted(self.load)
        if not chans:
            p.setPen(QPen(QColor("#777")))
            p.drawText(self.rect(), Qt.AlignCenter, "この周波数の Wi-Fi は見つかりませんでした。")
            p.end()
            return
        top_val = max(list(self.load.values()) + [2.0])
        cw = (w - left - right) / len(chans)
        for i, c in enumerate(chans):
            v = self.load[c]
            x = left + i * cw
            bh = (h - top - bottom) * v / top_val
            color = QColor("#e95420") if c == self.mine else (QColor("#b3261e") if v >= 2 else QColor("#7a9cc6"))
            p.fillRect(int(x + cw * 0.15), int(h - bottom - bh), max(2, int(cw * 0.7)), max(2, int(bh)), color)
            p.setPen(QPen(QColor("#e95420") if c == self.mine else QColor("#555")))
            p.drawText(int(x), h - bottom + 2, int(cw), 16, Qt.AlignCenter, str(c))
            if c == self.mine:
                p.drawText(int(x) - 20, h - bottom + 16, int(cw) + 40, 16, Qt.AlignCenter, "この家")
        p.setPen(QPen(QColor("#999")))
        p.drawLine(left, h - bottom, w - right, h - bottom)
        p.end()


class RadioDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        from . import wifitools
        self.wt = wifitools
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：電波さがし")
        self.resize(820, 760)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._room_tab(), "🏠 部屋ごとの電波")
        tabs.addTab(self._channel_tab(), "📊 チャンネルの混み具合")
        lay.addWidget(tabs, 1)
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)
        self._refresh_spots()

    # ---- 部屋ごと
    def _room_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(_label(
            "<b>ノートパソコンを持って部屋を回り、場所ごとに電波を測ります。</b>"
            "ルーターの置き場所や、中継器が要るかどうかを決めるのに使えます。1か所 10 秒ほどです。"))
        row = QHBoxLayout()
        row.addWidget(QLabel("家の名前："))
        self.survey_name = QComboBox()
        self.survey_name.setEditable(True)
        names = ["いまの家", "南港の新居"] if self.demo else (self.wt.surveys() or [])
        cur = "いまの家" if self.demo else self.wt.survey_settings()["name"]
        for n in [cur] + [n for n in names if n != cur]:
            self.survey_name.addItem(n)
        self.survey_name.setToolTip("引越し先など、家ごとに分けて記録できます")
        self.survey_name.currentTextChanged.connect(self._survey_changed)
        row.addWidget(self.survey_name, 1)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("いまいる場所："))
        self.place = QComboBox()
        self.place.setEditable(True)
        for n in ("居間", "台所", "寝室", "書斎", "玄関", "ベランダ側"):
            self.place.addItem(n)
        self.place.setCurrentText("")
        self.place.lineEdit().setPlaceholderText("例：居間、寝室、母の部屋")
        row2.addWidget(self.place, 1)
        self.measure_btn = _big_button("この場所で測る")
        self.measure_btn.clicked.connect(self._measure)
        row2.addWidget(self.measure_btn)
        lay.addLayout(row2)
        self.room_status = _label("")
        lay.addWidget(self.room_status)
        self.spot_chart = SpotChart()
        lay.addWidget(_scrolled(self.spot_chart), 1)
        self.room_advice = _label("")
        lay.addWidget(self.room_advice)
        drow = QHBoxLayout()
        dele = QPushButton("最後の測定を消す")
        dele.clicked.connect(self._delete_last)
        drow.addWidget(dele)
        drow.addStretch()
        lay.addLayout(drow)
        return w

    def _survey_changed(self, name):
        if not self.demo and name.strip():
            self.wt.save_survey_name(name.strip())
        self._refresh_spots()

    def _items(self):
        if self.demo:
            return self.demo.survey_spots(self.survey_name.currentText())
        return self.wt.spots(self.survey_name.currentText().strip() or None)

    def _refresh_spots(self):
        items = self._items()
        self.spot_chart.set_items(items)
        self.room_advice.setText(_advice_html(self.wt.survey_advice(items)))

    def _measure(self):
        place = self.place.currentText().strip()
        if not place:
            QMessageBox.information(self, APP_NAME, "いまいる場所の名前を入れてください（例：寝室）。")
            return
        self.measure_btn.setEnabled(False)
        self.room_status.setText(f"「{place}」で測っています…（10 秒ほど）")
        if self.demo:
            QTimer.singleShot(1500, lambda: self._measured(self.demo.measure_spot(place)))
            return
        run_later(self, lambda: self.wt.measure_spot(place), self._measured)

    def _measured(self, res):
        self.measure_btn.setEnabled(True)
        if isinstance(res, Exception):
            self.room_status.setText(f"<span style='color:#b3261e'>測れませんでした：{res}</span>")
            return
        if self.demo:
            self.demo.add_spot(self.survey_name.currentText(), res)
        else:
            self.wt.add_spot(res, self.survey_name.currentText().strip() or None)
        r = res.get("router_ms")
        self.room_status.setText(f"「{res['place']}」：電波 <b>{res['signal']}%</b>（{res['band']}・{res['chan']} チャンネル）"
                                 + (f"、ルーターまで {r} ms" if r is not None else "")
                                 + "。次の場所に移って、また測ってください。")
        self.place.setCurrentText("")
        self._refresh_spots()

    def _delete_last(self):
        items = self._items()
        if not items:
            return
        if self.demo:
            self.demo.delete_last_spot(self.survey_name.currentText())
        else:
            self.wt.delete_spot(len(items) - 1, self.survey_name.currentText().strip() or None)
        self._refresh_spots()

    # ---- チャンネル
    def _channel_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(_label(
            "<b>近所の Wi-Fi が、どのチャンネルに集まっているかを見ます。</b>"
            "同じチャンネルに強い電波が多いと、道路の渋滞のように遅くなります。"
            "空いているチャンネルが分かったら、ルーターの設定画面で変えられます。"))
        self.chan_btn = _big_button("近くの Wi-Fi を調べる")
        self.chan_btn.clicked.connect(self._scan)
        lay.addWidget(self.chan_btn, 0, Qt.AlignLeft)
        self.chart24 = ChannelChart()
        self.chart5 = ChannelChart()
        lay.addWidget(self.chart24)
        lay.addWidget(self.chart5)
        self.chan_advice = _label("")
        self.chan_advice.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(_scrolled(self.chan_advice), 1)
        return w

    def _scan(self):
        self.chan_btn.setEnabled(False)
        self.chan_advice.setText("調べています…（10 秒ほど）")
        if self.demo:
            QTimer.singleShot(1200, lambda: self._scanned(self.demo.scan_aps()))
            return
        run_later(self, self.wt.scan_all, self._scanned)

    def _scanned(self, aps):
        self.chan_btn.setEnabled(True)
        if isinstance(aps, Exception) or not aps:
            self.chan_advice.setText("近くの Wi-Fi を調べられませんでした。Wi-Fi が入になっているか確かめてください。")
            return
        r = self.wt.channel_advice(aps)
        m24 = r["mine24"]["chan"] if r["mine24"] else None
        m5 = r["mine5"]["chan"] if r["mine5"] else None
        self.chart24.set_data(r["load24"], m24, "2.4GHz の混み具合（高いほど混んでいる・オレンジが この家のチャンネル）")
        self.chart5.set_data(r["load5"], m5, "5GHz の混み具合")
        self.chan_advice.setText(_advice_html(r["lines"]))


# ====================================================================== ルーターの設定画面
class RouterDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        from . import wifitools
        self.wt = wifitools
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：ルーターの設定画面")
        self.resize(720, 640)
        lay = QVBoxLayout(self)
        info = {"ip": "192.168.3.1", "mac": "", "maker": "ZTE",
                "hint": wifitools.MAKER_HINT["ZTE"]} if self.demo else wifitools.router_info()
        self.ip = info["ip"]
        head = ("<span style='font-size:15pt; font-weight:bold'>🌐 ルーターの設定画面</span><br>"
                "ルーターの設定（IPv6・チャンネル・パスワードなど）は、ブラウザで開く「設定画面」で変えます。")
        if not self.ip:
            head += "<p><b style='color:#b3261e'>ルーターが見つかりません。</b>ネットにつながっているか確かめてください。</p>"
        else:
            head += f"<p>このパソコンのルーター：<b style='font-size:14pt'>{self.ip}</b>"
            if info.get("maker"):
                head += f"　（メーカー：<b>{info['maker']}</b>）"
            head += "</p>"
            if info.get("hint"):
                head += f"<p>🔑 {info['hint']}</p>"
            else:
                head += ("<p>🔑 設定画面に入るユーザー名とパスワードは、ルーター本体のシールか説明書に書いてあることが多いです。"
                         "Wi-Fi のパスワードとは別のものです。</p>")
        lay.addWidget(_label(head))
        row = QHBoxLayout()
        b1 = _big_button("設定画面を開く")
        b1.setEnabled(bool(self.ip))
        b1.clicked.connect(lambda: self._open("http"))
        b2 = QPushButton("開けないとき（https で開く）")
        b2.setMinimumHeight(44)
        b2.setEnabled(bool(self.ip))
        b2.clicked.connect(lambda: self._open("https"))
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch()
        lay.addLayout(row)
        tips = "".join(f"<li><b>{t}</b>：{d}</li>" for t, d in wifitools.ROUTER_TIPS)
        lay.addWidget(_label(
            "<h3 style='margin-bottom:0'>よく見るところ</h3><ul style='margin-top:4px'>" + tips + "</ul>"
            "<p><small>⚠ 設定を変える前に、いまの値をメモか写真で残しておくと、元に戻せて安心です。"
            "「初期化」「リセット」は押さないでください（全部の設定が消えます）。<br>"
            "ソフトバンクエアーやスマホの回線を使うホームルーターでは、IPv6 などの細かい設定はできないことがあります。</small></p>"))
        lay.addStretch()
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)

    def _open(self, scheme):
        url = f"{scheme}://{self.ip}/"
        if self.demo:
            QMessageBox.information(self, APP_NAME, f"（お試し）本物では、ブラウザで {url} を開きます。")
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(url))


# ====================================================================== 月ごとのまとめ
class MonthlyDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        from . import monthly, record, watch, history
        self.monthly = monthly
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：月ごとのまとめ")
        self.resize(900, 760)
        if self.demo:
            self.recs = []
            for r in self.demo.record_data():
                t = history.parse_time(r["time"])
                if t:
                    self.recs.append(dict(r, _t=t.astimezone()))
            self.outs, self.drops = self.demo.outages(), []
        else:
            self.recs, self.outs = record.records(), watch.outages()
            try:
                self.drops = history.drop_events(400)[0]
            except Exception:
                self.drops = []
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>🗓 月ごとのまとめ</span><br>"
            "「回線の記録」「見張り」「切れた記録」を、ひと月分 1 枚にまとめます。"
            "回線会社に相談するときに、そのまま見せたり印刷したりできます。"))
        row = QHBoxLayout()
        row.addWidget(QLabel("月："))
        self.combo = QComboBox()
        for ym in monthly.months_available(self.recs, self.outs):
            self.combo.addItem(f"{ym[0]}年{ym[1]}月", ym)
        self.combo.currentIndexChanged.connect(self._show)
        row.addWidget(self.combo)
        row.addStretch()
        lay.addLayout(row)
        self.body = _label("")
        self.body.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.body.setStyleSheet("QLabel { background: white; padding: 10px; }")
        lay.addWidget(_scrolled(self.body), 1)
        brow = QHBoxLayout()
        save = _big_button("保存（印刷・PDF にも）")
        save.setToolTip("HTML で保存します。ブラウザで開いて「印刷」から PDF にもできます")
        save.clicked.connect(self._save)
        copy = QPushButton("文章でコピー")
        copy.setMinimumHeight(44)
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.monthly.to_text(self.m)))
        brow.addWidget(save)
        brow.addWidget(copy)
        brow.addStretch()
        close = QPushButton("閉じる")
        close.setMinimumHeight(44)
        close.clicked.connect(self.accept)
        brow.addWidget(close)
        lay.addLayout(brow)
        self._show()

    def _show(self):
        ym = self.combo.currentData()
        self.m = self.monthly.build(ym, self.recs, self.outs, self.drops)
        self.body.setText(self.monthly.to_html(self.m, full=False))

    def _save(self):
        y, mo = self.m["ym"]
        path, _ = QFileDialog.getSaveFileName(self, "月まとめを保存",
                                              os.path.expanduser(f"~/回線の月まとめ_{y}-{mo:02d}.html"), "HTML (*.html)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.monthly.to_html(self.m, full=True))
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setText(f"保存しました。\n{path}\n\nブラウザで開いて「印刷」を選ぶと、紙や PDF にできます。")
        op = box.addButton("ブラウザで開く", QMessageBox.AcceptRole)
        box.addButton("閉じる", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is op:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))


# ====================================================================== 診断ファイル（家族の PC・入れる前に確かめる）
class ReportViewDialog(QDialog):
    """診断ファイル（.tsunagi）を見る。"""

    def __init__(self, window, rep):
        super().__init__(window)
        self.window, self.rep = window, rep
        self.setWindowTitle(f"{APP_NAME}：診断ファイル（{rep.get('host', '')}）")
        self.resize(820, 760)
        lay = QVBoxLayout(self)
        made = (rep.get("made") or "")[:16].replace("T", " ")
        head = (f"<span style='font-size:15pt; font-weight:bold'>🩺 {rep.get('host', '')} の診断</span><br>"
                f"パソコン：<b>{rep.get('machine', '不明')}</b><br>"
                f"OS：{rep.get('os', '不明')}" + ("　<b style='color:#e95420'>（Live USB で起動して調べたもの）</b>"
                                                 if rep.get("live") else "")
                + f"<br><small>調べた日時：{made}（つなぎ窓 {rep.get('app', '')}）</small>")
        lay.addWidget(_label(head))
        title = "Ubuntu を入れたら動くか（見立て）" if rep.get("live") else "見立て"
        lay.addWidget(_label(f"<h3 style='margin-bottom:0'>{title}</h3>" + _advice_html(
            [tuple(x) for x in rep.get("verdict", [])])))
        lay.addWidget(_label("<h3 style='margin-bottom:0'>くわしい診断結果</h3>"))
        from PySide6.QtWidgets import QPlainTextEdit
        te = QPlainTextEdit(rep.get("text", ""))
        te.setReadOnly(True)
        lay.addWidget(te, 1)
        brow = QHBoxLayout()
        copy = QPushButton("文章でコピー")
        copy.setMinimumHeight(40)
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._text()))
        brow.addWidget(copy)
        ask = QPushButton("💬 たずね窓に相談")
        ask.setMinimumHeight(40)
        ask.clicked.connect(self._ask)
        brow.addWidget(ask)
        brow.addStretch()
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        brow.addWidget(close)
        lay.addLayout(brow)

    def _text(self):
        from . import report
        r = self.rep
        return (f"つなぎ窓の診断ファイル（{r.get('host')} / {r.get('machine')} / {r.get('os')}"
                + ("・Live USB" if r.get("live") else "") + "）\n\n■ 見立て\n"
                + report.verdict_text([tuple(x) for x in r.get("verdict", [])]) + "\n\n" + r.get("text", ""))

    def _ask(self):
        w = self.window
        if hasattr(w, "ask_tazune_text"):
            w.ask_tazune_text("家族（または別）のパソコンを、つなぎ窓で調べた結果です。困っていること：（ここに書いてください）\n\n"
                              + self._text())


class FamilyDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        from . import report
        self.report = report
        self.window = window
        self.demo = window.demo
        self.setWindowTitle(f"{APP_NAME}：診断ファイル")
        self.resize(760, 700)
        lay = QVBoxLayout(self)
        lay.addWidget(_label(
            "<span style='font-size:15pt; font-weight:bold'>🩺 診断ファイル</span><br>"
            "パソコンの Wi-Fi・有線 LAN・Bluetooth を調べた結果を、1つのファイルにして持ち運べます。"))

        def section(title, text, buttons):
            box = QFrame()
            box.setObjectName("sec")
            box.setStyleSheet("#sec { background:#f6f6f6; border:1px solid #ddd; border-radius:8px; }"
                              " QLabel { background: transparent; }")
            bl = QVBoxLayout(box)
            bl.addWidget(_label(f"<b style='font-size:12pt'>{title}</b><br>{text}"))
            row = QHBoxLayout()
            for t, slot, big in buttons:
                b = _big_button(t) if big else QPushButton(t)
                b.setMinimumHeight(40)
                b.clicked.connect(slot)
                row.addWidget(b)
            row.addStretch()
            bl.addLayout(row)
            lay.addWidget(box)

        section("👪 家族や友だちのパソコンを見てあげる",
                "相手のパソコンで調べた「診断ファイル（.tsunagi）」を送ってもらい（LINE・メール・USB メモリなど）、"
                "ここで開きます。相手のパソコンにつなぎ窓が入っていれば、下の「このパソコンの診断ファイルを保存」で作れます。"
                "入っていなければ、いちばん下の「チェック道具」を渡してください（インストールなしで動きます）。",
                [("診断ファイルを開く", self._open, True)])
        section("💾 このパソコンの診断ファイルを保存",
                "このパソコンの結果をファイルにします。人に相談するときや、あとで比べるときに使えます。",
                [("このパソコンの診断ファイルを保存", self._save, False)])
        section("🔎 入れる前に確かめる（チェック道具）",
                "USB メモリに「チェック道具」を作っておくと、Ubuntu の Live USB（お試し起動）で起動したパソコンでも、"
                "インストールなしで「Ubuntu を入れたら Wi-Fi などが動くか」を調べられます。"
                "パソコンを買う前・事務所のパソコンを用意する前の確認や、家族のパソコンの診断に使えます。"
                "<br><small>使うときは、作ったフォルダーで端末を開き「python3 tsunagimado-check.pyz」と打つだけです"
                "（使い方の紙も一緒に作ります）。</small>",
                [("チェック道具を作る", self._tool, False)])
        lay.addStretch()
        close = QPushButton("閉じる")
        close.setMinimumHeight(40)
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)

    def _open(self):
        if self.demo:
            ReportViewDialog(self.window, self.demo.family_report()).exec()
            return
        path, _ = QFileDialog.getOpenFileName(self, "診断ファイルを開く", os.path.expanduser("~"),
                                              "つなぎ窓の診断ファイル (*.tsunagi);;すべてのファイル (*)")
        if not path:
            return
        try:
            rep = self.report.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"開けませんでした。\n{e}")
            return
        ReportViewDialog(self.window, rep).exec()

    def _save(self):
        if self.demo:
            QMessageBox.information(self, APP_NAME, "（お試し）本物では、このパソコンの診断ファイルを保存します。")
            return
        if not self.window.result:
            QMessageBox.information(self, APP_NAME, "まだ調べ終わっていません。少し待ってからもう一度押してください。")
            return
        rep = self.report.build(self.window.result)
        path, _ = QFileDialog.getSaveFileName(self, "診断ファイルを保存",
                                              os.path.join(os.path.expanduser("~"), self.report.default_filename(rep)),
                                              "つなぎ窓の診断ファイル (*.tsunagi)")
        if not path:
            return
        if not path.endswith(self.report.EXT):
            path += self.report.EXT
        try:
            self.report.save(rep, path)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"保存できませんでした。\n{e}")
            return
        QMessageBox.information(self, APP_NAME, f"保存しました。\n{path}\n\n"
                                "このファイルを、LINE やメールで相談相手に送ってください。")

    def _tool(self):
        if self.demo:
            QMessageBox.information(self, APP_NAME, "（お試し）本物では、選んだフォルダー（USB メモリなど）に\n"
                                    "「tsunagimado-check.pyz」と使い方の紙を作ります。")
            return
        folder = QFileDialog.getExistingDirectory(self, "チェック道具を作る場所（USB メモリなど）", "/media")
        if not folder:
            return
        try:
            tool, howto = self.report.make_tool(folder)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"作れませんでした。\n{e}")
            return
        QMessageBox.information(self, APP_NAME, f"作りました。\n{tool}\n{howto}\n\n"
                                "調べたいパソコンでこのフォルダーを開き、使い方の紙のとおりに動かしてください。"
                                "結果の「つなぎ窓診断_….tsunagi」は、ここの「診断ファイルを開く」で見られます。")
