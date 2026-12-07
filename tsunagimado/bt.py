"""Bluetooth の機器を調べる部分（管理者の権限は使いません）。"""

import glob
import os
import shutil

from .detect import SYS, _hex4, _read, _run, OK, NEED_FIRMWARE, RADIO_OFF, UNKNOWN

# Bluetooth のチップの種類（USB のメーカー番号で見分ける）
BT_RULES = {
    "0bda": ("Realtek", "btrtl",
             "Realtek の Bluetooth です。動かないときはファームウェア（linux-firmware）を入れ直すと直ることが多いです。"),
    "8087": ("Intel", "btintel",
             "Intel の Bluetooth です。Linux と相性がよく、ふつうは最初から動きます。"),
    "0e8d": ("MediaTek", "btmtk",
             "MediaTek の Bluetooth です。動かないときはファームウェアを入れ直します。"),
    "13d3": ("MediaTek / Realtek（IMC 製の内蔵カード）", "btmtk / btrtl",
             "ノートパソコンの内蔵カードによくある種類です。動かないときはファームウェアを入れ直します。"),
    "0489": ("MediaTek / Qualcomm（Foxconn 製の内蔵カード）", "btmtk / btqca",
             "ノートパソコンの内蔵カードによくある種類です。動かないときはファームウェアを入れ直します。"),
    "0cf3": ("Qualcomm Atheros", "ath3k / btqca",
             "Qualcomm の Bluetooth です。動かないときはファームウェアを入れ直します。"),
    "0a12": ("CSR（安い USB ドングルに多い）", "btusb",
             "CSR の USB ドングルです。安い物の中にはニセモノのチップがあり、Linux でうまく動かないことがあります。"
             "動かないときは、Realtek RTL8761B を使った子機（TP-Link UB500 など）に替えると確実です。"),
    "2357": ("TP-Link", "btusb",
             "TP-Link の Bluetooth 子機です。UB500 などは Realtek のチップで、Linux でもよく動きます。"),
    "0b05": ("ASUS", "btusb",
             "ASUS の Bluetooth 子機（中身は Realtek など）です。"),
}

# 製品名に入っているメーカー名（内蔵カードのメーカー番号だけでは中身がわからないとき用）
BRAND_IN_NAME = {
    "realtek": ("Realtek", "btrtl", BT_RULES["0bda"][2]),
    "intel": ("Intel", "btintel", BT_RULES["8087"][2]),
    "mediatek": ("MediaTek", "btmtk", BT_RULES["0e8d"][2]),
    "qualcomm": ("Qualcomm", "btqca", BT_RULES["0cf3"][2]),
}
# 中身がいろいろなメーカー番号（カードを作った会社の番号）
CARD_MAKERS = {"13d3": "IMC 製の内蔵カード", "0489": "Foxconn 製の内蔵カード"}
# ほぼ必ずパソコン内蔵のメーカー番号
INTERNAL_VENDORS = {"8087", "13d3", "0489"}

UNKNOWN_BT = ("わからない種類", "btusb",
              "この Bluetooth の情報は、つなぎ窓にまだ入っていません。")


def _realpath(p):
    return os.path.realpath(p) if os.path.exists(p) else ""


def _hci_parents():
    """{hci名: その hci が付いている USB 機器などの実パス}"""
    result = {}
    for hci in glob.glob(f"{SYS}/class/bluetooth/hci*"):
        name = os.path.basename(hci)
        if ":" in name:  # hci0:12 のような接続相手は除く
            continue
        dev = _realpath(f"{hci}/device")
        if dev:
            result[name] = dev
    return result


def _rfkill_bluetooth():
    """{hci名: {"soft","hard"}}"""
    result = {}
    for r in glob.glob(f"{SYS}/class/rfkill/rfkill*"):
        if _read(f"{r}/type") != "bluetooth":
            continue
        parent = os.path.basename(_realpath(f"{r}/device"))
        result[parent] = {"soft": _read(f"{r}/soft") == "1", "hard": _read(f"{r}/hard") == "1"}
    return result


def service_state():
    """Bluetooth の仕組み（bluetoothd）の状態。'active' / 'inactive' / 'missing' / None"""
    if not shutil.which("bluetoothctl") and not os.path.exists("/usr/libexec/bluetooth/bluetoothd") \
            and not os.path.exists("/usr/lib/bluetooth/bluetoothd"):
        return "missing"
    out = _run(["systemctl", "is-active", "bluetooth"]).strip()
    if out in ("active", "inactive", "failed"):
        return "active" if out == "active" else "inactive"
    return None


