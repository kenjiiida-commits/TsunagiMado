"""パソコンの Wi-Fi まわりを調べる部分（管理者の権限は使いません）。"""

import glob
import os
import re
import shutil
import subprocess

from . import knowledge

SYS = os.environ.get("TSUNAGIMADO_SYSFS", "/sys")


def _read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def _run(cmd, timeout=30):
    """コマンドを実行して出力を返す。無いコマンドや失敗は空文字。"""
    if not shutil.which(cmd[0]):
        return ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "LANG": "C", "LC_ALL": "C"})
        return r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _hex4(value):
    return value.lower().replace("0x", "").zfill(4)[-4:]


# ---------------------------------------------------------------- 無線の窓口
def wireless_interfaces():
    """{デバイスの実パス: [インターフェース名]} を返す。"""
    result = {}
    for net in glob.glob(f"{SYS}/class/net/*"):
        if not (os.path.isdir(f"{net}/wireless") or os.path.exists(f"{net}/phy80211")):
            continue
        dev = os.path.realpath(f"{net}/device")
        result.setdefault(dev, []).append(os.path.basename(net))
    return result


def _iface_state(name):
    return _read(f"{SYS}/class/net/{name}/operstate", "unknown")


# ---------------------------------------------------------------- PCI
def _pci_name(addr):
    out = _run(["lspci", "-s", addr])
    if ": " in out:
        return out.split(": ", 1)[1].strip()
    return ""


def pci_wifi_devices(ifaces):
    devices = []
    for path in glob.glob(f"{SYS}/bus/pci/devices/*"):
        cls = _read(f"{path}/class")
        if not cls.lower().startswith("0x0280"):  # 0280 = ネットワーク（無線）
            continue
        real = os.path.realpath(path)
        addr = os.path.basename(path)
        driver_link = f"{path}/driver"
        driver = os.path.basename(os.path.realpath(driver_link)) if os.path.exists(driver_link) else ""
        devices.append({
            "bus": "pci",
            "address": addr,
            "sysfs": real,
            "vendor": _hex4(_read(f"{path}/vendor")),
            "device": _hex4(_read(f"{path}/device")),
            "name": _pci_name(addr) or "無線LANアダプター（PCI）",
            "driver": driver,
            "interfaces": ifaces.get(real, []),
        })
    return devices


# ---------------------------------------------------------------- USB
def usb_wifi_devices(ifaces):
    devices = []
    for path in glob.glob(f"{SYS}/bus/usb/devices/*"):
        base = os.path.basename(path)
        if ":" in base or not os.path.exists(f"{path}/idVendor"):
            continue
        vendor = _hex4(_read(f"{path}/idVendor"))
        device = _hex4(_read(f"{path}/idProduct"))
        real = os.path.realpath(path)
        # この USB 機器そのもの（またはその直下の窓口）にある無線インターフェースだけ。
        # ハブやルートハブの「さらに下」にあるものは数えない。
        own_ifaces = [n for dev, names in ifaces.items()
                      if dev == real or os.path.dirname(dev) == real for n in names]
        drivers, classes = set(), set()
        for intf in glob.glob(f"{path}/{base}:*"):
            classes.add(_read(f"{intf}/bInterfaceClass").lower())
            if os.path.exists(f"{intf}/driver"):
                drivers.add(os.path.basename(os.path.realpath(f"{intf}/driver")))
        if not own_ifaces:
            # Bluetooth 子機（クラス e0 / btusb）やハブ（クラス 09）は Wi-Fi ではない
            if classes & {"e0", "09"} or "btusb" in drivers or "hub" in drivers:
                continue
            if not knowledge.is_probably_usb_wifi(vendor, device):
                continue
        name = " ".join(x for x in (_read(f"{path}/manufacturer"), _read(f"{path}/product")) if x)
        devices.append({
            "bus": "usb",
            "address": base,
            "sysfs": real,
            "vendor": vendor,
            "device": device,
            "name": name or "無線LAN子機（USB）",
            "driver": ", ".join(sorted(drivers)),
            "interfaces": own_ifaces,
        })
    return devices


