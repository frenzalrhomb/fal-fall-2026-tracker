"""Search the entire Winter roster and retain auditable candidate and verified-video metrics.
Candidates are not automatically verified; unknown coverage stays unknown.
Uses the existing official Google and MAL APIs and their configured secrets only.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import external_collect as ext
import tracker

STATE = ROOT / "youtube_discovery_state.json"
REPORT = ROOT / "youtube_discovery_report.md"
MAX_SEARCH_PER_DAY = 80
MAX_MATCHES = 5
EXTRA_VERIFIED = [
    {"mal_id":62100,"video_id":"UcqvcRTlY8M","publisher":"Netflix Anime","verified_official":True,"notes":"Publisher's official trailer; verified Dec 23"},
    {"mal_id":62100,"video_id":"IviAdocX4fU","publisher":"Netflix Anime","verified_official":True,"notes":"Publisher's official teaser; verified Dec 23"},
    {"mal_id":62100,"video_id":"3uHJk9TRiV4","publisher":"Netflix Japan","verified_official":True,"notes":"Publisher's Japanese trailer; verified Dec 23"},
]
PROMO = re.compile(r"\b(?:pv|trailer|teaser|promotional video|preview|commercial)\b|予告|特報|ティザー|プロモーション|宣传片|預告|預告片|预告|先行映像", re.I)
NOISE = re.compile(r"\b(?:reaction|review|breakdown|fan[\s-]?made|concept trailer|ai generated|amv|explained|manga recap)\b|反応集|考察|ファンメイド", re.I)
PUBLISHERS = re.compile(r"crunchyroll|netflix|aniplex|kadokawa|toho animation|pony canyon|bandai namco|avex pictures|tms anime|warner bros|hidive|muse asia|ani-one|bilibili|集英社|講談社|小学館|角川|アニプレックス|ポニーキャニオン|東映|東宝|バンダイ|公式", re.I)

def save(data):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(STATE)

def pacific_day():
    return dt.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()

def yt(endpoint, params):
    return ext.request("https://www.googleapis.com/youtube/v3/"+endpoint+"?"+urllib.parse.urlencode(params),
                       headers={"X-Goog-Api-Key":os.environ["YOUTUBE_API_KEY"]})

def aliases_for(row):
    """MAL alternate titles are useful for Japanese, English and other native-language search."""
    mid = row["mal_id"]
    a = {"romaji":row["title"],"english":"","native":"","synonyms":[]}
    try:
        payload,_=tracker.fetch("https://api.myanimelist.net/v2/anime/"+str(mid)+"?fields=alternative_titles",
                               {"X-MAL-CLIENT-ID":os.environ["MAL_CLIENT_ID"]})
        if payload.get("id")!=mid: raise ValueError("MAL ID mismatch")
        alt=payload.get("alternative_titles") or {}
        a.update(english=alt.get("en") or "",native=alt.get("ja") or "",synonyms=alt.get("synonyms") or [])
        a["status"]="mal_aliases"
    except (urllib.error.URLError,TimeoutError,ValueError,KeyError) as exc:
        a["status"]="romaji_fallback"
        a["http_status"]=getattr(exc,"code",None)
    return a

def compact(value):
    return re.sub(r"[\W_]+","",ext.norm(html.unescape(value or "")))

def matches_title(value, a):
    name=compact(value)
    return any(len(compact(x))>=4 and compact(x) in name
               for x in [a["romaji"],a["english"],a["native"],*a["synonyms"]] if x)

def is_candidate(item,a):
    title=item.get("title","")
    return bool(PROMO.search(title) and not NOISE.search(title)
                and matches_title(title,a))

def record_error(data,stage,exc,mid=None):
    data.setdefault("errors",[]).append({"at":tracker.now(),"stage":stage,"mal_id":mid,
        "http_status":getattr(exc,"code",None),"error":type(exc).__name__})
    save(data)

def main():
    roster=json.loads((ROOT/"roster_baseline.json").read_text())["roster"]
    registry=json.loads((ROOT/"youtube_registry.json").read_text())["videos"]+EXTRA_VERIFIED
    data=json.loads(STATE.read_text()) if STATE.exists() else {"aliases":{},"searches":[],"observations":[],"errors":[]}
    started=tracker.now()
    stop=False
    day=pacific_day()
    # Count attempted calls, including failures, to avoid retries exhausting shared quota.
    used=sum(r.get("quota_day")==day for r in data["searches"])
    aliases=data["aliases"]
    last={}
    for r in data["searches"]:
        if r.get("status")=="success": last[(r["mal_id"],r["market"])]=r["at"]
    pending=[]
    for market in ("native","english"):
        for row in roster:
            mid=row["mal_id"]
            prev=last.get((mid,market))
            if not prev or (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(prev)).total_seconds()>=72*3600:
                pending.append((not bool(prev),market,row))
    # All titles get at least one search before second-pass searches and refreshes.
    pending.sort(key=lambda v:(not v[0],v[1]!="native"))
    alias_blocked=False
    for _,market,row in pending:
        if used>=MAX_SEARCH_PER_DAY or stop: break
        mid=row["mal_id"]; key=str(mid)
        if key not in aliases:
            aliases[key]=aliases_for(row) if not alias_blocked else {"romaji":row["title"],"english":"","native":"","synonyms":[],"status":"romaji_fallback"}
            if aliases[key].get("http_status") in (401,403,429): alias_blocked=True
            save(data)
        a=aliases[key]
        # Native title plus PV; English title plus trailer. Avoid a restricted region.
        query=(a["native"] or a["romaji"])+" PV" if market=="native" else (a["english"] or a["romaji"])+" anime trailer"
        row_search={"mal_id":mid,"market":market,"query":query,"at":tracker.now(),"quota_day":day,"status":"attempted","results":[]}
        data["searches"].append(row_search); used+=1; save(data)
        try:
            res=yt("search",{"part":"snippet","type":"video","q":query,"maxResults":25,"order":"relevance",
                             "publishedAfter":"2025-01-01T00:00:00Z"})
            if not isinstance(res.get("items"),list): raise ValueError("Missing search results")
            for item in res["items"]:
                sn=item.get("snippet") or {}
                vid=(item.get("id") or {}).get("videoId")
                if not vid or not re.fullmatch(r"[A-Za-z0-9_-]{11}",vid): continue
                title=html.unescape(sn.get("title",""))
                row_search["results"].append({"video_id":vid,"title":title,"channel_id":sn.get("channelId"),
                    "channel_title":html.unescape(sn.get("channelTitle","")),"published_at":sn.get("publishedAt"),
                    "title_and_promo_match":is_candidate({"title":title},a),
                    "publisher_name_hint":bool(PUBLISHERS.search(sn.get("channelTitle","")))})
            row_search["status"]="success"; save(data)
        except (urllib.error.URLError,TimeoutError,ValueError,KeyError) as exc:
            row_search["status"]="error"
            record_error(data,"search",exc,mid)
            if getattr(exc,"code",None) in (401,403,429): stop=True
            elif sum(r["status"]=="error" for r in data["searches"][-3:])==3: stop=True
        time.sleep(.15)
    verified={(r["mal_id"],r["video_id"]):r for r in registry if r.get("verified_official")}
    selected={}
    for (mid,vid),r in verified.items():
        selected[(mid,vid)]={"identity":"verified_official","publisher":r.get("publisher")}
    web_path=ROOT/"youtube_web_discovery.json"
    if web_path.exists():
        for title in json.loads(web_path.read_text())["titles"]:
            for r in title["videos"]:
                pair=(title["mal_id"],r["video_id"])
                selected.setdefault(pair,{"identity":r["identity"],"publisher":r.get("publisher")})
    # Preserve search results even if excluded from tracking; never silently accept an
    # unrelated previous season, fan upload or a publisher merely claiming to be official.
    by_mid={}
    for s in data["searches"]:
        if s.get("status")!="success":continue
        for index,r in enumerate(s["results"]):
            if not r["title_and_promo_match"]:continue
            mid=s["mal_id"]
            # Newest results and publisher-name hints rank first. Exact season review still required.
            bucket=by_mid.setdefault(mid,{})
            candidate=dict(r,rank=index,market=s["market"])
            old=bucket.get(r["video_id"])
            if old is None or index<old["rank"]:bucket[r["video_id"]]=candidate
    for mid, vids in by_mid.items():
        ordered=sorted(vids.values(),key=lambda r:(not r["publisher_name_hint"],r["rank"],r["video_id"]))
        # Track selected per title; also retain already sampled candidates for comparable time series.
        for r in ordered[:MAX_MATCHES]:
            selected.setdefault((mid,r["video_id"]),{"identity":"candidate_needs_review","publisher":r["channel_title"]})
    for r in data["observations"]:
        if r["mal_id"] in {x["mal_id"] for x in roster}:
            selected.setdefault((r["mal_id"],r["video_id"]),{"identity":r["identity"],"publisher":r.get("publisher")})
    vid_ids=sorted({vid for mid,vid in selected})
    detail={}
    for offset in range(0,len(vid_ids),50):
        try:
            payload=yt("videos",{"part":"snippet,statistics,contentDetails","id":",".join(vid_ids[offset:offset+50])})
            for item in payload.get("items",[]):detail[item["id"]]=item
        except (urllib.error.URLError,TimeoutError,ValueError,KeyError) as exc:
            record_error(data,"video_stats",exc)
            if getattr(exc,"code",None) in (401,403,429):break
    # Each distinct video sampled once per run; store aggregated counts only.
    samples={}
    channel_ids=sorted({item.get("snippet",{}).get("channelId") for item in detail.values()}-{None})
    channels={}
    for offset in range(0,len(channel_ids),50):
        try:
            payload=yt("channels",{"part":"statistics","id":",".join(channel_ids[offset:offset+50])})
            for item in payload.get("items",[]):channels[item["id"]]=item.get("statistics") or {}
        except (urllib.error.URLError,TimeoutError,ValueError,KeyError) as exc:
            record_error(data,"channel_stats",exc)
            if getattr(exc,"code",None) in (401,403,429):break
    for (mid,vid),match in sorted(selected.items()):
        if vid not in detail:continue
        item=detail[vid]; sn=item.get("snippet") or {}; stats=item.get("statistics") or {}
        if vid not in samples:
            samples[vid]={}
            for order in ("relevance","time"):
                try:samples[vid][order]=ext.youtube_comment_sample(vid,os.environ["YOUTUBE_API_KEY"],order)
                except (urllib.error.URLError,TimeoutError,ValueError,KeyError) as exc:
                    samples[vid][order]={"status":"unavailable"}
                    record_error(data,"comments",exc,mid)
        def integer(x):
            return int(x) if x is not None else None
        ch=channels.get(sn.get("channelId"),{})
        data["observations"].append({"mal_id":mid,"video_id":vid,"observed_at":tracker.now(),
            "identity":match["identity"],"publisher":match.get("publisher"),"title":sn.get("title"),
            "channel_id":sn.get("channelId"),"channel_title":sn.get("channelTitle"),
            "published_at":sn.get("publishedAt"),"default_language":sn.get("defaultLanguage"),
            "channel_market":ext.infer_channel_market(sn.get("channelTitle"),sn.get("defaultLanguage")),
            "region_restriction":(item.get("contentDetails") or {}).get("regionRestriction"),
            "views":integer(stats.get("viewCount")),"likes":integer(stats.get("likeCount")),
            "comments":integer(stats.get("commentCount")),"subscriber_count":integer(ch.get("subscriberCount")) if not ch.get("hiddenSubscriberCount") else None,
            "comment_samples":samples[vid]})
    data.setdefault("runs",[]).append({"started_at":started,"finished_at":tracker.now(),
            "searches_today":used,"selected_pairs":len(selected),"retrieved_videos":len(detail)})
    save(data)
    latest={}
    for r in data["observations"]:latest[(r["mal_id"],r["video_id"])]=r
    searched={s["mal_id"] for s in data["searches"] if s["status"]=="success"}
    web_searched=len(json.loads(web_path.read_text())["titles"]) if web_path.exists() else 0
    found={mid for mid,vid in latest}
    verified_titles={mid for (mid,vid),r in latest.items() if r["identity"]=="verified_official"}
    native={s["mal_id"] for s in data["searches"] if s["status"]=="success" and s["market"]=="native"}
    english={s["mal_id"] for s in data["searches"] if s["status"]=="success" and s["market"]=="english"}
    lines=["# Winter 2027 trailer discovery","",
        f"API-searched titles: {len(searched)}/{len(roster)}; native pass: {len(native)}; English pass: {len(english)}; individual web searches: {web_searched}/{len(roster)}.",
        f"Titles with measured videos: {len(found)}/{len(roster)}; verified official titles: {len(verified_titles)}; distinct measured videos: {len({v for m,v in latest})}.",
        f"Most recent run: {data['runs'][-1]['finished_at']}; search attempts today (Pacific): {used}/{MAX_SEARCH_PER_DAY}.",
        "Candidates are not verified; historical views and comment language samples are not unique viewers. No result means not found, not no trailer.","",
        "| Title | Native search | English search | Verified measured | Candidate measured |","|---|---|---|---:|---:|"]
    for a in roster:
        mid=a["mal_id"]; rows=[r for (m,v),r in latest.items() if m==mid]
        lines.append(f"| {a['title'].replace('|','/')} | {'yes' if mid in native else 'pending'} | {'yes' if mid in english else 'pending'} | {sum(r['identity']=='verified_official' for r in rows)} | {sum(r['identity']!='verified_official' for r in rows)} |")
    lines+=["","## Latest measurements","","| Anime | Identity | Video | Channel | Views | Likes | Comments | EN/JP relevant (%) | Sample n | Published |","|---|---|---|---|---:|---:|---:|---|---:|---|"]
    title_by={r["mal_id"]:r["title"] for r in roster}
    def esc(x):return str(x if x is not None else "—").replace("|","/").replace("\n"," ")
    for r in sorted(latest.values(),key=lambda v:(v["mal_id"],v["identity"]!="verified_official",-(v["views"] or 0))):
        c=r["comment_samples"].get("relevance",{}); n=c.get("sample_size") or 0
        enjp="/".join(str(round(100*c.get("language_counts",{}).get(k,0)/n)) for k in ("english","japanese")) if n else "—"
        lines.append("| "+" | ".join(map(esc,[title_by.get(r["mal_id"]),r["identity"],
            f"[{esc(r['title'])}](https://www.youtube.com/watch?v={r['video_id']})",r["channel_title"],r["views"],r["likes"],r["comments"],enjp,n,r["published_at"]]))+" |")
    REPORT.write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(lines[2],lines[3],flush=True)

if __name__=="__main__":
    main()
