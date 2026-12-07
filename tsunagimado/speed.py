"""インターネットの速さを測る部分。

 - 応答の速さ：ping（1.1.1.1）の平均
 - 下り（ダウンロード）：Cloudflare の速度測定（speed.cloudflare.com/__down）。
   使えないときは、このパソコンの Ubuntu の配布サーバー（apt のミラー）のファイル一覧（数十 MB）を途中まで取って測る
 - 上り（アップロード）：Cloudflare（speed.cloudflare.com/__up）。使えないときは測らない
使う通信量の上限：下り 100MB ＋ 上り 25MB
"""

import os
import re
import subprocess
import time
import urllib.error
import urllib.request

DOWN_URL = "https://speed.cloudflare.com/__down?bytes={n}"
UP_URL = "https://speed.cloudflare.com/__up?bytes={n}"
DOWN_LIMIT = 100_000_000
UP_LIMIT = 25_000_000
TIME_LIMIT = 8.0
UA = {"User-Agent": "tsunagimado (Ubuntu Wi-Fi helper)"}


class Stopped(Exception):
    pass


def ping_ms(host="1.1.1.1", count=7):
    """応答の速さ（ミリ秒）。たまたま遅い1回に引っぱられないよう、真ん中の値（中央値）を使う。"""
    try:
        r = subprocess.run(["ping", "-c", str(count), "-i", "0.3", "-W", "2", host],
                           capture_output=True, text=True, timeout=count * 3 + 5,
                           env={**os.environ, "LANG": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    times = sorted(float(t) for t in re.findall(r"time=([\d.]+)", r.stdout))
    if not times:
        return None
    return round(times[len(times) // 2])


def gateway():
    """ルーターの IP アドレス（いちばん優先の道の行き先）。"""
    best = None
    try:
        with open("/proc/net/route") as f:
            next(f)
            for line in f:
                p = line.split()
                if len(p) > 6 and p[1] == "00000000" and p[2] != "00000000":
                    metric = int(p[6])
                    if best is None or metric < best[1]:
                        gw = int(p[2], 16)
                        best = (".".join(str((gw >> (8 * i)) & 255) for i in range(4)), metric)
    except (OSError, ValueError):
        pass
    return best[0] if best else None


def _mirror_base():
    """このパソコンの apt が使っている Ubuntu の配布サーバーの URL。"""
    import glob as _glob
    files = ["/etc/apt/sources.list.d/ubuntu.sources", "/etc/apt/sources.list"] + \
        sorted(_glob.glob("/etc/apt/sources.list.d/*.sources"))
    for path in files:
        try:
            text = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        m = re.search(r"^URIs:\s*(\S+)", text, re.M) or \
            re.search(r"^deb\s+(?:\[[^]]*\]\s+)?(https?://\S+ubuntu\S*)", text, re.M)
        if m and "ubuntu" in m.group(1):
            return m.group(1).rstrip("/")
    return "http://archive.ubuntu.com/ubuntu"


def mirror_url():
    """Ubuntu の配布サーバーにある大きめのファイル（ファイル一覧 Contents-amd64.gz、数十 MB）の URL。"""
    from .offline import os_release
    codename = os_release().get("VERSION_CODENAME") or "noble"
    return f"{_mirror_base()}/dists/{codename}/Contents-amd64.gz"


def _download(url, progress, should_stop):
    req = urllib.request.Request(url, headers=UA)
    total, start = 0, None
    with urllib.request.urlopen(req, timeout=15) as resp:
        start = time.monotonic()
        while True:
            if should_stop():
                raise Stopped()
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            total += len(chunk)
            elapsed = time.monotonic() - start
            if elapsed > 0.2:
                progress("down", total * 8 / elapsed / 1e6, min(elapsed / TIME_LIMIT, total / DOWN_LIMIT))
            if elapsed >= TIME_LIMIT or total >= DOWN_LIMIT:
                break
    elapsed = max(time.monotonic() - start, 0.001)
    return total * 8 / elapsed / 1e6, total


class _Body:
    """少しずつ送る本文（送った量で進み具合を出す）。"""

    def __init__(self, size, progress, should_stop):
        self.size, self.sent = size, 0
        self.progress, self.should_stop = progress, should_stop
        self.start = time.monotonic()
        self.block = b"\0" * (256 * 1024)

    def __iter__(self):
        while self.sent < self.size:
            if self.should_stop():
                raise Stopped()
            n = min(len(self.block), self.size - self.sent)
            self.sent += n
            elapsed = time.monotonic() - self.start
            if elapsed > 0.2:
                self.progress("up", self.sent * 8 / elapsed / 1e6, self.sent / self.size)
            yield self.block[:n]


def _upload(size, progress, should_stop):
    body = _Body(size, progress, should_stop)
    req = urllib.request.Request(UP_URL.format(n=size), data=body, method="POST",
                                 headers={**UA, "Content-Type": "application/octet-stream",
                                          "Content-Length": str(size)})
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()
    elapsed = max(time.monotonic() - start, 0.001)
    return size * 8 / elapsed / 1e6


def run(progress=lambda kind, mbps, frac: None, should_stop=lambda: False):
    """速さを測る。{"ping","down","up","source","down_bytes","error"}"""
    result = {"ping": None, "ping_router": None, "down": None, "up": None, "source": "",
              "error": None, "cf_error": None}
    progress("ping", 0, 0)
    gw = gateway()
    if gw:
        result["ping_router"] = ping_ms(gw)
    result["ping"] = ping_ms()
    try:
        try:
            result["down"], result["down_bytes"] = _download(DOWN_URL.format(n=DOWN_LIMIT), progress, should_stop)
            result["source"] = "Cloudflare"
            cloudflare_ok = True
        except (urllib.error.HTTPError, urllib.error.URLError, OSError) as e:
            if isinstance(e, Stopped):
                raise
            cloudflare_ok = False
            if isinstance(e, urllib.error.HTTPError):
                result["cf_error"] = f"HTTP {e.code}"
            elif isinstance(e, urllib.error.URLError):
                result["cf_error"] = str(e.reason)[:80]
            else:
                result["cf_error"] = str(e)[:80]
            url = mirror_url()
            if not url:
                raise
            result["down"], result["down_bytes"] = _download(url, progress, should_stop)
            result["source"] = "Ubuntu の配布サーバー"
        if cloudflare_ok:
            # 下りの速さに合わせて、上りで送る量を決める（遅い回線で待たせすぎない）
            size = int(min(UP_LIMIT, max(2_000_000, (result["down"] or 10) * 1e6 / 8 * 3)))
            try:
                result["up"] = _upload(size, progress, should_stop)
            except (urllib.error.HTTPError, urllib.error.URLError, OSError) as e:
                if isinstance(e, Stopped):
                    raise
    except Stopped:
        result["error"] = "とちゅうでやめました。"
    except Exception as e:  # ネットにつながらないなど
        result["error"] = f"測れませんでした（{e}）。インターネットにつながっているか確かめてください。"
    return result


def judge(mbps):
    """速さの目安（やさしい言葉）。"""
    if mbps is None:
        return ""
    if mbps < 5:
        return "遅め：ホームページは見られますが、動画は止まりやすい速さです。"
    if mbps < 25:
        return "ふつう：ふつうの画質の動画やビデオ通話なら大丈夫です。"
    if mbps < 100:
        return "速い：高画質（フル HD・4K）の動画も見られます。"
    return "とても速い：大きなファイルのダウンロードもすぐ終わります。"


def judge_ping(ms):
    if ms is None:
        return ""
    if ms < 30:
        return "とても速い反応です（オンラインゲームも快適）。"
    if ms < 80:
        return "ふつうの反応です。"
    return "反応がゆっくりです（ビデオ通話で声が遅れることがあります）。"


def ping_cause(router, internet):
    """ルーターまで・インターネットまでの応答から、遅い原因を見分ける。"""
    if router is None or internet is None:
        return ""
    if router >= 30:
        return ("<b>ルーターまでの時点で遅れています。</b>原因は家の中（Wi-Fi）の方です。"
                "Wi-Fi の省電力がオンだと、反応が遅れることがよくあります。"
                "つなぎ窓の「省電力を切る」を試すか、ルーターに近づいてください。")
    if internet >= 80:
        return ("<b>ルーターまでは速いので、家の中（Wi-Fi）は問題ありません。</b>"
                "遅れているのはルーターから先（回線・プロバイダー）です。"
                "時間帯を変えて測ってみて、いつも遅いなら回線の会社に相談してください。")
    return ""
