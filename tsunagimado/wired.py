"""有線 LAN（と USB テザリング）を調べる部分（管理者の権限は使いません）。"""

import glob
import os

from .detect import SYS, _hex4, _pci_name, _read, OK, NEED_DRIVER

TETHER_DRIVERS = {"rndis_host", "cdc_ether", "cdc_ncm", "ipheth", "cdc_mbim"}

WIRED_NOTES = {
    "10ec": "Realtek の有線 LAN です。Linux に最初からドライバー（r8169 など）が入っています。",
    "8086": "Intel の有線 LAN です。Linux に最初からドライバー（e1000e / igc など）が入っています。",
    "1969": "Qualcomm Atheros の有線 LAN です。Linux に最初からドライバーが入っています。",
    "14e4": "Broadcom の有線 LAN です。Linux に最初からドライバー（tg3 など）が入っています。",
}


def _usb_name(path):
    """USB の窓口（インターフェース）のパスから、機器の名前を探す。"""
    d = path
    for _ in range(3):
        if os.path.exists(f"{d}/product"):
            return " ".join(x for x in (_read(f"{d}/manufacturer"), _read(f"{d}/product")) if x)
        d = os.path.dirname(d)
    return ""


def wired_devices():
    devices = []
    seen = set()
    for net in sorted(glob.glob(f"{SYS}/class/net/*")):
        name = os.path.basename(net)
        if name == "lo" or os.path.isdir(f"{net}/wireless") or os.path.exists(f"{net}/phy80211"):
            continue
        if not os.path.exists(f"{net}/device"):  # 仮想のもの（docker0 など）は除く
            continue
        if _read(f"{net}/type") not in ("1", ""):
            continue
        dev = os.path.realpath(f"{net}/device")
        driver = os.path.basename(os.path.realpath(f"{dev}/driver")) if os.path.exists(f"{dev}/driver") else ""
        seen.add(dev)
        bus = "usb" if "/usb" in dev else "pci"
        tether = driver in TETHER_DRIVERS
        if bus == "pci":
            addr = os.path.basename(dev)
            vendor = _hex4(_read(f"{dev}/vendor"))
            device = _hex4(_read(f"{dev}/device"))
            label = _pci_name(addr) or "有線 LAN（内蔵）"
        else:
            addr = os.path.basename(dev)
            parent = dev if os.path.exists(f"{dev}/idVendor") else os.path.dirname(dev)
            vendor = _hex4(_read(f"{parent}/idVendor"))
            device = _hex4(_read(f"{parent}/idProduct"))
            label = _usb_name(dev) or ("USB テザリング（スマホ）" if tether else "USB LAN アダプター")
        devices.append({
            "bus": bus, "address": addr, "sysfs": dev, "vendor": vendor, "device": device,
            "name": label, "driver": driver, "interfaces": [name], "tether": tether,
            "status": OK, "note": WIRED_NOTES.get(vendor, ""),
        })
    # ドライバーが無くてネットの窓口ができていない内蔵 LAN
    for path in glob.glob(f"{SYS}/bus/pci/devices/*"):
        if not _read(f"{path}/class").lower().startswith("0x0200"):
            continue
        real = os.path.realpath(path)
        if real in seen or os.path.exists(f"{path}/driver"):
            continue
        addr = os.path.basename(path)
        vendor = _hex4(_read(f"{path}/vendor"))
        devices.append({
            "bus": "pci", "address": addr, "sysfs": real, "vendor": vendor,
            "device": _hex4(_read(f"{path}/device")), "name": _pci_name(addr) or "有線 LAN（内蔵）",
            "driver": "", "interfaces": [], "tether": False, "status": NEED_DRIVER,
            "note": ("この有線 LAN のドライバーが動いていません。とても新しいチップは、Ubuntu を最新にする"
                     "（ソフトウェアの更新、または新しいカーネル）と動くようになることが多いです。"),
        })
    return devices


def diagnose(states=None, log="", default_dev=None):
    from . import netcheck
    devices = wired_devices()
    if not devices:
        return {"devices": []}
    if netcheck.nm_available():
        states = netcheck.device_states() if states is None else states
        default_dev = netcheck.default_route_device() if default_dev is None else default_dev
        for d in devices:
            if d["interfaces"]:
                try:
                    d["checks"] = netcheck.check(d, states, log, default_dev, wired=True)
                except Exception as e:
                    d["checks"] = {"items": [{"level": "info", "action": None,
                                              "text": f"つながり具合を調べられませんでした（{e}）"}]}
    return {"devices": devices}
