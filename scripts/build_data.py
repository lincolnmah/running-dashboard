"""Combine Stryd + Garmin CSVs into site/data.js for the dashboard."""
import csv, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
num = lambda v: (None if v in ("", None) else (float(v) if "." in v else int(v)))
rd = lambda p: list(csv.DictReader(open(D / p, encoding="utf-8")))

def cols(rows, keys, conv=num):
    return {k: [conv(r[k]) if k != "date" and k not in ("type","name","start","mode","note","brand","default","bed","wake") else r[k] for r in rows] for k in keys}

out = {}
runs = rd("stryd/runs.csv")
out["stryd_runs"] = cols(runs, ["date","km","moving_s","power_w","rss","lower_body_stress","hr"])
out["cp"] = cols(rd("stryd/cp_history.csv"), ["date","cp_w","mode"])
out["races"] = rd("stryd/races.csv")
# running-form measures per run (Stryd), from 14 Feb 2025 (earlier runs used a different calibration)
form = rd("stryd/form.csv")
for r in form:  # vertical ratio, %: vertical oscillation as a share of stride length
    r["vr"] = f"{float(r['osc_cm']) / float(r['stride_m']):.2f}" if r["osc_cm"] and r["stride_m"] else ""
out["form"] = cols(form, ["date","km","lss","osc_cm","stride_m","gct_ms","ilr","cadence","vr"])
daily = rd("garmin/garmin_daily.csv")
out["g_daily"] = cols(daily, ["date","steps","rhr","bb_min","bb_max","stress_avg","kcal","int_mod","int_vig","resp","utc_offset_h"])
sl = rd("garmin/garmin_sleep.csv")
out["g_sleep"] = cols(sl, ["date","sleep_h","deep_h","light_h","rem_h","awake_min"])
acts = rd("garmin/garmin_activities.csv")
out["g_acts"] = cols(acts, ["date","type","km","min","avg_hr","avg_power","load","aerobic_te","kcal"])
out["generated"] = __import__("datetime").date.today().isoformat()
asof = D / "stryd" / "as_of.txt"
out["stryd_asof"] = asof.read_text().strip() if asof.exists() else max(out["stryd_runs"]["date"])
out["garmin_asof"] = max(out["g_daily"]["date"])
# training summary (weeks, 2-week blocks, months, 7-day rolling) and threshold/zone estimates
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ledger import build_ledger
out["ledger"] = build_ledger(D, max(out["stryd_asof"], out["garmin_asof"]))
js = "window.DASH = " + json.dumps(out, separators=(",", ":")) + ";\n"
(ROOT / "docs" / "data.js").write_text(js)
# cache-bust: point index.html at data.js?v=<hash of the data>
import hashlib, re
h = hashlib.sha1(js.encode()).hexdigest()[:10]
idx = ROOT / "docs" / "index.html"
idx.write_text(re.sub(r'<script src="data\.js(\?v=[0-9a-f]+)?"></script>', f'<script src="data.js?v={h}"></script>', idx.read_text()))
print(len(js)//1024, "KB", {k: (len(v["date"]) if isinstance(v, dict) and "date" in v else len(v) if isinstance(v,list) else '') for k, v in out.items()})
