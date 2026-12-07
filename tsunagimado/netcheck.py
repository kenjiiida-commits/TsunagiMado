"""ドライバーが動いたあとの「つながり具合」を調べる部分（管理者の権限は使いません）。

調べること：
 - Wi-Fi がどこかにつながっているか（つながっていなければ、前回の失敗の理由も）
 - 電波の強さ、IP アドレス、ルーターまで届くか、インターネットまで届くか、DNS が使えるか
 - 今回の起動から何回切れたか、省電力の設定（切れやすさの原因）
"""

import glob
import os
import re
import shutil
import subprocess

from .detect import _run

POWERSAVE_FILE = "/etc/NetworkManager/conf.d/99-tsunagimado-wifi-powersave.conf"
REALTEK_FILE = "/etc/modprobe.d/tsunagimado-realtek.conf"
DNS_SERVERS = "1.1.1.1 8.8.8.8"

REALTEK_OPTIONS = """# つなぎ窓が書いた設定（Realtek の Wi-Fi が切れにくくなるように省電力を弱める）
# 消すときは、このファイルを消して再起動してください。
options rtw88_core disable_lps_deep=y
options rtw88_pci disable_aspm=y
options rtw89_core disable_ps_mode=y
options rtw89_pci disable_aspm_l1=y disable_aspm_l1ss=y
"""

OK, WARN, NG, INFO = "ok", "warn", "ng", "info"


def split_terse(line):
    """nmcli -t の1行を、\\: を考えながら : で分ける。"""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def nm_available():
    return bool(shutil.which("nmcli"))


def device_states():
    """{インターフェース名: {"type", "state", "connection"}}"""
    result = {}
    out = _run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    for line in out.splitlines():
        parts = split_terse(line)
        if len(parts) >= 4:
            result[parts[0]] = {"type": parts[1], "state": parts[2], "connection": parts[3]}
    return result


def wifi_list(iface=None, rescan="auto"):
    """近くの Wi-Fi。[{"ssid","signal","security","freq","in_use"}]（強い順、同じ名前は1つ）"""
    cmd = ["nmcli", "-t", "-f", "IN-USE,SSID,SECURITY,SIGNAL,FREQ", "device", "wifi", "list",
           "--rescan", rescan]
    if iface:
        cmd += ["ifname", iface]
    best = {}
    for line in _run(cmd, timeout=40).splitlines():
        p = split_terse(line)
        if len(p) < 5 or not p[1]:
            continue
        try:
            signal = int(p[3])
        except ValueError:
            continue
        m = re.match(r"(\d+)", p[4])
        sec = p[2].strip()
        net = {"in_use": p[0].strip() == "*", "ssid": p[1], "security": "" if sec == "--" else sec,
               "signal": signal, "freq": int(m.group(1)) if m else 0}
        old = best.get(net["ssid"])
        if not old or net["in_use"] or (signal > old["signal"] and not old["in_use"]):
            best[net["ssid"]] = net
    return sorted(best.values(), key=lambda n: (not n["in_use"], -n["signal"]))


def band(freq):
    if freq >= 5925:
        return "6GHz"
    if freq >= 4900:
        return "5GHz"
    if freq:
        return "2.4GHz"
    return ""


