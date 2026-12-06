"""Download CC BY 4.0 Wyscout event archive and extract first-five goal labels.

Source: Pappalardo & Massucco (2019), Figshare collection 4415000.
Only goal-tagged events in the first half with eventSec <= 300 seconds count.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, urllib.request, zipfile
from pathlib import Path

API="https://api.figshare.com/v2"
COLLECTION=4415000
ATTRIBUTION="Pappalardo, L. & Massucco, E. (2019), Soccer match event dataset, Figshare collection 4415000, CC BY 4.0, https://doi.org/10.6084/m9.figshare.c.4415000"

def get_json(url):
    with urllib.request.urlopen(url,timeout=60) as r: return json.load(r)

def download_archive(out):
    out.mkdir(parents=True,exist_ok=True)
    articles=get_json(f"{API}/collections/{COLLECTION}/articles?page_size=100")
    wanted={"events.zip","matches.zip","teams.json"}
    found={}
    for article in articles:
        detail=get_json(f"{API}/articles/{article['id']}")
        for item in detail.get("files",[]):
            if item["name"] in wanted: found[item["name"]]=item
    missing=wanted-set(found)
    if missing: raise RuntimeError(f"Figshare archive missing files: {sorted(missing)}")
    for name,item in found.items():
        path=out/name
        if not path.exists():
            with urllib.request.urlopen(item["download_url"],timeout=180) as response, path.open("wb") as target:
                while chunk:=response.read(1024*1024): target.write(chunk)
        digest=hashlib.md5(path.read_bytes()).hexdigest()
        if digest!=item["supplied_md5"]: raise ValueError(f"MD5 mismatch for {name}")
        if name.endswith(".zip"):
            with zipfile.ZipFile(path) as archive: archive.extractall(out)
            path.unlink()

def first5_goal_label(events):
    """Return 1/0 for a known event list; caller omits matches with no event feed."""
    for event in events:
        if event.get("matchPeriod") != "1H" or float(event.get("eventSec", 999999)) > 300: continue
        tags = {int(t.get("id", -1)) for t in event.get("tags", []) if isinstance(t, dict)}
        if 101 in tags or 102 in tags: return 1
    return 0

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data-dir",default="data/wyscout")
    p.add_argument("--output",default="data/wyscout-first5.csv")
    p.add_argument("--download",action="store_true")
    a=p.parse_args()
    root=Path(a.data_dir)
    if a.download: download_archive(root)
    teams={int(t["wyId"]):t["name"] for t in json.loads((root/"teams.json").read_text(encoding="utf-8"))}
    rows=[]
    for match_path in sorted(root.glob("matches_*.json")):
        competition=match_path.stem.removeprefix("matches_")
        event_path=root/f"events_{competition}.json"
        if not event_path.exists(): continue
        matches=json.loads(match_path.read_text(encoding="utf-8"))
        events=json.loads(event_path.read_text(encoding="utf-8"))
        first5={int(mid) for mid in {e.get("matchId") for e in events if e.get("matchPeriod")=="1H" and float(e.get("eventSec",999999))<=300 and any(int(t.get("id",-1)) in (101,102) for t in e.get("tags",[]) if isinstance(t,dict))}}
        for match in matches:
            sides={v.get("side"):v for v in match.get("teamsData",{}).values()}
            home,away=sides.get("home",{}),sides.get("away",{})
            if not home or not away: continue
            rows.append({"date":str(match.get("dateutc",""))[:10],"competition":competition,
              "home_team":teams.get(int(home.get("teamId",-1)),str(home.get("teamId",""))),
              "away_team":teams.get(int(away.get("teamId",-1)),str(away.get("teamId",""))),
              "first5_goal":int(int(match["wyId"]) in first5),
              "home_corners":"","away_corners":"","home_cards":"","away_cards":"",
              "half_time_home_goals":"","half_time_away_goals":""})
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
    fields=["date","competition","home_team","away_team","home_corners","away_corners","home_cards","away_cards","half_time_home_goals","half_time_away_goals","first5_goal"]
    with out.open("w",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    print(json.dumps({"matches":len(rows),"labelled_first5":len(rows),"positive":sum(r["first5_goal"] for r in rows),
      "competitions":sorted({r["competition"] for r in rows}),"attribution":ATTRIBUTION},indent=2))
if __name__=="__main__": main()
