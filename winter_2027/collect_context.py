"""Winter source, franchise and studio evidence. Official MAL API only.
Unknown statuses remain null. Related sources are not assumed disjoint.
"""
import datetime as dt
import json
import os
from pathlib import Path
import sys
import time
import urllib.parse
import urllib.error

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
import tracker

PATH = ROOT / "context_state.json"
ANIME_FIELDS = "id,title,source,studios,genres,related_manga,related_anime,start_date,end_date,num_episodes,average_episode_duration,mean,num_list_users,num_scoring_users,status,media_type"
MANGA_FIELDS = "id,title,mean,num_list_users,num_scoring_users,status,media_type,num_chapters,num_volumes,start_date,end_date"
HIST_FIELDS = "id,title,studios,genres,mean,num_list_users,num_scoring_users,status,media_type,start_date,end_date"

def fetch(path, params):
    result, _ = tracker.fetch("https://api.myanimelist.net/v2/"+path+"?"+urllib.parse.urlencode(params),{"X-MAL-CLIENT-ID":os.environ["MAL_CLIENT_ID"]})
    time.sleep(1)
    return result

def latest(rows):
    return {x["id"]: x for x in rows}

def fresh(row, hours=24):
    return bool(row) and (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(row["observed_at"])).total_seconds()<hours*3600

def compact(payload, kind):
    row={k:v for k,v in payload.items() if k not in ("main_picture","synopsis","pictures")}
    for key in ("related_anime","related_manga"):
        if key in row:
            row[key]=[{"id":r["node"]["id"],"title":r["node"]["title"],"relation_type":r.get("relation_type")} for r in row[key]]
    row["observed_at"]=tracker.now()
    row["kind"]=kind
    return row

def save(state):
    tmp=PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(PATH)

def main():
    roster=json.loads((ROOT/"roster_baseline.json").read_text())["roster"]
    state=json.loads(PATH.read_text()) if PATH.exists() else {"anime":[],"manga":[],"prior_anime":[],"studio_reference":[],"errors":[]}
    run={"started_at":tracker.now(),"errors":[],"stopped":False}
    def get(kind, mid, fields):
        try:
            r=fetch(("manga" if kind=="manga" else "anime")+"/"+str(mid),{"fields":fields})
            if r.get("id")!=mid: raise ValueError("id mismatch")
            state[kind].append(compact(r,kind))
            save(state)
        except (urllib.error.URLError,TimeoutError,ValueError,KeyError) as e:
            code=getattr(e,"code",None)
            run["errors"].append({"kind":kind,"id":mid,"http_status":code,"error":type(e).__name__})
            if code in (401,403,429) or len(run["errors"])>=3: run["stopped"]=True
    for a in roster:
        if run["stopped"]: break
        mid=a["mal_id"]
        if not fresh(latest(state["anime"]).get(mid)):
            get("anime",mid,ANIME_FIELDS)
    anime=latest(state["anime"])
    sources={r["id"] for a in anime.values() for r in a.get("related_manga",[])}
    prior={r["id"] for a in anime.values() for r in a.get("related_anime",[]) if r.get("relation_type")=="prequel"}
    for kind, ids, fields in (("manga",sources,MANGA_FIELDS),("prior_anime",prior,ANIME_FIELDS)):
        for mid in sorted(ids):
            if run["stopped"]: break
            if not fresh(latest(state[kind]).get(mid)):
                get(kind,mid,fields)
    # Studio comparison catalog: completed TV anime from six prior seasons.
    # Current observed ratings are valid for Winter forecasts, not historical Fall backtests.
    seen={x["season"] for x in state["studio_reference"]}
    for year,season in [(2025,"winter"),(2025,"spring"),(2025,"summer"),(2025,"fall"),(2026,"winter"),(2026,"spring"),(2026,"summer")]:
        label=f"{year}_{season}"
        if label in seen or run["stopped"]: continue
        rows=[]; offset=0
        try:
            while True:
                payload=fetch(f"anime/season/{year}/{season}",{"fields":HIST_FIELDS,"limit":100,"offset":offset})
                page=payload.get("data")
                if not isinstance(page,list): raise ValueError("missing season data")
                rows.extend(compact(x["node"],"studio_reference") for x in page)
                if not payload.get("paging",{}).get("next"): break
                offset+=len(page)
                if not page or offset>2000: raise ValueError("invalid pagination")
            state["studio_reference"].append({"season":label,"rows":rows})
            save(state)
        except (urllib.error.URLError,TimeoutError,ValueError,KeyError) as e:
            run["errors"].append({"kind":"studio_reference","season":label,"http_status":getattr(e,"code",None),"error":type(e).__name__})
            if getattr(e,"code",None) in (401,403,429) or len(run["errors"])>=3: run["stopped"]=True
    run["finished_at"]=tracker.now()
    state.setdefault("runs",[]).append(run)
    save(state)
    manga=latest(state["manga"]); priors=latest(state["prior_anime"])
    hist={a["id"]:a for ss in state["studio_reference"] for a in ss["rows"] if a.get("media_type")=="tv" and a.get("status")=="finished_airing" and a.get("mean") and (a.get("num_scoring_users") or 0)>=100}
    lines=["# Winter source & studio coverage","","MAL source status breakdown is not provided by the documented manga detail API; public observations tracked separately. Studio reference scores are observed now, not historical preseason snapshots.","",f"Anime metadata: {len(anime)}/{len(roster)}; related manga fetched: {len(manga)}/{len(sources)}; direct prequels fetched: {len(priors)}/{len(prior)}; studio reference seasons: {len(state['studio_reference'])}/7; completed TV references: {len(hist)}.","","| Title | Studios (completed reference titles; mean) | Related manga (members; relation) | Direct prequel (members; score) |","|---|---|---|---|"]
    for r in roster:
        a=anime.get(r["mal_id"],{})
        studios=[]
        for st in a.get("studios",[]):
            group=[v["mean"] for v in hist.values() if st["id"] in {x["id"] for x in v.get("studios",[])}]
            studios.append(f"{st['name']} ({len(group)}; {sum(group)/len(group):.2f})" if group else f"{st['name']} (no qualifying reference)")
        ms=[f"{v['title']} ({manga.get(v['id'],{}).get('num_list_users','?')}; {v.get('relation_type','?')})" for v in a.get("related_manga",[])]
        ps=[f"{v['title']} ({priors.get(v['id'],{}).get('num_list_users','?')}; {priors.get(v['id'],{}).get('mean','?')})" for v in a.get("related_anime",[]) if v.get("relation_type")=="prequel"]
        lines.append("| "+" | ".join(str(c).replace("|","\\|") for c in (r["title"],"; ".join(studios) or "unknown","; ".join(ms) or "none linked / unknown","; ".join(ps) or "none linked / unknown"))+" |")
    (ROOT/"context_report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(lines[4],flush=True)

if __name__=="__main__":
    main()
