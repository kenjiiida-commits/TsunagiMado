"""回線の自動記録。

 - Ubuntu の「ユーザー用タイマー」（systemd --user）で、決まった間隔ごとに
   `tsunagimado --record` を動かして測る（画面は出さない。管理者の権限は使わない）
 - 測るもの：ルーターまで・インターネットまで（IPv4 / IPv6）の応答、下りの速さ（最大 約10MB、しない設定も可）
 - 記録は ~/.local/share/tsunagimado/history.json の "records" に残す
 - 「回線の名前」（例：ソフトバンクエアー）を付けて記録するので、回線を替えたあとに比べられる
"""

import datetime as dt
import os
import shutil
import subprocess

from . import history

UNIT_DIR = os.path.join(os.path.expanduser("~"), ".config", "systemd", "user")
SERVICE = "tsunagimado-record.service"
TIMER = "tsunagimado-record.timer"

INTERVALS = {          # 表示名: OnCalendar
    "15min": ("15分ごと", "*:0/15"),
    "30min": ("30分ごと", "*:0/30"),
    "1h": ("1時間ごと", "hourly"),
    "3h": ("3時間ごと", "*-*-* 0/3:00:00"),
}
DEFAULT_SETTINGS = {"label": "いまの回線", "speed": True, "interval": "1h"}
SPEED_BYTES = 10_000_000   # 1回の速さの測定で使う最大の通信量
SPEED_SECONDS = 4.0
KEEP_DAYS = 400
SLOW_MBPS = 5.0     # これより遅いときは、別の相手で測り直す


# ------------------------------------------------------------------ 設定
def settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(history._load().get("record_settings", {}))
    if s.get("interval") not in INTERVALS:
        s["interval"] = "1h"
    return s


def save_settings(**kw):
    data = history._load()
    s = dict(DEFAULT_SETTINGS)
    s.update(data.get("record_settings", {}))
    s.update(kw)
    data["record_settings"] = s
    history._save(data)


# ------------------------------------------------------------------ タイマー
def _systemctl(*args):
    try:
        r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=20)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def exec_command():
    exe = shutil.which("tsunagimado")
    if exe:
        return f"{exe} --record"
    return None


def enable(interval):
    """タイマーを作って動かす。(成功, メッセージ)"""
    cmd = exec_command()
    if not cmd:
        return False, "tsunagimado のコマンドが見つかりません（DEB で入れたつなぎ窓で使えます）。"
    os.makedirs(UNIT_DIR, exist_ok=True)
    with open(os.path.join(UNIT_DIR, SERVICE), "w", encoding="utf-8") as f:
        f.write("[Unit]\nDescription=TsunagiMado: record internet speed and response time\n"
                "After=network-online.target\n\n"
                f"[Service]\nType=oneshot\nExecStart={cmd}\nNice=10\n")
    with open(os.path.join(UNIT_DIR, TIMER), "w", encoding="utf-8") as f:
        f.write("[Unit]\nDescription=TsunagiMado: record internet speed periodically\n\n"
                f"[Timer]\nOnCalendar={INTERVALS[interval][1]}\nRandomizedDelaySec=60\n"
                "Persistent=false\n\n[Install]\nWantedBy=timers.target\n")
    ok, out = _systemctl("daemon-reload")
    if ok:
        ok, out = _systemctl("enable", "--now", TIMER)
        _systemctl("restart", TIMER)
    save_settings(interval=interval, enabled=ok)
    return ok, out


def disable():
    ok, out = _systemctl("disable", "--now", TIMER)
    save_settings(enabled=False)
    return ok, out


def is_enabled():
    ok, out = _systemctl("is-active", TIMER)
    return out.strip() == "active"


def next_run():
    ok, out = _systemctl("show", TIMER, "-p", "NextElapseUSecRealtime", "--value")
    out = out.strip()
    return out if ok and out and out != "n/a" else ""


# ------------------------------------------------------------------ 1回測る
def measure(with_speed=True):
    from . import netcheck, speed
    rec = {"time": history.now_text()}
    dev = netcheck.default_route_device()
    rec["iface"] = dev or ""
    if dev:
        st = netcheck.device_states().get(dev, {}) if netcheck.nm_available() else {}
        rec["kind"] = st.get("type", "")
        rec["conn"] = "" if st.get("connection") in (None, "--") else st.get("connection", "")
    gw = speed.gateway()
    rec["ping_router"] = speed.ping_ms(gw, count=5) if gw else None
    rec["ping"], rec["ping_host"], _ = speed.ping_internet()
    rec["ping6"], _ = speed.ping_internet6()
    rec["down"] = None
    if with_speed and rec["ping"] is not None:
        first = _down(speed, speed.mirror_url())
        rec["down"] = first
        if first is not None and first < SLOW_MBPS:
            # 極端に遅いときは、別の相手でもう一度測って、回線のせいか相手のせいかを見分ける
            alt = _down(speed, speed.alternate_mirror_url())
            rec["down_first"] = first
            rec["down_alt"] = alt
            if alt is not None and alt >= max(3 * first, SLOW_MBPS):
                rec["down"] = alt
                rec["slow"] = "server"   # 相手のサーバーが遅かった
            else:
                rec["slow"] = "line"     # どちらも遅い＝回線が遅かった
    rec["online"] = rec["ping"] is not None or rec["ping6"] is not None
    return rec


def _down(speed, url):
    try:
        mbps, _bytes = speed._download(url, lambda *a: None, lambda: False,
                                       time_limit=SPEED_SECONDS, byte_limit=SPEED_BYTES)
        return round(mbps, 1)
    except Exception:
        return None


