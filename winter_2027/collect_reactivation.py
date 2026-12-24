"""Daily MAL prequel panel, with frozen matched controls and descriptive excess growth."""
import datetime as dt
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time
import urllib.parse
import urllib.error

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import tracker

STATE = ROOT / "reactivation_state.json"
REPORT = ROOT / "reactivation_report.md"
FIELDS = ("id,title,start_date,end_date,mean,num_list_users,num_scoring_users,status,"
          "media_type,num_episodes,genres,related_anime,statistics")
CAT_FIELDS = "id,title,start_date,end_date,mean,num_list_users,status,media_type,num_episodes,genres"
METRICS = ("watching", "completed", "on_hold", "dropped", "plan_to_watch",
           "watching_completed", "members", "scoring_users")
SEASONS = ("winter", "spring", "summer", "fall")
MIN_CONTROLS = 3
TARGET_CONTROLS = 5

def save(state):
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    temp.replace(STATE)

def fetch(path, params):
    try:
        return tracker.fetch("https://api.myanimelist.net/v2/"+path+"?"+urllib.parse.urlencode(params),
                             {"X-MAL-CLIENT-ID":os.environ["MAL_CLIENT_ID"]})[0]
    finally:
        time.sleep(1.1)

def season_index(row):
    date = row.get("start_date", "")
    if len(date) < 7:
        return None
    return int(date[:4])*4+(int(date[5:7])-1)//3

def genre_ids(row):
    return {g["id"] for g in row.get("genres", [])}

def distance(a, b):
    """Selection-only distance; never used as a predictive weight."""
    sa, sb = season_index(a), season_index(b)
    if sa is None or sb is None or abs(sa-sb)>1:
        return None
    if b.get("media_type") != a.get("media_type") or b.get("status") != "finished_airing":
        return None
    am, bm = a.get("num_list_users"), b.get("num_list_users")
    ar, br = a.get("mean"), b.get("mean")
    if not am or not bm or not ar or not br or not b.get("end_date"):
        return None
    if abs(math.log(bm/am)) > math.log(3) or abs(ar-br)>1.75:
        return None
    try:
        end_gap = abs((dt.date.fromisoformat(a["end_date"])-dt.date.fromisoformat(b["end_date"])).days)
    except (ValueError, KeyError):
        return None
    if end_gap > 150:
        return None
    ga, gb = genre_ids(a), genre_ids(b)
    overlap = len(ga & gb)/max(1,len(ga | gb))
    ae, be = a.get("num_episodes"), b.get("num_episodes")
    ep_gap = abs(math.log(be/ae)) if ae and be else 0.5
    return (2*abs(math.log(bm/am)) + abs(ar-br)/1.75 + (1-overlap)
            + abs(sa-sb)*1.5 + end_gap/150 + ep_gap*0.5)

def compact(payload, mid):
    if payload.get("id") != mid:
        raise ValueError("MAL ID mismatch")
    users = (payload.get("statistics") or {}).get("status") or {}
    metrics = {}
    for key in METRICS[:5]:
        value = users.get(key)
        if isinstance(value, str) and value.isdigit():
            value = int(value)
        if type(value) is not int or value < 0:
            raise ValueError("Missing/invalid status: "+key)
        metrics[key] = value
    metrics["watching_completed"] = metrics["watching"]+metrics["completed"]
    for key, field in (("members","num_list_users"),("scoring_users","num_scoring_users")):
        v = payload.get(field)
        metrics[key] = v if type(v) is int and v>=0 else None
    metrics["score"] = payload.get("mean")
    # Official detail API does not reliably expose public favorites or rewatch counts.
    metrics["favorites"] = None
    metrics["rewatching"] = None
    return {"id":mid,"title":payload["title"],"observed_at":tracker.now(),
            "metrics":metrics,"source":"mal_official","airing_status":payload.get("status")}

def control_ok(payload, excluded):
    if payload.get("status") != "finished_airing":
        return False
    if not isinstance(payload.get("related_anime"), list):
        return False
    # Conservative: exclude all known direct sequel links, even past ones, plus
    # any direct relationship to Winter targets. Unlinked announcements remain possible.
    return not any(r.get("relation_type") == "sequel" or r.get("node",{}).get("id") in excluded
                   for r in payload["related_anime"])

