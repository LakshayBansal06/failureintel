"""Deterministic synthetic maintenance casebook.

Everything produced here is SYNTHETIC (provenance="synthetic"). It is generated from documented
rules (services/core/domain.py OUTCOME_MATRIX / ACTION_POLICY) with a fixed seed so that the
same inputs always produce the same casebook. It is not real operational history.
"""

from __future__ import annotations

import heapq
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from services.core.domain import (
    ACTION_POLICY,
    ACTION_TYPES,
    ASSET_COMPONENTS,
    BEARINGS,
    FAILURE_MODES,
    FM_BY_ID,
    NEGATIVE_OUTCOMES,
    OUTCOME_MATRIX,
    SYMPTOMS,
)

START = datetime(2023, 1, 1)
END = datetime(2025, 12, 20)
SENSOR_CLASS_FM = {"outer_race": "FM-ORD", "inner_race": "FM-IRD", "rolling_element": "FM-RED",
                   "unbalance": "FM-UNB", "misalignment": "FM-MIS"}

SITE = {"site_id": "S-KW", "name": "Kestrel Works", "location": "Synthetic demonstration site"}
LINES = [
    ("L1", "Line 1 · Stock preparation", "Pulping and stock transfer", [("motor", 6), ("pump", 5), ("gearbox", 3)]),
    ("L2", "Line 2 · Cooling water", "Cooling water circulation", [("motor", 4), ("pump", 7), ("fan", 2)]),
    ("L3", "Line 3 · Drying & ventilation", "Dryer section and exhaust", [("motor", 4), ("gearbox", 2), ("fan", 7), ("pump", 2)]),
]
PREFIX = {"motor": "MTR", "pump": "PMP", "gearbox": "GBX", "fan": "FAN"}
MODELS = {
    "motor": [
        {"model": "HM-280 TEFC", "manufacturer": "Halvik Motors", "de": "6316-C3", "nde": "6312-C3", "rpm": 1485, "kw": 90},
        {"model": "HM-225 TEFC", "manufacturer": "Halvik Motors", "de": "6312-C3", "nde": "6309-C3", "rpm": 1480, "kw": 45},
    ],
    "pump": [
        {"model": "CP-150 end-suction", "manufacturer": "Corran Pumpworks", "de": "NU312-ECP", "nde": "6312-C3", "rpm": 1480, "kw": 55},
        {"model": "CP-80 end-suction", "manufacturer": "Corran Pumpworks", "de": "6309-C3", "nde": "6309-C3", "rpm": 2950, "kw": 22},
    ],
    "gearbox": [
        {"model": "VG-4 helical", "manufacturer": "Vestergaard Gear", "de": "22216-E", "nde": "22216-E", "rpm": 1480, "kw": 75},
    ],
    "fan": [
        {"model": "TF-1250 centrifugal", "manufacturer": "Tarnow Air", "de": "22216-E", "nde": "22216-E", "rpm": 990, "kw": 110},
        {"model": "TF-800 axial", "manufacturer": "Tarnow Air", "de": "6309-C3", "nde": "6309-C3", "rpm": 1470, "kw": 30},
    ],
}
ROLE_NAMES = {
    "motor": ["Pulper drive motor", "Refiner motor", "Agitator motor", "Conveyor drive motor", "Feed pump motor",
              "Screen drive motor", "Cooling tower motor", "Circulation motor", "Dryer drive motor", "Exhaust fan motor"],
    "pump": ["Stock transfer pump", "Dilution water pump", "White water pump", "Cooling water pump", "Condensate pump",
             "Booster pump", "Make-up water pump", "Seal water pump"],
    "gearbox": ["Pulper gearbox", "Agitator gearbox", "Conveyor gearbox", "Dryer cylinder gearbox"],
    "fan": ["Hood exhaust fan", "Supply air fan", "Cooling tower fan", "Pocket ventilation fan", "Dust extraction fan"],
}
FM_WEIGHTS = {
    "motor": {"FM-ORD": 3, "FM-IRD": 2, "FM-RED": 1, "FM-LUB": 2, "FM-OVG": 1, "FM-MIS": 2, "FM-UNB": 2,
              "FM-LOOSE": 1, "FM-EDM": 2, "FM-CONT": 1, "FM-SOFT": 1},
    "pump": {"FM-ORD": 2, "FM-IRD": 1, "FM-LUB": 2, "FM-MIS": 3, "FM-SEAL": 3, "FM-CAV": 3, "FM-LOOSE": 1,
             "FM-CONT": 2, "FM-OVG": 1, "FM-SOFT": 1},
    "gearbox": {"FM-ORD": 1, "FM-IRD": 1, "FM-GEAR": 3, "FM-LUB": 2, "FM-MIS": 2, "FM-OVG": 1, "FM-CONT": 1},
    "fan": {"FM-ORD": 2, "FM-RED": 1, "FM-UNB": 4, "FM-LUB": 2, "FM-LOOSE": 2, "FM-MIS": 1, "FM-CONT": 1},
}
COMP_ABBR = {"bearing": "BRG", "shaft": "SHF", "rotor": "ROT", "coupling": "CPL", "impeller": "IMP",
             "mechanical_seal": "MSL", "seal": "SEL", "gear_set": "GRS", "fan_wheel": "FWH", "housing": "HSG"}
