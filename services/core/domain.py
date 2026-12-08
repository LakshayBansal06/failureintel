"""Domain vocabulary for rotating machinery and bearings.

Shared by the synthetic casebook generator, rule-based entity extraction, the query parser,
hypothesis generation and the claim verifier, so the whole system uses one controlled vocabulary.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

ASSET_TYPES = ("motor", "pump", "gearbox", "fan")

COMPONENT_TYPES = {
    "bearing": ["bearing", "bearings", "rolling element bearing", "ball bearing", "roller bearing"],
    "shaft": ["shaft"],
    "coupling": ["coupling", "flexible coupling"],
    "rotor": ["rotor"],
    "impeller": ["impeller"],
    "mechanical_seal": ["mechanical seal", "seal face", "pump seal"],
    "seal": ["lip seal", "oil seal", "seal"],
    "gear_set": ["gear set", "gears", "gear mesh", "pinion"],
    "fan_wheel": ["fan wheel", "fan blade", "blades", "impeller wheel"],
    "housing": ["housing", "bearing housing", "frame", "foundation", "baseplate"],
}

ASSET_COMPONENTS = {
    "motor": [("bearing", "DE"), ("bearing", "NDE"), ("shaft", ""), ("rotor", ""), ("coupling", ""), ("housing", "")],
    "pump": [("bearing", "DE"), ("bearing", "NDE"), ("shaft", ""), ("impeller", ""), ("mechanical_seal", ""),
             ("coupling", ""), ("housing", "")],
    "gearbox": [("bearing", "DE"), ("bearing", "NDE"), ("gear_set", ""), ("shaft", ""), ("seal", ""), ("housing", "")],
    "fan": [("bearing", "DE"), ("bearing", "NDE"), ("shaft", ""), ("fan_wheel", ""), ("housing", "")],
}

SYMPTOMS: dict[str, dict] = {
    "vibration_high": {"label": "High overall vibration", "terms": ["high vibration", "vibration high", "elevated vibration", "excessive vibration", "vibration alarm"]},
    "vibration_1x": {"label": "Dominant 1x running-speed vibration", "terms": ["1x", "running speed peak", "once per revolution"]},
    "vibration_2x": {"label": "Elevated 2x vibration", "terms": ["2x", "twice running speed"]},
    "axial_vibration": {"label": "High axial vibration", "terms": ["axial vibration", "axial direction"]},
    "impacting": {"label": "Impacting / high kurtosis", "terms": ["impacting", "impacts", "kurtosis", "spiky waveform"]},
    "noise_grinding": {"label": "Grinding noise", "terms": ["grinding", "grinding noise", "rumbling"]},
    "noise_squeal": {"label": "Squealing noise", "terms": ["squeal", "squealing", "whine"]},
    "temperature_high": {"label": "High bearing temperature", "terms": ["high temperature", "hot bearing", "temperature rise", "overheating", "bearing temperature"]},
    "grease_purge": {"label": "Grease purging from housing", "terms": ["grease purge", "grease purging", "grease leaking"]},
    "oil_leak": {"label": "Oil / fluid leak", "terms": ["leak", "leaking", "weeping", "drip"]},
    "flow_drop": {"label": "Reduced flow", "terms": ["reduced flow", "flow drop", "low flow"]},
    "pressure_fluctuation": {"label": "Discharge pressure fluctuation", "terms": ["pressure fluctuation", "pressure pulsation", "unstable discharge pressure"]},
    "crackling_noise": {"label": "Crackling / gravel noise", "terms": ["crackling", "gravel", "popping"]},
    "current_imbalance": {"label": "Motor current imbalance", "terms": ["current imbalance", "current draw", "amperage"]},
    "trip": {"label": "Protective trip", "terms": ["tripped", "trip", "shutdown"]},
    "discoloured_grease": {"label": "Discoloured / contaminated grease", "terms": ["discoloured grease", "dark grease", "contaminated grease", "particles in grease"]},
}


@dataclass(frozen=True)
class FailureModeDef:
    failure_mode_id: str
    name: str
    component_type: str
    asset_types: tuple[str, ...]
    symptoms: tuple[str, ...]
    sensor_indicators: tuple[str, ...]
    keywords: tuple[str, ...]
    description: str
    sensor_class: str | None = None
    extra: dict = field(default_factory=dict)


FAILURE_MODES: tuple[FailureModeDef, ...] = (
    FailureModeDef("FM-ORD", "Outer-race defect", "bearing", ASSET_TYPES,
                   ("vibration_high", "impacting", "noise_grinding", "temperature_high"),
                   ("envelope_bpfo", "kurtosis", "band_hf"),
                   ("outer race", "outer-race", "bpfo", "outer ring spall", "outer raceway"),
                   "Localized spall on the stationary outer raceway; produces impacts at BPFO.", "outer_race"),
    FailureModeDef("FM-IRD", "Inner-race defect", "bearing", ASSET_TYPES,
                   ("vibration_high", "impacting", "noise_grinding"),
                   ("envelope_bpfi", "kurtosis", "band_hf"),
                   ("inner race", "inner-race", "bpfi", "inner ring spall", "inner raceway"),
                   "Spall on the rotating inner raceway; impacts at BPFI modulated by shaft speed.", "inner_race"),
    FailureModeDef("FM-RED", "Rolling-element defect", "bearing", ASSET_TYPES,
                   ("vibration_high", "impacting", "noise_grinding"),
                   ("envelope_bsf", "kurtosis"),
                   ("rolling element", "ball defect", "roller defect", "bsf", "ball spin"),
                   "Damage on a ball or roller; impacts at 2x BSF modulated by cage frequency.", "rolling_element"),
    FailureModeDef("FM-LUB", "Lubrication starvation", "bearing", ASSET_TYPES,
                   ("temperature_high", "noise_squeal", "vibration_high"),
                   ("band_hf", "temperature"),
                   ("lubrication", "dry bearing", "insufficient grease", "lubricant starvation", "missed greasing"),
                   "Insufficient lubricant film; high-frequency noise floor and temperature rise."),
    FailureModeDef("FM-OVG", "Over-greasing", "bearing", ASSET_TYPES,
                   ("temperature_high", "grease_purge"),
                   ("temperature",),
                   ("over-greasing", "over greasing", "excess grease", "overfilled", "churning"),
                   "Excess grease causes churning, heat and seal damage."),
    FailureModeDef("FM-MIS", "Shaft misalignment", "coupling", ("motor", "pump", "gearbox", "fan"),
                   ("vibration_2x", "axial_vibration", "vibration_high", "temperature_high"),
                   ("amp_2x", "amp_1x"),
                   ("misalignment", "misaligned", "angular offset", "parallel offset", "alignment"),
                   "Angular/parallel misalignment across the coupling; 2x radial and high axial vibration.", "misalignment"),
    FailureModeDef("FM-UNB", "Rotor unbalance", "rotor", ("motor", "fan"),
                   ("vibration_1x", "vibration_high"),
                   ("amp_1x",),
                   ("unbalance", "imbalance", "out of balance", "mass unbalance", "build-up on blades"),
                   "Mass unbalance on rotor or fan wheel; dominant radial 1x vibration.", "unbalance"),
    FailureModeDef("FM-LOOSE", "Mechanical looseness", "housing", ASSET_TYPES,
                   ("vibration_high", "vibration_1x", "impacting"),
                   ("amp_1x", "harmonics"),
                   ("looseness", "loose", "loose bolts", "cracked base", "foundation"),
                   "Loose foot bolts, housing fit or cracked base; many running-speed harmonics."),
    FailureModeDef("FM-SEAL", "Mechanical seal leakage", "mechanical_seal", ("pump",),
                   ("oil_leak", "temperature_high"),
                   (),
                   ("seal leak", "seal failure", "seal face", "leakage at seal"),
                   "Seal face wear or thermal damage; process fluid leakage."),
    FailureModeDef("FM-CAV", "Pump cavitation", "impeller", ("pump",),
                   ("crackling_noise", "flow_drop", "pressure_fluctuation", "vibration_high"),
                   ("band_hf",),
                   ("cavitation", "npsh", "vapour bubbles", "suction pressure"),
                   "Vapour bubble collapse at low NPSH margin; erosion of impeller vanes."),
    FailureModeDef("FM-GEAR", "Gear tooth wear", "gear_set", ("gearbox",),
                   ("vibration_high", "noise_squeal", "temperature_high"),
                   ("band_mid",),
                   ("gear wear", "tooth wear", "pitting", "gear mesh", "sidebands"),
                   "Progressive pitting or wear of gear teeth; gear-mesh sidebands."),
    FailureModeDef("FM-EDM", "Electrical fluting (VFD shaft currents)", "bearing", ("motor",),
                   ("noise_squeal", "vibration_high", "discoloured_grease"),
                   ("band_hf", "envelope_bpfo"),
                   ("fluting", "electrical discharge", "shaft current", "edm", "frosting", "washboard"),
                   "Shaft voltage discharges through the bearing (VFD-driven motors); washboard fluting."),
    FailureModeDef("FM-CONT", "Contamination ingress", "bearing", ASSET_TYPES,
                   ("noise_grinding", "discoloured_grease", "vibration_high"),
                   ("kurtosis", "band_hf"),
                   ("contamination", "ingress", "dirt", "water ingress", "particles", "washdown"),
                   "Particles or water entering the bearing through worn seals; abrasive wear."),
    FailureModeDef("FM-SOFT", "Soft foot", "housing", ("motor", "pump", "gearbox", "fan"),
                   ("vibration_1x", "vibration_high"),
                   ("amp_1x",),
                   ("soft foot", "uneven feet", "frame distortion", "shim"),
                   "Uneven mounting feet distort the frame and bearing alignment."),
)

FM_BY_ID = {fm.failure_mode_id: fm for fm in FAILURE_MODES}

ACTION_TYPES = {
    "bearing_replacement": "Replace bearing",
    "relubrication": "Relubricate bearing to specified quantity",
    "grease_flush": "Purge and flush grease, refill to specification",
    "alignment": "Laser alignment of coupling",
    "balancing": "Field balance rotor / fan wheel",
    "tighten_foundation": "Re-torque foot bolts and repair base",
    "seal_replacement": "Replace mechanical seal",
    "impeller_replacement": "Replace impeller",
    "gear_replacement": "Replace gear set",
    "shaft_grounding": "Install shaft grounding ring and insulated NDE bearing",
    "seal_upgrade": "Upgrade bearing seals / install breather",
    "soft_foot_correction": "Correct soft foot with shims",
    "operating_change": "Raise suction head / adjust operating point",
    "monitor_only": "Increase monitoring frequency, no corrective work",
}

ACTION_TERMS = {
    "bearing_replacement": ["replaced bearing", "bearing replaced", "bearing replacement", "new bearing", "fitted new"],
    "relubrication": ["relubricated", "regreased", "re-greased", "relubrication", "greased"],
    "grease_flush": ["flushed", "grease flush", "purged grease"],
    "alignment": ["aligned", "alignment", "laser alignment", "realigned"],
    "balancing": ["balanced", "balancing", "trim balance"],
    "tighten_foundation": ["re-torqued", "tightened", "foot bolts", "grouted"],
    "seal_replacement": ["replaced seal", "new seal", "seal replacement"],
    "impeller_replacement": ["replaced impeller", "new impeller", "impeller replacement"],
    "gear_replacement": ["replaced gear", "gear set replaced", "gear replacement"],
    "shaft_grounding": ["grounding ring", "insulated bearing", "shaft grounding"],
    "seal_upgrade": ["seal upgrade", "breather", "labyrinth seal"],
    "soft_foot_correction": ["soft foot", "shimmed", "shims"],
    "operating_change": ["suction head", "operating point", "throttled", "adjusted setpoint"],
    "monitor_only": ["monitor only", "increased monitoring", "no corrective"],
}

# P(outcome | failure mode, action). Used only by the synthetic generator to create plausible histories.
# Encodes engineering knowledge: replacing a bearing without fixing misalignment or shaft currents tends to recur.
OUTCOME_MATRIX: dict[tuple[str, str], dict[str, float]] = {
    ("FM-ORD", "bearing_replacement"): {"verified_successful": 0.72, "temporary_improvement": 0.1, "recurrence": 0.08, "unknown": 0.1},
    ("FM-IRD", "bearing_replacement"): {"verified_successful": 0.7, "temporary_improvement": 0.1, "recurrence": 0.1, "unknown": 0.1},
    ("FM-RED", "bearing_replacement"): {"verified_successful": 0.7, "recurrence": 0.12, "unknown": 0.18},
    ("FM-LUB", "relubrication"): {"verified_successful": 0.45, "temporary_improvement": 0.35, "no_improvement": 0.1, "unknown": 0.1},
    ("FM-LUB", "bearing_replacement"): {"verified_successful": 0.65, "recurrence": 0.15, "unknown": 0.2},
    ("FM-OVG", "grease_flush"): {"verified_successful": 0.75, "temporary_improvement": 0.1, "unknown": 0.15},
    ("FM-OVG", "relubrication"): {"worsened": 0.55, "no_improvement": 0.3, "unknown": 0.15},
    ("FM-MIS", "alignment"): {"verified_successful": 0.8, "temporary_improvement": 0.08, "unknown": 0.12},
    ("FM-MIS", "bearing_replacement"): {"recurrence": 0.6, "temporary_improvement": 0.25, "unknown": 0.15},
    ("FM-UNB", "balancing"): {"verified_successful": 0.78, "temporary_improvement": 0.12, "unknown": 0.1},
    ("FM-UNB", "bearing_replacement"): {"no_improvement": 0.6, "recurrence": 0.25, "unknown": 0.15},
    ("FM-LOOSE", "tighten_foundation"): {"verified_successful": 0.7, "temporary_improvement": 0.2, "unknown": 0.1},
    ("FM-LOOSE", "bearing_replacement"): {"no_improvement": 0.55, "recurrence": 0.3, "unknown": 0.15},
    ("FM-SEAL", "seal_replacement"): {"verified_successful": 0.68, "recurrence": 0.17, "unknown": 0.15},
    ("FM-CAV", "operating_change"): {"verified_successful": 0.6, "temporary_improvement": 0.25, "unknown": 0.15},
    ("FM-CAV", "impeller_replacement"): {"recurrence": 0.55, "temporary_improvement": 0.3, "unknown": 0.15},
    ("FM-GEAR", "gear_replacement"): {"verified_successful": 0.8, "unknown": 0.2},
    ("FM-GEAR", "monitor_only"): {"worsened": 0.6, "no_improvement": 0.25, "unknown": 0.15},
    ("FM-EDM", "shaft_grounding"): {"verified_successful": 0.75, "temporary_improvement": 0.1, "unknown": 0.15},
    ("FM-EDM", "bearing_replacement"): {"recurrence": 0.65, "temporary_improvement": 0.2, "unknown": 0.15},
    ("FM-CONT", "seal_upgrade"): {"verified_successful": 0.7, "temporary_improvement": 0.15, "unknown": 0.15},
    ("FM-CONT", "bearing_replacement"): {"recurrence": 0.45, "temporary_improvement": 0.3, "verified_successful": 0.1, "unknown": 0.15},
    ("FM-SOFT", "soft_foot_correction"): {"verified_successful": 0.8, "unknown": 0.2},
    ("FM-SOFT", "alignment"): {"temporary_improvement": 0.5, "no_improvement": 0.3, "unknown": 0.2},
}

# Probability a technician picks each action for a given (true) failure mode.
ACTION_POLICY: dict[str, dict[str, float]] = {
    "FM-ORD": {"bearing_replacement": 1.0},
    "FM-IRD": {"bearing_replacement": 1.0},
    "FM-RED": {"bearing_replacement": 1.0},
    "FM-LUB": {"relubrication": 0.65, "bearing_replacement": 0.35},
    "FM-OVG": {"grease_flush": 0.6, "relubrication": 0.4},
    "FM-MIS": {"alignment": 0.55, "bearing_replacement": 0.45},
    "FM-UNB": {"balancing": 0.7, "bearing_replacement": 0.3},
    "FM-LOOSE": {"tighten_foundation": 0.65, "bearing_replacement": 0.35},
    "FM-SEAL": {"seal_replacement": 1.0},
    "FM-CAV": {"operating_change": 0.55, "impeller_replacement": 0.45},
    "FM-GEAR": {"gear_replacement": 0.6, "monitor_only": 0.4},
    "FM-EDM": {"bearing_replacement": 0.55, "shaft_grounding": 0.45},
    "FM-CONT": {"bearing_replacement": 0.55, "seal_upgrade": 0.45},
    "FM-SOFT": {"soft_foot_correction": 0.6, "alignment": 0.4},
}

OUTCOME_DISPLAY = {
    "verified_successful": "Verified successful",
    "temporary_improvement": "Temporary improvement",
    "no_improvement": "No improvement",
    "recurrence": "Recurrence",
    "worsened": "Worsened",
    "unknown": "Unknown / unverified",
}

OUTCOME_TERMS = {
    "verified_successful": ["verified successful", "resolved", "successful", "returned to normal", "worked", "effective"],
    "temporary_improvement": ["temporary", "temporarily", "short-lived", "partial"],
    "no_improvement": ["no improvement", "did not improve", "unchanged", "ineffective"],
    "recurrence": ["recurrence", "recurred", "came back", "returned", "repeat failure"],
    "worsened": ["worsened", "deteriorated", "got worse", "escalated"],
    "unknown": ["unknown", "not verified", "unverified", "no follow-up"],
}
NEGATIVE_OUTCOMES = {"no_improvement", "recurrence", "worsened"}


@dataclass(frozen=True)
class BearingGeometry:
    designation: str
    n_elements: int
    ball_d_mm: float
    pitch_d_mm: float
    contact_deg: float = 0.0

    def fault_orders(self) -> dict[str, float]:
        """Fault frequencies as multiples of shaft frequency."""
        r = self.ball_d_mm / self.pitch_d_mm * math.cos(math.radians(self.contact_deg))
        n = self.n_elements
        return {
            "bpfo": n / 2 * (1 - r),
            "bpfi": n / 2 * (1 + r),
            "bsf": self.pitch_d_mm / (2 * self.ball_d_mm) * (1 - r * r),
            "ftf": 0.5 * (1 - r),
        }

    def fault_frequencies(self, rpm: float) -> dict[str, float]:
        fr = rpm / 60.0
        return {k: round(v * fr, 3) for k, v in self.fault_orders().items()}


BEARINGS = {
    "6205-2RS": BearingGeometry("6205-2RS", 9, 7.94, 39.04),
    "6309-C3": BearingGeometry("6309-C3", 8, 17.46, 72.5),
    "6312-C3": BearingGeometry("6312-C3", 8, 22.23, 95.0),
    "6316-C3": BearingGeometry("6316-C3", 8, 28.58, 125.0),
    "NU312-ECP": BearingGeometry("NU312-ECP", 13, 19.0, 97.0),
    "22216-E": BearingGeometry("22216-E", 17, 17.0, 112.0, 10.0),
    "6312-C3-INS": BearingGeometry("6312-C3-INS", 8, 22.23, 95.0),
    # NASA IMS test rig (real public data): Rexnord ZA-2115 double-row, 16 rollers per row,
    # roller 0.331 in, pitch 2.815 in, contact angle 15.17 deg (IMS readme). Orders use 16 elements per row.
    "ZA-2115": BearingGeometry("ZA-2115", 16, 8.4074, 71.501, 15.17),
}


def symptom_label(code: str) -> str:
    return SYMPTOMS.get(code, {}).get("label", code.replace("_", " "))
