"""Wi-Fi まわりの道具（画面なしで使える部分）：
 - 部屋ごとの電波さがし（場所ごとに電波の強さ・ルーターまでの応答を記録）
 - チャンネル混雑（近所の Wi-Fi がどのチャンネルに集まっているか）
 - ルーターの設定画面（ルーターのアドレスとメーカー）
"""

import datetime as dt
import os
import re

from . import history
from .detect import _run

# ====================================================================== 近くの Wi-Fi（全部）
def scan_all(iface=None, rescan="yes"):
    """近くの Wi-Fi の電波を全部（同じ名前でも親機ごと）。
    [{"in_use","bssid","ssid","chan","freq","signal","rate"}]"""
    from . import netcheck
    cmd = ["nmcli", "-t", "-f", "IN-USE,BSSID,SSID,CHAN,FREQ,SIGNAL,RATE", "device", "wifi", "list",
           "--rescan", rescan]
    if iface:
        cmd += ["ifname", iface]
    aps = []
    for line in _run(cmd, timeout=40).splitlines():
        p = netcheck.split_terse(line)
        if len(p) < 7:
            continue
        try:
            chan, signal = int(p[3]), int(p[5])
        except ValueError:
            continue
        m = re.match(r"(\d+)", p[4])
        r = re.match(r"(\d+)", p[6])
        aps.append({"in_use": p[0].strip() == "*", "bssid": p[1], "ssid": p[2] or "（名前なし）",
                    "chan": chan, "freq": int(m.group(1)) if m else 0, "signal": signal,
                    "rate": int(r.group(1)) if r else 0})
    return aps


# ====================================================================== チャンネル混雑
CH24 = list(range(1, 14))
GOOD24 = (1, 6, 11)


def _weight(signal):
    """電波が強い相手ほど邪魔になる（弱い相手はほとんど気にしなくてよい）。"""
    if signal >= 70:
        return 1.0
    if signal >= 50:
        return 0.6
    if signal >= 30:
        return 0.3
    return 0.1


def crowd_24(aps, exclude_bssids=()):
    """2.4GHz：チャンネルごとの混み具合。となり合うチャンネル（±4）も重なって邪魔になる。"""
    load = {c: 0.0 for c in CH24}
    for a in aps:
        if a["freq"] >= 4900 or a["bssid"] in exclude_bssids:
            continue
        for c in CH24:
            d = abs(c - a["chan"])
            if d <= 4:
                load[c] += _weight(a["signal"]) * (1 - d / 5)
    return load


def crowd_5(aps, exclude_bssids=()):
    load = {}
    for a in aps:
        if a["freq"] < 4900 or a["freq"] >= 5925 or a["bssid"] in exclude_bssids:
            continue
        load[a["chan"]] = load.get(a["chan"], 0) + _weight(a["signal"])
    return load


def _stem(ssid):
    """「Home-WiFi-2G」と「Home-WiFi-5G」のように、同じルーターの 2.4GHz と 5GHz の名前をそろえる。"""
    return re.sub(r"[-_ ]?(2\.?4g(hz)?|2g|5g(hz)?|6g|g|a|ax|ac|n|_?ext)$", "", ssid.lower())


def own_aps(aps):
    mine = next((a for a in aps if a["in_use"]), None)
    if not mine:
        return None, set()
    pre = mine["bssid"].lower()[:14]   # 先頭5つ（同じ機械の別の電波は、ここが同じことが多い）
    own = {a["bssid"] for a in aps if a["ssid"] == mine["ssid"] or _stem(a["ssid"]) == _stem(mine["ssid"])
           or (len(pre) == 14 and a["bssid"].lower().startswith(pre[:11]) and
               abs(int(a["bssid"][12:14] or "0", 16) - int(pre[12:14] or "0", 16)) <= 2)}
    return mine, own


