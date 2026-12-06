"""Wi-Fiチップごとの知識（どのドライバーで動くか、何を入れればよいか）。

ルールは上から順に調べ、最初に当てはまったものを使います。
- builtin: True なら Linux カーネルに最初からドライバーが入っている種類
- packages: ドライバーが動いていないときに入れる候補（上から順に、apt で入れられるものを使う）
"""

# Broadcom で「wl」（bcmwl-kernel-source）が必要な主なチップ
BROADCOM_WL = {
    "4311", "4312", "4315", "4328", "4329", "432a", "432b", "432c", "432d",
    "4331", "4353", "4357", "4358", "4359", "4360", "4365", "43a0", "43b1",
}

# Realtek RTL8812AU / RTL8821AU 系の USB 子機
USB_8812AU = {
    "0bda:8812", "0bda:881a", "0bda:881b", "0bda:881c", "0bda:a811",
    "0bda:0811", "0bda:0820", "0bda:0821", "0bda:0823",
    "2357:0101", "2357:0103", "2357:010d", "2357:010e", "2357:010f",
    "2357:0115", "2357:0120", "2357:011e", "2357:011f",
    "0411:0242", "0411:025d", "056e:4007", "056e:400e", "056e:400f",
    "2001:3314", "2001:3315", "2001:3316", "7392:a811", "7392:a812",
}

# Realtek RTL8821CU / RTL8811CU 系
USB_8821CU = {
    "0bda:c811", "0bda:c820", "0bda:c821", "0bda:c82a", "0bda:c82b",
    "0bda:8811", "0bda:2006", "7392:c811",
}

# Realtek RTL88x2BU（RTL8812BU / RTL8822BU）系
USB_88X2BU = {
    "0bda:b812", "0bda:b82c", "0bda:b81a", "2357:012d", "2357:0138",
    "0411:0312", "056e:4011", "7392:b822", "2001:331c",
}

# Wi-Fi 子機をほぼ専門に作っている USB メーカー（型番がわからなくても Wi-Fi とみなす）
USB_WIFI_VENDORS = {"2357", "148f", "7392"}

