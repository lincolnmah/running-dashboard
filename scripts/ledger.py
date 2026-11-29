"""Training summary and threshold estimates for the dashboard (standard library only).

build_ledger(data_dir, end_date) returns a dict that build_data.py stores as DASH.ledger:
  weeks / blocks / months : per-period frequency, volume and intensity (column store)
  roll                    : 7-day rolling totals for every day (column store)
  thresholds, zones       : LT1/LT2 estimates and Stryd's five power zones
  excluded                : Garmin activities saved as runs that are left out (walks, likely rides)

Intensity uses Stryd's own second-by-second time in power zones (data/stryd/zones.csv), grouped as
below LT1 (zone 1), LT1-LT2 (zones 2-3) and above LT2 (zones 4-5). Garmin's time in HR zones is kept
alongside. Two-week blocks are fixed Monday-to-Sunday pairs anchored on BLOCK_EPOCH, so they don't shift.
"""
import csv
from datetime import date, timedelta
from pathlib import Path

LTHR = 172          # bpm: last 20 min of the 57-min effort at 99% of CP on 9 Aug 2026 (Stryd laps)
KG = 62             # body weight in Stryd
FIT_END = "2026-08-31"   # "fit" CP = last Stryd CP on or before this date (before the hamstring strain)
BLOCK_EPOCH = date(2026, 11, 16)  # a Monday that starts a 2-week block
STRYD_ZONES = [("1", "Easy", .65, .80), ("2", "Moderate", .80, .90), ("3", "Threshold", .90, 1.00),
               ("4", "Interval", 1.00, 1.15), ("5", "Repetition", 1.15, 1.30)]


