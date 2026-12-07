"""Chronological, leakage-resistant football team-strength model.

Input is a CSV supplied from a source whose licence permits this use.
Required columns: date, home_team, away_team, home_goals, away_goals.
Optional columns: home_corners, away_corners, home_cards, away_cards.
Predictions are generated before each match and only then is its result added
to team history. No future rows, bookmaker odds, or final scores are features.
"""
from __future__ import annotations
import csv, json, math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

MARKETS = ("over_1_5", "over_2_5", "over_3_5", "btts_yes")
OPTIONAL_STATS = ("home_corners", "away_corners", "home_cards", "away_cards")


def _date(value: str) -> datetime:
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d %H:%M:%S"):
        try: return datetime.strptime(value, fmt)
        except ValueError: pass
    try: return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError as exc: raise ValueError(f"Unsupported match date: {value}") from exc


def load_matches(path: str | Path) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = {"date", "home_team", "away_team", "home_goals", "away_goals"}
        missing = required - set(reader.fieldnames or [])
        if missing: raise ValueError(f"Historical CSV missing columns: {', '.join(sorted(missing))}")
        for line, raw in enumerate(reader, 2):
            try:
                date = _date(raw["date"])
                home, away = raw["home_team"].strip(), raw["away_team"].strip()
                hg, ag = int(raw["home_goals"]), int(raw["away_goals"])
                if not home or not away or home.casefold() == away.casefold() or min(hg, ag) < 0:
                    raise ValueError("invalid teams or score")
                row = {"date":date, "home_team":home, "away_team":away,
                       "home_goals":hg, "away_goals":ag}
                for key in OPTIONAL_STATS:
                    value = raw.get(key, "")
                    row[key] = float(value) if value not in (None, "") else None
                    if row[key] is not None and row[key] < 0: raise ValueError(f"negative {key}")
                rows.append(row)
            except Exception as exc:
                raise ValueError(f"Invalid historical CSV row {line}: {exc}") from exc
    rows.sort(key=lambda x: x["date"])
    if len(rows) < 100: raise ValueError("At least 100 chronological matches are required.")
    return rows


class SigmoidCalibrator:
    """One-dimensional logistic recalibration of model log-odds."""
    def __init__(self, slope=1.0, intercept=0.0):
        self.slope, self.intercept = float(slope), float(intercept)

    def predict(self, probability: float) -> float:
        p = min(max(float(probability), 1e-6), 1 - 1e-6)
        z = max(-30.0, min(30.0, self.slope * math.log(p/(1-p)) + self.intercept))
        return 1.0 / (1.0 + math.exp(-z))

    def fit(self, probabilities: list[float], outcomes: list[int], steps=2500, rate=0.02):
        if len(probabilities) != len(outcomes) or len(outcomes) < 30:
            raise ValueError("At least 30 calibration predictions with labels are required.")
        slope, intercept = 1.0, 0.0
        xs = [math.log(min(max(p,1e-6),1-1e-6)/(1-min(max(p,1e-6),1-1e-6))) for p in probabilities]
        # Batch gradient descent with conservative step size and L2 slope regularization.
        for _ in range(steps):
            gs = sum((1/(1+math.exp(-max(-30,min(30,slope*x+intercept))))-y)*x for x,y in zip(xs,outcomes))/len(xs) + 0.002*(slope-1)
            gi = sum((1/(1+math.exp(-max(-30,min(30,slope*x+intercept))))-y) for x,y in zip(xs,outcomes))/len(xs)
            slope -= rate*gs; intercept -= rate*gi
        self.slope, self.intercept = slope, intercept
        return self


@dataclass
class TeamState:
    home_for: list[float]
    home_against: list[float]
    away_for: list[float]
    away_against: list[float]
    elo: float = 1500.0
    played: int = 0