def add_record(rec, label=None, source="auto"):
    data = history._load()
    rec = dict(rec, label=label or settings()["label"], source=source)
    records = data.setdefault("records", [])
    records.append(rec)
    limit = dt.datetime.now().astimezone() - dt.timedelta(days=KEEP_DAYS)
    data["records"] = [r for r in records
                       if (history.parse_time(r.get("time")) or limit) >= limit][-20000:]
    history._save(data)


def run_once():
    """タイマーから呼ばれる（画面なし）。"""
    s = settings()
    try:
        rec = measure(with_speed=s.get("speed", True))
        add_record(rec, s["label"])
    except Exception as e:  # 記録できなくても、タイマーは止めない
        print(f"tsunagimado --record: {e}")
        return 1
    return 0


# ------------------------------------------------------------------ まとめる
def records(days=None):
    out = []
    since = dt.datetime.now().astimezone() - dt.timedelta(days=days) if days else None
    for r in history._load().get("records", []):
        t = history.parse_time(r.get("time"))
        if not t or (since and t < since):
            continue
        out.append(dict(r, _t=t.astimezone()))
    return out


def labels_of(recs):
    seen = []
    for r in recs:
        if r.get("label") not in seen:
            seen.append(r.get("label"))
    return seen


def _avg(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def by_hour(recs, key="ping"):
    """{label: [24 時間帯ごとの平均 or None]}"""
    result = {}
    for label in labels_of(recs):
        buckets = [[] for _ in range(24)]
        for r in recs:
            if r.get("label") == label and r.get(key) is not None:
                buckets[r["_t"].hour].append(r[key])
        result[label] = [_avg(b) for b in buckets]
    return result


def by_day(recs, days=30, key="ping", today=None):
    """[(日付, {label: 平均})]"""
    today = today or dt.date.today()
    table = [(today - dt.timedelta(days=i), {}) for i in range(days - 1, -1, -1)]
    index = {d: v for d, v in table}
    tmp = {}
    for r in recs:
        if r.get(key) is None:
            continue
        d = r["_t"].date()
        if d in index:
            tmp.setdefault((d, r.get("label")), []).append(r[key])
    for (d, label), vals in tmp.items():
        index[d][label] = _avg(vals)
    return table


def summary(recs):
    """やさしい言葉のまとめ（行のリスト）。"""
    lines = []
    if not recs:
        return lines
    hours = by_hour(recs, "ping")
    for label, vals in hours.items():
        pairs = [(h, v) for h, v in enumerate(vals) if v is not None]
        n = sum(1 for r in recs if r.get("label") == label)
        if len(pairs) < 2:
            lines.append(f"「{label}」：記録 {n} 回。まだ時間帯ごとに比べるには記録が足りません。")
            continue
        worst = max(pairs, key=lambda p: p[1])
        best = min(pairs, key=lambda p: p[1])
        downs = [r["down"] for r in recs if r.get("label") == label and r.get("down") is not None]
        text = (f"「{label}」：記録 {n} 回。応答がいちばん遅い時間帯は <b>{worst[0]}時台（平均 {worst[1]:.0f} ms）</b>、"
                f"いちばん速いのは <b>{best[0]}時台（平均 {best[1]:.0f} ms）</b>。")
        if downs:
            text += f"下りの速さは平均 {sum(downs) / len(downs):.0f} Mbps。"
        if worst[1] >= 2.5 * max(best[1], 1) and worst[1] >= 80:
            text += "時間帯によって大きく遅くなっています。混み合う時間帯がある回線のようです。"
        mine = [r for r in recs if r.get("label") == label]
        line_slow = [r for r in mine if r.get("slow") == "line"]
        server_slow = [r for r in mine if r.get("slow") == "server"]
        if line_slow or server_slow:
            text += (f"下りが極端に遅かったのは {len(line_slow) + len(server_slow)} 回"
                     f"（回線が遅かった {len(line_slow)} 回、測る相手のサーバーが遅かった {len(server_slow)} 回）。")
            if line_slow:
                hours = sorted({r['_t'].hour for r in line_slow})
                text += "回線が遅かった時間帯：" + "、".join(f"{h}時台" for h in hours) + "。"
        lines.append(text)
    labels = list(hours)
    if len(labels) >= 2:
        a, b = labels[-2], labels[-1]
        night = [h for h in (19, 20, 21, 22)]
        va = _avg([hours[a][h] for h in night])
        vb = _avg([hours[b][h] for h in night])
        if va and vb:
            better = b if vb < va else a
            lines.append(f"夜（19〜22時）の応答の平均：「{a}」{va:.0f} ms ／「{b}」{vb:.0f} ms。"
                         f"<b>「{better}」の方が {abs(va - vb):.0f} ms 速く</b>なっています。")
    return lines


def to_csv(path, recs):
    import csv
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["日時", "回線の名前", "接続", "ルーターまで(ms)", "インターネットまで IPv4(ms)",
                    "インターネットまで IPv6(ms)", "下り(Mbps)", "記録のしかた", "下り・いつもの相手(Mbps)", "下り・別の相手(Mbps)", "メモ"])
        for r in recs:
            w.writerow([r["_t"].strftime("%Y-%m-%d %H:%M"), r.get("label", ""),
                        r.get("conn") or r.get("iface", ""), r.get("ping_router"), r.get("ping"),
                        r.get("ping6"), r.get("down"), "自動" if r.get("source") == "auto" else "手動",
                        r.get("down_first", ""), r.get("down_alt", ""),
                        {"line": "回線が遅かった", "server": "測る相手のサーバーが遅かった"}.get(r.get("slow"), "")])