RULES = [
    # ---------- PCI（パソコン内蔵のWi-Fi） ----------
    {
        "bus": "pci", "vendor": "8086",
        "family": "Intel",
        "builtin": True, "driver": "iwlwifi",
        "packages": ["linux-firmware"],
        "note": "Intel の Wi-Fi は Linux に最初からドライバー（iwlwifi）が入っています。"
                "動かないときは「ファームウェア」という部品が足りないことが多いので、"
                "linux-firmware を入れ直すと直ることがあります。",
    },
    {
        "bus": "pci", "vendor": "14e4", "devices": BROADCOM_WL,
        "family": "Broadcom（wl 対応チップ）",
        "builtin": False, "driver": "wl",
        "packages": ["bcmwl-kernel-source"],
        "note": "この Broadcom のチップは、Ubuntu 標準では動かないことが多い種類です。"
                "「bcmwl-kernel-source」を入れると使えるようになります。",
    },
    {
        "bus": "pci", "vendor": "14e4",
        "family": "Broadcom",
        "builtin": True, "driver": "brcmfmac / brcmsmac / b43",
        "packages": ["linux-firmware", "bcmwl-kernel-source"],
        "note": "Broadcom のチップはいくつかのドライバーに分かれています。"
                "まず linux-firmware、だめなら bcmwl-kernel-source を試します。",
    },
    {
        "bus": "pci", "vendor": "10ec", "devices": {"c821"},
        "family": "Realtek RTL8821CE",
        "builtin": True, "driver": "rtw88_8821ce",
        "packages": ["rtl8821ce-dkms"],
        "note": "RTL8821CE は新しい Linux では最初から動きます。"
                "うまく動かないときは、別のドライバー（rtl8821ce-dkms）を入れると安定することがあります。",
    },
    {
        "bus": "pci", "vendor": "10ec",
        "family": "Realtek",
        "builtin": True, "driver": "rtw88 / rtw89",
        "packages": ["linux-firmware"],
        "note": "Realtek の内蔵 Wi-Fi は、新しい Linux なら最初からドライバーが入っています。"
                "動かないときはファームウェア（linux-firmware）を入れ直します。",
    },
    {
        "bus": "pci", "vendor": "14c3",
        "family": "MediaTek（AMD RZ600 シリーズを含む）",
        "builtin": True, "driver": "mt7921e など（mt76）",
        "packages": ["linux-firmware"],
        "note": "MediaTek の Wi-Fi（AMD の RZ608 / RZ616 もこれ）は最初からドライバーが入っています。"
                "動かないときはファームウェアを入れ直します。",
    },
    {
        "bus": "pci", "vendor": "168c",
        "family": "Qualcomm Atheros",
        "builtin": True, "driver": "ath9k / ath10k",
        "packages": ["linux-firmware"],
        "note": "Atheros の Wi-Fi は最初からドライバーが入っています。",
    },
    {
        "bus": "pci", "vendor": "17cb",
        "family": "Qualcomm",
        "builtin": True, "driver": "ath11k / ath12k",
        "packages": ["linux-firmware"],
        "note": "Qualcomm の新しい Wi-Fi は最初からドライバーが入っています。"
                "動かないときはファームウェアを入れ直します。",
    },
    # ---------- USB（USB 子機） ----------
    {
        "bus": "usb", "ids": USB_8812AU,
        "family": "Realtek RTL8812AU / RTL8821AU",
        "builtin": True, "driver": "rtw88_8812au / rtw88_8821au",
        "packages": ["rtl8812au-dkms"],
        "note": "よく売られている 5GHz 対応の USB 子機です。新しい Linux では最初から動きますが、"
                "動かないときは rtl8812au-dkms を入れます。",
    },
    {
        "bus": "usb", "ids": USB_8821CU,
        "family": "Realtek RTL8821CU / RTL8811CU",
        "builtin": True, "driver": "rtw88_8821cu",
        "packages": ["rtl8821cu-dkms"],
        "note": "小さな USB 子機によく使われるチップです。新しい Linux では最初から動きます。",
    },
    {
        "bus": "usb", "ids": USB_88X2BU,
        "family": "Realtek RTL8812BU / RTL8822BU",
        "builtin": True, "driver": "rtw88_8822bu",
        "packages": ["rtl88x2bu-dkms"],
        "note": "新しい Linux では最初から動きます。動かないときは rtl88x2bu-dkms を入れます。",
    },
    {
        "bus": "usb", "vendor": "0e8d",
        "family": "MediaTek（USB）",
        "builtin": True, "driver": "mt76 系",
        "packages": ["linux-firmware"],
        "note": "MediaTek の USB 子機は Linux と相性がよく、たいてい挿すだけで動きます。",
    },
    {
        "bus": "usb", "vendor": "148f",
        "family": "Ralink / MediaTek（USB）",
        "builtin": True, "driver": "rt2800usb / mt7601u",
        "packages": ["linux-firmware"],
        "note": "Ralink の USB 子機は最初からドライバーが入っています。",
    },
    {
        "bus": "usb", "vendor": "0bda",
        "family": "Realtek（USB）",
        "builtin": True, "driver": "rtl8xxxu / rtw88",
        "packages": ["linux-firmware"],
        "note": "Realtek の USB 子機です。多くは最初からドライバーが入っています。",
    },
]

UNKNOWN_RULE = {
    "family": "わからない種類",
    "builtin": None, "driver": "",
    "packages": [],
    "note": "このチップの情報は、つなぎ窓にまだ入っていません。"
            "下の「Ubuntu のおすすめ」に何か出ていればそれを試してください。"
            "「診断結果をコピー」で内容を貼り付けて人に聞くこともできます。",
}


def find_rule(bus, vendor, device):
    """bus は 'pci' か 'usb'、vendor/device は小文字4桁の16進数。"""
    vid_pid = f"{vendor}:{device}"
    for rule in RULES:
        if rule["bus"] != bus:
            continue
        if "ids" in rule:
            if vid_pid in rule["ids"]:
                return rule
            continue
        if rule.get("vendor") != vendor:
            continue
        if "devices" in rule and device not in rule["devices"]:
            continue
        return rule
    return None


def is_probably_usb_wifi(vendor, device):
    vid_pid = f"{vendor}:{device}"
    if any(vid_pid in r.get("ids", ()) for r in RULES):
        return True
    return vendor in USB_WIFI_VENDORS