class HistoricalTeamModel:
    def __init__(self, decay=0.94, home_advantage=1.12, elo_k=18.0):
        if not 0 < decay < 1: raise ValueError("decay must be between 0 and 1")
        self.decay, self.home_advantage, self.elo_k = decay, home_advantage, elo_k
        self.teams = {}
        self.league_home, self.league_away = [], []
        self.calibrators = {}
        self.history_count = 0

    def _team(self, name):
        if name not in self.teams:
            self.teams[name] = TeamState([], [], [], [])
        return self.teams[name]

    def _weighted(self, values, prior, min_count=1):
        if not values: return prior
        weights = [self.decay ** (len(values)-1-i) for i in range(len(values))]
        return (sum(v*w for v,w in zip(values,weights)) + prior*min_count) / (sum(weights)+min_count)

    def predict(self, home: str, away: str) -> dict:
        h, a = self._team(home), self._team(away)
        league_h = sum(self.league_home)/len(self.league_home) if self.league_home else 1.45
        league_a = sum(self.league_away)/len(self.league_away) if self.league_away else 1.15
        home_attack = self._weighted(h.home_for, league_h)
        home_defence = self._weighted(h.home_against, league_a)
        away_attack = self._weighted(a.away_for, league_a)
        away_defence = self._weighted(a.away_against, league_h)
        hxg = max(0.15,min(4.5, league_h * (home_attack/max(league_h,.1)) * (away_defence/max(league_h,.1)) * self.home_advantage))
        axg = max(0.15,min(4.5, league_a * (away_attack/max(league_a,.1)) * (home_defence/max(league_a,.1))))
        # Elo is an independent opponent-strength adjustment, not a result-market target.
        elo_delta = h.elo - a.elo
        elo_factor = max(0.82,min(1.18,1.0 + elo_delta/5000))
        hxg = max(.15,min(4.5,hxg*elo_factor))
        axg = max(.15,min(4.5,axg/elo_factor))
        total = hxg + axg
        p15 = 1-math.exp(-total)*(1+total)
        p25 = 1-math.exp(-total)*(1+total+total**2/2)
        p35 = 1-math.exp(-total)*(1+total+total**2/2+total**3/6)
        pbtts = (1-math.exp(-hxg))*(1-math.exp(-axg))
        raw = {"over_1_5":p15,"over_2_5":p25,"over_3_5":p35,"btts_yes":pbtts}
        return {"home_xg":hxg,"away_xg":axg,"raw_probabilities":raw,
                "model_inputs":{"home_xg":hxg,"away_xg":axg},
                "team_sample":{"home":h.played,"away":a.played}}

    def update(self, row: dict):
        hname, aname = row["home_team"], row["away_team"]
        h, a = self._team(hname), self._team(aname)
        hg, ag = row["home_goals"], row["away_goals"]
        self.league_home.append(float(hg)); self.league_away.append(float(ag))
        h.home_for.append(float(hg)); h.home_against.append(float(ag))
        a.away_for.append(float(ag)); a.away_against.append(float(hg))
        expected = 1/(1+10**((a.elo-h.elo)/400))
        actual = 1.0 if hg>ag else 0.5 if hg==ag else 0.0
        delta = self.elo_k*(actual-expected)
        h.elo += delta; a.elo -= delta
        h.played += 1; a.played += 1
        self.history_count += 1

    def fit_calibration(self, predictions: list[dict], rows: list[dict]):
        if len(predictions) != len(rows): raise ValueError("Prediction/row mismatch")
        for market in MARKETS:
            ps, ys = [], []
            for pred, row in zip(predictions, rows):
                ps.append(pred[market])
                total = row["home_goals"] + row["away_goals"]
                ys.append(int(total >= {"over_1_5":2,"over_2_5":3,"over_3_5":4}.get(market,0)) if market != "btts_yes" else int(row["home_goals"]>0 and row["away_goals"]>0))
            self.calibrators[market] = SigmoidCalibrator().fit(ps,ys)
        return self

    def calibrated(self, prediction: dict) -> dict:
        return {k:(self.calibrators[k].predict(v) if k in self.calibrators else v)
                for k,v in prediction["raw_probabilities"].items()}

    def to_dict(self) -> dict:
        return {"decay":self.decay,"home_advantage":self.home_advantage,"elo_k":self.elo_k,
            "league_home":self.league_home,"league_away":self.league_away,"history_count":self.history_count,
            "teams":{name:{"home_for":t.home_for,"home_against":t.home_against,
                "away_for":t.away_for,"away_against":t.away_against,"elo":t.elo,"played":t.played}
                for name,t in self.teams.items()},
            "calibrators":{name:{"slope":c.slope,"intercept":c.intercept}
                for name,c in self.calibrators.items()},
            "model_version":"historical-team-model-v1"}

    @classmethod
    def from_dict(cls, data: dict):
        model=cls(decay=float(data["decay"]),home_advantage=float(data["home_advantage"]),elo_k=float(data["elo_k"]))
        model.league_home=list(data["league_home"]); model.league_away=list(data["league_away"])
        model.history_count=int(data["history_count"])
        for name,value in data["teams"].items():
            model.teams[name]=TeamState(list(value["home_for"]),list(value["home_against"]),
                list(value["away_for"]),list(value["away_against"]),float(value["elo"]),int(value["played"]))
        for name,value in data.get("calibrators",{}).items():
            model.calibrators[name]=SigmoidCalibrator(float(value["slope"]),float(value["intercept"]))
        return model