SEVERITY_W = {"low": 0.25, "medium": 0.4, "high": 0.25, "critical": 0.1}
VERIFY_SOURCES = ["vibration survey", "visual inspection", "oil analysis", "thermography", "operator report"]
TECH_ROLES = ["maintenance technician", "millwright", "electrician", "vibration analyst", "reliability engineer"]
SWAP_ACTIONS = {"bearing_replacement": "bearing", "impeller_replacement": "impeller", "gear_replacement": "gear_set",
                "seal_replacement": "mechanical_seal", "shaft_grounding": "bearing"}


@dataclass
class Casebook:
    site: dict
    lines: list[dict]
    assets: list[dict] = field(default_factory=list)
    components: list[dict] = field(default_factory=list)
    failure_modes: list[dict] = field(default_factory=list)
    incidents: list[dict] = field(default_factory=list)
    hypotheses: list[dict] = field(default_factory=list)
    interventions: list[dict] = field(default_factory=list)
    outcomes: list[dict] = field(default_factory=list)
    contradictions: list[dict] = field(default_factory=list)
    sensor_scenarios: list[dict] = field(default_factory=list)
    documents: list[dict] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {k: len(v) for k, v in self.__dict__.items() if isinstance(v, list)}


def _wchoice(rng: random.Random, weights: dict[str, float]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys], k=1)[0]