# ---------------------------------------------------------------- そのほか
def rfkill_state():
    """Wi-Fi の電波オフ状態。
    {'soft': bool, 'hard': bool, 'per_device': {機器の実パス: {'soft','hard'}}} または None。"""
    found = None
    for r in glob.glob(f"{SYS}/class/rfkill/rfkill*"):
        if _read(f"{r}/type") != "wlan":
            continue
        found = found or {"soft": False, "hard": False, "per_device": {}}
        soft = _read(f"{r}/soft") == "1"
        hard = _read(f"{r}/hard") == "1"
        found["soft"] |= soft
        found["hard"] |= hard
        # rfkillN/device は phyN、その device が本物の機器
        hw = f"{r}/device/device"
        if os.path.exists(hw):
            found["per_device"][os.path.realpath(hw)] = {"soft": soft, "hard": hard}
    return found


def _device_rfkill(dev, rf):
    """その機器が電波オフか。{'soft','hard'} または None。"""
    if not rf:
        return None
    per = rf.get("per_device") or {}
    hits = [v for path, v in per.items()
            if path == dev["sysfs"] or os.path.dirname(path) == dev["sysfs"]]
    if hits:
        return {"soft": any(h["soft"] for h in hits), "hard": any(h["hard"] for h in hits)}
    if per:  # ほかの機器の情報はあるが、この機器のは無い
        return {"soft": False, "hard": False}
    return {"soft": rf["soft"], "hard": rf["hard"]}


def has_internet_route():
    """どこかにつながる道（デフォルトルート）があるか。"""
    try:
        with open("/proc/net/route") as f:
            next(f)
            for line in f:
                parts = line.split()
                if len(parts) > 1 and parts[1] == "00000000":
                    return True
    except OSError:
        pass
    return bool(_run(["ip", "-6", "route", "show", "default"]).strip())


def secure_boot_enabled():
    out = _run(["mokutil", "--sb-state"])
    if "enabled" in out.lower():
        return True
    if "disabled" in out.lower():
        return False
    return None


WIFI_LOG_WORDS = ("iwlwifi", "rtw88", "rtw89", "rtl8", "mt76", "mt79", "mt76", "ath9k",
                  "ath10k", "ath11k", "ath12k", "brcmfmac", "brcmsmac", "b43", "wl:", "wlan", "wlp", "wlx")


def kernel_log():
    return _run(["journalctl", "-k", "-b", "--no-pager", "-q"], timeout=20)


def firmware_errors(out=None):
    """起動時の記録から Wi-Fi のファームウェア関係の失敗を拾う（読めなければ空）。
    グラフィック（nouveau など）のエラーはまぎらわしいので除く。"""
    if out is None:
        out = kernel_log()
    lines = []
    for line in out.splitlines():
        low = line.lower()
        if "firmware" in low and ("fail" in low or "error" in low or "no suitable" in low) \
                and any(w in low for w in WIFI_LOG_WORDS):
            lines.append(line.strip())
    return lines[-8:]


def apt_package_info(pkg):
    """{'installed': 版 or None, 'candidate': 版 or None}"""
    out = _run(["apt-cache", "policy", pkg])
    info = {"installed": None, "candidate": None}
    m = re.search(r"Installed:\s*(\S+)", out)
    if m and m.group(1) != "(none)":
        info["installed"] = m.group(1)
    m = re.search(r"Candidate:\s*(\S+)", out)
    if m and m.group(1) != "(none)":
        info["candidate"] = m.group(1)
    return info