def channel_advice(aps):
    """{"mine": 使っている親機, "mine24", "mine5", "load24", "load5", "lines": [(level, text)]}"""
    mine, own = own_aps(aps)
    load24, load5 = crowd_24(aps, own), crowd_5(aps, own)
    n24 = sum(1 for a in aps if a["freq"] < 4900 and a["bssid"] not in own)
    n5 = sum(1 for a in aps if 4900 <= a["freq"] < 5925 and a["bssid"] not in own)
    lines = [("info", f"近くに見える Wi-Fi：2.4GHz が {n24} 個、5GHz が {n5} 個（自分の家のものを除く）。")]
    best24 = min(GOOD24, key=lambda c: load24[c])
    own24 = [a for a in aps if a["bssid"] in own and a["freq"] < 4900]
    own5 = [a for a in aps if a["bssid"] in own and 4900 <= a["freq"] < 5925]
    mine24 = mine if mine and mine["freq"] < 4900 else (max(own24, key=lambda a: a["signal"]) if own24 else None)
    mine5 = mine if mine and 4900 <= mine["freq"] < 5925 else (max(own5, key=lambda a: a["signal"]) if own5 else None)
    result = {"mine": mine, "mine24": mine24, "mine5": mine5, "load24": load24, "load5": load5, "lines": lines}
    if not mine:
        lines.append(("info", "いまは Wi-Fi につながっていないので、空いているチャンネルだけ案内します。"))
        lines.append(("info", f"2.4GHz で空いているのは <b>{best24} チャンネル</b>です。"))
        return result
    if mine5:
        ch = mine5["chan"]
        here = load5.get(ch, 0)
        free = [c for c in (36, 40, 44, 48) if load5.get(c, 0) == 0]
        who = "いまの Wi-Fi " if mine5 is mine else f"この家の「{mine5['ssid']}」"
        if here >= 1.5:
            hint = f"空いているのは {'・'.join(map(str, free))} チャンネルです。" if free else ""
            lines.append(("warn", f"{who}は 5GHz の {ch} チャンネルで、同じチャンネルに強い電波がほかにもあります。"
                                  "ルーターのチャンネルを「自動」にするか、ほかのチャンネルに変えてみてください。" + hint))
        else:
            lines.append(("ok", f"{who}は 5GHz の {ch} チャンネルで、混んでいません。5GHz は混みにくいので安心です。"))
        if ch >= 52:
            lines.append(("info", f"{ch} チャンネルは気象レーダーと同じ電波（DFS）を使うため、レーダーを見つけると"
                                  "1分ほど Wi-Fi が止まることがあります。たまに切れるときは 36〜48 チャンネルにすると落ち着きます。"))
    if mine24:
        ch = mine24["chan"]
        here = load24.get(ch, 0)
        who = "いまの Wi-Fi " if mine24 is mine else f"この家の「{mine24['ssid']}」"
        if ch not in GOOD24:
            lines.append(("warn", f"{who}は 2.4GHz の <b>{ch} チャンネル</b>です。1・6・11 以外のチャンネルは"
                                  "となりと重なりやすいので、ルーターで 1・6・11 のどれかに変えるのがおすすめです。"
                                  f"このあたりでは <b>{best24} チャンネル</b>がいちばん空いています。"))
        elif here >= 1.5 and load24[best24] < here * 0.6:
            lines.append(("warn", f"{who}は 2.4GHz の {ch} チャンネルで、近所の電波と混んでいます。"
                                  f"<b>{best24} チャンネル</b>の方が空いています。"))
        else:
            lines.append(("ok", f"{who}は 2.4GHz の {ch} チャンネルで、このあたりでは比較的空いています。"))
        if mine24 is mine:
            lines.append(("info", "2.4GHz は電子レンジや近所の Wi-Fi と混みやすい電波です。ルーターに 5GHz の名前"
                                  "（「-5G」「-A」などが付いた名前）があれば、そちらにつなぐと速く安定しやすくなります。"))
    return result


# ====================================================================== 部屋ごとの電波さがし
def link_info(iface=None):
    """いまつながっている親機の電波（なければ None）。"""
    for a in scan_all(iface, rescan="no"):
        if a["in_use"]:
            return a
    return None


def measure_spot(place, iface=None):
    from . import netcheck, speed
    if not iface:
        for name, st in netcheck.device_states().items():
            if st.get("type") == "wifi" and str(st.get("state", "")).startswith("connected"):
                iface = name
                break
    if not iface:
        raise RuntimeError("Wi-Fi につながっていません。")
    ap = link_info(iface)
    if not ap:
        raise RuntimeError("つながっている Wi-Fi の電波を読み取れませんでした。")
    gw = speed.gateway()
    router = speed.ping_ms(gw, count=10) if gw else None
    return {"time": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "place": place.strip(),
            "ssid": ap["ssid"], "band": netcheck.band(ap["freq"]),
            "chan": ap["chan"], "signal": ap["signal"], "rate": ap["rate"], "router_ms": router}


def survey_settings():
    return history._load().get("survey_settings", {"name": "いまの家"})


def save_survey_name(name):
    data = history._load()
    data["survey_settings"] = {"name": name}
    history._save(data)


def add_spot(spot, survey=None):
    data = history._load()
    spot = dict(spot, survey=survey or survey_settings()["name"])
    data.setdefault("survey", []).append(spot)
    history._save(data)


def spots(survey=None):
    s = survey or survey_settings()["name"]
    return [x for x in history._load().get("survey", []) if x.get("survey") == s]


def surveys():
    names = []
    for x in history._load().get("survey", []):
        if x.get("survey") not in names:
            names.append(x.get("survey"))
    return names


def delete_spot(index, survey=None):
    s = survey or survey_settings()["name"]
    data = history._load()
    items = data.get("survey", [])
    mine = [i for i, x in enumerate(items) if x.get("survey") == s]
    if 0 <= index < len(mine):
        del items[mine[index]]
        history._save(data)


