"""Vibration feature extraction (time, frequency and envelope domain).

Inputs are acceleration waveforms in g. Outputs are plain floats so they can be stored as JSON
and cited as structured sensor evidence.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import hilbert

BANDS = ((0, 500), (500, 1500), (1500, 3000), (3000, 4096))
ENV_BAND = (2000.0, 3800.0)
FEATURE_KEYS = (
    "rms", "peak", "p2p", "crest", "kurtosis", "skewness", "std", "velocity_rms_mm_s", "spectral_centroid",
    "band_0_500", "band_500_1500", "band_1500_3000", "band_3000_4096", "amp_1x", "amp_2x",
    "env_bpfo", "env_bpfi", "env_bsf", "env_ftf",
)
MODEL_FEATURES = ("rms", "kurtosis", "crest", "velocity_rms_mm_s", "spectral_centroid", "band_1500_3000",
                  "band_3000_4096", "amp_1x", "amp_2x", "env_bpfo", "env_bpfi", "env_bsf")


def _peak_near(freqs: np.ndarray, spec: np.ndarray, f0: float, tol: float = 0.03) -> float:
    if f0 <= 0 or f0 >= freqs[-1]:
        return 0.0
    half = max(f0 * tol, 1.01 * (freqs[1] - freqs[0]))  # never narrower than one FFT bin
    m = (freqs >= f0 - half) & (freqs <= f0 + half)
    return float(spec[m].max()) if m.any() else 0.0


def spectrum(x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    w = np.hanning(len(x))
    spec = np.abs(np.fft.rfft((x - x.mean()) * w)) * 2.0 / w.sum()
    freqs = np.fft.rfftfreq(len(x), 1.0 / fs)
    return freqs, spec


def envelope_spectrum(x: np.ndarray, fs: float, band: tuple[float, float] = ENV_BAND) -> tuple[np.ndarray, np.ndarray]:
    X = np.fft.rfft(x - x.mean())
    f = np.fft.rfftfreq(len(x), 1.0 / fs)
    X[(f < band[0]) | (f > band[1])] = 0
    xb = np.fft.irfft(X, n=len(x))
    env = np.abs(hilbert(xb))
    env -= env.mean()
    return spectrum(env, fs)


def window_features(x: np.ndarray, fs: float, rpm: float, orders: dict[str, float],
                    env_band: tuple[float, float] = ENV_BAND) -> dict[str, float]:
    x = np.asarray(x, dtype=np.float64)
    xc = x - x.mean()
    std = float(xc.std()) or 1e-12
    rms = float(np.sqrt(np.mean(x * x)))
    peak = float(np.max(np.abs(x)))
    kurt = float(np.mean(xc**4) / std**4)
    skew = float(np.mean(xc**3) / std**3)
    freqs, spec = spectrum(x, fs)
    power = spec**2
    centroid = float((freqs * power).sum() / max(power.sum(), 1e-12))
    feats: dict[str, float] = {
        "rms": rms, "peak": peak, "p2p": float(x.max() - x.min()), "crest": peak / max(rms, 1e-12),
        "kurtosis": kurt, "skewness": skew, "std": std, "spectral_centroid": centroid,
    }
    for lo, hi in BANDS:
        m = (freqs >= lo) & (freqs < hi)
        feats[f"band_{lo}_{hi}"] = float(np.sqrt(power[m].sum() / 2.0))
    # velocity RMS 10–1000 Hz, mm/s (acceleration in g → m/s² → integrate in frequency domain)
    m = (freqs >= 10) & (freqs <= 1000)
    vel = spec[m] * 9.80665 / (2 * np.pi * freqs[m]) * 1000.0
    feats["velocity_rms_mm_s"] = float(np.sqrt((vel**2).sum() / 2.0))
    fr = rpm / 60.0
    feats["amp_1x"] = _peak_near(freqs, spec, fr)
    feats["amp_2x"] = _peak_near(freqs, spec, 2 * fr)
    ef, es = envelope_spectrum(x, fs, env_band)
    floor = float(np.median(es[1:])) or 1e-9
    targets = {"env_bpfo": orders.get("bpfo", 0) * fr, "env_bpfi": orders.get("bpfi", 0) * fr,
               "env_bsf": 2 * orders.get("bsf", 0) * fr, "env_ftf": orders.get("ftf", 0) * fr}
    for k, f0 in targets.items():
        feats[k] = _peak_near(ef, es, f0) / floor
    return {k: round(float(v), 6) for k, v in feats.items()}


def downsampled_spectrum(x: np.ndarray, fs: float, n_bins: int = 256, f_max: float = 4096.0) -> tuple[list[float], list[float]]:
    """Max-pooled amplitude spectrum for charts / waterfall (keeps narrow peaks visible)."""
    freqs, spec = spectrum(np.asarray(x, dtype=np.float64), fs)
    m = freqs <= f_max
    freqs, spec = freqs[m], spec[m]
    edges = np.linspace(0, f_max, n_bins + 1)
    idx = np.clip(np.digitize(freqs, edges) - 1, 0, n_bins - 1)
    out = np.zeros(n_bins)
    np.maximum.at(out, idx, spec)
    centers = (edges[:-1] + edges[1:]) / 2
    return [round(float(c), 2) for c in centers], [round(float(v), 6) for v in out]
