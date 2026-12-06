"""ネットがないパソコンに、USB メモリでドライバーを持ち込むための部分。

流れ：
 1. このパソコンで「ダウンロード表」（HTML）を USB メモリに書き出す
    （apt-get --print-uris で、足りないファイルとそのURLを調べる。ネットは使わない）
 2. 別のパソコン（Windows / Mac / Ubuntu どれでもよい）で HTML を開き、
    リンクから .deb ファイルをダウンロードして USB メモリに入れる
 3. このパソコンに戻り、USB メモリから入れる（ハッシュで中身を確かめてから apt で入れる）
"""

import glob
import hashlib
import html
import json
import os
import re
import subprocess
import urllib.parse

LIST_NAME = "tsunagimado-list.json"
HTML_NAME = "tsunagimado-download.html"
FILES_DIR = "tsunagimado-files"

HASH_NAMES = {"MD5Sum": "md5", "SHA1": "sha1", "SHA256": "sha256", "SHA512": "sha512"}


def os_release():
    info = {}
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if "=" in line:
                    k, v = line.rstrip("\n").split("=", 1)
                    info[k] = v.strip('"')
    except OSError:
        pass
    return info


def needs_build(pkg):
    """パソコンの中でドライバーを組み立てる（DKMS）種類か。"""
    return pkg.endswith("-dkms") or pkg == "bcmwl-kernel-source"


def packages_for(pkg):
    """そのドライバーを入れるのに一緒に必要なもの。"""
    if needs_build(pkg):
        return ["dkms", f"linux-headers-{os.uname().release}", pkg]
    return [pkg]


