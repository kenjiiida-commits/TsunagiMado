"""月ごとのまとめ：回線の記録・止まった記録・勝手に切れた記録を、ひと月分 1 枚にまとめる。
回線会社（プロバイダー）に相談するときの資料にも使えるようにする。"""

import datetime as dt
import html
import statistics

NIGHT = range(19, 24)       # 混みやすい夜
DAY = range(6, 18)          # 昼（くらべる相手）
CAUSE = {"line": "回線側", "home": "家の中", "nolink": "つながっていない"}


def months_available(recs, outs):
    ms = {(r["_t"].year, r["_t"].month) for r in recs} | {(o["_s"].year, o["_s"].month) for o in outs}
    today = dt.date.today()
    ms.add((today.year, today.month))
    return sorted(ms, reverse=True)


def _in_month(t, ym):
    return (t.year, t.month) == ym


def _med(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def _fmt(v, unit, nd=0):
    return "—" if v is None else f"{v:.{nd}f} {unit}"


def build(ym, recs, outs, drops):
    """ひと月分の数字。recs/outs/drops はそれぞれ全部渡してよい（ここで絞る）。"""
    recs = [r for r in recs if _in_month(r["_t"], ym)]
    outs = [o for o in outs if _in_month(o["_s"], ym)]
    drops = [d for d in drops if _in_month(d["time"].astimezone(), ym)]
    labels = []
    for r in recs:
        if r.get("label") not in labels:
            labels.append(r.get("label"))
    per_label = []
    for lb in labels:
        mine = [r for r in recs if r.get("label") == lb]
        night = [r for r in mine if r["_t"].hour in NIGHT]
        day = [r for r in mine if r["_t"].hour in DAY]
        downs = [r.get("down") for r in mine]
        slow_line = [r for r in mine if r.get("slow") == "line"]
        failed = [r for r in mine if r.get("ping") is None]
        per_label.append({
            "label": lb or "（名前なし）", "count": len(mine),
            "first": min(r["_t"] for r in mine), "last": max(r["_t"] for r in mine),
            "ping_day": _med(r.get("ping") for r in day), "ping_night": _med(r.get("ping") for r in night),
            "down_day": _med(r.get("down") for r in day), "down_night": _med(r.get("down") for r in night),
            "down_med": _med(downs), "down_min": min([d for d in downs if d is not None], default=None),
            "slow_line": len(slow_line), "slow_line_hours": sorted({r["_t"].hour for r in slow_line}),
            "failed": len(failed),
            "ipv6": sum(1 for r in mine if r.get("ping6") is not None), "router": _med(r.get("ping_router") for r in mine),
        })
    return {"ym": ym, "labels": per_label, "outages": outs, "drops": drops,
            "out_minutes": sum(o["minutes"] for o in outs),
            "out_line": sum(1 for o in outs if o.get("cause") == "line"),
            "out_home": sum(1 for o in outs if o.get("cause") in ("home", "nolink"))}


def findings(m):
    """気づいたこと [(level, text)]"""
    out = []
    for p in m["labels"]:
        if p["ping_day"] and p["ping_night"] and p["ping_night"] >= 2 * p["ping_day"] and p["ping_night"] >= 60:
            out.append(("warn", f"「{p['label']}」は夜（19〜23時）の応答が昼の約 {p['ping_night'] / p['ping_day']:.1f} 倍"
                                f"（昼 {p['ping_day']:.0f} ms → 夜 {p['ping_night']:.0f} ms）。夜に混み合う回線です。"))
        if p["down_day"] and p["down_night"] and p["down_night"] <= p["down_day"] * 0.5:
            out.append(("warn", f"「{p['label']}」は夜の下りの速さが昼の半分以下"
                                f"（昼 {p['down_day']:.0f} Mbps → 夜 {p['down_night']:.0f} Mbps）。"))
        if p["slow_line"]:
            out.append(("warn", f"「{p['label']}」は回線が極端に遅かった（5 Mbps 未満）ことが {p['slow_line']} 回ありました"
                                "（" + "、".join(f"{h}時台" for h in p["slow_line_hours"]) + "）。"))
        if p["failed"]:
            out.append(("warn", f"「{p['label']}」は記録のときにインターネットに届かなかったことが {p['failed']} 回ありました。"))
    if m["outages"]:
        out.append(("warn", f"インターネットが止まったのは {len(m['outages'])} 回、合計 {m['out_minutes']} 分"
                            f"（回線側 {m['out_line']} 回・家の中 {m['out_home']} 回）。"))
        if m["out_line"] >= 3:
            out.append(("info", "回線側で何度も止まっています。下の「止まった記録」を見せて、回線会社に相談する価値があります。"))
        if m["out_home"] >= 3:
            out.append(("info", "家の中（ルーター・Wi-Fi・ケーブル）で何度も止まっています。ルーターの再起動・置き場所・"
                                "LAN ケーブルを確かめてみてください。"))
    if len(m["drops"]) >= 5:
        out.append(("info", f"Wi-Fi が勝手に切れたのは {len(m['drops'])} 回。つなぎ窓の「省電力をやめる」などの対策を試してみてください。"))
    if not out and (m["labels"] or m["outages"]):
        out.append(("ok", "この月は、目立った問題はありませんでした。"))
    return out


WEEK = "月火水木金土日"


def _day(t):
    return f"{t.month}/{t.day}（{WEEK[t.weekday()]}）"


def _table(rows, head):
    th = "".join(f"<th style='background:#f3f3f3'>{html.escape(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table border='1' cellspacing='0' cellpadding='5' style='border-color:#bbb'><tr>{th}</tr>{tr}</table>"


def to_html(m, full=True):
    """画面用（full=False）と、保存・印刷用（full=True）の HTML。"""
    y, mo = m["ym"]
    icon = {"ok": "✔", "info": "ℹ", "warn": "⚠"}
    parts = [f"<h1>つなぎ窓 回線の月まとめ　{y}年{mo}月</h1>"]
    fs = findings(m)
    if fs:
        parts.append("<h2>気づいたこと</h2><ul>" + "".join(f"<li>{icon.get(l, '・')} {t}</li>" for l, t in fs) + "</ul>")
    if m["labels"]:
        rows = []
        for p in m["labels"]:
            rows.append([html.escape(p["label"]), f"{p['count']} 回",
                         f"{p['first'].strftime('%m/%d')}〜{p['last'].strftime('%m/%d')}",
                         _fmt(p["ping_day"], "ms"), _fmt(p["ping_night"], "ms"),
                         _fmt(p["down_day"], "Mbps"), _fmt(p["down_night"], "Mbps"),
                         _fmt(p["down_min"], "Mbps", 1), "あり" if p["ipv6"] else "なし"])
        parts.append("<h2>回線の記録（中央値）</h2>" + _table(
            rows, ["回線", "記録", "期間", "応答・昼", "応答・夜", "下り・昼", "下り・夜", "下り・最低", "IPv6"]))
        parts.append("<p class='small'>昼＝6〜18時、夜＝19〜23時。中央値は、たまたま速い・遅い記録に左右されにくい「まん中の値」です。</p>")
    else:
        parts.append("<p>この月の回線の記録はありません（「📈 回線の記録」で自動記録を始めると、ここに出ます）。</p>")
    if m["outages"]:
        rows = [[_day(o["_s"]) + o["_s"].strftime(" %H:%M"), o["_e"].strftime("%H:%M"), f"{o['minutes']} 分",
                 CAUSE.get(o.get("cause"), "不明")] for o in m["outages"]]
        parts.append(f"<h2>止まった記録（{len(m['outages'])} 回・合計 {m['out_minutes']} 分）</h2>"
                     + _table(rows, ["止まった", "戻った", "長さ", "原因の見立て"]))
    else:
        parts.append("<h2>止まった記録</h2><p>この月は止まった記録はありません"
                     "（「🔔 見張り」をつけていない間のことは分かりません）。</p>")
    if m["drops"]:
        parts.append(f"<h2>Wi-Fi が勝手に切れた記録</h2><p>{len(m['drops'])} 回</p>")
    if full:
        parts.append("<p class='small'>回線会社に相談するときは、このページを見せるか印刷して渡すと、"
                     "いつ・どれくらい遅い／止まったかが伝わりやすくなります。<br>"
                     f"作成：つなぎ窓　{dt.datetime.now().strftime('%Y-%m-%d %H:%M')}</p>")
        style = ("body{font-family:'Noto Sans CJK JP',sans-serif;margin:2em;color:#222} h1{font-size:20pt}"
                 " h2{font-size:14pt;border-bottom:2px solid #e95420;margin-top:1.4em} table{border-collapse:collapse}"
                 " th,td{border:1px solid #bbb;padding:4px 8px;font-size:10.5pt} th{background:#f3f3f3}"
                 " .small{font-size:9pt;color:#666} li{margin:4px 0}")
        return (f"<!DOCTYPE html><html lang='ja'><head><meta charset='utf-8'><title>回線の月まとめ {y}-{mo:02d}</title>"
                f"<style>{style}</style></head><body>" + "".join(parts) + "</body></html>")
    return "".join(parts)


def to_text(m):
    import re
    y, mo = m["ym"]
    lines = [f"つなぎ窓 回線の月まとめ {y}年{mo}月", ""]
    for lv, t in findings(m):
        lines.append("・" + re.sub(r"<[^>]+>", "", t))
    for p in m["labels"]:
        lines.append(f"\n[{p['label']}] 記録 {p['count']} 回 / 応答 昼 {_fmt(p['ping_day'], 'ms')}・夜 {_fmt(p['ping_night'], 'ms')}"
                     f" / 下り 昼 {_fmt(p['down_day'], 'Mbps')}・夜 {_fmt(p['down_night'], 'Mbps')}")
    if m["outages"]:
        lines.append(f"\n止まった記録（{len(m['outages'])} 回・合計 {m['out_minutes']} 分）")
        for o in m["outages"]:
            lines.append(f"  {o['_s'].strftime('%m/%d %H:%M')}〜{o['_e'].strftime('%H:%M')} {o['minutes']}分 "
                         f"（{CAUSE.get(o.get('cause'), '不明')}）")
    return "\n".join(lines)
