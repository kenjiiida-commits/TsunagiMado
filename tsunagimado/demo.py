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

DEMO_NETWORKS = [
    {"ssid": "Home-WiFi-2G", "signal": 92, "security": "WPA2", "freq": 2437, "in_use": False},
    {"ssid": "Home-WiFi-5G", "signal": 84, "security": "WPA2", "freq": 5180, "in_use": False},
    {"ssid": "aterm-3f2a1c-g", "signal": 58, "security": "WPA2", "freq": 2412, "in_use": False},
    {"ssid": "Buffalo-G-7E20", "signal": 41, "security": "WPA2 WPA3", "freq": 2462, "in_use": False},
    {"ssid": "Free_Wi-Fi", "signal": 22, "security": "", "freq": 2437, "in_use": False},
]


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
        self.connected_ssid = None

    def networks(self):
        return [dict(n, in_use=(n["ssid"] == self.connected_ssid)) for n in DEMO_NETWORKS]

    def checks(self):
        iface = self.s["iface"]
        if not self.connected_ssid:
            return {"iface": iface, "state": "disconnected", "connection": "", "ssid": "",
                    "signal": None, "band": "",
                    "items": [{"level": "ng", "action": "connect",
                               "text": "Wi-Fi はまだどこにもつながっていません。「Wi-Fi につなぐ」から選んでつないでください。"}]}
        n = next(x for x in self.networks() if x["in_use"])
        from .netcheck import band
        b = band(n["freq"])
        return {"iface": iface, "state": "connected", "connection": n["ssid"], "ssid": n["ssid"],
                "signal": n["signal"], "band": b, "items": [
                    {"level": "ok", "action": "connect", "text": f"「{n['ssid']}」につながっています（{b}）。"},
                    {"level": "ok", "action": None, "text": f"電波の強さ：<b>強い</b>（{n['signal']}%）"},
                    {"level": "ok", "action": None, "text": "IP アドレス：192.168.1.23"},
                    {"level": "ok", "action": None, "text": "ルーターまで届いています。"},
                    {"level": "ok", "action": None, "text": "インターネットまで届いています。"},
                    {"level": "ok", "action": None, "text": "ホームページの名前も引けています（DNS は正常）。"},
                    {"level": "info", "action": "powersave_off",
                     "text": "省電力：<b>オン</b>。Wi-Fi がよく切れるときは、省電力を切ると直ることがあります。"},
                ]}

    def result(self):
        s = self.s
        rule = knowledge.find_rule(s["bus"], s["vendor"], s["device"]) or knowledge.UNKNOWN_RULE
        works = self.installed and self.rebooted
        connected = works and bool(self.connected_ssid)
        dev = {
            "bus": s["bus"], "address": s["address"], "sysfs": "", "vendor": s["vendor"],
            "device": s["device"], "name": s["name"], "known": True, "rule": rule,
            "driver": s["driver_after"] if works else "",
            "interfaces": [s["iface"]] if works else [],
            "iface_states": {s["iface"]: "up" if connected else "down"} if works else {},
            "rfkill": {"soft": False, "hard": False},
            "status": detect.OK if works else detect.NEED_DRIVER,
            "ubuntu_suggest": s["suggest"],
            "packages": [{"name": s["package"],
                          "installed": s["version"] if self.installed else None,
                          "candidate": s["version"]}],
        }
        if works:
            dev["checks"] = self.checks()
        return {
            "devices": [dev],
            "bluetooth": None,
            "rfkill": {"soft": False, "hard": False},
            "internet": self.internet or connected,
            "secure_boot": False,
            "kernel": "7.0.0-44-generic",
            "firmware_errors": [],
            "demo": True,
            "demo_connected": connected,
        }

    def drop_history(self, days=14):
        """お試し用の「切れた記録」：省電力を切った日から、切れる回数が減っている。"""
        import datetime as dt
        now = dt.datetime.now().astimezone()
        iface = self.s["iface"]
        counts = [3, 5, 2, 4, 6, 3, 4, 5, 3, 0, 1, 0, 0, 0][-days:]
        reasons = ["supplicant-disconnect", "carrier-changed", "ssid-not-found"]
        events = []
        for i, c in enumerate(counts):
            day = now - dt.timedelta(days=len(counts) - 1 - i)
            for k in range(c):
                t = day.replace(hour=9 + (k * 3) % 13, minute=(k * 17) % 60, second=0, microsecond=0)
                events.append({"time": t, "iface": iface, "reason": reasons[(i + k) % 3]})
        fix_day = now - dt.timedelta(days=len(counts) - 1 - 9)
        acts = [{"time": fix_day.replace(hour=20, minute=0).isoformat(), "action": "powersave_off"}]
        return sorted(events, key=lambda e: e["time"]), True, acts

    # ---- 回線の記録（お試し用：ソフトバンクエアー → 光回線に替えた、という流れ）
    record_on = True
    record_label = "ソフトバンク光"

    def record_settings(self):
        return {"label": self.record_label, "speed": True, "interval": "1h"}

    def record_data(self, days=None):
        import datetime as dt
        import random
        rnd = random.Random(7)
        now = dt.datetime.now().astimezone().replace(minute=0, second=0, microsecond=0)
        total_days = 40
        recs = []
        for i in range(total_days * 24, 0, -1):
            t = now - dt.timedelta(hours=i)
            fiber = i <= 12 * 24     # 最後の12日は光回線
            h = t.hour
            if fiber:
                ping = 8 + rnd.random() * 4 + (3 if 19 <= h <= 23 else 0)
                down = 420 + rnd.random() * 180 - (60 if 19 <= h <= 23 else 0)
                label = "ソフトバンク光"
            else:
                busy = 1.0 if 19 <= h <= 23 else 0.5 if h in (12, 18) else 0.0
                ping = 40 + rnd.random() * 15 + busy * (150 + rnd.random() * 60)
                down = 62 - busy * 32 + rnd.random() * 8
                label = "ソフトバンクエアー"
            recs.append({"time": t.isoformat(), "_t": t, "label": label, "ping": round(ping),
                         "ping_router": 1, "ping6": None, "down": round(down, 1), "source": "auto"})
        if days:
            since = now - dt.timedelta(days=days)
            recs = [r for r in recs if r["_t"] >= since]
        return recs

    # ---- 見張り（お試し用）
    watch_on = True

    def outages(self):
        import datetime as dt
        now = dt.datetime.now().astimezone().replace(second=0, microsecond=0)
        out = []
        for days, hour, minute, mins, cause in ((26, 21, 14, 38, "line"), (19, 3, 2, 6, "line"),
                                                (11, 22, 40, 4, "home"), (2, 9, 30, 12, "line")):
            s = (now - dt.timedelta(days=days)).replace(hour=hour, minute=minute)
            out.append({"start": s.isoformat(), "end": (s + dt.timedelta(minutes=mins)).isoformat(),
                        "minutes": mins, "cause": cause, "_s": s, "_e": s + dt.timedelta(minutes=mins)})
        return out

    # ---- 光回線の開通チェック（お試し用）
    def fiber_result(self):
        return {"speed": None, "items": [
            {"level": "ok", "text": "LAN ケーブルでつながっています（つながりの速さ 1000 Mbps）。"},
            {"level": "ok", "text": "下りの速さ：<b>538 Mbps</b>。光回線として十分な速さです。"},
            {"level": "ok", "text": "ルーターまでの応答：1 ms"},
            {"level": "ok", "text": "インターネットまでの応答：<b>9 ms</b>。光回線らしい、とても速い反応です。"},
            {"level": "warn", "text": "<b>IPv6 が使えていません。</b>光回線の多くは、IPv6 の新しいつなぎ方（IPoE）を使うと"
                                      "夜でも混みにくくなります。契約しているプロバイダーの IPv6 のサービス（「IPv6 高速ハイブリッド」"
                                      "「v6プラス」などの名前）と、それに対応したルーターの設定が働いているか、プロバイダーの案内で確かめてください。"},
            {"level": "ok", "text": "ホームページの名前も引けています（DNS は正常）。"}]}

    # ---- 電波さがし（お試し用）
    _spots = None

    def survey_spots(self, name):
        if self._spots is None:
            self._spots = {"いまの家": [
                {"place": "居間", "signal": 84, "band": "5GHz", "chan": 36, "router_ms": 2, "rate": 866},
                {"place": "台所", "signal": 66, "band": "5GHz", "chan": 36, "router_ms": 4, "rate": 585},
                {"place": "寝室", "signal": 38, "band": "2.4GHz", "chan": 6, "router_ms": 31, "rate": 65},
            ], "南港の新居": []}
        return self._spots.setdefault(name, [])

    def measure_spot(self, place):
        import random
        sig = random.randint(35, 90)
        return {"place": place, "signal": sig, "band": "5GHz" if sig > 50 else "2.4GHz",
                "chan": 36 if sig > 50 else 6, "router_ms": 2 if sig > 70 else 12, "rate": sig * 9}

    def add_spot(self, name, spot):
        self.survey_spots(name).append(spot)

    def delete_last_spot(self, name):
        items = self.survey_spots(name)
        if items:
            items.pop()

    def scan_aps(self):
        def ap(i, ssid, chan, sig, use=False):
            return {"in_use": use, "bssid": f"{i:02x}:11:22:33:44:{i:02x}", "ssid": ssid, "chan": chan,
                    "freq": 2407 + chan * 5 if chan <= 13 else 5000 + chan * 5, "signal": sig, "rate": 0}
        return [ap(1, "Home-WiFi-2G", 8, 88), ap(2, "Home-WiFi-5G", 36, 80, True),
                ap(3, "aterm-1a2b3c-g", 1, 72), ap(4, "Buffalo-G-1234", 6, 66), ap(5, "SPWN_H36_ab12", 6, 58),
                ap(6, "elecom-5c2d", 11, 41), ap(7, "0024A5XXXXXX", 3, 35), ap(8, "aterm-1a2b3c-a", 36, 64),
                ap(9, "Buffalo-A-1234", 44, 55), ap(10, "SPWN_H36_ab12_5G", 100, 47), ap(11, "jcom-xxxx", 1, 28)]

    # ---- 診断ファイル（お試し用）
    def family_report(self):
        return {"format": "tsunagimado-report", "version": 1, "app": "0.8.0", "made": "2026-12-11T19:30:00+09:00",
                "host": "ani-laptop", "os": "Ubuntu 26.04 LTS", "machine": "LENOVO IdeaPad Slim 3", "live": True,
                "verdict": [
                    ["info", "Wi-Fi（MediaTek MT7902）：Ubuntu に最初から入っているドライバーでは動きませんが、"
                             "<b>ドライバー（linux-oem-26.04）を入れれば動く見込み</b>です。入れるにはネットが要るので、"
                             "有線 LAN かスマホの USB テザリングを用意してください。"],
                    ["ok", "有線 LAN（Realtek RTL8111）：そのまま動きます。"],
                    ["ok", "Bluetooth（MediaTek MT7902 Bluetooth）：動きます。"]],
                "text": "つなぎ窓 診断結果\nカーネル: 7.0.0-14-generic\nインターネット: つながっている\n"
                        "セキュアブート: True\n電波: オン\n\n[PCI 0000:02:00.0] MediaTek MT7902 802.11ax\n"
                        "  ID: 14c3:7902\n  種類: MediaTek MT7902\n  使用中のドライバー: なし\n"
                        "  無線インターフェース: なし\n  状態: ドライバーなし\n"}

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
