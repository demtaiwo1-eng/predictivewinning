"""Collect the public non-commercial open-matchday CSV snapshot and normalize training rows.

Source: https://github.com/oladeeayo/open-matchday
Use only for personal/non-commercial research with attribution; inspect DISCLAIMER.md
and upstream provider conditions before redistributing or deploying elsewhere.
"""
from __future__ import annotations
import argparse, csv, hashlib, io, json, re, urllib.error, urllib.request, zipfile
from pathlib import Path

API_URL = "https://api.github.com/repos/oladeeayo/open-matchday/commits/master"
ARCHIVE_URL = "https://codeload.github.com/oladeeayo/open-matchday/zip/{}"
# Last successfully pinned public snapshot; used only if GitHub's commit API is rate-limited.
FALLBACK_SOURCE_COMMIT = "022e8f03d119263e5720587f855a284578cf9045"
FIELDS = ["date","competition","home_team","away_team","home_corners","away_corners",
          "home_cards","away_cards","half_time_home_goals","half_time_away_goals","first5_goal"]

def minute_values(value):
    found=[]
    for token in str(value or "").split(","):
        token=token.strip()
        if not token: continue
        m=re.match(r"^(\d+)(?:\+\d+)?$",token)
        if m: found.append(int(m.group(1)))
    return found

def optional_sum(row, *keys):
    vals=[row.get(k,"") for k in keys]
    if any(v in ("",None) for v in vals): return ""
    return sum(int(v) for v in vals)

def normalize(root):
    output=[]
    for path in sorted(Path(root).glob("*/results_*.csv")):
        competition=path.parent.name
        with path.open(newline="",encoding="utf-8-sig") as stream:
            for r in csv.DictReader(stream):
                goal_minutes=r.get("goal_minutes","")
                first5="" if not str(goal_minutes).strip() else int(any(1 <= m <= 5 for m in minute_values(goal_minutes)))
                output.append({
                    "date":r.get("date",""),"competition":competition,
                    "home_team":r.get("home",""),"away_team":r.get("away",""),
                    "home_corners":r.get("home_corners",""),"away_corners":r.get("away_corners",""),
                    "home_cards":optional_sum(r,"home_yellow","home_red"),
                    "away_cards":optional_sum(r,"away_yellow","away_red"),
                    "half_time_home_goals":r.get("ht_home",""),
                    "half_time_away_goals":r.get("ht_away",""),
                    "first5_goal":first5,
                })
    return output

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",help="Existing open-matchday ZIP; omit to download current public snapshot")
    p.add_argument("--output",default="data/open-matchday-noncommercial.csv")
    p.add_argument("--archive-output", help="Optional copy of the exact downloaded ZIP for independent source audit")
    p.add_argument("--archive-commit-output", help="Optional file to record the immutable upstream commit SHA")
    p.add_argument("--source-commit", help="Upstream commit SHA when --archive is supplied")
    p.add_argument("--metadata-output", help="Optional JSON with immutable source and fallback provenance")
    a=p.parse_args()
    source_commit = a.source_commit
    source_resolution = "provided_archive" if a.archive else "latest_api"
    api_error = None
    if a.archive:
        archive=Path(a.archive).read_bytes()
    else:
        headers={"User-Agent":"PredictiveWinning-noncommercial-research/1.0"}
        meta_req=urllib.request.Request(API_URL,headers=headers)
        try:
            with urllib.request.urlopen(meta_req,timeout=30) as response:
                source_commit=json.load(response).get("sha")
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 429):
                raise
            # The archive is used only for candidate-rights auditing, never model
            # training. Fall back to the last pinned snapshot rather than letting
            # a GitHub API quota outage block independently licensed retraining.
            source_commit=FALLBACK_SOURCE_COMMIT
            source_resolution="pinned_fallback_after_api_rate_limit"
            api_error=f"GitHub commit API returned HTTP {exc.code}"
        if not isinstance(source_commit,str) or not re.fullmatch(r"[0-9a-f]{40}",source_commit):
            raise RuntimeError("Could not resolve an immutable open-matchday commit SHA.")
        req=urllib.request.Request(ARCHIVE_URL.format(source_commit),headers=headers)
        with urllib.request.urlopen(req,timeout=90) as response: archive=response.read()
    if source_commit and not re.fullmatch(r"[0-9a-f]{40}",source_commit):
        raise ValueError("--source-commit must be a full 40-character Git commit SHA.")
    if a.archive_output:
        archive_path=Path(a.archive_output); archive_path.parent.mkdir(parents=True,exist_ok=True)
        archive_path.write_bytes(archive)
    if a.archive_commit_output:
        commit_path=Path(a.archive_commit_output); commit_path.parent.mkdir(parents=True,exist_ok=True)
        commit_path.write_text(source_commit or "",encoding="utf-8")
    source_metadata = {
        "source": "oladeeayo/open-matchday",
        "source_commit": source_commit,
        "resolution": source_resolution,
        "api_error": api_error,
        "archive_sha256": hashlib.sha256(archive).hexdigest(),
        "training_admitted": False,
        "note": "Candidate inventory only. open-matchday rows remain excluded from model training until field-level upstream rights are verified.",
    }
    if a.metadata_output:
        metadata_path=Path(a.metadata_output); metadata_path.parent.mkdir(parents=True,exist_ok=True)
        metadata_path.write_text(json.dumps(source_metadata,indent=2),encoding="utf-8")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        names=[n for n in z.namelist() if re.search(r"/data/[^/]+/results_\d+\.csv$",n)]
        rows=[]
        for name in names:
            folder=Path(name).parent.name
            with z.open(name) as raw:
                text=io.TextIOWrapper(raw,encoding="utf-8-sig",newline="")
                for r in csv.DictReader(text):
                    gm=r.get("goal_minutes","")
                    first5="" if not str(gm).strip() else int(any(1 <= m <= 5 for m in minute_values(gm)))
                    rows.append({"date":r.get("date",""),"competition":folder,
                      "home_team":r.get("home",""),"away_team":r.get("away",""),
                      "home_corners":r.get("home_corners",""),"away_corners":r.get("away_corners",""),
                      "home_cards":optional_sum(r,"home_yellow","home_red"),
                      "away_cards":optional_sum(r,"away_yellow","away_red"),
                      "half_time_home_goals":r.get("ht_home",""),"half_time_away_goals":r.get("ht_away",""),
                      "first5_goal":first5})
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
    with out.open("w",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=FIELDS); writer.writeheader(); writer.writerows(rows)
    print({"matches":len(rows),"first5_labelled":sum(r["first5_goal"]!="" for r in rows),
           "competitions":len(set(r["competition"] for r in rows)),"output":str(out),
           "source_commit":source_commit,"source_resolution":source_resolution,
           "training_admitted":False})
if __name__=="__main__": main()