def ip_info(iface):
    info = {"address": None, "gateway": None, "dns": []}
    out = _run(["nmcli", "-t", "-f", "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "device", "show", iface])
    for line in out.splitlines():
        key, _, val = line.partition(":")
        if key.startswith("IP4.ADDRESS") and val and not info["address"]:
            info["address"] = val.split("/")[0]
        elif key == "IP4.GATEWAY" and val and val != "--":
            info["gateway"] = val
        elif key.startswith("IP4.DNS") and val:
            info["dns"].append(val)
    return info


def default_route_device():
    """インターネットへの通信に使われているインターフェース名（いちばん優先のもの）。"""
    best = None
    try:
        with open("/proc/net/route") as f:
            next(f)
            for line in f:
                p = line.split()
                if len(p) > 6 and p[1] == "00000000":
                    metric = int(p[6])
                    if best is None or metric < best[1]:
                        best = (p[0], metric)
    except (OSError, ValueError):
        pass
    return best[0] if best else None


def ping(host, timeout=2):
    if not shutil.which("ping"):
        return None
    try:
        r = subprocess.run(["ping", "-c", "1", "-W", str(timeout), host],
                           capture_output=True, timeout=timeout + 3)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def dns_works():
    if not shutil.which("getent"):
        return None
    for host in ("ubuntu.com", "www.google.com"):
        try:
            r = subprocess.run(["getent", "ahostsv4", host], capture_output=True, timeout=6)
            if r.returncode == 0 and r.stdout.strip():
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
    return False


def nm_log():
    return _run(["journalctl", "-u", "NetworkManager", "-u", "wpa_supplicant", "-b", "-q",
                 "--no-pager", "-n", "1200", "-o", "cat"], timeout=20)


def last_failure(iface, log):
    """前回つなごうとして失敗した理由。'password' / 'notfound' / None"""
    reason = None
    for line in log.splitlines():
        low = line.lower()
        if iface not in line:
            continue
        if "-> activated" in line and iface in line:
            reason = None
        elif "no-secrets" in low or "pre-shared key may be incorrect" in low \
                or "4-way handshake failed" in low:
            reason = "password"
        elif "ssid-not-found" in low:
            reason = "notfound"
    return reason


# 自分で切った・スリープなど、「勝手に切れた」とは言えない理由
IGNORED_REASONS = {"user-requested", "sleeping", "new-activation", "connection-removed", "removed",
                   "unmanaged", "now-unmanaged", "device-removed", "quitting", "none"}
DROP_RE = re.compile(r"device \(([^)]+)\): state change: activated -> (?:deactivating|failed|disconnected)"
                     r"(?: \(reason '([^']+)')?")

REASON_TEXT = {
    "supplicant-disconnect": "Wi-Fi の認証が切れた",
    "supplicant-timeout": "つなぎ直しが時間切れになった",
    "supplicant-failed": "Wi-Fi の仕組みがうまく動かなかった",
    "ssid-not-found": "Wi-Fi が見つからなくなった",
    "carrier-changed": "電波・ケーブルが途切れた",
    "ip-config-unavailable": "IP アドレスがもらえなくなった",
    "ip-config-expired": "IP アドレスの期限が切れた",
    "config-failed": "設定がうまくいかなかった",
    "no-secrets": "パスワードが合わなかった",
    "dependency-failed": "ほかの接続につられて切れた",
}


def drop_reason_text(reason):
    return REASON_TEXT.get(reason or "", reason or "理由不明")


def is_unexpected_drop(line, iface=None):
    """勝手に切れた行なら (iface, reason)、そうでなければ None。"""
    m = DROP_RE.search(line)
    if not m:
        return None
    if iface and m.group(1) != iface:
        return None
    reason = m.group(2) or ""
    if reason in IGNORED_REASONS:
        return None
    return m.group(1), reason


def drop_count(iface, log):
    """今回の起動から、勝手に切れた回数（自分で切ったときやスリープは数えない）。"""
    return sum(1 for line in log.splitlines() if is_unexpected_drop(line, iface))


def _conf_powersave():
    value = None
    for d in ("/usr/lib/NetworkManager/conf.d", "/etc/NetworkManager/conf.d"):
        for path in sorted(glob.glob(f"{d}/*.conf")):
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        m = re.match(r"\s*wifi\.powersave\s*=\s*(\d)", line)
                        if m:
                            value = int(m.group(1))
            except OSError:
                pass
    return value


def powersave_state(iface, connection):
    """{"on": True/False/None, "ours": bool, "realtek_fix": bool}"""
    on = None
    if shutil.which("iw"):
        out = _run(["iw", "dev", iface, "get", "power_save"])
        m = re.search(r"Power save:\s*(on|off)", out)
        if m:
            on = m.group(1) == "on"
    if on is None:
        value = None
        if connection:
            out = _run(["nmcli", "-g", "802-11-wireless.powersave", "connection", "show", "id", connection]).strip()
            m = re.match(r"(\d)", out)
            if m and int(m.group(1)) >= 2:
                value = int(m.group(1))
        if value is None:
            value = _conf_powersave()
        if value is not None and value >= 2:
            on = value == 3
    return {"on": on, "ours": os.path.exists(POWERSAVE_FILE),
            "realtek_fix": os.path.exists(REALTEK_FILE)}


def dns_overridden(connection):
    if not connection:
        return False
    out = _run(["nmcli", "-g", "ipv4.ignore-auto-dns", "connection", "show", "id", connection]).strip()
    return out == "yes"


def signal_of(iface, ssid):
    for n in wifi_list(iface, rescan="no"):
        if n["in_use"] or n["ssid"] == ssid:
            return n
    return None


def _other_route_text(default_dev, states):
    """インターネットに使われている、別の道の説明。"""
    t = (states.get(default_dev) or {}).get("type", "")
    if t == "wifi":
        return f"別の Wi-Fi（{default_dev}）"
    if t == "ethernet":
        if default_dev.startswith(("usb", "enx")):
            return f"有線 LAN か USB テザリング（{default_dev}）"
        return f"有線 LAN（{default_dev}）"
    return f"別の接続（{default_dev}）"


def check(dev, states=None, log=None, default_dev=None, wired=False):
    """1つの Wi-Fi 機器の「つながり具合」を調べて、項目の一覧を返す。

    返り値：{"state","ssid","signal","band","items":[{"level","text","action"}],"connection"}
    """
    iface = dev["interfaces"][0]
    states = device_states() if states is None else states
    st = states.get(iface, {})
    state = st.get("state", "")
    conn = st.get("connection", "")
    if conn == "--":
        conn = ""
    log = nm_log() if log is None else log
    default_dev = default_route_device() if default_dev is None else default_dev
    items = []
    res = {"iface": iface, "state": state, "connection": conn, "ssid": "", "signal": None,
           "band": "", "items": items}

    def add(level, text, action=None):
        items.append({"level": level, "text": text, "action": action})

    if not st:
        add(INFO, "NetworkManager の情報が読めなかったので、つながり具合は調べられませんでした。")
        return res
    if wired and state.startswith("unavailable"):
        # 有線で「使えない」は、ほとんどが LAN ケーブルが抜けているとき
        other = f"（今は{_other_route_text(default_dev, states)}でネットにつながっています）" \
            if default_dev and default_dev != iface else ""
        add(INFO if other else NG,
            "<b>LAN ケーブルがつながっていません。</b>有線で使うときは、ケーブルの両はし（パソコンとルーター）が"
            "「カチッ」と奥まで挿さっているか、ルーターの電源が入っているかを確かめてください。" + other)
        return res
    if state.startswith("unavailable") or state.startswith("unmanaged"):
        what = "この LAN" if wired else "この Wi-Fi"
        add(INFO, f"{what}は今使えない状態です（電波オフや、別のソフトが管理している場合など）。")
        return res
    if state.startswith("connecting"):
        add(INFO, "いま Wi-Fi につなごうとしています。少し待ってから「もう一度しらべる」を押してください。")
        return res

    if not state.startswith("connected"):
        fail = last_failure(iface, log)
        if fail == "password":
            add(NG, "前回つなごうとしたとき、<b>パスワードが違う</b>と言われて失敗しています。"
                    "パスワードは大文字・小文字も区別されます。ルーターのシールの「暗号化キー」「パスワード」を確かめてください。",
                "connect")
        elif fail == "notfound":
            add(NG, "前回つなごうとした Wi-Fi が見つかりませんでした。ルーターの電源や、近くにあるかを確かめてください。",
                "connect")
        elif wired:
            other = default_dev and default_dev != iface
            other_text = f"（今は{_other_route_text(default_dev, states)}でネットにつながっています）" if other else ""
            if _read_carrier(iface) is False:
                add(INFO if other else NG,
                    "<b>LAN ケーブルがつながっていません。</b>有線で使うときは、ケーブルの両はし（パソコンとルーター）が"
                    "「カチッ」と奥まで挿さっているか、ルーターの電源が入っているかを確かめてください。" + other_text)
            elif other:
                add(INFO, "LAN ケーブルはつながっていますが、今は有線 LAN を使っていません" + other_text + "。"
                          "有線で使いたいときは「つなぎ直す」を押してください。", "reconnect")
            else:
                add(NG, "LAN ケーブルはつながっていますが、ネットにつながっていません。「つなぎ直す」を押してください。",
                    "reconnect")
        elif default_dev and default_dev != iface:
            add(INFO, f"Wi-Fi はどこにもつながっていません。（今は{_other_route_text(default_dev, states)}で"
                      "ネットにつながっています）", "connect")
        else:
            add(NG, "Wi-Fi はまだどこにもつながっていません。「Wi-Fi につなぐ」から選んでつないでください。",
                "connect")
        return res

    # ---- つながっているとき
    if wired:
        speed = _read_speed(iface)
        add(OK, "LAN ケーブルでつながっています" + (f"（つながりの速さ {speed} Mbps）。" if speed else "。"))
        if speed and 0 < speed < 1000:
            add(WARN if speed <= 100 else INFO,
                f"つながりの速さが {speed} Mbps です。ふつうは 1000 Mbps 以上です。"
                "LAN ケーブルが古い（カテゴリ5 など）か傷んでいる、またはルーターの差し込み口が古い可能性があります。"
                "カテゴリ 5e 以上のケーブルに替えると速くなることがあります。")
        return _check_ip_and_beyond(dev, iface, conn, states, log, default_dev, res, add, wired=True)
    net = signal_of(iface, conn) or {}
    res["ssid"] = net.get("ssid") or conn
    res["signal"] = net.get("signal")
    res["band"] = band(net.get("freq", 0))
    band_txt = f"（{res['band']}）" if res["band"] else ""
    add(OK, f"「{res['ssid']}」につながっています{band_txt}。", "connect")

    sig = res["signal"]
    if sig is not None:
        if sig >= 60:
            add(OK, f"電波の強さ：<b>強い</b>（{sig}%）")
        elif sig >= 35:
            add(WARN, f"電波の強さ：<b>ふつう</b>（{sig}%）。動画が止まるときは、ルーターに近づくと良くなります。")
        else:
            tip = ("5GHz は壁や床に弱いので、同じルーターの 2.4GHz の方（名前の最後が -2G や -g など）につなぐと安定することがあります。"
                   if res["band"] in ("5GHz", "6GHz") else "ルーターに近づくか、間の壁やドアを減らしてください。")
            add(WARN, f"電波の強さ：<b>弱い</b>（{sig}%）。切れたり遅くなったりしやすい状態です。{tip}")

    return _check_ip_and_beyond(dev, iface, conn, states, log, default_dev, res, add, wired=False)


def _read_carrier(iface):
    from .detect import SYS, _read
    v = _read(f"{SYS}/class/net/{iface}/carrier")
    return {"1": True, "0": False}.get(v)


def _read_speed(iface):
    from .detect import SYS, _read
    try:
        v = int(_read(f"{SYS}/class/net/{iface}/speed", "0"))
    except ValueError:
        return None
    return v if v > 0 else None


def _check_ip_and_beyond(dev, iface, conn, states, log, default_dev, res, add, wired):
    ip = ip_info(iface)
    if not ip["address"] or ip["address"].startswith("169.254."):
        add(NG, "ルーターから<b>IP アドレス（ネットの住所）がもらえていません</b>。"
                "「つなぎ直す」を押し、だめならルーターの電源を入れ直してください。", "reconnect")
        return res
    add(OK, f"IP アドレス：{ip['address']}")

    if ip["gateway"]:
        if ping(ip["gateway"]) is False:
            add(NG, "<b>ルーターと通信できません</b>。「つなぎ直す」を押し、だめならルーターの電源を入れ直してください。",
                "reconnect")
            return res
        add(OK, "ルーターまで届いています。")

    if default_dev and default_dev != iface:
        what = "LAN ケーブル" if wired else "Wi-Fi"
        add(INFO, f"インターネットへの通信は、{_other_route_text(default_dev, states)}を通っています。"
                  f"そのため、こちらの{what}はルーターまでを確かめました。")
    else:
        net_ok = ping("1.1.1.1", 3) or ping("8.8.8.8", 3)
        if net_ok is False:
            add(NG, "ルーターまでは届いていますが、<b>その先のインターネット回線</b>につながりません。"
                    "ルーター（とモデム）の電源を入れ直してください。直らなければ回線の会社に問い合わせてください。")
        else:
            add(OK, "インターネットまで届いています。")
            dns = dns_works()
            overridden = dns_overridden(conn)
            if dns is False:
                add(NG, "インターネットには届いていますが、<b>ホームページの名前が引けません（DNS の不具合）</b>。"
                        "「DNS を変える」を押すと直ることがあります。",
                    "dns_revert" if overridden else "dns_change")
            elif overridden:
                add(INFO, f"DNS は、つなぎ窓で変えたもの（{DNS_SERVERS}）を使っています。", "dns_revert")
            elif dns:
                add(OK, "ホームページの名前も引けています（DNS は正常）。")

    if wired:
        return res

    # ---- 切れやすさ
    drops = drop_count(iface, log)
    ps = powersave_state(iface, conn)
    res["drops"] = drops
    res["powersave"] = ps
    realtek = (dev.get("driver") or "").startswith(("rtw88", "rtw89"))
    if drops >= 3:
        add(WARN, f"今回パソコンを起動してから、Wi-Fi が <b>{drops} 回</b>切れています。下の対策を試してください。")
    if ps["ours"]:
        add(INFO, "省電力：<b>オフ</b>（切れにくくするため、つなぎ窓で切りました）", "powersave_revert")
    elif ps["on"]:
        add(WARN if drops >= 2 else INFO,
            "省電力：<b>オン</b>。Wi-Fi がよく切れるときは、省電力を切ると直ることがあります。", "powersave_off")
    if realtek:
        if ps["realtek_fix"]:
            add(INFO, "Realtek 向けの切れにくくする設定：<b>使用中</b>（つなぎ窓で設定）", "realtek_revert")
        elif drops >= 2 or ps["ours"]:
            add(INFO, "Realtek のチップは、ドライバーの省電力で切れることがあります。"
                      "省電力を切っても直らないときは「Realtek 向けの対策」を試してください（再起動が必要）。",
                "realtek_fix")
    return res