def delta(base, current, metric):
    x, y = base["metrics"].get(metric), current["metrics"].get(metric)
    if x is None or y is None:
        return None
    days = (dt.datetime.fromisoformat(current["observed_at"]) -
            dt.datetime.fromisoformat(base["observed_at"])).total_seconds()/86400
    if days < 0.75 or base["observed_at"][:10] == current["observed_at"][:10]:
        return None
    return {"absolute":y-x,"relative_pct":100*(y-x)/x if x>0 else None,
            "days":days,"per_day":(y-x)/days,
            "pct_per_day":100*(y-x)/x/days if x>0 else None}

def compare(base, current, controls, metric):
    target = delta(base,current,metric)
    if not target:
        return None
    # Require identical baseline and current UTC dates, not stale control values.
    pairs = [(b,c) for b,c in controls if b["observed_at"][:10]==base["observed_at"][:10]
             and c["observed_at"][:10]==current["observed_at"][:10]]
    ds = [delta(b,c,metric) for b,c in pairs]
    ds = [d for d in ds if d and d["pct_per_day"] is not None]
    if len(ds)<MIN_CONTROLS or target["pct_per_day"] is None:
        return {"target":target,"n_controls":len(ds),"excess_pp":None,"excess_users":None}
    daily = statistics.median(d["pct_per_day"] for d in ds)
    expected_pct = daily*target["days"]
    excess = target["relative_pct"]-expected_pct
    return {"target":target,"n_controls":len(ds),"control_expected_pct":expected_pct,
            "excess_pp":excess,"excess_users":base["metrics"][metric]*excess/100,
            "excess_pp_per_day":excess/target["days"]}