def ubuntu_drivers_suggestions():
    """{デバイスの実パス: [(パッケージ名, おすすめか)]}"""
    out = _run(["ubuntu-drivers", "devices"], timeout=90)
    result, current = {}, None
    for line in out.splitlines():
        m = re.match(r"==\s*(\S+)\s*==", line)
        if m:
            current = os.path.realpath(m.group(1))
            continue
        m = re.match(r"driver\s*:\s*(\S+)(.*)", line)
        if m and current:
            result.setdefault(current, []).append((m.group(1), "recommended" in m.group(2)))
    return result


# ---------------------------------------------------------------- まとめて診断
OK, NEED_DRIVER, NEED_FIRMWARE, RADIO_OFF, UNKNOWN = (
    "ok", "need_driver", "need_firmware", "radio_off", "unknown")


def diagnose():
    from . import bt, netcheck, wired
    ifaces = wireless_interfaces()
    devices = pci_wifi_devices(ifaces) + usb_wifi_devices(ifaces)
    rf = rfkill_state()
    suggestions = ubuntu_drivers_suggestions() if devices else {}
    klog = kernel_log()
    fw_errors = firmware_errors(klog) if devices else []
    pkg_cache = {}

    def pkg_info(p):
        if p not in pkg_cache:
            pkg_cache[p] = apt_package_info(p)
        return pkg_cache[p]

    for d in devices:
        rule = knowledge.find_rule(d["bus"], d["vendor"], d["device"])
        d["known"] = rule is not None
        d["rule"] = rule or knowledge.UNKNOWN_RULE

        # Ubuntu 公式（ubuntu-drivers）のおすすめ
        d["ubuntu_suggest"] = suggestions.get(d["sysfs"], [])

        # 入れられる候補パッケージ
        candidates = []
        names = [p for p, _ in d["ubuntu_suggest"]] + d["rule"]["packages"]
        for p in dict.fromkeys(names):
            info = pkg_info(p)
            if info["candidate"] or info["installed"]:
                candidates.append({"name": p, **info})
        d["packages"] = candidates

        if d["interfaces"]:
            d["rfkill"] = _device_rfkill(d, rf)
            blocked = d["rfkill"] and (d["rfkill"]["soft"] or d["rfkill"]["hard"])
            d["status"] = RADIO_OFF if blocked else OK
        elif d["driver"]:
            d["status"] = NEED_FIRMWARE
        elif d["known"] or d["ubuntu_suggest"]:
            d["status"] = NEED_DRIVER
        else:
            d["status"] = UNKNOWN
        d["iface_states"] = {n: _iface_state(n) for n in d["interfaces"]}

    # ドライバーが動いている Wi-Fi は「つながり具合」も調べる
    states, nmlog, default_dev = {}, "", netcheck.default_route_device()
    if netcheck.nm_available():
        states = netcheck.device_states()
        nmlog = netcheck.nm_log()
    if any(d["status"] == OK for d in devices) and netcheck.nm_available():
        for d in devices:
            if d["status"] == OK:
                try:
                    d["checks"] = netcheck.check(d, states, nmlog, default_dev)
                except Exception as e:  # 調べきれなくても全体は止めない
                    d["checks"] = {"items": [{"level": "info", "text": f"つながり具合を調べられませんでした（{e}）",
                                              "action": None}]}

    return {
        "devices": devices,
        "bluetooth": bt.diagnose(klog),
        "wired": wired.diagnose(states, nmlog, default_dev),
        "default_dev": default_dev,
        "rfkill": rf,
        "internet": has_internet_route(),
        "secure_boot": secure_boot_enabled(),
        "kernel": os.uname().release,
        "firmware_errors": fw_errors,
    }


STATUS_TEXT = {OK: "動いている", RADIO_OFF: "電波がオフ", NEED_FIRMWARE: "ドライバーはあるが動いていない",
               NEED_DRIVER: "ドライバーなし", UNKNOWN: "不明"}


def _rf_text(rf):
    if not rf:
        return "情報なし"
    if rf.get("hard"):
        return "スイッチ・キーでオフ"
    if rf.get("soft"):
        return "設定でオフ"
    return "オン"