class _Gen:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.cb = Casebook(site=dict(SITE, provenance="synthetic"), lines=[])
        self.comp_versions: dict[tuple[str, str, str], list[dict]] = {}
        self.inc_seq = 0
        self.iv_seq = 0
        self.wo_seq = 24000
        self.swaps = 0

    # ------------------------------------------------------------------ assets
    def build_assets(self) -> None:
        rng = self.rng
        for line_id, name, process, plan in LINES:
            self.cb.lines.append({"line_id": line_id, "site_id": SITE["site_id"], "name": name, "process": process})
            idx = 1
            for atype, count in plan:
                for _ in range(count):
                    m = rng.choice(MODELS[atype])
                    aid = f"{PREFIX[atype]}-{line_id[1]}{idx:02d}"
                    idx += 1
                    commissioned = datetime(rng.randint(2012, 2021), rng.randint(1, 12), rng.randint(1, 28))
                    vfd = atype == "motor" and rng.random() < 0.5
                    asset = {
                        "asset_id": aid,
                        "name": f"{rng.choice(ROLE_NAMES[atype])} {aid.split('-')[1]}",
                        "asset_type": atype, "model": m["model"], "manufacturer": m["manufacturer"],
                        "site_id": SITE["site_id"], "line_id": line_id, "commissioned_at": commissioned,
                        "status": "in_service", "criticality": rng.choices("ABC", weights=[3, 5, 2])[0],
                        "rated_speed_rpm": float(m["rpm"]), "rated_power_kw": float(m["kw"]),
                        "access_level": "internal", "provenance": "synthetic",
                        "attributes": {"vfd": vfd, "bearing_de": m["de"], "bearing_nde": m["nde"],
                                       "lubrication": "grease" if atype != "gearbox" else "oil bath",
                                       "relube_interval_days": rng.choice([60, 90, 120])},
                    }
                    self.cb.assets.append(asset)
                    for ctype, pos in ASSET_COMPONENTS[atype]:
                        if atype == "fan" and ctype == "rotor":
                            continue
                        part = ""
                        spec: dict = {}
                        if ctype == "bearing":
                            part = m["de"] if pos == "DE" else m["nde"]
                            g = BEARINGS[part]
                            spec = {"designation": part, "n_elements": g.n_elements, "ball_d_mm": g.ball_d_mm,
                                    "pitch_d_mm": g.pitch_d_mm, "contact_deg": g.contact_deg,
                                    "fault_orders": {k: round(v, 4) for k, v in g.fault_orders().items()}}
                        elif ctype == "impeller":
                            part = f"IMP-{m['model'].split()[0]}-R1"
                        elif ctype == "gear_set":
                            part = "GS-VG4-31:97"
                            spec = {"teeth_in": 31, "teeth_out": 97}
                        elif ctype == "mechanical_seal":
                            part = "MS-35-SiC"
                        self._add_component(aid, ctype, pos, part, commissioned, spec)

    def _add_component(self, aid, ctype, pos, part, valid_from, spec) -> dict:
        key = (aid, ctype, pos)
        versions = self.comp_versions.setdefault(key, [])
        ver = len(versions) + 1
        cid = f"{aid}-{COMP_ABBR[ctype]}{('-' + pos) if pos else ''}-{ver}"
        parent = f"{aid}-SHF-1" if ctype in ("bearing", "impeller", "fan_wheel", "rotor") else None
        comp = {"component_id": cid, "asset_id": aid, "component_type": ctype, "position": pos,
                "parent_component_id": parent, "part_number": part, "valid_from": valid_from, "valid_to": None,
                "replaced_by": None, "spec": spec, "provenance": "synthetic"}
        versions.append(comp)
        self.cb.components.append(comp)
        return comp

    def component_at(self, aid: str, ctype: str, pos: str, when: datetime) -> dict | None:
        for c in self.comp_versions.get((aid, ctype, pos), []):
            if c["valid_from"] <= when and (c["valid_to"] is None or when < c["valid_to"]):
                return c
        vs = self.comp_versions.get((aid, ctype, pos))
        return vs[-1] if vs else None

    def swap_component(self, comp: dict, when: datetime, new_part: str | None = None) -> dict:
        comp["valid_to"] = when
        spec = dict(comp["spec"])
        part = new_part or comp["part_number"]
        if comp["component_type"] == "bearing" and part in BEARINGS:
            g = BEARINGS[part]
            spec.update({"designation": part, "n_elements": g.n_elements, "ball_d_mm": g.ball_d_mm,
                         "pitch_d_mm": g.pitch_d_mm, "contact_deg": g.contact_deg,
                         "fault_orders": {k: round(v, 4) for k, v in g.fault_orders().items()}})
        new = self._add_component(comp["asset_id"], comp["component_type"], comp["position"], part, when, spec)
        comp["replaced_by"] = new["component_id"]
        self.swaps += 1
        return new

    # --------------------------------------------------------------- incidents
    def _fm_component(self, asset: dict, fm_id: str) -> tuple[str, str]:
        fm = FM_BY_ID[fm_id]
        ctype = fm.component_type
        if ctype == "rotor" and asset["asset_type"] == "fan":
            ctype = "fan_wheel"
        if ctype == "bearing":
            return "bearing", "DE" if self.rng.random() < 0.6 else "NDE"
        return ctype, ""

    def _pick_fm(self, asset: dict) -> str:
        w = dict(FM_WEIGHTS[asset["asset_type"]])
        if not asset["attributes"].get("vfd"):
            w.pop("FM-EDM", None)
        return _wchoice(self.rng, w)

    def new_incident(self, asset: dict, fm_id: str, when: datetime, *, pattern: str, recurrence_of: str | None = None,
                     severity: str | None = None, ctype_pos: tuple[str, str] | None = None) -> dict:
        rng = self.rng
        self.inc_seq += 1
        iid = f"INC-{self.inc_seq:04d}"
        fm = FM_BY_ID[fm_id]
        ctype, pos = ctype_pos or self._fm_component(asset, fm_id)
        comp = self.component_at(asset["asset_id"], ctype, pos, when)
        sym = list(rng.sample(fm.symptoms, k=min(len(fm.symptoms), rng.randint(2, 3))))
        if rng.random() < 0.25:
            extra = rng.choice([s for s in SYMPTOMS if s not in sym])
            sym.append(extra)
        sev = severity or _wchoice(rng, SEVERITY_W)
        rpm = asset["rated_speed_rpm"] * (rng.uniform(0.6, 1.0) if asset["attributes"].get("vfd") else rng.uniform(0.98, 1.0))
        ctx = {"load_pct": round(rng.uniform(55, 100), 1), "speed_rpm": round(rpm, 1),
               "ambient_c": round(rng.uniform(8, 36), 1), "duty": rng.choice(["continuous", "continuous", "intermittent"]),
               "days_since_lubrication": rng.randint(5, 160) if ctype == "bearing" else None}
        where = f"{pos} " if pos else ""
        part_txt = comp["part_number"] if comp and comp["part_number"] else ctype.replace("_", " ")
        sym_txt = ", ".join(SYMPTOMS[s]["terms"][0] for s in sym)
        title = f"{SYMPTOMS[sym[0]]['label']} — {asset['name']} {where}{ctype.replace('_', ' ')}"
        desc = (f"Operator reported {sym_txt} on {asset['asset_id']} ({asset['name']}), {where}{ctype.replace('_', ' ')} "
                f"[{part_txt}]. Load {ctx['load_pct']}%, speed {ctx['speed_rpm']} rpm, ambient {ctx['ambient_c']} °C, "
                f"{ctx['duty']} duty.")
        if recurrence_of:
            desc += f" Symptoms are similar to {recurrence_of} on the same asset."
        inc = {
            "incident_id": iid, "asset_id": asset["asset_id"], "component_id": comp["component_id"] if comp else None,
            "component_type": ctype, "position": pos, "title": title[:200], "description": desc,
            "observed_at": when, "reported_at": when + timedelta(hours=rng.randint(1, 30)),
            "symptoms": sym, "severity": sev, "status": "closed", "operating_context": ctx,
            "confirmed_failure_mode_id": None, "true_failure_mode_id": fm_id, "recurrence_of": recurrence_of,
            "review_status": "reviewed", "retrievable": True,
            "access_level": "restricted" if (sev == "critical" and rng.random() < 0.5) else "internal",
            "provenance": "synthetic", "pattern": pattern,
            "downtime_hours": round({"low": 0.5, "medium": 3, "high": 10, "critical": 30}[sev] * rng.uniform(0.5, 1.8), 1),
        }
        self.cb.incidents.append(inc)
        return inc

    def resolve(self, inc: dict, asset: dict, queue: list, *, learned: bool = False) -> None:
        """Create hypotheses, intervention and outcome for a closed incident; may schedule a follow-up."""
        rng = self.rng
        fm_id = inc["true_failure_mode_id"]
        pattern = inc["pattern"]
        iid = inc["incident_id"]
        # --- cause hypotheses
        others = [f.failure_mode_id for f in FAILURE_MODES
                  if f.failure_mode_id != fm_id and asset["asset_type"] in f.asset_types
                  and (f.failure_mode_id != "FM-EDM" or asset["attributes"].get("vfd"))]
        alt = rng.choice(others)
        hyps = []
        if pattern == "insufficient":
            hyps.append((fm_id, "suspected"))
            hyps.append((alt, "suspected"))
        else:
            hyps.append((fm_id, "confirmed"))
            inc["confirmed_failure_mode_id"] = fm_id
            if pattern == "contradiction":
                inc["wo_stated_cause"] = alt
                hyps.append((alt, "suspected"))
            elif rng.random() < 0.45:
                hyps.append((alt, "ruled_out"))
        for k, (fmid, status) in enumerate(hyps, 1):
            self.cb.hypotheses.append({
                "hypothesis_id": f"HYP-{iid[4:]}-{k}", "incident_id": iid, "failure_mode_id": fmid,
                "cause_text": FM_BY_ID[fmid].name, "status": status,
                "confidence": {"type": "reviewer_assessment", "calibrated": False}, "evidence_refs": [],
                "source": "casebook"})
        # --- intervention
        if pattern == "insufficient":
            action = rng.choice(["monitor_only", "relubrication"])
        else:
            pol = dict(ACTION_POLICY[fm_id])
            if learned:  # after a failed fix the team usually picks the most effective action
                best = max(pol, key=lambda a: OUTCOME_MATRIX.get((fm_id, a), {}).get("verified_successful", 0))
                action = best if rng.random() < 0.7 else _wchoice(rng, pol)
            else:
                action = _wchoice(rng, pol)
        performed = inc["observed_at"] + timedelta(hours=rng.randint(6, 120))
        self.iv_seq += 1
        self.wo_seq += rng.randint(3, 40)
        ivid = f"IV-{self.iv_seq:04d}"
        comp = self.component_at(inc["asset_id"], inc["component_type"], inc["position"], performed)
        parts = []
        if action in SWAP_ACTIONS and comp is not None and comp["component_type"] == SWAP_ACTIONS[action]:
            new_part = None
            if action == "shaft_grounding":
                new_part = "6312-C3-INS"
            elif comp["component_type"] == "bearing" and comp["part_number"] in ("6312-C3",) and rng.random() < 0.3:
                new_part = "NU312-ECP"
            new = self.swap_component(comp, performed, new_part)
            parts = [new["part_number"] or new["component_type"]]
        iv = {"intervention_id": ivid, "incident_id": iid, "asset_id": inc["asset_id"],
              "component_id": comp["component_id"] if comp else None,
              "action": ACTION_TYPES[action], "action_type": action, "performed_at": performed,
              "performed_by": rng.choice(TECH_ROLES), "work_order_ref": f"WO-{self.wo_seq}", "parts_used": parts,
              "provenance": "synthetic"}
        self.cb.interventions.append(iv)
        # --- outcome
        if pattern == "insufficient":
            label = "unknown"
        else:
            label = _wchoice(rng, OUTCOME_MATRIX.get((fm_id, action), {"unknown": 1.0}))
        window = rng.choice([30, 60, 90])
        verified_by = "none" if label == "unknown" else rng.choice(VERIFY_SOURCES)
        obs_end = performed + timedelta(days=window)
        self.cb.outcomes.append({
            "outcome_id": f"OUT-{self.iv_seq:04d}", "intervention_id": ivid, "outcome_label": label,
            "observed_at": obs_end if label != "unknown" else None, "recurrence_window_days": window,
            "observation_start": performed, "observation_end": obs_end, "verification_source": verified_by,
            "reviewer_id": "U-REL-1" if label != "unknown" else None, "review_status": "reviewed",
            "notes": "" if label != "unknown" else "No follow-up measurement recorded; outcome not verified."})
        inc["outcome_label"] = label
        inc["intervention_id"] = ivid
        inc["action_type"] = action
        # --- follow-up incident for negative / partial outcomes
        if label in NEGATIVE_OUTCOMES or label == "temporary_improvement":
            delay = {"recurrence": rng.randint(15, window), "temporary_improvement": window + rng.randint(10, 60),
                     "no_improvement": rng.randint(3, 15), "worsened": rng.randint(2, 10)}[label]
            when = performed + timedelta(days=delay)
            sev = "critical" if label == "worsened" else None
            heapq.heappush(queue, (when, self.rng.random(), "followup", inc["asset_id"], fm_id, iid, sev,
                                   (inc["component_type"], inc["position"])))

    # ------------------------------------------------------------- top level
    def build(self, n_primary: int = 116, cap: int = 180) -> Casebook:
        rng = self.rng
        self.build_assets()
        self.cb.failure_modes = [
            {"failure_mode_id": f.failure_mode_id, "name": f.name, "component_type": f.component_type,
             "description": f.description,
             "signature": {"symptoms": list(f.symptoms), "sensor_indicators": list(f.sensor_indicators),
                           "keywords": list(f.keywords), "asset_types": list(f.asset_types),
                           "sensor_class": f.sensor_class}}
            for f in FAILURE_MODES]
        assets = {a["asset_id"]: a for a in self.cb.assets}
        weights = {a["asset_id"]: {"A": 3, "B": 2, "C": 1}[a["criticality"]] for a in self.cb.assets}

        # sensor scenarios: 14 assets with bearing histories
        sensor_assets = rng.sample([a["asset_id"] for a in self.cb.assets], 14)
        kinds = ["healthy"] * 5 + ["degrading"] * 6 + ["failed"] * 3
        classes = ["outer_race", "inner_race", "rolling_element", "outer_race", "unbalance", "misalignment",
                   "outer_race", "inner_race", "rolling_element"]
        queue: list = []
        ci = 0
        for aid, kind in zip(sensor_assets, kinds, strict=True):
            asset = assets[aid]
            end = datetime(2025, rng.randint(3, 10), rng.randint(1, 28), 9, 0)
            scen = {"asset_id": aid, "kind": kind, "end": end, "start": end - timedelta(days=119),
                    "fault_class": "healthy", "linked_incident": None}
            if kind != "healthy":
                cls = classes[ci]
                ci += 1
                if cls == "unbalance" and asset["asset_type"] not in ("motor", "fan"):
                    cls = "outer_race"
                scen["fault_class"] = cls
                scen["onset"] = end - timedelta(days=rng.randint(35, 70))
                heapq.heappush(queue, (end, rng.random(), "anchor", aid, SENSOR_CLASS_FM[cls], None,
                                       "critical" if kind == "failed" else "high", None))
            self.cb.sensor_scenarios.append(scen)

        span = (END - START).days - 25
        for _ in range(n_primary):
            aid = rng.choices(list(weights), weights=list(weights.values()))[0]
            when = START + timedelta(days=rng.randint(0, span), hours=rng.randint(0, 23))
            heapq.heappush(queue, (when, rng.random(), "primary", aid, self._pick_fm(assets[aid]), None, None, None))

        pattern_w = {"clear": 0.76, "contradiction": 0.12, "insufficient": 0.12}
        open_cut = datetime(2025, 10, 20)
        while queue and len(self.cb.incidents) < cap:
            when, _, kind, aid, fm_id, parent, sev, cpos = heapq.heappop(queue)
            if when > END:
                continue
            asset = assets[aid]
            pattern = "clear" if kind == "anchor" else _wchoice(rng, pattern_w)
            inc = self.new_incident(asset, fm_id, when, pattern=pattern, recurrence_of=parent, severity=sev,
                                    ctype_pos=cpos if cpos else (("bearing", "DE") if kind == "anchor" and
                                                                  FM_BY_ID[fm_id].component_type == "bearing" else None))
            if kind == "anchor":
                for scen in self.cb.sensor_scenarios:
                    if scen["asset_id"] == aid and scen["end"] == when:
                        scen["linked_incident"] = inc["incident_id"]
                        inc["sensor_linked"] = True
            if when >= open_cut and kind != "anchor":
                inc["status"] = rng.choice(["open", "investigating"])
                inc["review_status"] = "pending"
                continue
            self.resolve(inc, asset, queue, learned=parent is not None)

        self.cb.incidents.sort(key=lambda i: i["observed_at"])
        return self.cb


def generate_casebook(seed: int = 20260101) -> Casebook:
    cb = _Gen(seed).build()
    # contradiction ground truth is filled in by the document builder once documents have IDs
    return cb
