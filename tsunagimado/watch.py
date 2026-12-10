"""見張り：インターネットが止まったら知らせて、止まっていた時間を記録する。

 - Ubuntu の「ユーザー用タイマー」で、数分ごとに `tsunagimado --watch` を動かす（画面なし）
 - 確かめるのは ping 数回だけ（通信量はほぼゼロ）
 - 2回続けてつながらなかったら「止まった」とみなして通知する（一瞬の途切れでは騒がない）
 - 戻ったら「○分止まっていました」と通知し、止まった記録（history.json の "outages"）に残す
"""

import datetime as dt
import json
import os
import shutil
import subprocess

from . import history

UNIT_DIR = os.path.join(os.path.expanduser("~"), ".config", "systemd", "user")
SERVICE = "tsunagimado-watch.service"
TIMER = "tsunagimado-watch.timer"
STATE_FILE = os.path.join(os.path.dirname(history.HISTORY_FILE), "watch_state.json")

INTERVALS = {"1min": ("1分ごと", "1min"), "2min": ("2分ごと", "2min"), "5min": ("5分ごと", "5min")}
FAILS_TO_ALERT = 2
TARGETS = ["1.1.1.1", "8.8.8.8", "9.9.9.9"]

CAUSE_TEXT = {
    "nolink": "パソコンがどこにもつながっていません（LAN ケーブルや Wi-Fi が切れています）",
    "home": "ルーターにも届きません。家の中（ルーター・Wi-Fi・ケーブル）の問題です",
    "line": "ルーターまでは届いていますが、その先の回線につながりません。回線側の問題です",
}


# ------------------------------------------------------------------ 設定・タイマー
def settings():
    s = {"interval": "2min", "notify": True}
    s.update(history._load().get("watch_settings", {}))
    if s["interval"] not in INTERVALS:
        s["interval"] = "2min"
    return s


def save_settings(**kw):
    data = history._load()
    s = settings()
    s.update(kw)
    data["watch_settings"] = s
    history._save(data)


def _systemctl(*args):
    try:
        r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=20)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def enable(interval):
    exe = shutil.which("tsunagimado")
    if not exe:
        return False, "tsunagimado のコマンドが見つかりません（DEB で入れたつなぎ窓で使えます）。"
    os.makedirs(UNIT_DIR, exist_ok=True)
    with open(os.path.join(UNIT_DIR, SERVICE), "w", encoding="utf-8") as f:
        f.write("[Unit]\nDescription=TsunagiMado: watch the internet connection\n\n"
                f"[Service]\nType=oneshot\nExecStart={exe} --watch\nNice=10\n")
    with open(os.path.join(UNIT_DIR, TIMER), "w", encoding="utf-8") as f:
        f.write("[Unit]\nDescription=TsunagiMado: watch the internet connection periodically\n\n"
                f"[Timer]\nOnBootSec=2min\nOnUnitActiveSec={INTERVALS[interval][1]}\nAccuracySec=15s\n\n"
                "[Install]\nWantedBy=timers.target\n")
    ok, out = _systemctl("daemon-reload")
    if ok:
        ok, out = _systemctl("enable", "--now", TIMER)
        _systemctl("restart", TIMER)
    save_settings(interval=interval)
    return ok, out


def disable():
    return _systemctl("disable", "--now", TIMER)


def is_enabled():
    return _systemctl("is-active", TIMER)[1].strip() == "active"


# ------------------------------------------------------------------ 状態
def _load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"state": "up", "fails": 0}


def _save_state(st):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)


def _ping(host):
    try:
        return subprocess.run(["ping", "-c", "1", "-W", "2", host], capture_output=True,
                              timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def check():
    """いまの状態。('up', None) か ('down', 原因)"""
    from . import speed
    gw = speed.gateway()
    if not gw:
        return "down", "nolink"
    for host in TARGETS:
        if _ping(host):
            return "up", None
    return "down", "home" if not _ping(gw) else "line"


def notify(title, body):
    if not settings().get("notify", True) or not shutil.which("notify-send"):
        return
    try:
        subprocess.run(["notify-send", "-a", "つなぎ窓", "-i", "tsunagimado", "-u", "critical"
                        if "止まって" in title else "normal", title, body], timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _minutes(a, b):
    return max(0, round((b - a).total_seconds() / 60))


def run_once(now=None, result=None):
    """タイマーから呼ばれる（画面なし）。now/result はテスト用。"""
    now = now or dt.datetime.now().astimezone()
    state, cause = result or check()
    st = _load_state()
    if state == "down":
        st["fails"] = st.get("fails", 0) + 1
        if st["fails"] == 1:
            st["first_fail"] = now.isoformat(timespec="seconds")
        st["cause"] = cause
        if st["fails"] == FAILS_TO_ALERT and st.get("state") != "down":
            st["state"] = "down"
            st["since"] = st.get("first_fail", now.isoformat(timespec="seconds"))
            notify("インターネットが止まっています", CAUSE_TEXT.get(cause, ""))
    else:
        if st.get("state") == "down":
            start = history.parse_time(st.get("since")) or now
            minutes = _minutes(start, now)
            add_outage(start, now, st.get("cause"))
            notify("インターネットが戻りました", f"{minutes} 分ほど止まっていました（{start.strftime('%H:%M')}〜{now.strftime('%H:%M')}）。")
        st = {"state": "up", "fails": 0, "last_ok": now.isoformat(timespec="seconds")}
    _save_state(st)
    return 0


def add_outage(start, end, cause):
    data = history._load()
    out = data.setdefault("outages", [])
    out.append({"start": start.isoformat(timespec="seconds"), "end": end.isoformat(timespec="seconds"),
                "minutes": _minutes(start, end), "cause": cause or ""})
    data["outages"] = out[-1000:]
    history._save(data)


def outages():
    result = []
    for o in history._load().get("outages", []):
        s, e = history.parse_time(o.get("start")), history.parse_time(o.get("end"))
        if s and e:
            result.append(dict(o, _s=s.astimezone(), _e=e.astimezone()))
    return result


def current_state():
    return _load_state()