def download_list(pkgs):
    """足りない .deb ファイルの一覧を返す。(files, エラー文 or None)

    files: [{"url", "filename", "size", "hash_type", "hash"}]
    """
    cmd = ["apt-get", "install", "--print-uris", "-qq", "-y"] + list(pkgs)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                           env={**os.environ, "LANG": "C", "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as e:
        return [], str(e)
    files = []
    for line in r.stdout.splitlines():
        m = re.match(r"'([^']+)'\s+(\S+)\s+(\d+)\s+(\w+):(\w+)", line)
        if m:
            files.append({"url": m.group(1), "filename": m.group(2), "size": int(m.group(3)),
                          "hash_type": m.group(4), "hash": m.group(5).lower()})
    if r.returncode != 0 and not files:
        return [], (r.stderr or r.stdout).strip() or "一覧を作れませんでした"
    return files, None


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def search_links(pkgs, codename):
    """一覧が作れないときの、packages.ubuntu.com の検索リンク。"""
    return [(p, "https://packages.ubuntu.com/search?" + urllib.parse.urlencode(
        {"keywords": p, "searchon": "names", "suite": codename or "all", "section": "all"}))
        for p in pkgs]


def write_kit(folder, pkgs, files):
    """USB メモリ（folder）にダウンロード表を書き出す。書いた HTML のパスを返す。"""
    rel = os_release()
    kernel = os.uname().release
    os.makedirs(os.path.join(folder, FILES_DIR), exist_ok=True)
    data = {
        "app": "tsunagimado", "packages": list(pkgs), "kernel": kernel,
        "ubuntu": rel.get("PRETTY_NAME", ""), "codename": rel.get("VERSION_CODENAME", ""),
        "files": files,
    }
    with open(os.path.join(folder, LIST_NAME), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    path = os.path.join(folder, HTML_NAME)
    with open(path, "w", encoding="utf-8") as f:
        f.write(kit_html(data))
    return path


def kit_html(data):
    e = html.escape
    rows = []
    for i, x in enumerate(data["files"], 1):
        rows.append(f"<tr><td>{i}</td><td><a href=\"{e(x['url'])}\" download>{e(x['filename'])}</a></td>"
                    f"<td class=r>{human_size(x['size'])}</td></tr>")
    total = human_size(sum(x["size"] for x in data["files"]))
    if data["files"]:
        body = (f"<p>ダウンロードするファイルは <b>{len(data['files'])} 個</b>（合計 {total}）です。</p>"
                "<table><tr><th>番号</th><th>ファイル（クリックでダウンロード）</th><th>大きさ</th></tr>"
                + "".join(rows) + "</table>")
    else:
        links = "".join(f"<li><a href=\"{e(u)}\">{e(p)}</a></li>"
                        for p, u in search_links(data["packages"], data["codename"]))
        body = ("<p class=warn>このパソコンでは、必要なファイルの一覧を自動で作れませんでした。"
                "下のリンクから Ubuntu のパッケージのページを開き、"
                f"「{e(data['codename'] or 'お使いの版')}」の「amd64」用の .deb ファイルをダウンロードしてください。</p>"
                f"<ul>{links}</ul>")
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>つなぎ窓 ダウンロード表</title>
<style>
body {{ font-family: sans-serif; max-width: 860px; margin: 2em auto; padding: 0 1em; line-height: 1.7; }}
h1 {{ color: #c34113; }} table {{ border-collapse: collapse; width: 100%; }}
td, th {{ border: 1px solid #ccc; padding: 6px 10px; }} th {{ background: #fbe3d9; }}
.r {{ text-align: right; white-space: nowrap; }} .box {{ background: #fff8d6; border: 1px solid #d9b400; padding: 10px 14px; border-radius: 8px; }}
.warn {{ color: #b3261e; }}
</style></head><body>
<h1>つなぎ窓 ダウンロード表</h1>
<p>このページは、Wi-Fi が使えないパソコンのために「つなぎ窓」が作りました。<br>
対象：{e(data['ubuntu'])}（カーネル {e(data['kernel'])}）／入れるもの：{e('、'.join(data['packages']))}</p>
<div class=box>
<b>やること</b>
<ol>
<li>このページを、<b>ネットにつながっている別のパソコン</b>で開きます（Windows・Mac・Ubuntu、どれでもかまいません）。</li>
<li>下のリンクを<b>上から順に全部</b>クリックしてダウンロードします。ブラウザが「安全でない可能性」と警告したら「保存」を選んでください。</li>
<li>ダウンロードしたファイルを、この USB メモリの「<b>{FILES_DIR}</b>」フォルダに入れます。</li>
<li>USB メモリを Wi-Fi が使えないパソコンに挿し、つなぎ窓の「USB メモリから入れる」を押します。</li>
</ol>
ファイルの名前は変えないでください。足りないファイルがあれば、つなぎ窓が教えてくれます。
</div>
{body}
</body></html>
"""


def _hash_file(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_kit(folder):
    """フォルダ（またはその親）から一覧を読む。見つからなければ None。"""
    for d in (folder, os.path.dirname(folder.rstrip("/"))):
        p = os.path.join(d, LIST_NAME)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f), d
    return None, None


def check_kit(folder):
    """USB メモリの中身を確かめる。

    返り値：{"ok": bool, "found": [パス], "missing": [ファイル名], "message": 文}
    """
    data, base = load_kit(folder)
    if data is None:
        debs = sorted(glob.glob(os.path.join(folder, "*.deb")))
        if debs:  # 一覧が無くても .deb があればそれを入れる
            return {"ok": True, "found": debs, "missing": [], "data": None,
                    "message": f".deb ファイルが {len(debs)} 個見つかりました。"}
        return {"ok": False, "found": [], "missing": [], "data": None,
                "message": f"このフォルダに「{LIST_NAME}」も .deb ファイルも見つかりませんでした。"
                           "USB メモリのいちばん上のフォルダを選んでください。"}

    # 置いてありそうな場所の .deb を全部集め、ハッシュで照らし合わせる
    candidates = set()
    for d in (base, os.path.join(base, FILES_DIR), folder):
        candidates.update(glob.glob(os.path.join(d, "*.deb")))
    found, missing = [], []
    cache = {}
    for x in data["files"]:
        algo = HASH_NAMES.get(x["hash_type"], "sha256")
        hit = None
        for c in sorted(candidates):
            key = (c, algo)
            if key not in cache:
                try:
                    cache[key] = _hash_file(c, algo)
                except OSError:
                    cache[key] = ""
            if cache[key] == x["hash"]:
                hit = c
                break
        if hit:
            found.append(hit)
        else:
            missing.append(x["filename"])
    if not data["files"]:
        debs = sorted(candidates)
        return {"ok": bool(debs), "found": debs, "missing": [], "data": data,
                "message": f".deb ファイルが {len(debs)} 個見つかりました。" if debs
                else "まだ .deb ファイルが入っていません。"}
    if missing:
        return {"ok": False, "found": found, "missing": missing, "data": data,
                "message": f"{len(data['files'])} 個のうち {len(missing)} 個が足りないか、"
                           "ダウンロードが途中で切れています。"}
    return {"ok": True, "found": found, "missing": [], "data": data,
            "message": f"必要なファイル {len(found)} 個が全部そろっていました。"}