def firmware_errors(log):
    words = ("bluetooth", "btusb", "btrtl", "btintel", "btmtk", "btqca", "hci")
    lines = []
    for line in log.splitlines():
        low = line.lower()
        if any(w in low for w in words) and (
                ("firmware" in low and ("fail" in low or "error" in low or "not found" in low))
                or "failed to load" in low):
            lines.append(line.strip())
    return lines[-5:]


def bt_devices(log=""):
    hcis = _hci_parents()
    rf = _rfkill_bluetooth()
    fw = firmware_errors(log)
    devices = []
    seen = set()
    for path in glob.glob(f"{SYS}/bus/usb/devices/*"):
        base = os.path.basename(path)
        if ":" in base or not os.path.exists(f"{path}/idVendor"):
            continue
        is_bt, drivers = False, set()
        for intf in glob.glob(f"{path}/{base}:*"):
            if (_read(f"{intf}/bInterfaceClass").lower(), _read(f"{intf}/bInterfaceSubClass"),
                    _read(f"{intf}/bInterfaceProtocol")) == ("e0", "01", "01"):
                is_bt = True
            if os.path.exists(f"{intf}/driver"):
                drivers.add(os.path.basename(os.path.realpath(f"{intf}/driver")))
        if not is_bt:
            continue
        real = os.path.realpath(path)
        seen.add(real)
        my_hci = [h for h, p in hcis.items() if p == real or os.path.dirname(p) == real]
        vendor = _hex4(_read(f"{path}/idVendor"))
        name = " ".join(x for x in (_read(f"{path}/manufacturer"), _read(f"{path}/product")) if x)
        devices.append(_make(
            bus="usb", address=base, sysfs=real, vendor=vendor,
            device=_hex4(_read(f"{path}/idProduct")),
            name=name or "Bluetooth アダプター",
            internal=_read(f"{path}/removable") == "fixed",
            driver=", ".join(sorted(d for d in drivers if d != "usbfs")),
            hcis=my_hci, rf=rf, fw=fw))
    # USB 以外（内蔵の UART や SDIO の Bluetooth）
    for h, p in hcis.items():
        if any(p == s or os.path.dirname(p) == s for s in seen):
            continue
        devices.append(_make(bus="other", address=h, sysfs=p, vendor="----", device="----",
                             name="内蔵 Bluetooth", internal=True,
                             driver=os.path.basename(_realpath(f"{p}/driver")), hcis=[h], rf=rf, fw=fw))
    return devices


def _make(bus, address, sysfs, vendor, device, name, internal, driver, hcis, rf, fw):
    family, drv, note = BT_RULES.get(vendor, UNKNOWN_BT)
    low = name.lower()
    for word, (brand, bdrv, bnote) in BRAND_IN_NAME.items():
        if word in low and (vendor in CARD_MAKERS or vendor not in BT_RULES):
            family, drv, note = brand, bdrv, bnote
            if vendor in CARD_MAKERS:
                family = f"{brand}（{CARD_MAKERS[vendor]}）"
            break
    if vendor in INTERNAL_VENDORS:
        internal = True
    block = {"soft": False, "hard": False}
    for h in hcis:
        if h in rf:
            block["soft"] |= rf[h]["soft"]
            block["hard"] |= rf[h]["hard"]
    if hcis:
        status = RADIO_OFF if (block["soft"] or block["hard"]) else OK
    elif driver:
        status = NEED_FIRMWARE
    else:
        status = UNKNOWN
    return {"bus": bus, "address": address, "sysfs": sysfs, "vendor": vendor, "device": device,
            "name": name, "internal": internal, "driver": driver, "hcis": hcis,
            "rfkill": block, "status": status, "family": family, "expected_driver": drv,
            "note": note, "firmware_errors": fw if status != OK else []}


def _hci_index(name):
    try:
        return int(name[3:])
    except ValueError:
        return 9999


def diagnose(log=""):
    devices = bt_devices(log)
    working = [d for d in devices if d["hcis"]]
    default = None
    if len(working) >= 2:
        # BlueZ はふつう番号のいちばん小さい窓口（hci0）を使う
        default = min(working, key=lambda d: min(_hci_index(h) for h in d["hcis"]))
        for d in working:
            d["is_default"] = d is default
    return {"devices": devices, "service": service_state() if devices else None,
            "multiple": len(working) >= 2}
