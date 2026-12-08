"""Physically plausible SYNTHETIC bearing vibration generator.

Model (acceleration, g):
  * shaft-synchronous 1x / 2x components (unbalance raises 1x, misalignment raises 2x and 1x)
  * broadband Gaussian noise
  * localized bearing defects as impulse trains at the defect frequency (BPFO, BPFI, 2xBSF) with
    1–2 % slip jitter, each impulse exciting a structural resonance (~2.9 kHz, exponential decay);
    inner-race impulses are amplitude-modulated at shaft speed, rolling-element impulses at FTF
  * progressive degradation: severity grows exponentially from an onset date; "failed" runs reach
    severity > 1 with a late temperature excursion

All output carries provenance="synthetic". This is a stand-in for public run-to-failure data
(NASA IMS / Paderborn), which was not downloaded in this environment.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

FS = 8192.0
N_SAMPLES = 4096
RESONANCE_HZ = 2900.0
TAU_S = 0.0011
DETECTABLE_SEVERITY = 0.15


@dataclass
class WindowSample:
    t_start: datetime
    rpm: float
    load_pct: float
    temperature_c: float
    severity: float
    label: str
    signal: np.ndarray


def _impulse_train(rng: np.random.Generator, t: np.ndarray, f_fault: float, amp: float, mod=None) -> np.ndarray:
    out = np.zeros_like(t)
    if f_fault <= 0 or amp <= 0:
        return out
    period = 1.0 / f_fault
    kernel_len = int(6 * TAU_S * FS)
    kt = np.arange(kernel_len) / FS
    kernel = np.exp(-kt / TAU_S) * np.sin(2 * np.pi * RESONANCE_HZ * kt)
    tk = rng.uniform(0, period)
    n = len(t)
    while tk < t[-1]:
        i0 = int(tk * FS)
        a = amp * (mod(tk) if mod else 1.0) * rng.uniform(0.85, 1.15)
        i1 = min(n, i0 + kernel_len)
        out[i0:i1] += a * kernel[: i1 - i0]
        tk += period * (1 + rng.normal(0, 0.012))
    return out


def severity_curve(day: float, onset_day: float | None, end_day: float, kind: str) -> float:
    if onset_day is None or day < onset_day:
        return 0.0
    span = max(end_day - onset_day, 1.0)
    x = (day - onset_day) / span
    k = 3.2
    s = (math.exp(k * x) - 1) / (math.exp(k) - 1)
    if kind == "failed":
        s *= 1.6
    return float(s)


def simulate_run(scenario: dict, orders: dict[str, float], rated_rpm: float, vfd: bool, seed: int,
                 n_windows: int = 120) -> list[WindowSample]:
    rng = np.random.default_rng(seed)
    t = np.arange(N_SAMPLES) / FS
    start: datetime = scenario["start"]
    end: datetime = scenario["end"]
    total_days = (end - start).total_seconds() / 86400
    onset = scenario.get("onset")
    onset_day = (onset - start).total_seconds() / 86400 if onset else None
    cls = scenario.get("fault_class", "healthy")
    kind = scenario["kind"]
    base_speed = rated_rpm * (rng.uniform(0.8, 0.95) if vfd else 1.0)
    load = rng.uniform(70, 90)
    base_temp = rng.uniform(38, 48)
    a1_base = rng.uniform(0.05, 0.09)
    out: list[WindowSample] = []
    for i in range(n_windows):
        day = total_days * i / (n_windows - 1)
        ts = start + timedelta(days=day)
        rpm = base_speed * (1 + rng.normal(0, 0.004))
        load = float(np.clip(load + rng.normal(0, 2.0), 55, 100))
        fr = rpm / 60.0
        s = severity_curve(day, onset_day, total_days, kind)
        a1 = a1_base * (1 + (4.0 * s if cls == "unbalance" else 0.4 * s if cls == "misalignment" else 0.0))
        a2 = 0.25 * a1_base + (0.35 * s if cls == "misalignment" else 0.0)
        x = a1 * np.sin(2 * np.pi * fr * t + rng.uniform(0, 6.28))
        x += a2 * np.sin(2 * np.pi * 2 * fr * t + rng.uniform(0, 6.28))
        x += 0.02 * np.sin(2 * np.pi * 3 * fr * t + rng.uniform(0, 6.28))
        x += rng.normal(0, 0.045 * (1 + 0.15 * s), N_SAMPLES)
        imp_amp = 1.3 * s
        if cls == "outer_race":
            x += _impulse_train(rng, t, orders["bpfo"] * fr, imp_amp)
        elif cls == "inner_race":
            ph = rng.uniform(0, 6.28)
            x += _impulse_train(rng, t, orders["bpfi"] * fr, imp_amp, lambda tk, fr=fr, ph=ph: 1 + 0.6 * math.cos(2 * math.pi * fr * tk + ph))
        elif cls == "rolling_element":
            ph = rng.uniform(0, 6.28)
            ftf = orders["ftf"] * fr
            x += _impulse_train(rng, t, 2 * orders["bsf"] * fr, 0.8 * imp_amp,
                                lambda tk, ftf=ftf, ph=ph: 1 + 0.5 * math.cos(2 * math.pi * ftf * tk + ph))
        temp = base_temp + 0.12 * (load - 70) + 18 * s * s + rng.normal(0, 0.6)
        if kind == "failed" and s > 1.2:
            temp += 25 * (s - 1.2)
        label = cls if s >= DETECTABLE_SEVERITY else "healthy"
        out.append(WindowSample(ts, round(float(rpm), 2), round(load, 2), round(float(temp), 2), round(s, 4), label,
                                x.astype(np.float32)))
    return out