def spot_level(spot):
    s, r = spot.get("signal", 0), spot.get("router_ms")
    if s >= 70 and (r is None or r < 10):
        return "ok"
    if s >= 45 and (r is None or r < 30):
        return "info"
    return "warn"


def survey_advice(items):
    if not items:
        return []
    lines = []
    latest = {}
    for x in items:
        latest[x["place"]] = x
    pts = list(latest.values())
    best = max(pts, key=lambda x: x["signal"])
    worst = min(pts, key=lambda x: x["signal"])
    lines.append(("ok", f"いちばん電波が強いのは「{best['place']}」（{best['signal']}%）。"))
    if worst is not best:
        lv = spot_level(worst)
        lines.append((lv, f"いちばん弱いのは「{worst['place']}」（{worst['signal']}%"
                          + (f"、ルーターまで {worst['router_ms']} ms" if worst.get("router_ms") is not None else "") + "）。"))
    weak = [x["place"] for x in pts if spot_level(x) == "warn"]
    if weak:
        lines.append(("warn", f"電波が弱い場所：{'・'.join(weak)}。ルーターを家の真ん中・高い所（床から 1〜2 m）に"
                              "置き直すと良くなることが多いです。金属の棚・水槽・電子レンジのそばは避けてください。"
                              "それでも弱いときは、中継器やメッシュ Wi-Fi で電波を広げられます。"))
    b24 = [x["place"] for x in pts if x.get("band") == "2.4GHz"]
    if b24 and len(b24) < len(pts):
        lines.append(("info", f"「{'・'.join(b24)}」では 2.4GHz でつながっていました。5GHz は速い代わりに壁に弱いので、"
                              "遠い部屋では 2.4GHz の方がつながりやすいこともあります。"))
    return lines


# ====================================================================== ルーターの設定画面
OUI_FILES = ("/usr/share/ieee-data/oui.txt", "/usr/share/hwdata/oui.txt", "/var/lib/ieee-data/oui.txt")
MAKER_JA = {
    "BUFFALO": "バッファロー", "NEC": "NEC（Aterm）", "I-O DATA": "アイ・オー・データ", "ELECOM": "エレコム",
    "TP-LINK": "TP-Link", "ASUSTEK": "ASUS", "SHARP": "シャープ", "ZTE": "ZTE", "HUAWEI": "ファーウェイ",
    "SAGEMCOM": "Sagemcom", "SOFTBANK": "ソフトバンク", "SERCOMM": "Sercomm", "FUJITSU": "富士通",
    "SUMITOMO": "住友電工", "YAMAHA": "ヤマハ", "NETGEAR": "NETGEAR",
}
MAKER_HINT = {
    "バッファロー": "初期のユーザー名は「admin」。パスワードはルーター本体のシールに書いてあることが多いです。",
    "NEC（Aterm）": "ユーザー名は「admin」。パスワードは初めて開いたときに自分で決めたものか、本体のシールの「Web PW」です。",
    "TP-Link": "初めて開いたときに、管理用のパスワードを自分で決めます。",
    "ZTE": "ソフトバンクエアーなどのホームルーターでは、本体の底やシールに管理用のパスワードが書いてあります。",
    "ソフトバンク": "ソフトバンクのルーターは、本体のシールに管理用のパスワードが書いてあります。",
}


def router_mac(ip):
    for line in _run(["ip", "neigh", "show", ip]).splitlines():
        m = re.search(r"lladdr ([0-9a-f:]{17})", line)
        if m:
            return m.group(1)
    return ""


def maker_of(mac):
    if not mac:
        return ""
    prefix = mac.upper().replace(":", "")[:6]
    for path in OUI_FILES:
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith(prefix):
                        name = line.split("\t")[-1].strip() or line[22:].strip()
                        up = name.upper()
                        for k, v in MAKER_JA.items():
                            if k in up:
                                return v
                        return name
        except OSError:
            pass
    return ""


def router_info():
    from . import speed
    ip = speed.gateway()
    mac = router_mac(ip) if ip else ""
    maker = maker_of(mac)
    return {"ip": ip, "mac": mac, "maker": maker, "hint": MAKER_HINT.get(maker, "")}


ROUTER_TIPS = [
    ("IPv6（IPoE）", "「IPv6」「v6プラス」「IPv6 IPoE」「DS-Lite」などの項目。光回線で夜も速くしたいときに確かめます。"),
    ("Wi-Fi のチャンネル", "「無線設定」「無線LAN」の中の「チャンネル」。混んでいるときは、つなぎ窓のおすすめに変えます。"),
    ("ファームウェアの更新", "「メンテナンス」「ファームウェア更新」。ルーターの不具合や安全のため、ときどき最新にします。"),
    ("Wi-Fi のパスワード", "「暗号化キー」「パスワード」「事前共有キー」。変えたら、スマホや家族のパソコンもつなぎ直しが要ります。"),
    ("つながっている機器", "「接続機器一覧」「DHCP」。知らない機器がつながっていないか確かめられます。"),
]
