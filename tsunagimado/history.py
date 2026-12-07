"""切れた記録と、つなぎ窓でした対策・速さの記録。

 - 切れた記録：Ubuntu の記録（journalctl）から、何日分かの「勝手に切れた」できごとを集める
   （Ubuntu は記録をディスクに残すので、つなぎ窓を常に動かしておく必要はありません）
 - 対策と速さ：~/.local/share/tsunagimado/history.json に残す
"""

import datetime as dt
import json
import os
import re

from .detect import _run

HISTORY_FILE = os.path.join(os.path.expanduser("~"), ".local", "share", "tsunagimado", "history.json")

ACTION_TEXT = {
    "powersave_off": "省電力を切った",
    "powersave_revert": "省電力を元に戻した",
    "realtek_fix": "Realtek 向けの対策をした",
    "realtek_revert": "Realtek 向けの対策をやめた",
    "dns_change": "DNS を変えた",
    "dns_revert": "DNS を元に戻した",
    "install": "ドライバーを入れた",
}


def _load():
    try:
        with open(HISTORY_FILE, encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        pass
    return {}


def _save(data):
    os.makedirs(os.path.dirname(HISTORY_FILE), exist_ok=True)
    tmp = HISTORY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, HISTORY_FILE)


def now_text():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def add_action(action, detail=""):
    try:
        data = _load()
        data.setdefault("actions", []).append({"time": now_text(), "action": action, "detail": detail})
        data["actions"] = data["actions"][-200:]
        _save(data)
    except OSError:
        pass


def add_speed(result):
    try:
        data = _load()
        data.setdefault("speeds", []).append(dict(result, time=now_text()))
        data["speeds"] = data["speeds"][-100:]
        _save(data)
    except OSError:
        pass


def actions():
    return _load().get("actions", [])


def speeds():
    return _load().get("speeds", [])


def parse_time(text):
    try:
        return dt.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def drop_events(days=14):
    """[{"time": datetime, "iface", "reason"}]（古い順）と、記録が読めたかどうか。"""
    from .netcheck import is_unexpected_drop
    out = _run(["journalctl", "-u", "NetworkManager", "--since", f"-{days}d", "-q", "--no-pager",
                "-o", "short-iso", "--grep", "state change: activated"], timeout=40)
    readable = bool(out.strip()) or bool(_run(["journalctl", "-u", "NetworkManager", "-n", "1", "-q",
                                               "--no-pager"]).strip())
    events = []
    for line in out.splitlines():
        hit = is_unexpected_drop(line)
        if not hit:
            continue
        stamp = line.split(" ", 1)[0]
        t = parse_time(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", stamp)) or parse_time(stamp)
        if t:
            events.append({"time": t, "iface": hit[0], "reason": hit[1]})
    return events, readable


def per_day(events, days=14, today=None):
    """[(日付, {iface: 回数})]（古い日から）"""
    today = today or dt.date.today()
    table = [(today - dt.timedelta(days=i), {}) for i in range(days - 1, -1, -1)]
    index = {d: counts for d, counts in table}
    for e in events:
        d = e["time"].astimezone().date()
        if d in index:
            index[d][e["iface"]] = index[d].get(e["iface"], 0) + 1
    return table
