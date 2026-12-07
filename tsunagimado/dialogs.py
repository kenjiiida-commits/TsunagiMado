"""つなぎ窓の小窓（ダイアログ）たち。"""

import os

from PySide6.QtCore import QObject, QProcess, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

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
