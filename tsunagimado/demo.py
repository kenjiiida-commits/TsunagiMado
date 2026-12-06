"""お試しモード：本物のパソコンは調べず、設定も変えずに、画面の流れだけを再現する。

場面は2つ：
 - pci : ノートパソコンの内蔵 Wi-Fi（Broadcom BCM4352）が動かない
 - usb : 買ってきた USB 子機（Realtek RTL8812AU）を挿しても動かない

流れ：ネットなし → スマホのテザリングでつなぐ（または USB メモリで持ち込む）
      → ドライバーを入れる → 再起動 → Wi-Fi につながる
"""

from . import detect, knowledge

SCENARIOS = {
    "pci": {
        "title": "ノートパソコンの内蔵 Wi-Fi が動かない",
        "short": "内蔵 Wi-Fi（Broadcom）",
        "bus": "pci", "address": "0000:03:00.0", "vendor": "14e4", "device": "43b1",
        "name": "Broadcom Inc. and subsidiaries BCM4352 802.11ac Wireless Network Adapter",
        "package": "bcmwl-kernel-source", "version": "6.30.223.271+bdcom-23ubuntu1",
        "suggest": [("bcmwl-kernel-source", True)],
        "driver_after": "wl", "iface": "wlp3s0",
        "files": [
            ("dkms_3.1.8-1ubuntu1_all.deb", 52_100),
            ("linux-headers-7.0.0-44_7.0.0-44.44_all.deb", 14_120_300),
            ("linux-headers-7.0.0-44-generic_7.0.0-44.44_amd64.deb", 3_870_400),
            ("broadcom-sta-dkms_6.30.223.271-23ubuntu1_all.deb", 2_485_600),
            ("bcmwl-kernel-source_6.30.223.271+bdcom-23ubuntu1_amd64.deb", 8_900),
        ],
    },
    "usb": {
        "title": "買ってきた USB 子機を挿しても動かない",
        "short": "USB 子機（Realtek）",
        "bus": "usb", "address": "1-4", "vendor": "0bda", "device": "8812",
        "name": "Realtek 802.11ac WLAN Adapter",
        "package": "rtl8812au-dkms", "version": "5.13.6-23-0ubuntu1",
        "suggest": [],
        "driver_after": "rtl8812au", "iface": "wlx00e04c8812aa",
        "files": [
            ("dkms_3.1.8-1ubuntu1_all.deb", 52_100),
            ("linux-headers-7.0.0-44_7.0.0-44.44_all.deb", 14_120_300),
            ("linux-headers-7.0.0-44-generic_7.0.0-44.44_amd64.deb", 3_870_400),
            ("rtl8812au-dkms_5.13.6-23-0ubuntu1_all.deb", 2_103_500),
        ],
    },
}

NETWORK_NAME = "Home-WiFi-5G"


class DemoSession:
    def __init__(self, scenario):
        self.key = scenario
        self.s = SCENARIOS[scenario]
        self.reset()

    def reset(self):
        self.internet = False     # 最初はネットにつながっていない
        self.tethering = False
        self.installed = False
        self.rebooted = False

    @property
    def connected(self):
        return self.rebooted

    def result(self):
        s = self.s
        rule = knowledge.find_rule(s["bus"], s["vendor"], s["device"]) or knowledge.UNKNOWN_RULE
        works = self.installed and self.rebooted
        dev = {
            "bus": s["bus"], "address": s["address"], "sysfs": "", "vendor": s["vendor"],
            "device": s["device"], "name": s["name"], "known": True, "rule": rule,
            "driver": s["driver_after"] if works else "",
            "interfaces": [s["iface"]] if works else [],
            "iface_states": {s["iface"]: "up"} if works else {},
            "rfkill": {"soft": False, "hard": False},
            "status": detect.OK if works else detect.NEED_DRIVER,
            "ubuntu_suggest": s["suggest"],
            "packages": [{"name": s["package"],
                          "installed": s["version"] if self.installed else None,
                          "candidate": s["version"]}],
        }
        return {
            "devices": [dev],
            "rfkill": {"soft": False, "hard": False},
            "internet": self.internet or works,
            "secure_boot": False,
            "kernel": "7.0.0-44-generic",
            "firmware_errors": [],
            "demo": True,
            "demo_connected": works,
        }

    def files(self):
        return [{"filename": n, "size": z, "url": "", "hash_type": "SHA256", "hash": ""}
                for n, z in self.s["files"]]

    def install_log(self, from_usb=False):
        """インストール中に流す、それらしい記録。"""
        s = self.s
        pkgs = [f.split("_")[0] for f, _ in s["files"]]
        lines = []
        if not from_usb:
            lines += ["Hit:1 http://archive.ubuntu.com/ubuntu resolute InRelease",
                      "Get:2 http://archive.ubuntu.com/ubuntu resolute-updates InRelease [126 kB]",
                      "Fetched 126 kB in 1s (210 kB/s)",
                      "Reading package lists... Done"]
        lines += ["Reading package lists...", "Building dependency tree...",
                  "The following NEW packages will be installed:",
                  "  " + " ".join(pkgs)]
        for i, (f, z) in enumerate(s["files"], 1):
            if not from_usb:
                lines.append(f"Get:{i} http://archive.ubuntu.com/ubuntu resolute/main {f.split('_')[0]} [{z // 1024} kB]")
        for p in pkgs:
            lines.append(f"Setting up {p} ...")
        lines += [f"Loading new {s['package']} DKMS files...",
                  f"Building for 7.0.0-44-generic",
                  "Building initial module for 7.0.0-44-generic",
                  "Done.",
                  f"{s['driver_after']}.ko:",
                  "Running module version sanity check.",
                  " - Installation",
                  f"   - Installing to /lib/modules/7.0.0-44-generic/updates/dkms/",
                  "depmod... done."]
        return lines
