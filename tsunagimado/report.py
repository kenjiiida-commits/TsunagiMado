"""診断ファイル（.tsunagi）と、持ち運べるチェック道具（tsunagimado-check.pyz）。

 - 入れる前に確かめる：Ubuntu の Live USB で起動したパソコンで、チェック道具を動かして
   「Ubuntu を入れたら Wi-Fi・有線 LAN・Bluetooth が動くか」を前もって調べる
 - 家族の PC を助ける：家族のパソコンで調べた結果をファイルにして送ってもらい、自分のつなぎ窓で開く
画面（PySide6）なしで動くように、標準の部品だけで書いています。
"""

import datetime as dt
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import zipapp

from . import __version__

FORMAT = "tsunagimado-report"
EXT = ".tsunagi"
TOOL_NAME = "tsunagimado-check.pyz"


# ------------------------------------------------------------------ このパソコンのこと
def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def os_name():
    for line in _read("/etc/os-release").splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip('"')
    return "不明"


JUNK = ("to be filled", "default string", "system product name", "system version", "system manufacturer",
        "not applicable", "o.e.m", "none", "not specified", "type1productconfigid", "x.x", "123456789")


def _good(text):
    return bool(text) and not any(j in text.lower() for j in JUNK)


def _short_vendor(v):
    up = v.upper()
    for key, short in (("ASUSTEK", "ASUS"), ("MICRO-STAR", "MSI"), ("GIGA-BYTE", "GIGABYTE"),
                       ("ASROCK", "ASRock"), ("HEWLETT", "HP"), ("LENOVO", "Lenovo"), ("DELL", "Dell")):
        if key in up:
            return short
    return v


def machine_name():
    """パソコンの名前。メーカー製はその型番、自作 PC はマザーボードの名前。"""
    vendor = _read("/sys/class/dmi/id/sys_vendor")
    product = _read("/sys/class/dmi/id/product_name")
    version = _read("/sys/class/dmi/id/product_version")
    if _good(product):
        parts = [_short_vendor(vendor) if _good(vendor) else ""]
        parts.append(product)
        if _good(version) and version not in product and vendor.upper().startswith("LENOVO"):
            parts.append(version)   # Lenovo は型番が version 側に入っている
        return " ".join(p for p in parts if p)
    bv = _read("/sys/class/dmi/id/board_vendor")
    bn = _read("/sys/class/dmi/id/board_name")
    if _good(bn):
        return f"自作 PC（マザーボード：{_short_vendor(bv) + ' ' if _good(bv) else ''}{bn}）"
    return "不明"


def is_live_session():
    """Ubuntu の Live USB（お試し起動）で動いているか。"""
    cmd = _read("/proc/cmdline")
    if "boot=casper" in cmd or "boot=live" in cmd:
        return True
    return os.path.isdir("/cdrom/casper") or os.path.exists("/run/live/medium")


# ------------------------------------------------------------------ 見立て
def verdict(result):
    """「Ubuntu で動くか」をやさしい言葉で。[(level, text)]"""
    from .detect import NEED_DRIVER, NEED_FIRMWARE, OK, RADIO_OFF
    out = []
    devs = result.get("devices") or []
    if not devs:
        out.append(("warn", "Wi-Fi の機器が見つかりませんでした。Wi-Fi が付いていないパソコンか、Ubuntu が"
                            "まったく知らない機器です。USB の Wi-Fi 子機を使えば Wi-Fi が使えます。"))
    for d in devs:
        name = f"Wi-Fi（{d.get('name') or d.get('rule', {}).get('family', '')}）"
        st = d.get("status")
        pkgs = [p["name"] for p in d.get("packages", [])]
        if st == OK:
            out.append(("ok", f"{name}：<b>そのまま動きます</b>。"))
        elif st == RADIO_OFF:
            out.append(("ok", f"{name}：ドライバーは動いています。電波がオフになっているだけなので、"
                              "キーや設定でオンにすれば使えます。"))
        elif st == NEED_DRIVER and pkgs:
            out.append(("info", f"{name}：Ubuntu に最初から入っているドライバーでは動きませんが、"
                                f"<b>ドライバー（{', '.join(pkgs)}）を入れれば動く見込み</b>です。"
                                "入れるにはネットが要るので、有線 LAN かスマホの USB テザリングを用意してください。"))
        elif st == NEED_DRIVER:
            out.append(("info", f"{name}：ドライバーを入れれば動く見込みです（{d.get('rule', {}).get('family', '')}）。"
                                "Ubuntu を入れたあと、つなぎ窓で案内します。"))
        elif st == NEED_FIRMWARE:
            out.append(("warn", f"{name}：ドライバーはありますが、まだ動いていません（ファームウェアが足りない可能性）。"
                                "Ubuntu を入れて最新にすると動くことが多いです。"))
        else:
            out.append(("warn", f"{name}：<b>Ubuntu で動くか分かりません</b>。動かないときは、Ubuntu で動きやすい "
                                "USB の Wi-Fi 子機（つなぎ窓の「USB 子機の選び方」）を使うのが確実です。"))
    wr = (result.get("wired") or {}).get("devices") or []
    for w in wr:
        if w.get("tether"):
            continue
        if w.get("status") == OK:
            out.append(("ok", f"{_wired_name(w)}：そのまま動きます。"))
        else:
            out.append(("warn", f"{_wired_name(w)}：ドライバーが見つかりません。"))
    for b in (result.get("bluetooth") or {}).get("devices") or []:
        if b.get("status") in (OK, RADIO_OFF):
            out.append(("ok", f"Bluetooth（{b.get('name')}）：動きます。"))
        else:
            out.append(("info", f"Bluetooth（{b.get('name')}）：まだ動いていません。Ubuntu を入れて最新にすると"
                                "動くことがあります。"))
    if result.get("secure_boot") is True and any(d.get("status") == NEED_DRIVER for d in devs):
        out.append(("info", "セキュアブートがオンです。追加のドライバーを入れるときに、パスワードを決めて"
                            "再起動後に青い画面で登録する手順（MOK）があります。つなぎ窓が案内します。"))
    return out


