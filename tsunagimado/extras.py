"""Wi-Fi の QR コードと、光回線の開通チェック（画面なしで使える部分）。"""

from .detect import _run

# ====================================================================== Wi-Fi の QR コード
def saved_wifi():
    """保存してある Wi-Fi の接続の名前（いま使っているものを先頭に）。"""
    from . import netcheck
    names = []
    for line in _run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"]).splitlines():
        p = netcheck.split_terse(line)
        if len(p) >= 2 and p[1] in ("802-11-wireless", "wifi"):
            names.append(p[0])
    active = [st.get("connection") for st in netcheck.device_states().values() if st.get("type") == "wifi"]
    names.sort(key=lambda n: n not in active)
    return names, set(active)


def wifi_secret(name):
    """(SSID, 方式, パスワード)。読めなければパスワードは ""。"""
    out = _run(["nmcli", "-s", "-g", "802-11-wireless.ssid,802-11-wireless-security.key-mgmt,"
                "802-11-wireless-security.psk", "connection", "show", "id", name])
    lines = out.splitlines() + ["", "", ""]
    ssid, mgmt, psk = lines[0].strip(), lines[1].strip(), lines[2].strip()
    if psk.lower().startswith("error"):
        psk = ""
    return ssid or name, mgmt, psk


def qr_payload(ssid, password, kind="WPA", hidden=False):
    """スマホのカメラで読める Wi-Fi の QR コードの中身。"""
    def esc(s):
        for ch in ('\\', ';', ',', ':', '"'):
            s = s.replace(ch, '\\' + ch)
        return s
    t = "nopass" if not password else ("WEP" if kind == "none" else "WPA")
    text = f"WIFI:T:{t};S:{esc(ssid)};"
    if password:
        text += f"P:{esc(password)};"
    if hidden:
        text += "H:true;"
    return text + ";"


def qr_matrix(text):
    """QR コードの白黒の並び（True が黒）。qrcode が無ければ None。"""
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    q.add_data(text)
    q.make(fit=True)
    return q.get_matrix()


# ====================================================================== 光回線の開通チェック
OK, WARN, NG, INFO = "ok", "warn", "ng", "info"


def fiber_check(progress=lambda *a: None, should_stop=lambda: False):
    """光回線の目安で採点する。{"items": [{"level","text"}], "speed": 結果, ...}"""
    from . import netcheck, speed
    items = []

    def add(level, text):
        items.append({"level": level, "text": text})

    states = netcheck.device_states() if netcheck.nm_available() else {}
    dev = netcheck.default_route_device()
    kind = (states.get(dev) or {}).get("type", "")
    if not dev:
        add(NG, "インターネットにつながっていません。ケーブルとルーター（ONU）のランプを確かめてください。")
        return {"items": items, "speed": None}
    if kind == "wifi":
        add(INFO, "いまは Wi-Fi で測っています。光回線そのものの速さは、LAN ケーブルでつないで測るといちばんよく分かります。")
    else:
        link = netcheck._read_speed(dev)
        if link and link < 1000:
            add(WARN, f"LAN ケーブルのつながりの速さが {link} Mbps です。光回線（1 Gbps 以上）の速さを生かすには、"
                      "カテゴリ 5e 以上の LAN ケーブルと、1000 Mbps 以上に対応したルーターの差し込み口が必要です。")
        elif link:
            add(OK, f"LAN ケーブルでつながっています（つながりの速さ {link} Mbps）。")

    r = speed.run(progress, should_stop)
    down, ping, ping6, router = r.get("down"), r.get("ping"), r.get("ping6"), r.get("ping_router")
    if r.get("error") and down is None:
        add(NG, "下りの速さを測れませんでした。" + r["error"])
    elif down is not None:
        if down >= 100:
            add(OK, f"下りの速さ：<b>{down:.0f} Mbps</b>。光回線として十分な速さです。")
        elif down >= 30:
            add(INFO, f"下りの速さ：<b>{down:.0f} Mbps</b>。ふつうに使える速さですが、光回線としては控えめです。"
                      "時間帯を変えて測るか、ルーターの設定（IPv6）を確かめてみてください。")
        else:
            add(WARN, f"下りの速さ：<b>{down:.0f} Mbps</b>。光回線としては遅めです。下の IPv6 の項目と、"
                      "ルーター・LAN ケーブルを確かめてください。")
    if router is not None:
        add(OK if router < 10 else WARN, f"ルーターまでの応答：{router} ms" + ("" if router < 10 else "（家の中で遅れています）"))
    if ping is not None:
        if ping < 25:
            add(OK, f"インターネットまでの応答：<b>{ping} ms</b>。光回線らしい、とても速い反応です。")
        elif ping < 60:
            add(INFO, f"インターネットまでの応答：<b>{ping} ms</b>。ふつうの反応です。")
        else:
            add(WARN, f"インターネットまでの応答：<b>{ping} ms</b>。光回線としては遅めです。")
    if ping6 is not None:
        add(OK, f"<b>IPv6 が使えています</b>（応答 {ping6} ms）。IPv6 の新しいつなぎ方（IPoE）が働いていれば、"
                "夜でも混みにくくなります。")
    else:
        add(WARN, "<b>IPv6 が使えていません。</b>光回線の多くは、IPv6 の新しいつなぎ方（IPoE）を使うと夜でも混みにくくなります。"
                  "契約しているプロバイダーの IPv6 のサービス（「IPv6 高速ハイブリッド」「v6プラス」などの名前）と、"
                  "それに対応したルーターの設定が働いているか、プロバイダーの案内で確かめてください。")
    dns = netcheck.dns_works()
    if dns is False:
        add(NG, "ホームページの名前が引けません（DNS の不具合）。")
    elif dns:
        add(OK, "ホームページの名前も引けています（DNS は正常）。")
    for name, st in states.items():
        if st.get("type") == "wifi" and str(st.get("state", "")).startswith("connected"):
            net = netcheck.signal_of(name, st.get("connection", "")) or {}
            band = netcheck.band(net.get("freq", 0))
            if band == "2.4GHz":
                add(INFO, f"Wi-Fi（{name}）は 2.4GHz でつながっています。ルーターの近くなら 5GHz の方につなぐと、"
                          "光回線の速さを生かせます。")
            elif band:
                add(OK, f"Wi-Fi（{name}）は {band} でつながっています（電波 {net.get('signal')}%）。")
    return {"items": items, "speed": r}


def fiber_report(result, label=""):
    import re
    lines = ["つなぎ窓 光回線の開通チェック" + (f"（{label}）" if label else "")]
    mark = {OK: "○", INFO: "・", WARN: "△", NG: "×"}
    for it in result["items"]:
        lines.append(f"{mark.get(it['level'], '・')} " + re.sub(r"<[^>]+>", "", it["text"]))
    return "\n".join(lines)