def _f(v):
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def _rd(p):
    with open(p, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _median(a):
    s = sorted(a); n = len(s)
    return None if not n else (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2)


def _monday(d):
    return d - timedelta(days=d.weekday())


def _block_start(d):
    m = _monday(d)
    return m - timedelta(days=7) if ((m - BLOCK_EPOCH).days // 7) % 2 else m


def _r(v, n=1):
    return None if v is None else round(v, n)


def build_ledger(data_dir, end_date):
    D = Path(data_dir)
    END = date.fromisoformat(end_date)
    # ---- Garmin runs, minus activities that were not runs
    acts = _rd(D / "garmin/garmin_activities.csv")
    runs, excluded = [], []
    for a in acts:
        if a["type"] not in ("running", "track_running"):
            continue
        km, mn, cad = _f(a["km"]), _f(a["min"]), _f(a["cadence"])
        if not km or not mn or date.fromisoformat(a["date"]) > END:
            continue
        pace = mn / km
        why = None
        if pace < 3.75:
            why = "Faster than 3:45/km average (likely a ride)"
        elif cad is not None and cad < 100 and pace > 6.5:
            why = "Walk-like: cadence under 100, slower than 6:30/km"
        if why:
            excluded.append({"date": a["date"], "km": km, "min": mn, "cadence": cad, "reason": why})
            continue
        hz = [(_f(a[f"hrz{i}"]) or 0) for i in range(1, 6)]
        runs.append({"d": date.fromisoformat(a["date"]), "km": km, "h": mn / 60, "min": mn, "hr": _f(a["avg_hr"]),
                     "hz": hz if any(hz) else None, "elev": _f(a["elev_gain"])})
    xt = [a for a in acts if a["type"] in ("indoor_rowing", "strength_training")]
    is_excl = lambda ds, km: any(e["date"] == ds and abs(e["km"] - km) < 0.3 for e in excluded)

    # ---- Stryd runs with RSS and time in power zones
    zmap = {(z["date"], z["km"]): [_f(z[f"z{i}_s"]) for i in range(1, 6)] for z in _rd(D / "stryd/zones.csv")}
    srows = []
    for s in _rd(D / "stryd/runs.csv"):
        km = float(s["km"])
        if is_excl(s["date"], km) or date.fromisoformat(s["date"]) > END:
            continue
        z = zmap.get((s["date"], s["km"]))
        srows.append({"d": date.fromisoformat(s["date"]), "km": km, "rss": _f(s["rss"]), "power": _f(s["power_w"]),
                      "hr": _f(s["hr"]), "moving_s": _f(s["moving_s"]), "z": z if z and all(v is not None for v in z) else None})

    def agg(a, b):
        rr = [r for r in runs if a <= r["d"] <= b]
        ss = [s for s in srows if a <= s["d"] <= b]
        km = sum(r["km"] for r in rr); h = sum(r["h"] for r in rr)
        hw = [(r["hr"], r["h"]) for r in rr if r["hr"]]
        hz = [sum(r["hz"][i] for r in rr if r["hz"]) for i in range(5)]; th = sum(hz)
        pz = [sum(s["z"][i] for s in ss if s["z"]) for i in range(5)]; tp = sum(pz)
        pct = lambda x, t: _r(100 * x / t) if t else None
        return {"runs": len(rr), "days": len({r["d"] for r in rr}), "km": _r(km), "h": _r(h, 2),
                "long": _r(max((r["km"] for r in rr), default=0)),
                "pace_s": round(60 * sum(r["min"] for r in rr) / km) if km else None,
                "hr": round(sum(x * w for x, w in hw) / sum(w for _, w in hw)) if hw else None,
                "rss": round(sum(s["rss"] or 0 for s in ss)) if ss else None,
                "p1": pct(pz[0], tp), "p2": pct(pz[1], tp), "p3": pct(pz[2], tp), "p4": pct(pz[3], tp), "p5": pct(pz[4], tp),
                "below": pct(pz[0], tp), "mid": pct(pz[1] + pz[2], tp), "above": pct(pz[3] + pz[4], tp),
                "hz12": pct(hz[0] + hz[1], th), "hz3": pct(hz[2], th), "hz45": pct(hz[3] + hz[4], th),
                "row": sum(1 for x in xt if a <= date.fromisoformat(x["date"]) <= b and x["type"] == "indoor_rowing"),
                "str": sum(1 for x in xt if a <= date.fromisoformat(x["date"]) <= b and x["type"] == "strength_training")}

    def columns(rows):
        keys = list(rows[0].keys()) if rows else []
        return {k: [r[k] for r in rows] for k in keys}

    first = min(r["d"] for r in runs)
    periods = {"weeks": [], "blocks": [], "months": []}
    w = _monday(first)
    while w <= END:
        e = w + timedelta(days=6)
        periods["weeks"].append({"start": w.isoformat(), "end": min(e, END).isoformat(), "partial": e > END, **agg(w, e)})
        w += timedelta(days=7)
    b = _block_start(first)
    while b <= END:
        e = b + timedelta(days=13)
        periods["blocks"].append({"start": b.isoformat(), "end": min(e, END).isoformat(), "partial": e > END, **agg(b, e)})
        b += timedelta(days=14)
    m = date(first.year, first.month, 1)
    while m <= END:
        nx = date(m.year + (m.month == 12), m.month % 12 + 1, 1); e = nx - timedelta(days=1)
        periods["months"].append({"start": m.isoformat(), "end": min(e, END).isoformat(), "partial": e > END, **agg(m, e)})
        m = nx

    # ---- 7-day rolling totals
    day_km, day_n, day_h, day_z = {}, {}, {}, {}
    for r in runs:
        day_km[r["d"]] = day_km.get(r["d"], 0) + r["km"]; day_n[r["d"]] = day_n.get(r["d"], 0) + 1
        day_h[r["d"]] = day_h.get(r["d"], 0) + r["h"]
    for s in srows:
        if s["z"]:
            z = day_z.setdefault(s["d"], [0, 0, 0])
            z[0] += s["z"][0]; z[1] += s["z"][1] + s["z"][2]; z[2] += s["z"][3] + s["z"][4]
    roll = []
    d = first + timedelta(days=6)
    while d <= END:
        win = [d - timedelta(days=i) for i in range(7)]
        z = [sum(day_z.get(x, [0, 0, 0])[i] for x in win) for i in range(3)]; tz = sum(z)
        roll.append({"date": d.isoformat(), "km": _r(sum(day_km.get(x, 0) for x in win)), "runs": sum(day_n.get(x, 0) for x in win),
                     "h": _r(sum(day_h.get(x, 0) for x in win), 2),
                     "below": _r(100 * z[0] / tz) if tz else None, "mid": _r(100 * z[1] / tz) if tz else None,
                     "above": _r(100 * z[2] / tz) if tz else None})
        d += timedelta(days=1)

    # ---- thresholds and zones
    cp = sorted(_rd(D / "stryd/cp_history.csv"), key=lambda c: c["date"])
    cp_at = lambda ds: next((float(c["cp_w"]) for c in reversed(cp) if c["date"] <= ds), float(cp[0]["cp_w"]))
    cp_now = round(float(cp[-1]["cp_w"])); cp_fit = round(cp_at(FIT_END))
    # HR-power slope from steady Jan-Apr 2026 runs (25-200 min, above 60% of CP)
    pts = [(s["power"], s["hr"]) for s in srows if date(2026, 1, 1) <= s["d"] <= date(2026, 4, 30) and s["hr"] and s["power"]
           and s["moving_s"] and 1500 <= s["moving_s"] <= 12000 and s["power"] / cp_at(s["d"].isoformat()) > 0.6]
    mx = sum(p for p, _ in pts) / len(pts); my = sum(h for _, h in pts) / len(pts)
    slope = sum((p - mx) * (h - my) for p, h in pts) / sum((p - mx) ** 2 for p, _ in pts)
    icpt = my - slope * mx
    # how far heart rate sits from that Jan-Apr line at the same power, over the last 30 days
    recent = [s["hr"] - (icpt + slope * s["power"]) for s in srows if s["d"] > END - timedelta(days=30)
              and s["hr"] and s["power"] and s["moving_s"] and s["moving_s"] >= 1200]
    hr_offset = round(_median(recent)) if len(recent) >= 3 else None
    # running effectiveness on flat runs since Jun 2025 (Garmin elevation under 8 m/km, 20+ min)
    gby = {}
    for r in runs:
        gby.setdefault(r["d"], []).append(r)
    re_vals = []
    for s in srows:
        if s["d"] < date(2025, 6, 1) or not s["power"] or s["power"] <= 120 or not s["moving_s"] or s["moving_s"] < 1200:
            continue
        g = [r for r in gby.get(s["d"], []) if abs(r["km"] - s["km"]) <= max(0.05 * s["km"], 0.2)]
        if g and g[0]["elev"] is not None and g[0]["elev"] / s["km"] < 8:
            re_vals.append(s["km"] * 1000 / s["moving_s"] / (s["power"] / KG))
    RE = _median(re_vals)
    pace = lambda wv: (lambda sec: f"{sec // 60}:{sec % 60:02d}")(int(round(1000 / (RE * wv / KG))))
    hr_at = lambda wv: int(round(LTHR + slope * (wv - cp_fit)))
    zones = []
    for z, name, lo, hi in STRYD_ZONES:
        zones.append({"zone": z, "name": name, "band": "Below LT1" if z == "1" else ("LT1 to LT2" if z in "23" else "Above LT2"),
                      "pct": f"{round(lo * 100)}–{round(hi * 100)}%",
                      "w_now": f"{round(lo * cp_now)}–{round(hi * cp_now)}", "w_fit": f"{round(lo * cp_fit)}–{round(hi * cp_fit)}",
                      "hr_fit": f"{hr_at(lo * cp_fit)}–{hr_at(hi * cp_fit)}" if hi <= 1.0 else (f"{LTHR}+" if z == "4" else "–"),
                      "pace_now": f"{pace(lo * cp_now)}–{pace(hi * cp_now)}"})
    thresholds = {"cp_now": cp_now, "cp_now_date": cp[-1]["date"], "cp_fit": cp_fit, "lthr": LTHR, "lt1_hr": hr_at(0.8 * cp_fit),
                  "lt2_pace_now": pace(cp_now), "lt2_pace_fit": pace(cp_fit), "lt1_pace_now": pace(0.8 * cp_now), "lt1_pace_fit": pace(0.8 * cp_fit),
                  "lt1_w_now": round(0.8 * cp_now), "lt1_w_fit": round(0.8 * cp_fit), "slope": round(slope, 3), "re": round(RE, 3), "kg": KG,
                  "hr_offset_30d": hr_offset, "hr_offset_runs": len(recent)}
    return {"end": END.isoformat(), **{k: columns(v) for k, v in periods.items()}, "roll": columns(roll),
            "thresholds": thresholds, "zones": zones, "excluded": excluded}


if __name__ == "__main__":
    import json, sys
    L = build_ledger(Path(__file__).resolve().parent.parent / "data", sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat())
    print(json.dumps(L["thresholds"], indent=1)); print(L["zones"])
    print({k: len(L[k]["start"]) for k in ("weeks", "blocks", "months")}, len(L["roll"]["date"]), len(L["excluded"]))
    i = -1; print({k: v[i] for k, v in L["weeks"].items()}); print({k: v[i] for k, v in L["blocks"].items()})