def _wired_name(w):
    n = w.get("name") or ""
    return n if n.startswith("有線") else f"有線 LAN（{n}）"


def verdict_text(lines):
    mark = {"ok": "○", "info": "・", "warn": "△", "ng": "×"}
    return "\n".join(f"{mark.get(lv, '・')} " + re.sub(r"<[^>]+>", "", t) for lv, t in lines)


# ------------------------------------------------------------------ 診断ファイル
def _clean(obj):
    """JSON にできない物を取り除く。"""
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


def build(result, note=""):
    from .detect import report_text
    return {
        "format": FORMAT, "version": 1, "app": __version__,
        "made": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "host": socket.gethostname(), "os": os_name(), "machine": machine_name(),
        "live": is_live_session(), "note": note,
        "verdict": verdict(result), "text": report_text(result), "result": _clean(result),
    }


def default_filename(rep):
    host = re.sub(r"[^\w.-]", "_", rep.get("host") or "pc")
    stamp = (rep.get("made") or "")[:16].replace(":", "").replace("T", "_")
    return f"つなぎ窓診断_{host}_{stamp}{EXT}"


def save(rep, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    return path


def load(path):
    with open(path, encoding="utf-8") as f:
        rep = json.load(f)
    if rep.get("format") != FORMAT:
        raise ValueError("つなぎ窓の診断ファイルではありません。")
    return rep


# ------------------------------------------------------------------ 画面なしのチェック（--check）
def run_check(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out_dir = None
    if "--out" in argv:
        i = argv.index("--out")
        out_dir = argv[i + 1] if i + 1 < len(argv) else None
    if not out_dir:
        here = os.path.dirname(os.path.abspath(sys.argv[0] or "."))
        out_dir = here if os.access(here, os.W_OK) else os.path.expanduser("~")
    from .detect import diagnose
    print("つなぎ窓チェック：このパソコンの Wi-Fi・有線 LAN・Bluetooth を調べています…\n")
    rep = build(diagnose())
    print(f"パソコン：{rep['machine']}")
    print(f"OS：{rep['os']}" + ("（Live USB で起動中）" if rep["live"] else ""))
    print("\n■ 見立て")
    print(verdict_text(rep["verdict"]))
    try:
        path = save(rep, os.path.join(out_dir, default_filename(rep)))
        print(f"\n結果を保存しました：{path}")
        print("このファイルをつなぎ窓の「診断ファイルを開く」で開くと、くわしく見られます。")
    except OSError as e:
        print(f"\n結果を保存できませんでした（{e}）。上の文章をメモしてください。")
    return 0


# ------------------------------------------------------------------ 持ち運べるチェック道具を作る
HOWTO = """つなぎ窓チェック 使い方
========================

Ubuntu を入れる前のパソコン（Live USB で起動したもの）や、家族のパソコンで、
Wi-Fi・有線 LAN・Bluetooth が Ubuntu で動くかを調べる道具です。
インストールは要りません。ネットにつながっていなくても動きます。

1. このファイルと同じフォルダーにある「{tool}」を確かめます。
2. フォルダーの何もないところを右クリックして「端末で開く」を選びます。
3. 出てきた黒い画面に、次の1行を打って Enter を押します。

     python3 {tool}

4. 「見立て」が表示され、同じフォルダーに「つなぎ窓診断_….tsunagi」という
   ファイルができます。
5. そのファイルを自分のパソコンに持ってきて（USB メモリ・メール・LINE など）、
   つなぎ窓の「🩺 診断ファイル」→「診断ファイルを開く」で開くと、くわしく見られます。

作った日：{date}（つなぎ窓 {ver}）
"""


def make_tool(folder):
    """folder に tsunagimado-check.pyz と使い方.txt を作る。作ったファイルのパスを返す。"""
    pkg = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as tmp:
        dst = os.path.join(tmp, "tsunagimado")
        shutil.copytree(pkg, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        with open(os.path.join(tmp, "__main__.py"), "w", encoding="utf-8") as f:
            f.write("import sys\nfrom tsunagimado.report import run_check\nsys.exit(run_check())\n")
        tool = os.path.join(folder, TOOL_NAME)
        zipapp.create_archive(tmp, tool, interpreter="/usr/bin/env python3")
    try:
        os.chmod(tool, 0o755)   # USB メモリ（FAT）では付けられないことがあるが、python3 で動かすので問題ない
    except OSError:
        pass
    howto = os.path.join(folder, "つなぎ窓チェックの使い方.txt")
    with open(howto, "w", encoding="utf-8") as f:
        f.write(HOWTO.format(tool=TOOL_NAME, date=dt.date.today().isoformat(), ver=__version__))
    return tool, howto
