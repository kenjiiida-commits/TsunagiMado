"""インターネットの速さを測る部分。

 - 応答の速さ：ルーターまでと、インターネットまで（いくつかの相手に ping して、いちばん速い値）
 - 下り（ダウンロード）：このパソコンの Ubuntu の配布サーバー（apt のミラー）のファイル一覧
   （数十 MB）を途中まで取って測る
 - 上り（アップロード）：無料で使える測定先がないため測らない
   （Cloudflare の速度測定は、許可のしるし＝トークンが必要になったため使わない）
"""

import os
import re
import subprocess
import time
import urllib.error
import urllib.request

DOWN_LIMIT = 100_000_000
TIME_LIMIT = 8.0
UA = {"User-Agent": "tsunagimado (Ubuntu Wi-Fi helper)"}


class Stopped(Exception):
    pass


def ping_ms(host="1.1.1.1", count=7, v6=False):
    """応答の速さ（ミリ秒）。たまたま遅い1回に引っぱられないよう、真ん中の値（中央値）を使う。"""
    try:
        r = subprocess.run(["ping", "-6" if v6 else "-4", "-c", str(count), "-i", "0.3", "-W", "2", host],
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


WARMUP = 0.4   # 測り始めの立ち上がり（だんだん速くなる部分）として計算から外す秒数


def _download(url, progress, should_stop, time_limit=None, byte_limit=None):
    """下りの速さ（Mbps）と受け取ったバイト数。

    ダウンロードは、始めの一瞬はゆっくりで、だんだん速くなる。短く測るときにその部分まで
    平均すると低く出てしまうので、最初の WARMUP 秒を除いた「安定してからの速さ」を返す。
    """
    time_limit = time_limit or TIME_LIMIT
    byte_limit = byte_limit or DOWN_LIMIT
    req = urllib.request.Request(url, headers=UA)
    total, start = 0, None
    warm = None   # (時刻, その時点までのバイト数)
    with urllib.request.urlopen(req, timeout=15) as resp:
        start = time.monotonic()
        while True:
            if should_stop():
                raise Stopped()
            chunk = resp.read(128 * 1024)
            if not chunk:
                break
            total += len(chunk)
            elapsed = time.monotonic() - start
            if warm is None and elapsed >= WARMUP:
                warm = (elapsed, total)
            if elapsed > 0.2:
                progress("down", _rate(total, elapsed, warm), min(elapsed / time_limit, total / byte_limit))
            if elapsed >= time_limit or total >= byte_limit:
                break
    elapsed = max(time.monotonic() - start, 0.001)
    return _rate(total, elapsed, warm), total


def _rate(total, elapsed, warm):
    if warm and elapsed - warm[0] >= 0.25 and total > warm[1]:
        return (total - warm[1]) * 8 / (elapsed - warm[0]) / 1e6
    return total * 8 / max(elapsed, 0.001) / 1e6


def alternate_mirror_url():
    """いつもの配布サーバーと別の相手（比べるため）。"""
    from .offline import os_release
    codename = os_release().get("VERSION_CODENAME") or "noble"
    base = _mirror_base()
    alt = "http://archive.ubuntu.com/ubuntu"
    if base.rstrip("/") == alt:
        alt = "http://jp.archive.ubuntu.com/ubuntu"
    return f"{alt}/dists/{codename}/Contents-amd64.gz"


PING_TARGETS = ["1.1.1.1", "8.8.8.8", "9.9.9.9"]
PING6_TARGETS = ["2606:4700:4700::1111", "2001:4860:4860::8888", "2620:fe::fe"]


def has_ipv6_route():
    """IPv6 でインターネットへ出る道があるか。"""
    try:
        r = subprocess.run(["ip", "-6", "route", "show", "default"], capture_output=True, text=True, timeout=5)
        return bool(r.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return False


def ping_internet6():
    """IPv6 でのインターネットまでの応答（いちばん速い値）。IPv6 が使えなければ (None, None)。"""
    from concurrent.futures import ThreadPoolExecutor
    if not has_ipv6_route():
        return None, None
    with ThreadPoolExecutor(max_workers=len(PING6_TARGETS)) as ex:
        results = dict(zip(PING6_TARGETS, ex.map(lambda h: ping_ms(h, v6=True), PING6_TARGETS)))
    ok = {h: v for h, v in results.items() if v is not None}
    if not ok:
        return None, None
    best = min(ok, key=ok.get)
    return ok[best], best


def ping_internet():
    """インターネットまでの応答。いくつかの相手に同時に聞いて、いちばん速い値を使う
    （相手によっては道が遠回りだったり、返事を後回しにされたりするため）。"""
    from concurrent.futures import ThreadPoolExecutor
    targets = list(PING_TARGETS)
    host = re.sub(r"^https?://([^/]+).*$", r"\1", _mirror_base())
    if host and host not in targets:
        targets.append(host)
    with ThreadPoolExecutor(max_workers=len(targets)) as ex:
        results = dict(zip(targets, ex.map(ping_ms, targets)))
    ok = {h: v for h, v in results.items() if v is not None}
    if not ok:
        return None, None, results
    best = min(ok, key=ok.get)
    return ok[best], best, results


def run(progress=lambda kind, mbps, frac: None, should_stop=lambda: False):
    """速さを測る。{"ping","ping_router","ping_host","down","up","source","error"}

    下りは、このパソコンの Ubuntu の配布サーバーのファイル一覧（数十 MB）を途中まで取って測る。
    上りは、無料で使える測定先がないため測らない（up は None）。
    """
    result = {"ping": None, "ping_router": None, "ping_host": None, "ping6": None, "ping6_host": None,
              "ipv6": False, "down": None, "up": None, "source": "", "error": None}
    progress("ping", 0, 0)
    gw = gateway()
    if gw:
        result["ping_router"] = ping_ms(gw)
    result["ping"], result["ping_host"], _ = ping_internet()
    result["ipv6"] = has_ipv6_route()
    result["ping6"], result["ping6_host"] = ping_internet6()
    try:
        url = mirror_url()
        result["down"], result["down_bytes"] = _download(url, progress, should_stop)
        result["source"] = "Ubuntu の配布サーバー（" + re.sub(r"^https?://([^/]+).*$", r"\1", url) + "）"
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


def ping_cause(router, internet, internet6=None, ipv6=None):
    """ルーターまで・インターネットまで（IPv4 / IPv6）の応答から、遅い原因を見分ける。"""
    if router is None or internet is None:
        return ""
    if router >= 30:
        return ("<b>ルーターまでの時点で遅れています。</b>原因は家の中（Wi-Fi）の方です。"
                "Wi-Fi の省電力がオンだと、反応が遅れることがよくあります。"
                "つなぎ窓の「省電力を切る」を試すか、ルーターに近づいてください。")
    if internet >= 80 and internet6 is not None and internet6 < 50:
        return ("<b>IPv6 は速いのに、IPv4 だけが遅れています。</b>"
                "家の中（Wi-Fi）や回線そのものではなく、プロバイダーへの古いつなぎ方（PPPoE）が"
                "混んでいる、という日本でよくある状態です。特に夜に遅くなります。"
                "プロバイダーの「IPv6（IPoE）」「v6プラス」などのサービスと、それに対応したルーターを使うと、"
                "IPv4 の通信も混みにくくなります。契約しているプロバイダーのページで確かめてください。")
    if internet >= 80 and ipv6 is False:
        return ("<b>ルーターまでは速いので、家の中（Wi-Fi）は問題ありません。</b>"
                "いくつかの相手に聞いても遅かったので、ルーターから先で遅れているようです。"
                "このパソコンは IPv6 でつながっていません。夜だけ遅いなら、プロバイダーへの古いつなぎ方（PPPoE）の"
                "混雑かもしれません。プロバイダーが「IPv6（IPoE）」「v6プラス」などに対応しているか確かめてみてください。"
                "朝や昼にも測って比べると、混雑かどうか分かります。")
    if internet >= 80:
        return ("<b>ルーターまでは速いので、家の中（Wi-Fi）は問題ありません。</b>"
                "いくつかの相手に聞いても遅かったので、ルーターから先（回線・プロバイダー）で遅れているようです。"
                "時間帯を変えて測ってみて、いつも遅いなら回線の会社に相談してください。")
    return ""