def report(state, run):
    dates = {}
    for x in sorted(state["observations"],key=lambda x:x["observed_at"]):
        dates.setdefault(x["id"],{}).setdefault(x["observed_at"][:10],x)
    latest_date=run["started_at"][:10]
    # Do not use a stale same-day observation to disguise a failed refresh.
    fresh_ids={x["id"] for x in state["observations"] if x["observed_at"]>=run["started_at"]}
    lines=["# Prequel reactivation — Winter 2027","",
           f"Latest run UTC: {run['started_at']}; status observations {run['successes']}/{run['expected']}; errors {len(run['errors'])}.",
           "","PRI = baseline-relative excess growth (percentage points) in Watching + Completed, versus the median time-normalized growth of matched controls. Positive = above catalogue baseline; not a probability, calibrated forecast or causal estimate.",
           "Watching and Completed are also reported separately (net status changes, not observed user transitions). Favorites and rewatch counts are unavailable in this official endpoint and remain null. A single UTC day is a baseline only.",
           "Controls are frozen per prequel at enrollment, matched on format, season (±1), completion date (±150 days), members (within factor 3), score, genre and episode count when available. Known direct sequel links and Winter-related titles are excluded. Unlinked franchise promotions cannot be ruled out. At least three date-aligned controls are required.",
           "","| Winter sequel | Direct prequel | Watching | Completed | W+C | Controls | W+C Δ users | W+C Δ % | PRI (pp) | Excess users |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    results=[]
    for link in state["links"]:
        pid=link["prequel_id"]; panel=state["panels"].get(str(pid),{})
        seq=dates.get(pid,{})
        cur=seq.get(latest_date) if pid in fresh_ids else None
        enrolled=panel.get("baseline_date")
        base=seq.get(enrolled)
        ids=panel.get("control_ids",[])
        pairs=[(dates[c][enrolled],dates[c][latest_date]) for c in ids
               if enrolled in dates.get(c,{}) and latest_date in dates.get(c,{}) and c in fresh_ids]
        metrics={m:compare(base,cur,pairs,m) if base and cur else None for m in METRICS}
        d=metrics["watching_completed"] or {}
        t=d.get("target",{})
        m=cur["metrics"] if cur else {}
        def fmt(v):
            return "—" if v is None else f"{v:,.2f}" if isinstance(v,float) else f"{v:,}"
        fields=(link["sequel_title"],link["prequel_title"],fmt(m.get("watching")),fmt(m.get("completed")),
                fmt(m.get("watching_completed")),str(len(pairs))+"/"+str(len(ids)),
                fmt(t.get("absolute")),fmt(t.get("relative_pct")),fmt(d.get("excess_pp")),fmt(d.get("excess_users")))
        lines.append("| "+" | ".join(str(x).replace("|","\\|") for x in fields)+" |")
        def share(rec):
            if not rec: return None
            m=rec["metrics"]
            return 100*m["watching"]/m["members"] if m.get("members") else None
        shares=[share(dates[c][latest_date]) for c in ids if c in fresh_ids and latest_date in dates.get(c,{})]
        shares=[x for x in shares if x is not None]
        target_share=share(cur)
        control_share=statistics.median(shares) if len(shares)>=MIN_CONTROLS else None
        results.append({"watching_share_pct":target_share,"control_watching_share_pct":control_share,**link,"baseline_date":enrolled,"current_date":latest_date,"metrics":metrics,
                        "controls":ids,"matched_today":len(pairs)})
    lines+=["","## Frozen control cohorts",""]
    for pid,p in state["panels"].items():
        lines.append(f"- [{p['title']}](https://myanimelist.net/anime/{pid}): "+
                     (", ".join(f"[{x['title']}](https://myanimelist.net/anime/{x['id']})" for x in p["matches"]) or "no qualifying controls")
                     + (" (limited match availability)" if len(p["control_ids"])<TARGET_CONTROLS else ""))
    lines+=["","## Current watching share (cross-sectional diagnostic, not growth)","",
            "| Prequel | Watching / members % | Control median % | Difference pp |","|---|---:|---:|---:|"]
    for r in results:
        a,b=r["watching_share_pct"],r["control_watching_share_pct"]
        lines.append("| "+" | ".join([r["prequel_title"].replace("|","\\|"),fmt(a),fmt(b),fmt(a-b if a is not None and b is not None else None)])+" |")
    lines+=["","## Separate status signals","",
            "| Prequel | Watching Δ | Watching excess pp | Completed Δ | Completed excess pp | PTW Δ | PTW excess pp |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for r in results:
        vals=[]
        for k in ("watching","completed","plan_to_watch"):
            d=r["metrics"][k] or {}; vals.extend([fmt(d.get("target",{}).get("absolute")),fmt(d.get("excess_pp"))])
        lines.append("| "+" | ".join([r["prequel_title"].replace("|","\\|"),*vals])+" |")
    REPORT.write_text("\n".join(lines)+"\n",encoding="utf-8")
    state["results"].append({"run":run["started_at"],"rows":results})

def main():
    ctx=json.loads((ROOT/"context_state.json").read_text())
    state=json.loads(STATE.read_text()) if STATE.exists() else {
        "schema_version":1,"links":[],"panels":{},"catalog":{},"observations":[],"runs":[],"results":[]}
    anime={x["id"]:x for x in ctx["anime"]}
    priors={x["id"]:x for x in ctx["prior_anime"]}
    links=[{"sequel_id":mid,"sequel_title":a["title"],"prequel_id":r["id"],"prequel_title":r["title"]}
           for mid,a in anime.items() for r in a.get("related_anime",[]) if r.get("relation_type")=="prequel"]
    if not links:
        raise ValueError("No direct prequel links in context state")
    state["links"]=links
    excluded=set(anime)|{x["prequel_id"] for x in links}
    run={"started_at":tracker.now(),"errors":[],"expected":0,"successes":0}
    cache={}; stop=False
    def get(mid):
        nonlocal stop
        if mid in cache: return cache[mid]
        if stop: return None
        try:
            payload=fetch("anime/"+str(mid),{"fields":FIELDS})
            rec=compact(payload,mid)
            cache[mid]=(payload,rec)
            return cache[mid]
        except (urllib.error.URLError,TimeoutError,ValueError,KeyError,TypeError) as e:
            code=getattr(e,"code",None)
            run["errors"].append({"id":mid,"status":code,"type":type(e).__name__})
            if code in (401,403,429) or len(run["errors"])>=5: stop=True
            return None
    catalog={x["id"]:x for s in ctx["studio_reference"] for x in s["rows"]}
    known={s["season"] for s in ctx["studio_reference"]}
    for si in sorted({season_index(priors[x["prequel_id"]])+offset for x in links
                      if x["prequel_id"] in priors and season_index(priors[x["prequel_id"]]) is not None
                      and str(x["prequel_id"]) not in state["panels"] for offset in (-1,0,1)}):
        year, i=divmod(si,4); label=f"{year}_{SEASONS[i]}"
        if label in known or stop: continue
        if label not in state["catalog"]:
            rows=[]; offset=0
            try:
                while True:
                    p=fetch(f"anime/season/{year}/{SEASONS[i]}",{"fields":CAT_FIELDS,"limit":100,"offset":offset})
                    page=p["data"]; rows.extend(x["node"] for x in page)
                    if not p.get("paging",{}).get("next"): break
                    offset+=len(page)
                    if not page or offset>2000: raise ValueError("invalid pagination")
                state["catalog"][label]=rows
                save(state)
            except (urllib.error.URLError,TimeoutError,ValueError,KeyError,TypeError) as e:
                code=getattr(e,"code",None)
                run["errors"].append({"season":label,"status":code,"type":type(e).__name__})
                if code in (401,403,429) or len(run["errors"])>=5: stop=True
        catalog.update({x["id"]:x for x in state["catalog"].get(label,[])})
    for pid in sorted({x["prequel_id"] for x in links}):
        if str(pid) in state["panels"] or stop: continue
        p=get(pid)
        if not p: continue
        a=p[0]
        candidates=sorted((d,b["id"]) for b in catalog.values() if b["id"] not in excluded
                          for d in [distance(a,b)] if d is not None)
        matches=[]
        for _,mid in candidates[:25]:
            item=get(mid)
            if item and control_ok(item[0],excluded):
                d=distance(a,item[0])
                if d is not None:
                    b=item[0]; matches.append({"id":mid,"title":b["title"],"distance":d,
                            "start_date":b.get("start_date"),"end_date":b.get("end_date"),
                            "members":b.get("num_list_users"),"score":b.get("mean"),
                            "episodes":b.get("num_episodes"),"genres":b.get("genres",[]),
                            "media_type":b.get("media_type")})
            if stop or len(matches)>=TARGET_CONTROLS: break
        if stop: break
        state["panels"][str(pid)]={"title":a["title"],"control_ids":[m["id"] for m in matches],
                                   "matches":matches,"baseline_date":run["started_at"][:10],
                                   "prequel_end_date":a.get("end_date")}
    ids={x["prequel_id"] for x in links}|{i for p in state["panels"].values() for i in p["control_ids"]}
    run["expected"]=len(ids)
    for mid in sorted(ids):
        item=get(mid)
        if item:
            state["observations"].append(item[1]); run["successes"]+=1
    run["finished_at"]=tracker.now()
    # Keep earliest date with a prequel and all its frozen controls observed.
    by_date={}
    for rec in state["observations"]:
        by_date.setdefault(rec["observed_at"][:10],set()).add(rec["id"])
    for pid,panel in state["panels"].items():
        needed={int(pid),*panel["control_ids"]}
        qualifying=[d for d,seen in by_date.items() if needed<=seen]
        panel["baseline_date"]=min(qualifying) if qualifying else None
    state["runs"].append(run)
    report(state,run)
    save(state)
    print(f"Prequel reactivation: {run['successes']}/{run['expected']} observations; {len(state['panels'])}/{len({x['prequel_id'] for x in links})} panels; {len(run['errors'])} errors",flush=True)
    return int(run["successes"]!=run["expected"] or len(state["panels"])!=len({x["prequel_id"] for x in links}))

if __name__=="__main__":
    raise SystemExit(main())
