"""Independent pre-match event models for corners, cards, first-half and first-five-minute goals.

The model is competition-scoped. It never derives these rates from full-time xG.
CSV schema: date,competition,home_team,away_team plus independently recorded
home_corners/away_corners,home_cards/away_cards,half_time_home_goals/
half_time_away_goals. Missing target labels are not imputed.
"""
from __future__ import annotations
import base64, csv, gzip, json, math, unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

MIN_FEATURE_HISTORY = 100
COMPETITION_ALIASES = {
    "english premier league": "ENG_1_premier-league",
    "epl": "ENG_1_premier-league",
    "la liga": "ESP_1_la-liga",
    "spanish la liga": "ESP_1_la-liga",
    "italian serie a": "ITA_1_serie-a",
    "german bundesliga": "GER_1_bundesliga",
    "french ligue 1": "FRA_1_ligue-1",
    "euro 2016": "UEFA_1_european-championship",
    "uefa european championship": "UEFA_1_european-championship",
    "world cup": "FIFA_1_world-cup",
    "fifa world cup": "FIFA_1_world-cup",
    "copa libertadores": "CONMEBOL_1_copa-libertadores",
    "copa sudamericana": "CONMEBOL_2_copa-sudamericana",
    "concacaf champions league": "CONCACAF_1_champions-league",
    "uefa conference league": "UEFA_1_conference-league",
    "uefa champions league": "UEFA_1_champions-league",
    "uefa europa league": "UEFA_1_europa-league",
    "fa cup": "ENG_fa-cup",
    "efl cup": "ENG_efl-cup",
    "coupe de france": "FRA_coupe-de-france",
    "dfb pokal": "GER_dfb-pokal",
    "coppa italia": "ITA_coppa-italia",
    "ofb cup": "AUT_ofb-cup",
}

COUNTRY_COMPETITION_ALIASES = {
    ("BRA", "brasileiroseriea"): "BRA_1_serie-a",
    ("BRA", "brazilianseriea"): "BRA_1_serie-a",
    ("BRA", "brasileiroserieb"): "BRA_2_serie-b",
    ("ARG", "argentinaprimeradivision"): "ARG_1_primera-division",
    ("MEX", "ligamx"): "MEX_1_liga-mx",
    ("AUS", "aleague"): "AUS_1_a-league",
    ("JPN", "j1league"): "JPN_1_j1-league",
    ("CHN", "superleague"): "CHN_1_super-league",
    ("NED", "eredivisie"): "NED_1_eredivisie",
    ("POR", "primeiraliga"): "POR_1_primeira-liga",
    ("SCO", "premiership"): "SCO_1_premiership",
    ("AUT", "bundesliga"): "AUT_1_bundesliga",
    ("SUI", "superleague"): "SUI_1_super-league",
    ("BEL", "firstdivisiona"): "BEL_1_first-division-a",
    ("TUR", "superlig"): "TUR_1_super-lig",
    ("GRE", "superleague"): "GRE_1_super-league",
    ("MAR", "botolapro1"): "MAR_1_botola-pro-1",
    ("ISR", "premierleague"): "ISR_1_premier-league",
    ("RSA", "premierleague"): "RSA_1_premier-league",
    ("COL", "primeraa"): "COL_1_primera-a",
    ("USA", "majorleaguesoccer"): "USA_1_mls",
    ("CRC", "primeradivision"): "CRC_1_primera-division",
    ("CZE", "firstleague"): "CZE_1_first-league",
    ("RUS", "premierleague"): "RUS_1_premier-league",
    ("HUN", "nemzetibajnoksagi"): "HUN_1_nemzeti-bajnoksag-i",
    ("EGY", "premiership"): "EGY_1_premiership",
    ("SAU", "saudiprofessionalleague"): "SAU_1_pro-league",
    ("NGA", "nigeriaprofessionalleague"): "NGA_1_premier-football-league",
    ("NGA", "nigeriapremierfootballleague"): "NGA_1_premier-football-league",
}

FEATURES = {
    "corners": ("home_corners", "away_corners", (7.5, 8.5, 9.5, 10.5)),
    "cards": ("home_cards", "away_cards", (2.5, 3.5, 4.5, 5.5)),
    "first_half_goals": ("half_time_home_goals", "half_time_away_goals", (0.5, 1.5)),
}

def _date(value):
    value = str(value).strip()
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
            try: return datetime.strptime(value, fmt)
            except ValueError: pass
    raise ValueError(f"Unsupported date: {value}")

