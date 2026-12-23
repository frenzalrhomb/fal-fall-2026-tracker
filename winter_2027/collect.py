"""Winter preseason collection; isolated paths, reuse Fall tested source collectors."""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import tracker
import external_collect as ext

tracker.STATE = ROOT / "tracking_state.json"
ext.ROOT = ROOT
ext.PATH = ROOT / "external_state.json"
ext.YOUTUBE_REGISTRY = ROOT / "youtube_registry.json"

def main():
    baseline = json.loads((ROOT / "roster_baseline.json").read_text(encoding="utf-8"))
    roster = baseline["roster"]
    assert len(roster) == len({r["mal_id"] for r in roster}) == 62
    state = json.loads(tracker.STATE.read_text(encoding="utf-8")) if tracker.STATE.exists() else {"schema_version":1,"roster":roster,"snapshots":[],"runs":[]}
    assert {x["mal_id"] for x in state["roster"]} == {x["mal_id"] for x in roster}
    run = tracker.collect(state,"mal")
    tracker.save(state)
    data = json.loads(ext.PATH.read_text(encoding="utf-8")) if ext.PATH.exists() else {"schema_version":1,"snapshots":[],"runs":[],"paused":{}}
    yt = ext.run_source("youtube",roster,data)
    ext.report(data,roster)
    groups = {}
    for rec in state["snapshots"]:
        if rec["source"] == "mal_official":
            groups.setdefault(rec["mal_id"], []).append(rec)
    lines = ["# Winter 2027 preseason evidence", "", "Official MAL snapshots; date-only FAL baseline not used for exact growth.", "", f"Latest MAL run: {run['successes']}/{run['expected']}; YouTube: {yt['successes']}/{yt['expected']} (registry subset only).", "", "| Title | MAL members | PTW | Members/day | Last observed UTC |", "|---|---:|---:|---:|---|"]
    for title in roster:
        seq = sorted(groups.get(title["mal_id"], []), key=lambda r:r["observed_at"])
        last = seq[-1] if seq else {}
        m = last.get("metrics", {})
        pace = None
        if seq:
            for before in reversed(seq[:-1]):
                pair = tracker.growth_pair(before, last)
                if pair:
                    pace = round(pair["per_day"],1)
                    break
        name=title["title"].replace("|","\\|")
        lines.append(f"| {name} | {m.get('members','—')} | {m.get('plan_to_watch','—')} | {pace if pace is not None else '—'} | {last.get('observed_at','—')} |")
    (ROOT/"tracking_report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return 0 if tracker.collection_complete(run) else 1

if __name__ == "__main__":
    raise SystemExit(main())
