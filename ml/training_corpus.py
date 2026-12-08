"""Domain-randomized SYNTHETIC training corpus for the sensor models.

Why: the casebook contains only 14 simulated runs, all at 8 192 Hz with one structural resonance and one
noise level. Models fitted on so little, so uniform, data learn the simulator rather than bearing physics.
Here every run draws its own machine and measurement chain:

  * bearing geometry (all catalogue bearings EXCEPT the NASA IMS rig bearing ZA-2115, which is reserved
    for real-data evaluation), shaft speed 600–3 600 rpm;
  * sampling rate (8 192 / 12 000 / 20 480 / 25 600 Hz) and window length (4 096 / 8 192 samples);
  * structural resonance (inside the envelope band, which follows the rule env_band = 0.15–0.40 × fs),
    resonance damping, broadband noise level, 1x / 2x / 3x amplitudes;
  * defect impulse strength, onset point and growth rate;
  * nuisance behaviour that must NOT raise alarms: slow noise-floor drift, random non-periodic knocks,
    speed steps and a run-in period with elevated noise that settles.

Runs are features-only (no waveforms are stored); generation is deterministic from the seed.
Labels exist because the data is synthetic (label = fault class once severity >= 0.15).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from services.core.domain import BEARINGS
from services.sensor_pipeline.features import window_features

CLASSES = ("healthy", "outer_race", "inner_race", "rolling_element", "unbalance", "misalignment")
DETECTABLE = 0.15
RESERVED_BEARINGS = {"ZA-2115"}  # real-data rig, never used for training


def env_band_for(fs: float) -> tuple[float, float]:
    """Envelope-demodulation band chosen from the sampling rate only (same rule is applied to real data)."""
    return 0.15 * fs, 0.40 * fs


@dataclass
class CorpusRun:
    run_id: str
    fault_class: str
    meta: dict
    features: list[dict]
    labels: list[str]
    severity: list[float]


def _impulses(rng, n, fs, f_fault, amp, res_hz, tau, mod=None):
    out = np.zeros(n)
    if f_fault <= 0 or amp <= 0:
        return out
    klen = max(8, int(6 * tau * fs))
    kt = np.arange(klen) / fs
    kernel = np.exp(-kt / tau) * np.sin(2 * np.pi * res_hz * kt)
    period, tk, t_end = 1.0 / f_fault, rng.uniform(0, 1.0 / f_fault), n / fs
    while tk < t_end:
        i0 = int(tk * fs)
        i1 = min(n, i0 + klen)
        out[i0:i1] += amp * (mod(tk) if mod else 1.0) * rng.uniform(0.8, 1.2) * kernel[: i1 - i0]
        tk += period * (1 + rng.normal(0, 0.015))
    return out


def simulate_corpus_run(seed: int, fault_class: str) -> CorpusRun:
    rng = np.random.default_rng(seed)
    parts = sorted(p for p in BEARINGS if p not in RESERVED_BEARINGS)
    part = parts[rng.integers(len(parts))]
    orders = BEARINGS[part].fault_orders()
    fs = float(rng.choice([8192.0, 12000.0, 20480.0, 25600.0]))
    n = int(rng.choice([4096, 8192]))
    band = env_band_for(fs)
    res_hz = rng.uniform(band[0] + 0.1 * (band[1] - band[0]), band[1] - 0.1 * (band[1] - band[0]))
    tau = rng.uniform(0.0006, 0.0018)
    rpm0 = rng.uniform(600, 3600)
    noise0 = rng.uniform(0.02, 0.12)
    a1 = rng.uniform(0.02, 0.2)
    a2 = a1 * rng.uniform(0.1, 0.5)
    imp_scale = rng.uniform(0.4, 2.0)
    n_win = int(rng.integers(70, 131))
    onset = rng.uniform(0.35, 0.8) if fault_class != "healthy" else None
    growth = rng.uniform(2.2, 4.5)
    peak_sev = rng.uniform(0.8, 1.8)
    drift = rng.uniform(-0.3, 0.4)           # noise-floor drift over the run (nuisance)
    runin = rng.uniform(0, 0.12)             # fraction of run with elevated, settling noise (nuisance)
    knock_p = rng.uniform(0, 0.06)           # probability a window contains random knocks (nuisance)
    speed_step = rng.random() < 0.3
    t = np.arange(n) / fs
    feats, labels, sev = [], [], []
    for i in range(n_win):
        x_frac = i / (n_win - 1)
        rpm = rpm0 * (1 + rng.normal(0, 0.004)) * (rng.uniform(0.85, 1.0) if speed_step and x_frac > 0.5 else 1.0)
        fr = rpm / 60.0
        s = 0.0
        if onset is not None and x_frac >= onset:
            z = (x_frac - onset) / (1 - onset)
            s = peak_sev * (math.exp(growth * z) - 1) / (math.exp(growth) - 1)
        noise = noise0 * (1 + drift * x_frac) * (1 + (2.0 * (1 - x_frac / runin) if runin and x_frac < runin else 0.0))
        a1_i = a1 * (1 + (4.0 * s if fault_class == "unbalance" else 0.4 * s if fault_class == "misalignment" else 0.0))
        a2_i = a2 + (0.35 * s * a1 / 0.07 if fault_class == "misalignment" else 0.0)
        x = a1_i * np.sin(2 * np.pi * fr * t + rng.uniform(0, 6.28))
        x += a2_i * np.sin(2 * np.pi * 2 * fr * t + rng.uniform(0, 6.28))
        x += 0.3 * a2 * np.sin(2 * np.pi * 3 * fr * t + rng.uniform(0, 6.28))
        x += rng.normal(0, noise * (1 + 0.15 * s), n)
        amp = imp_scale * noise0 * 25 * s
        if fault_class == "outer_race":
            x += _impulses(rng, n, fs, orders["bpfo"] * fr, amp, res_hz, tau)
        elif fault_class == "inner_race":
            ph = rng.uniform(0, 6.28)
            x += _impulses(rng, n, fs, orders["bpfi"] * fr, amp, res_hz, tau,
                           lambda tk, fr=fr, ph=ph: 1 + 0.6 * math.cos(2 * math.pi * fr * tk + ph))
        elif fault_class == "rolling_element":
            ph, ftf = rng.uniform(0, 6.28), orders["ftf"] * fr
            x += _impulses(rng, n, fs, 2 * orders["bsf"] * fr, 0.8 * amp, res_hz, tau,
                           lambda tk, ftf=ftf, ph=ph: 1 + 0.5 * math.cos(2 * math.pi * ftf * tk + ph))
        if rng.random() < knock_p:  # isolated non-periodic knocks (e.g. handling, process noise)
            for _ in range(int(rng.integers(1, 4))):
                k0 = int(rng.integers(0, n - 64))
                x[k0:k0 + 64] += rng.uniform(5, 15) * noise0 * np.exp(-np.arange(64) / 10) * np.sin(2 * np.pi * res_hz * np.arange(64) / fs)
        feats.append(window_features(x, fs, rpm, orders, band))
        labels.append(fault_class if s >= DETECTABLE else "healthy")
        sev.append(round(s, 4))
    meta = {"bearing": part, "fs": fs, "n_samples": n, "rpm": round(rpm0, 1), "resonance_hz": round(res_hz, 1),
            "noise": round(noise0, 4), "onset_frac": onset, "nuisance": {"drift": round(drift, 3), "runin": round(runin, 3),
                                                                         "knock_p": round(knock_p, 3), "speed_step": speed_step}}
    return CorpusRun(f"CORPUS-{seed}", fault_class, meta, feats, labels, sev)


def build_corpus(n_per_class: int = 24, base_seed: int = 9000) -> list[CorpusRun]:
    """Healthy runs are over-represented (2x) because false alarms on healthy machines are the main failure mode."""
    runs = []
    k = 0
    for cls in CLASSES:
        for _ in range(n_per_class * (2 if cls == "healthy" else 1)):
            runs.append(simulate_corpus_run(base_seed + k, cls))
            k += 1
    return runs