def report_text(result):
    """人に相談するときに貼り付ける文章。"""
    lines = ["つなぎ窓 診断結果", f"カーネル: {result['kernel']}",
             f"インターネット: {'つながっている' if result['internet'] else 'つながっていない'}",
             f"セキュアブート: {result['secure_boot']}",
             f"電波: {_rf_text(result['rfkill'])}", ""]
    if not result["devices"]:
        lines.append("Wi-Fi の機器が見つかりませんでした。")
    for d in result["devices"]:
        lines += [
            f"[{d['bus'].upper()} {d['address']}] {d['name']}",
            f"  ID: {d['vendor']}:{d['device']}",
            f"  種類: {d['rule']['family']}",
            f"  使用中のドライバー: {d['driver'] or 'なし'}",
            f"  無線インターフェース: {', '.join(d['interfaces']) or 'なし'}",
            f"  状態: {STATUS_TEXT.get(d['status'], d['status'])}",
            f"  電波: {_rf_text(d.get('rfkill'))}",
            f"  Ubuntu のおすすめ: {', '.join(p for p, _ in d['ubuntu_suggest']) or 'なし'}",
            "",
        ]
    for d in result["devices"]:
        c = d.get("checks")
        if c:
            lines.append(f"[{d['address']}] つながり具合: 状態={c.get('state')} 接続先={c.get('ssid') or c.get('connection')} 電波={c.get('signal')}")
            for it in c["items"]:
                lines.append(f"  {it['level']}: " + re.sub(r"<[^>]+>", "", it["text"]))
            lines.append("")
    wr = result.get("wired") or {}
    if wr.get("devices"):
        lines.append("有線 LAN")
        for w in wr["devices"]:
            lines.append(f"  [{w['bus'].upper()} {w['address']}] {w['name']}  ID {w['vendor']}:{w['device']}"
                         f" / ドライバー: {w['driver'] or 'なし'} / 窓口: {', '.join(w['interfaces']) or 'なし'}"
                         + (" / USB テザリング" if w.get("tether") else ""))
            c = w.get("checks")
            if c:
                lines.append(f"    つながり具合: 状態={c.get('state')}")
                for it in c["items"]:
                    lines.append(f"    {it['level']}: " + re.sub(r"<[^>]+>", "", it["text"]))
        lines.append("")
    working = [d for d in result["devices"] if d["status"] == OK]
    if len(working) >= 2:
        lines.append(f"お知らせ: Wi-Fi が {len(working)} つあります（"
                     + "、".join(d["interfaces"][0] for d in working) + "）。"
                     f" インターネットに使っている接続: {result.get('default_dev') or '不明'}")
        lines.append("")
    btr = result.get("bluetooth") or {}
    if btr.get("devices"):
        lines.append(f"Bluetooth（サービス: {btr.get('service')}）")
        if btr.get("multiple"):
            d0 = next((b for b in btr["devices"] if b.get("is_default")), None)
            lines.append(f"  お知らせ: Bluetooth が複数あります。Ubuntu がふだん使うのは "
                         f"{d0['name'] + '（' + ', '.join(d0['hcis']) + '）' if d0 else 'hci0'} です。")
        for b in btr["devices"]:
            lines += [f"  [{b['bus'].upper()} {b['address']}] {b['name']}  ID {b['vendor']}:{b['device']}",
                      f"    種類: {b['family']} / ドライバー: {b['driver'] or 'なし'} / hci: {', '.join(b['hcis']) or 'なし'}"
                      f" / 状態: {STATUS_TEXT.get(b['status'], b['status'])} / 電波: {_rf_text(b['rfkill'])}"]
            lines += ["    " + x for x in b.get("firmware_errors", [])]
        lines.append("")
    if result["firmware_errors"]:
        lines.append("ファームウェア関係のエラー:")
        lines += ["  " + x for x in result["firmware_errors"]]
    return "\n".join(lines)
