"""Evaluate the sensor models on REAL CWRU bearing data (second public dataset, after NASA IMS).

Source: Case Western Reserve University Bearing Data Center, https://engineering.case.edu/bearingdatacenter
  * 12 kHz drive-end accelerometer, SKF 6205-2RS JEM deep-groove ball bearing, 2 hp motor at 0-3 hp load
  * seeded single-point faults (EDM) of 0.007, 0.014 and 0.021 in on the inner race, a ball, or the outer race
    (centred @6:00), plus a healthy ("normal baseline") recording at each load
  * file numbers and speeds from the site's "12k Drive End Bearing Fault Data" and "Normal Baseline Data" tables;
    defect multiples from its "Bearing Information" page: BPFI 5.4152, BPFO 3.5848, FTF 0.39828,
    rolling element 4.7135 (= 2 x ball spin 2.357, which is what the feature extractor expects)

What this tests: transfer of models trained ONLY on the domain-randomized simulator corpus to a real rig they have
never seen. Nothing is fitted on CWRU: no thresholds, no class priors, no feature scaling.

Protocol (fixed before looking at results):
  * windows of 8192 samples (0.68 s), non-overlapping, envelope band from the sampling rate (env_band_for)
  * baseline = median features of the FIRST half of the healthy recording at the same load; the second half is the
    healthy hold-out used for false-alarm rate. Note the difference from IMS: CWRU fault files are a separately
    installed bearing, so "baseline" here is the rig's healthy state at that load, not the same bearing's early life.
  * a window is "detected" if the learned-limit detector OR the Isolation Forest flags it (same as the app's events)
  * classification is scored on fault windows only, over the three bearing classes plus "healthy" (a miss)

    python -m scripts.eval_cwru          # needs the .mat files in data/external/cwru/ (see README)
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict

import joblib
import numpy as np
from scipy.io import loadmat

from ml.pipeline import IF_VERSION, LIMIT_QUANTILE, RF_VERSION, TH_VERSION, _models_dir
from ml.training_corpus import env_band_for
from services.core.config import REPO_ROOT
from services.sensor_pipeline.features import MODEL_FEATURES, window_features

SRC = REPO_ROOT / "data" / "external" / "cwru"
OUT = REPO_ROOT / "evaluation" / "sensor_models" / "cwru_results.json"
SOURCE_URL = "https://engineering.case.edu/bearingdatacenter"
FS = 12000.0
WIN = 8192
ORDERS = {"bpfi": 5.4152, "bpfo": 3.5848, "ftf": 0.39828, "bsf": 4.7135 / 2}
RPM = {0: 1797, 1: 1772, 2: 1750, 3: 1730}
NORMAL = {0: 97, 1: 98, 2: 99, 3: 100}
FAULTS = {  # (class, diameter in) -> files at loads 0..3
    ("inner_race", 0.007): [105, 106, 107, 108], ("rolling_element", 0.007): [118, 119, 120, 121],
    ("outer_race", 0.007): [130, 131, 132, 133], ("inner_race", 0.014): [169, 170, 171, 172],
    ("rolling_element", 0.014): [185, 186, 187, 188], ("outer_race", 0.014): [197, 198, 199, 200],
    ("inner_race", 0.021): [209, 210, 211, 212], ("rolling_element", 0.021): [222, 223, 224, 225],
    ("outer_race", 0.021): [234, 235, 236, 237],
}
BEARING_CLASSES = ["outer_race", "inner_race", "rolling_element"]


def read_de(num: int) -> tuple[np.ndarray, float | None]:
    m = loadmat(SRC / f"{num}.mat")
    key = next(k for k in m if k.endswith("_DE_time"))
    rpm_key = next((k for k in m if k.endswith("RPM")), None)
    rpm = float(np.ravel(m[rpm_key])[0]) if rpm_key else None
    return np.ravel(m[key]).astype(np.float64), rpm


def windows(x: np.ndarray, rpm: float) -> list[dict]:
    band = env_band_for(FS)
    return [window_features(x[i:i + WIN], FS, rpm, ORDERS, band) for i in range(0, len(x) - WIN + 1, WIN)]


def rel(feats: list[dict], med: dict) -> np.ndarray:
    return np.asarray([[np.clip(np.log((max(w[f], 0.0) + 1e-6) / (med[f] + 1e-6)), -5, 8) for f in MODEL_FEATURES]
                       for w in feats], dtype=np.float64)


def main() -> dict:
    d = _models_dir()
    limits = joblib.load(d / f"{TH_VERSION}.joblib")["limits"]
    iso = joblib.load(d / f"{IF_VERSION}.joblib")
    rf = joblib.load(d / f"{RF_VERSION}.joblib")
    files, healthy_flags = [], []
    win_true, win_pred = [], []
    for load in range(4):
        xn, rpm_n = read_de(NORMAL[load])
        fn = windows(xn, rpm_n or RPM[load])
        half = len(fn) // 2
        med = {f: float(np.median([w[f] for w in fn[:half]])) for f in MODEL_FEATURES}

        def score(feats, med=med):
            X = rel(feats, med)
            th = (X > limits).any(axis=1)
            ifl = -iso["model"].score_samples(X) > iso["threshold"]
            pred = [rf["classes"][k] for k in np.argmax(rf["model"].predict_proba(X), axis=1)]
            return th, ifl, pred

        th, ifl, pred = score(fn[half:])
        flags = th | ifl
        healthy_flags += list(flags)
        files.append({"file": NORMAL[load], "class": "healthy", "diameter_in": None, "load_hp": load, "rpm": rpm_n,
                      "n_windows": len(fn) - half, "detected_frac": round(float(flags.mean()), 3),
                      "threshold_frac": round(float(th.mean()), 3), "if_frac": round(float(ifl.mean()), 3),
                      "predicted": dict(Counter(pred))})
        for (cls, dia), nums in FAULTS.items():
            x, rpm = read_de(nums[load])
            th, ifl, pred = score(windows(x, rpm or RPM[load]))
            flags = th | ifl
            win_true += [cls] * len(pred)
            win_pred += pred
            vote = Counter(p for p in pred if p != "healthy").most_common(1)
            files.append({"file": nums[load], "class": cls, "diameter_in": dia, "load_hp": load, "rpm": rpm,
                          "n_windows": len(pred), "detected_frac": round(float(flags.mean()), 3),
                          "threshold_frac": round(float(th.mean()), 3), "if_frac": round(float(ifl.mean()), 3),
                          "predicted": dict(Counter(pred)), "file_vote": vote[0][0] if vote else "healthy"})
    labels = BEARING_CLASSES + ["healthy", "unbalance", "misalignment"]
    conf = {t: {p: sum(1 for a, b in zip(win_true, win_pred, strict=True) if a == t and b == p) for p in labels}
            for t in BEARING_CLASSES}
    f1s = {}
    for c in BEARING_CLASSES:
        tp = conf[c][c]
        fp = sum(conf[t][c] for t in BEARING_CLASSES if t != c)
        fn_ = sum(conf[c].values()) - tp
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn_) if tp + fn_ else 0.0
        f1s[c] = round(2 * p * r / (p + r), 3) if p + r else 0.0
    fault_files = [f for f in files if f["class"] != "healthy"]
    by = defaultdict(list)
    for f in fault_files:
        by[(f["class"], f["diameter_in"])].append(f)
    summary = {
        "healthy_false_alarm_rate": round(float(np.mean(healthy_flags)), 3),
        "fault_window_detection_rate": round(float(np.mean([f["detected_frac"] for f in fault_files])), 3),
        "fault_files_detected_majority": sum(f["detected_frac"] >= 0.5 for f in fault_files),
        "n_fault_files": len(fault_files),
        "window_accuracy_bearing_class": round(sum(a == b for a, b in zip(win_true, win_pred, strict=True)) / len(win_true), 3),
        "macro_f1_bearing_classes": round(float(np.mean(list(f1s.values()))), 3),
        "f1_per_class": f1s,
        "file_vote_accuracy": round(sum(f["file_vote"] == f["class"] for f in fault_files) / len(fault_files), 3),
        "detection_by_fault": {f"{c} {dia}in": round(float(np.mean([f["detected_frac"] for f in v])), 3)
                               for (c, dia), v in sorted(by.items())},
        "file_vote_by_fault": {f"{c} {dia}in": [f["file_vote"] for f in v] for (c, dia), v in sorted(by.items())},
    }
    result = {"dataset": "CWRU Bearing Data Center, 12k drive end", "source": SOURCE_URL, "provenance": "real_public",
              "models": {"threshold": TH_VERSION, "isolation_forest": IF_VERSION, "random_forest": RF_VERSION,
                         "limit_quantile": LIMIT_QUANTILE},
              "trained_on_cwru": False, "window_samples": WIN, "env_band_hz": list(env_band_for(FS)),
              "orders": ORDERS, "summary": summary, "confusion_windows": conf, "files": files}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return result


if __name__ == "__main__":
    main()