def _raw_backtest(rows: list[dict], train_end_date, cal_end_date):
    model = HistoricalTeamModel()
    calibration_preds, calibration_rows = [], []
    test_preds, test_rows = [], []
    # All matches on the same calendar date are predicted before any result
    # from that date is revealed. This avoids same-day leakage when kick-off
    # times are absent from historical CSV exports.
    grouped = defaultdict(list)
    for row in rows: grouped[row["date"].date()].append(row)
    for match_date in sorted(grouped):
        day = grouped[match_date]
        predictions = [model.predict(r["home_team"],r["away_team"])["raw_probabilities"] for r in day]
        if train_end_date <= match_date < cal_end_date:
            calibration_preds.extend(predictions); calibration_rows.extend(day)
        elif match_date >= cal_end_date:
            test_preds.extend(predictions); test_rows.extend(day)
        for row in day: model.update(row)
    return model, calibration_preds, calibration_rows, test_preds, test_rows


def _metrics(probabilities, outcomes):
    eps=1e-9
    brier=sum((p-y)**2 for p,y in zip(probabilities,outcomes))/len(outcomes)
    logloss=-sum(y*math.log(max(eps,p))+(1-y)*math.log(max(eps,1-p)) for p,y in zip(probabilities,outcomes))/len(outcomes)
    bins=[]
    for lower in [i/10 for i in range(10)]:
        group=[(p,y) for p,y in zip(probabilities,outcomes) if lower <= p < lower+.1 or (lower==.9 and p==1)]
        if group: bins.append({"range":f"{lower:.1f}-{lower+.1:.1f}","count":len(group),
            "mean_probability":sum(p for p,_ in group)/len(group),
            "observed_rate":sum(y for _,y in group)/len(group)})
    ece=sum(len([(p,y) for p,y in zip(probabilities,outcomes) if lo <= p < lo+.1]) / len(outcomes) *
            abs(sum(y for p,y in zip(probabilities,outcomes) if lo <= p < lo+.1) /
                max(1,len([(p,y) for p,y in zip(probabilities,outcomes) if lo <= p < lo+.1])) -
                sum(p for p,y in zip(probabilities,outcomes) if lo <= p < lo+.1) /
                max(1,len([(p,y) for p,y in zip(probabilities,outcomes) if lo <= p < lo+.1])))
            for lo in [i/10 for i in range(10)])
    return {"matches":len(outcomes),"brier_score":brier,"log_loss":logloss,"ece_10_bins":ece,"reliability_bins":bins}


def train_evaluate(rows: list[dict]) -> dict:
    rows=sorted(rows,key=lambda r:r["date"])
    n=len(rows)
    if n < 200: raise ValueError("At least 200 matches are required for chronological train/calibration/test splits.")
    days=sorted({r["date"].date() for r in rows})
    if len(days) < 30: raise ValueError("At least 30 distinct match dates are required.")
    train_date=days[int(len(days)*.60)]
    cal_date=days[int(len(days)*.80)]
    train_rows=[r for r in rows if r["date"].date() < train_date]
    calibration_rows=[r for r in rows if train_date <= r["date"].date() < cal_date]
    test_partition=[r for r in rows if r["date"].date() >= cal_date]
    if len(calibration_rows) < 30 or len(test_partition) < 30:
        raise ValueError("Need at least 30 matches in calibration and test partitions.")
    model, cal_preds, cal_rows, test_preds, test_rows = _raw_backtest(rows,train_date,cal_date)
    # Fit calibrators only on the middle chronological slice, never on final test.
    model.fit_calibration(cal_preds,cal_rows)
    metrics={}
    for market in MARKETS:
        ys=[]
        for row in test_rows:
            total=row["home_goals"]+row["away_goals"]
            ys.append(int(total >= {"over_1_5":2,"over_2_5":3,"over_3_5":4}.get(market,0)) if market!="btts_yes" else int(row["home_goals"]>0 and row["away_goals"]>0))
        raw=[p[market] for p in test_preds]
        calibrated=[model.calibrators[market].predict(p) for p in raw]
        base_rate=sum(ys)/len(ys)\n        metrics[market]={"raw":_metrics(raw,ys),"calibrated":_metrics(calibrated,ys),\n            "training_rate_baseline":_metrics([base_rate]*len(ys),ys),"test_positive_rate":base_rate}
    return {"status":"evaluated","sample":{"total":n,"train":len(train_rows),"calibration":len(calibration_rows),"test":len(test_partition),
        "train_end_date_exclusive":train_date.isoformat(),"calibration_end_date_exclusive":cal_date.isoformat(),
        "first_date":rows[0]["date"].isoformat(),"last_date":rows[-1]["date"].isoformat()},
        "metrics":metrics,"model":model,"method":"chronological 60/20/20; prequential team ratings; calibration fitted only on middle split; final test untouched"}


def predict_upcoming(model: HistoricalTeamModel, home: str, away: str) -> dict:
    pred=model.predict(home,away)
    return {"home_team":home,"away_team":away,**pred,
            "calibrated_probabilities":model.calibrated(pred),
            "calibration_status":"calibrated" if model.calibrators else "uncalibrated_raw_probabilities"}