def load_model_artifact(path):
    """Load a JSON, gzip JSON, or base64-encoded gzip JSON model artifact."""
    artifact_path = Path(path)
    raw = artifact_path.read_bytes()
    if artifact_path.name.endswith(".json.gz.b64"):
        raw = gzip.decompress(base64.b64decode(raw.strip()))
    elif artifact_path.suffix == ".gz":
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def write_model_artifact(path, model):
    """Write compact model JSON; use deterministic gzip+base64 for .json.gz.b64."""
    artifact_path = Path(path)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    payload = model.to_dict() if hasattr(model, "to_dict") else model
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if artifact_path.name.endswith(".json.gz.b64"):
        encoded = base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0))
        artifact_path.write_bytes(encoded + b"\n")
    elif artifact_path.suffix == ".gz":
        artifact_path.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    else:
        artifact_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return artifact_path.stat().st_size


def load_event_matches(path, quarantine_path=None):
    rows = []
    quarantined_future_rows = []
    required = {"date", "competition", "home_team", "away_team"}
    with open(path, newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = required - set(reader.fieldnames or [])
        if missing: raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")
        seen = set()
        for number, raw in enumerate(reader, 2):
            row = {"date": _date(raw["date"]), "competition": raw["competition"].strip(),
                   "home_team": raw["home_team"].strip(), "away_team": raw["away_team"].strip()}
            # Training and holdout labels must be observed historical results.
            # Future-dated rows can otherwise shift chronological split boundaries
            # into the future and contaminate current deployment-readiness reports.
            if row["date"].date() > datetime.now().date():
                quarantined_future_rows.append({
                    "csv_row": number,
                    "date": row["date"].date().isoformat(),
                    "competition": row["competition"],
                    "home_team": row["home_team"],
                    "away_team": row["away_team"],
                    "reason": "Future-dated fixture is not an observed historical result.",
                })
                continue
            if not all(row[k] for k in ("competition", "home_team", "away_team")):
                raise ValueError(f"Empty competition/team at CSV row {number}")
            identity = (row["date"].date(), " ".join(row["competition"].casefold().split()),
                        " ".join(row["home_team"].casefold().split()),
                        " ".join(row["away_team"].casefold().split()))
            if identity in seen:
                raise ValueError(f"Duplicate match identity at CSV row {number}: {identity}")
            seen.add(identity)
            for feature, (home_key, away_key, _) in FEATURES.items():
                for key in (home_key, away_key):
                    value = raw.get(key, "")
                    if value in (None, ""):
                        row[key] = None
                        continue
                    try:
                        numeric = float(value)
                    except (TypeError, ValueError):
                        raise ValueError(f"Invalid {key} at CSV row {number}") from None
                    if not math.isfinite(numeric) or numeric < 0 or not numeric.is_integer():
                        raise ValueError(f"{key} must be a finite non-negative whole-number count at CSV row {number}")
                    row[key] = int(numeric)
            first5 = raw.get("first5_goal", "")
            if first5 in (None, ""):
                row["first5_goal"] = None
            elif str(first5).strip() in ("0", "1"):
                row["first5_goal"] = int(first5)
            else:
                raise ValueError(f"first5_goal must be exactly 0 or 1 at CSV row {number}")
            rows.append(row)
    rows.sort(key=lambda r: (r["date"], r["competition"].casefold(),
                             r["home_team"].casefold(), r["away_team"].casefold()))
    if quarantined_future_rows and quarantine_path is None:
        raise ValueError(
            f"{len(quarantined_future_rows)} future-dated rows were quarantined; "
            "a quarantine_path is required to preserve the audit record."
        )
    if quarantine_path is not None:
        quarantine_file = Path(quarantine_path)
        quarantine_file.parent.mkdir(parents=True, exist_ok=True)
        quarantine_file.write_text(json.dumps({
            "generated_at_utc": datetime.now().astimezone().isoformat(),
            "quarantined_row_count": len(quarantined_future_rows),
            "rows": quarantined_future_rows,
        }, indent=2), encoding="utf-8")
    if len(rows) < 200: raise ValueError("At least 200 match rows are required.")
    return rows

def _pois(rate, maximum=40):
    values = [math.exp(-rate) * rate**k / math.factorial(k) for k in range(maximum + 1)]
    total = sum(values)
    return [v / total for v in values]

def _over_sum_probability(home_rate, away_rate, line):
    a, b = _pois(home_rate), _pois(away_rate)
    return sum(x*y for i,x in enumerate(a) for j,y in enumerate(b) if i+j > line)

class _Calibrator:
    """Regularised Platt scaling fitted with damped Newton steps and line search."""
    def __init__(self, slope=1.0, intercept=0.0):
        self.slope, self.intercept = float(slope), float(intercept)

    def predict(self, p):
        p = min(max(float(p), 1e-6), 1-1e-6)
        z = max(-30, min(30, self.slope*math.log(p/(1-p))+self.intercept))
        return 1/(1+math.exp(-z))

    @staticmethod
    def _objective(slope, intercept, xs, ys):
        total = 0.0
        for x, y in zip(xs, ys):
            z = max(-30.0, min(30.0, slope*x + intercept))
            total += max(z, 0.0) - y*z + math.log1p(math.exp(-abs(z)))
        return total / len(xs) + 0.001 * (slope - 1.0) ** 2

    def fit(self, ps, ys):
        if len(ps) < 30 or len(ps) != len(ys) or len(set(ys)) < 2:
            raise ValueError("Calibration needs 30+ examples from both outcome classes.")
        xs = [
            math.log(min(max(float(p), 1e-6), 1-1e-6) /
                     (1-min(max(float(p), 1e-6), 1-1e-6)))
            for p in ps
        ]
        if any(not math.isfinite(x) for x in xs) or any(y not in (0, 1) for y in ys):
            raise ValueError("Calibration inputs must be finite probabilities and binary labels.")

        slope, intercept = 1.0, 0.0
        current = self._objective(slope, intercept, xs, ys)
        for _ in range(100):
            g_s = g_i = h_ss = h_si = h_ii = 0.0
            n = len(xs)
            for x, y in zip(xs, ys):
                z = max(-30.0, min(30.0, slope*x + intercept))
                q = 1.0 / (1.0 + math.exp(-z))
                w = max(q * (1.0 - q), 1e-9)
                error = q - y
                g_s += error * x
                g_i += error
                h_ss += w * x * x
                h_si += w * x
                h_ii += w
            g_s = g_s / n + 0.002 * (slope - 1.0)
            g_i /= n
            h_ss = h_ss / n + 0.002 + 1e-9
            h_si /= n
            h_ii = h_ii / n + 1e-9
            determinant = h_ss * h_ii - h_si * h_si
            if not math.isfinite(determinant) or determinant <= 1e-12:
                break
            step_s = (h_ii * g_s - h_si * g_i) / determinant
            step_i = (h_ss * g_i - h_si * g_s) / determinant
            if max(abs(step_s), abs(step_i)) < 1e-8:
                break

            accepted = False
            scale = 1.0
            for _ in range(30):
                candidate_s = max(-10.0, min(10.0, slope - scale * step_s))
                candidate_i = max(-10.0, min(10.0, intercept - scale * step_i))
                candidate = self._objective(candidate_s, candidate_i, xs, ys)
                if math.isfinite(candidate) and candidate <= current + 1e-12:
                    slope, intercept, current = candidate_s, candidate_i, candidate
                    accepted = True
                    break
                scale *= 0.5
            if not accepted:
                break
        self.slope, self.intercept = slope, intercept
        return self

class IndependentEventModel:
    """Competition-specific, recency-weighted home/away team event-rate model."""
    def __init__(self, decay=.94, shrinkage=5.0):
        self.decay, self.shrinkage = float(decay), float(shrinkage)
        self.competitions, self.calibrators, self.samples = {}, {}, {}
        self.market_gates = {}
    def _state(self, comp, team):
        return self.competitions.setdefault(comp, {}).setdefault(team, {
            "home_for": {f: [] for f in FEATURES}, "home_against": {f: [] for f in FEATURES},
            "away_for": {f: [] for f in FEATURES}, "away_against": {f: [] for f in FEATURES},
            "played": 0, "home_first5": [], "away_first5": []})
    @staticmethod
    def _sum_count(values):
        """Return unweighted totals for either raw or compact event histories."""
        if isinstance(values, dict) and values.get("_compact") is True:
            return float(values["sum"]), int(values["count"])
        return float(sum(values)), len(values)

    def _mean(self, values, prior):
        if isinstance(values, dict) and values.get("_compact") is True:
            if not values["count"]:
                return prior
            return (values["weighted_sum"] + prior*self.shrinkage) / (values["weight_sum"] + self.shrinkage)
        if not values: return prior
        weights = [self.decay ** (len(values)-1-i) for i in range(len(values))]
        return (sum(v*w for v,w in zip(values,weights))+prior*self.shrinkage)/(sum(weights)+self.shrinkage)

    def _append_value(self, values, value):
        """Append to raw training histories or update a compact loaded state."""
        if isinstance(values, dict) and values.get("_compact") is True:
            values["weighted_sum"] = self.decay * values["weighted_sum"] + float(value)
            values["weight_sum"] = self.decay * values["weight_sum"] + 1.0
            values["sum"] += float(value)
            values["count"] += 1
        else:
            values.append(value)

    def _compact_values(self, values):
        if isinstance(values, dict) and values.get("_compact") is True:
            return dict(values)
        weights = [self.decay ** (len(values)-1-i) for i in range(len(values))]
        return {
            "_compact": True,
            "weighted_sum": sum(v*w for v, w in zip(values, weights)),
            "weight_sum": sum(weights),
            "sum": sum(values),
            "count": len(values),
        }

    def _compact_team_state(self, state):
        return {
            "home_for": {feature: self._compact_values(values) for feature, values in state["home_for"].items()},
            "home_against": {feature: self._compact_values(values) for feature, values in state["home_against"].items()},
            "away_for": {feature: self._compact_values(values) for feature, values in state["away_for"].items()},
            "away_against": {feature: self._compact_values(values) for feature, values in state["away_against"].items()},
            "played": state["played"],
            "home_first5": self._compact_values(state["home_first5"]),
            "away_first5": self._compact_values(state["away_first5"]),
        }
    def predict(self, competition, home, away, country=None):
        raw_comp = str(competition).strip()
        comp = raw_comp if raw_comp in self.competitions else None
        if comp is None:
            def norm(value):
                normalized = unicodedata.normalize("NFKD", str(value).casefold())
                return "".join(ch for ch in normalized
                               if not unicodedata.combining(ch) and ch.isalnum())
            suffix = norm(raw_comp)
            country_codes = {
                "algeria": "ALG", "argentina": "ARG", "australia": "AUS",
                "austria": "AUT", "belgium": "BEL", "brazil": "BRA",
                "bulgaria": "BUL", "canada": "CAN", "chile": "CHI",
                "china": "CHN", "colombia": "COL", "croatia": "CRO",
                "czech republic": "CZE", "czechia": "CZE", "denmark": "DEN",
                "england": "ENG", "estonia": "EST", "finland": "FIN",
                "france": "FRA", "germany": "GER", "greece": "GRE",
                "hungary": "HUN", "iceland": "ISL", "india": "IND",
                "indonesia": "IDN", "ireland": "IRL", "republic of ireland": "IRL",
                "albania": "ALB", "algeria": "ALG", "andorra": "AND",
                "armenia": "ARM", "azerbaijan": "AZE", "belarus": "BLR",
                "bosnia and herzegovina": "BIH", "ghana": "GHA", "gibraltar": "GIB",
                "kenya": "KEN", "kosovo": "KVX", "liechtenstein": "LIE",
                "luxembourg": "LUX", "malawi": "MWI", "malta": "MLT",
                "moldova": "MDA", "montenegro": "MNE", "north macedonia": "MKD",
                "northern ireland": "NIR", "rwanda": "RWA", "san marino": "SMR",
                "senegal": "SEN", "tanzania": "TAN", "uganda": "UGA",
                "zambia": "ZAM", "zimbabwe": "ZIM", "wales": "WAL",
                "israel": "ISR", "italy": "ITA", "italia": "ITA",
                "japan": "JPN", "latvia": "LVA", "lithuania": "LTU",
                "mexico": "MEX", "morocco": "MAR", "nigeria": "NGA",
                "egypt": "EGY", "saudi arabia": "SAU", "costa rica": "CRC",
                "cyprus": "CYP", "el salvador": "SLV", "united arab emirates": "UAE",
                "uae": "UAE", "peru": "PER", "uruguay": "URU", "ecuador": "ECU",
                "paraguay": "PAR", "bolivia": "BOL", "venezuela": "VEN",
                "panama": "PAN", "honduras": "HON",
                "netherlands": "NED", "portugal": "POR",
                "new zealand": "NZL", "northern ireland": "NIR", "norway": "NOR",
                "poland": "POL", "romania": "ROU", "russia": "RUS",
                "scotland": "SCO", "serbia": "SRB", "slovakia": "SVK",
                "slovenia": "SVN", "south africa": "RSA", "south korea": "KOR",
                "korea republic": "KOR", "spain": "ESP", "sweden": "SWE",
                "switzerland": "SUI", "turkey": "TUR", "turkiye": "TUR",
                "ukraine": "UKR", "usa": "USA", "united states": "USA",
                "united states of america": "USA", "wales": "WAL",
            }
            country_value = str(country or "").strip().casefold()
            code = country_codes.get(country_value) or country_codes.get(norm(country_value))
            matches = []
            for key in self.competitions:
                candidates = [norm(key)]
                prefix, separator, remainder = key.partition("_")
                if separator:
                    parts = remainder.split("_")
                    # IDs such as ENG_2_championship and GER_3_3-liga
                    # include a numeric tier before the actual competition.
                    if len(parts) > 1 and parts[0].isdigit():
                        remainder = "_".join(parts[1:])
                    candidates.append(norm(remainder.replace("-", " ")))
                if suffix in candidates:
                    matches.append(key)
            if code:
                matches = [key for key in matches if key.startswith(code + "_")]
                country_alias = COUNTRY_COMPETITION_ALIASES.get((code, suffix))
                if country_alias in self.competitions:
                    matches = [country_alias]
            if len(matches) == 1:
                comp = matches[0]
            elif len(matches) > 1:
                raise ValueError(
                    f"Insufficient independent event history: no unambiguous historical competition match (ambiguous) for: {raw_comp}"
                )
            else:
                # Broad historical aliases are a fallback only. Prefer a
                # country-specific, tier-specific competition whenever present.
                alias = COMPETITION_ALIASES.get(raw_comp.casefold())
                if alias in self.competitions:
                    comp = alias
        if comp is None:
            raise ValueError(
                f"Insufficient independent event history: no unambiguous historical competition match for: {raw_comp}"
            )
        teams = self.competitions.get(comp, {})
        # League baseline is built only from the selected competition's history.
        baseline = {}
        for feature, (hk, ak, _) in FEATURES.items():
            hf_sum = hf_count = af_sum = af_count = 0
            for team_state in teams.values():
                total, count = self._sum_count(team_state["home_for"][feature])
                hf_sum += total; hf_count += count
                total, count = self._sum_count(team_state["away_for"][feature])
                af_sum += total; af_count += count
            baseline[feature] = (
                hf_sum / hf_count if hf_count else None,
                af_sum / af_count if af_count else None,
            )
        empty_state = {"home_for": {f: [] for f in FEATURES}, "home_against": {f: [] for f in FEATURES},
                       "away_for": {f: [] for f in FEATURES}, "away_against": {f: [] for f in FEATURES},
                       "played": 0, "home_first5": [], "away_first5": []}
        h = teams.get(home) or empty_state
        a = teams.get(away) or empty_state
        output = {"competition": comp, "team_sample": {"home": h["played"], "away": a["played"]},
                  "market_gates": self.market_gates.get(comp, {})}
        available = 0
        first5_home_sum = first5_home_count = first5_away_sum = first5_away_count = 0
        for team_state in teams.values():
            total, count = self._sum_count(team_state["home_first5"])
            first5_home_sum += total; first5_home_count += count
            total, count = self._sum_count(team_state["away_first5"])
            first5_away_sum += total; first5_away_count += count
        if (first5_home_count >= MIN_FEATURE_HISTORY and first5_away_count >= MIN_FEATURE_HISTORY
                and self._sum_count(h["home_first5"])[1] >= 5
                and self._sum_count(a["away_first5"])[1] >= 5):
            prior5 = (first5_home_sum + first5_away_sum) / (first5_home_count + first5_away_count)
            h5 = self._mean(h["home_first5"], prior5)
            a5 = self._mean(a["away_first5"], prior5)
            raw5 = max(.001, min(.999, (h5 + a5) / 2))
            cal5 = self.calibrators.get(comp, {}).get("first5_goal_yes") or self.calibrators.get("__global__", {}).get("first5_goal_yes")
            calibrated5 = cal5.predict(raw5) if cal5 else raw5
            gate = self.market_gates.get(comp, self.market_gates.get("*", {})).get("first5_goal")
            output["first5_goal_research_estimate"] = calibrated5
            output["first5_goal_research_no_estimate"] = 1.0 - calibrated5
            output["first5_market_eligible"] = gate is True
            if gate is not False:
                output["first5_goal_yes_raw"] = raw5
                output["first5_goal_yes"] = calibrated5
                output["first5_goal_no"] = 1.0 - calibrated5
            available += 1
        for feature, (hk, ak, lines) in FEATURES.items():
            lh, la = baseline[feature]
            if lh is None or la is None:
                continue
            # Do not publish a feature rate until its own competition history
            # has at least 100 labelled matches for this event type.
            home_feature_count = sum(self._sum_count(t["home_for"][feature])[1] for t in teams.values())
            away_feature_count = sum(self._sum_count(t["away_for"][feature])[1] for t in teams.values())
            if home_feature_count < MIN_FEATURE_HISTORY or away_feature_count < MIN_FEATURE_HISTORY:
                continue
            available += 1
            ha = self._mean(h["home_for"][feature], lh)
            hd = self._mean(h["home_against"][feature], la)
            aa = self._mean(a["away_for"][feature], la)
            ad = self._mean(a["away_against"][feature], lh)
            hr = max(.05, min(30, lh*(ha/max(lh,.05))*(ad/max(lh,.05))))
            ar = max(.05, min(30, la*(aa/max(la,.05))*(hd/max(la,.05))))
            output[f"home_{feature}_rate"], output[f"away_{feature}_rate"] = hr, ar
            for line in lines:
                key = f"{feature}_over_{str(line).replace('.', '_')}"
                raw = _over_sum_probability(hr, ar, line)
                cal = self.calibrators.get(comp, {}).get(key)
                output[key] = cal.predict(raw) if cal else raw
        if not available:
            raise ValueError(f"Insufficient independent event history for competition: {comp}")
        return output
    def update(self, row):
        comp, home, away = row["competition"], row["home_team"], row["away_team"]
        h, a = self._state(comp, home), self._state(comp, away)
        h["played"] += 1; a["played"] += 1
        if row.get("first5_goal") is not None:
            self._append_value(h["home_first5"], int(row["first5_goal"]))
            self._append_value(a["away_first5"], int(row["first5_goal"]))
        for feature, (hk, ak, _) in FEATURES.items():
            if row.get(hk) is None or row.get(ak) is None: continue
            self._append_value(h["home_for"][feature], row[hk])
            self._append_value(h["home_against"][feature], row[ak])
            self._append_value(a["away_for"][feature], row[ak])
            self._append_value(a["away_against"][feature], row[hk])
    def to_dict(self):
        compact_competitions = {
            competition: {
                team: self._compact_team_state(state)
                for team, state in teams.items()
            }
            for competition, teams in self.competitions.items()
        }
        return {"version":"independent-event-model-v1","decay":self.decay,
                "shrinkage":self.shrinkage,"competitions":compact_competitions,
                "history_encoding":"decayed_sufficient_statistics_v1",
                "calibrators":{c:{k:{"slope":v.slope,"intercept":v.intercept} for k,v in d.items()}
                               for c,d in self.calibrators.items()}, "market_gates":self.market_gates}
    @classmethod
    def from_dict(cls, data):
        obj=cls(data["decay"],data["shrinkage"]); obj.competitions=data["competitions"]
        obj.calibrators={c:{k:_Calibrator(**v) for k,v in d.items()} for c,d in data.get("calibrators",{}).items()}
        obj.market_gates=data.get("market_gates", {"*": {"first5_goal": False, "reasons": ["Legacy model artifact has no deployment validation"]}})
        return obj

def _score(ps, ys):
    n=len(ys)
    if not n: return {"count":0}
    brier=sum((p-y)**2 for p,y in zip(ps,ys))/n
    logloss=-sum(y*math.log(max(p,1e-9))+(1-y)*math.log(max(1-p,1e-9)) for p,y in zip(ps,ys))/n
    ece=0.0
    for i in range(10):
        group=[(p,y) for p,y in zip(ps,ys) if i/10 <= p < (i+1)/10 or (i==9 and p==1)]
        if group: ece += len(group)/n*abs(sum(p for p,_ in group)/len(group)-sum(y for _,y in group)/len(group))
    return {"count":n,"positive_rate":sum(ys)/n,"brier":brier,"log_loss":logloss,"ece_10_bins":ece}

def train_event_model(rows, decay=0.94, shrinkage=5.0):
    rows=sorted(rows,key=lambda r:r["date"])
    dates_by_comp = {comp: sorted({r["date"].date() for r in rows if r["competition"] == comp})
                     for comp in {r["competition"] for r in rows}}
    if len(rows)<200: raise ValueError("Need at least 200 match rows.")
    splits = {}
    for comp, dates in dates_by_comp.items():
        if len(dates) < 30:
            splits[comp] = None
        else:
            splits[comp] = (dates[int(.60*len(dates))], dates[int(.80*len(dates))])
    model=IndependentEventModel(decay=decay, shrinkage=shrinkage)
    cal_data, test_data = defaultdict(list), defaultdict(list)
    train_first5_y = defaultdict(list)
    train_market_y = defaultdict(list)
    grouped=defaultdict(list)
    for row in rows: grouped[row["date"].date()].append(row)
    for day in sorted(grouped):
        batch=grouped[day]
        predictions=[]
        for row in batch:
            try: predictions.append((row,model.predict(row["competition"],row["home_team"],row["away_team"])))
            except ValueError: predictions.append((row,None))
        for row,pred in predictions:
            split = splits.get(row["competition"])
            if split is not None:
                train_end, cal_end = split
                if day < train_end:
                    if row.get("first5_goal") is not None:
                        train_first5_y[row["competition"]].append(int(row["first5_goal"]))
                    for feature, (hk, ak, lines) in FEATURES.items():
                        if row.get(hk) is None or row.get(ak) is None:
                            continue
                        for line in lines:
                            key = f"{feature}_over_{str(line).replace('.', '_')}"
                            train_market_y[(row["competition"], key)].append(int(row[hk] + row[ak] > line))
                if pred is not None and train_end <= day < cal_end:
                    cal_data[row["competition"]].append((row,pred))
                if pred is not None and day >= cal_end:
                    test_data[row["competition"]].append((row,pred))
        for row in batch: model.update(row)
    global_p5, global_y5 = [], []
    for items in cal_data.values():
        for row, pred in items:
            if row.get("first5_goal") is not None and "first5_goal_yes" in pred:
                global_p5.append(pred["first5_goal_yes"]); global_y5.append(int(row["first5_goal"]))
    if len(global_p5) >= 50 and min(sum(global_y5), len(global_y5)-sum(global_y5)) >= 10:
        model.calibrators["__global__"] = {"first5_goal_yes": _Calibrator().fit(global_p5, global_y5)}
    reports={}
    for comp, items in cal_data.items():
        comp_cals={}
        for feature, (hk,ak,lines) in FEATURES.items():
            for line in lines:
                key=f"{feature}_over_{str(line).replace('.', '_')}"
                ps,ys=[],[]
                for row,pred in items:
                    if f"home_{feature}_rate" not in pred or row.get(hk) is None or row.get(ak) is None: continue
                    ps.append(_over_sum_probability(pred[f"home_{feature}_rate"],pred[f"away_{feature}_rate"],line))
                    ys.append(int(row[hk]+row[ak]>line))
                if len(ps)>=30 and len(set(ys))==2:
                    comp_cals[key]=_Calibrator().fit(ps,ys)
        model.calibrators[comp]=comp_cals
        p5, y5 = [], []
        for row, pred in items:
            if row.get("first5_goal") is not None and "first5_goal_yes" in pred:
                p5.append(pred["first5_goal_yes"]); y5.append(int(row["first5_goal"]))
        if len(p5) >= 50 and len(set(y5)) == 2 and min(sum(y5), len(y5)-sum(y5)) >= 10:
            model.calibrators[comp]["first5_goal_yes"] = _Calibrator().fit(p5, y5)
        raw5, cal5, ytest5 = [], [], []
        for row, pred in test_data.get(comp, []):
            if row.get("first5_goal") is None or "first5_goal_yes" not in pred: continue
            p = pred["first5_goal_yes"]; raw5.append(p); ytest5.append(int(row["first5_goal"]))
            calibrator = model.calibrators.get(comp, {}).get("first5_goal_yes") or model.calibrators.get("__global__", {}).get("first5_goal_yes") or _Calibrator()
            cal5.append(calibrator.predict(p))
        base_rate = (sum(train_first5_y[comp]) / len(train_first5_y[comp])) if train_first5_y[comp] else None
        baseline = _score([base_rate] * len(ytest5), ytest5) if base_rate is not None and ytest5 else {"count":0}
        reports[comp]={"first5_goal_yes_no":{"raw":_score(raw5,ytest5),"calibrated":_score(cal5,ytest5),
          "training_base_rate_baseline":baseline,"calibration_sample_count":len(p5),
          "calibration_positive_count":sum(y5),"calibration_negative_count":len(y5)-sum(y5),
          "calibration_source":"competition" if "first5_goal_yes" in model.calibrators.get(comp,{}) else ("pooled_competitions" if "first5_goal_yes" in model.calibrators.get("__global__",{}) else "none")}}
        latest_date = max(r["date"].date() for r in rows if r["competition"] == comp)
        age_days = (datetime.now().date() - latest_date).days
        first5_label_dates = [
            r["date"].date() for r in rows
            if r["competition"] == comp and r.get("first5_goal") is not None
        ]
        latest_first5_label_date = max(first5_label_dates) if first5_label_dates else None
        first5_age_days = (
            (datetime.now().date() - latest_first5_label_date).days
            if latest_first5_label_date else None
        )
        feature_gates = {}
        for feature,(hk,ak,lines) in FEATURES.items():
            labelled_dates = [
                r["date"].date() for r in rows
                if r["competition"] == comp and r.get(hk) is not None and r.get(ak) is not None
            ]
            latest_label_date = max(labelled_dates) if labelled_dates else None
            market_age_days = (
                (datetime.now().date() - latest_label_date).days
                if latest_label_date else None
            )
            reports[comp][feature]={}
            for line in lines:
                key=f"{feature}_over_{str(line).replace('.', '_')}"
                raw,cal,ys=[],[],[]
                for row,pred in test_data.get(comp,[]):
                    if f"home_{feature}_rate" not in pred or row.get(hk) is None or row.get(ak) is None: continue
                    p=_over_sum_probability(pred[f"home_{feature}_rate"],pred[f"away_{feature}_rate"],line)
                    raw.append(p); ys.append(int(row[hk]+row[ak]>line))
                    cal.append(model.calibrators.get(comp,{}).get(key,_Calibrator()).predict(p))
                cal_ps, cal_ys = [], []
                for row,pred in cal_data.get(comp,[]):
                    if f"home_{feature}_rate" not in pred or row.get(hk) is None or row.get(ak) is None: continue
                    p=_over_sum_probability(pred[f"home_{feature}_rate"],pred[f"away_{feature}_rate"],line)
                    cal_ps.append(p); cal_ys.append(int(row[hk]+row[ak]>line))
                training_labels = train_market_y.get((comp,key),[])
                base_rate = sum(training_labels)/len(training_labels) if training_labels else None
                baseline = _score([base_rate]*len(ys),ys) if base_rate is not None and ys else {"count":0}
                raw_metrics = _score(raw, ys)
                calibrated_metrics = _score(cal, ys)
                reasons=[]
                if calibrated_metrics.get("count",0)<50: reasons.append("fewer than 50 out-of-sample matches")
                if (raw_metrics.get("count", 0) and
                        calibrated_metrics.get("brier", float("inf")) > raw_metrics.get("brier", float("inf")) + 1e-12):
                    reasons.append("calibration worsens out-of-sample Brier score versus raw model")
                if (raw_metrics.get("count", 0) and
                        calibrated_metrics.get("log_loss", float("inf")) > raw_metrics.get("log_loss", float("inf")) + 1e-12):
                    reasons.append("calibration worsens out-of-sample log loss versus raw model")
                if not baseline.get("count") or calibrated_metrics.get("brier",1)>=baseline.get("brier",0):
                    reasons.append("Brier score does not beat training-rate baseline")
                if not baseline.get("count") or calibrated_metrics.get("log_loss",1)>=baseline.get("log_loss",0):
                    reasons.append("log loss does not beat training-rate baseline")
                if calibrated_metrics.get("ece_10_bins",1)>0.05: reasons.append("ECE exceeds 0.05")
                if len(cal_ps)<30 or len(set(cal_ys))<2: reasons.append("insufficient calibration sample")
                if latest_label_date is None:
                    reasons.append("no independently labelled market history")
                elif market_age_days > 365:
                    reasons.append("historical data is older than 365 days")
                gate={
                    "passed":not reasons,"sport_id":"sr:sport:1","market_key":key,"test_matches":calibrated_metrics.get("count",0),
                    "calibration_matches":len(cal_ps),"brier":calibrated_metrics.get("brier"),
                    "baseline_brier":baseline.get("brier"),"log_loss":calibrated_metrics.get("log_loss"),
                    "baseline_log_loss":baseline.get("log_loss"),"ece":calibrated_metrics.get("ece_10_bins"),
                    "data_age_days":market_age_days,
                    "latest_label_date":latest_label_date.isoformat() if latest_label_date else None,
                    "latest_competition_fixture_date":latest_date.isoformat(),
                    "reasons":reasons
                }
                feature_gates[key]=gate
                reports[comp][key]={"raw":raw_metrics,"calibrated":calibrated_metrics,
                    "training_base_rate_baseline":baseline,"calibration_matches":len(cal_ps),
                    "deployment_gate":gate}
        metric = reports[comp]["first5_goal_yes_no"]
        base, calibrated = metric["training_base_rate_baseline"], metric["calibrated"]
        raw5_metrics = metric["raw"]
        reasons = []
        if calibrated.get("count", 0) < 50: reasons.append("fewer than 50 out-of-sample matches")
        if (raw5_metrics.get("count", 0) and
                calibrated.get("brier", float("inf")) > raw5_metrics.get("brier", float("inf")) + 1e-12):
            reasons.append("calibration worsens out-of-sample Brier score versus raw model")
        if (raw5_metrics.get("count", 0) and
                calibrated.get("log_loss", float("inf")) > raw5_metrics.get("log_loss", float("inf")) + 1e-12):
            reasons.append("calibration worsens out-of-sample log loss versus raw model")
        if not base.get("count") or calibrated.get("brier", 1) >= base.get("brier", 0): reasons.append("Brier score does not beat training-rate baseline")
        if not base.get("count") or calibrated.get("log_loss", 1) >= base.get("log_loss", 0): reasons.append("log loss does not beat training-rate baseline")
        if calibrated.get("ece_10_bins", 1) > 0.05: reasons.append("ECE exceeds 0.05")
        if metric.get("calibration_source") == "none": reasons.append("no adequately sampled calibration")
        if latest_first5_label_date is None:
            reasons.append("no independently labelled first-five-minute history")
        elif first5_age_days > 365:
            reasons.append("historical data is older than 365 days")
        eligible = not reasons
        model.market_gates[comp] = {
            "first5_goal": eligible,
            "latest_data_date": latest_date.isoformat(),
            "latest_first5_label_date": latest_first5_label_date.isoformat() if latest_first5_label_date else None,
            "first5_data_age_days": first5_age_days,
            "data_age_days": age_days,
            "test_matches": calibrated.get("count", 0),
            "reasons": reasons,
            **feature_gates,
        }
        metric["deployment_gate"] = model.market_gates[comp]
    for comp in model.competitions:
        model.market_gates.setdefault(comp, {"first5_goal": False, "reasons": ["No adequate first-five holdout report"]})
    return {"model":model,"sample":{"total":len(rows),"competition_splits":{comp:({"train_end_exclusive":v[0].isoformat(),"calibration_end_exclusive":v[1].isoformat(),"test_start":v[1].isoformat()} if v else None) for comp,v in splits.items()}},
            "competition_metrics":reports,
            "method":"competition-specific event rates; chronological 60/20/20 prequential evaluation; same-date batches are predicted before updates; earlier settled test outcomes may update later test rows; calibration is fit only on the middle slice; final test is not used for hyperparameter selection"}
