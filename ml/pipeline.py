"""Sensor ML: learned-limit threshold detector, Isolation Forest and Random Forest fault classifier (v2).

Data policy (documented in docs/data_dictionary/sensor_split.md):
  * TRAINING uses only the domain-randomized synthetic corpus (ml/training_corpus.py): 168 simulated runs with
    their own bearing, speed, sampling rate, resonance, noise level and nuisance behaviour. 80 % of runs fit
    the models; 20 % (whole runs) are the VALIDATION split used to choose the alarm thresholds.
  * TEST is the 14 casebook sensor runs. They come from a different simulator configuration and are never used
    for fitting or threshold selection.
  * REAL-DATA check: NASA IMS runs (scripts/import_ims.py) are only scored, never used for fitting.
Features are scale-free: each feature is expressed as log(value / median of the first 20 % of the same run).
That makes the models compare a machine with its own early life instead of with the simulator's absolute levels.
Labels exist only because the data is synthetic; they are never shown as real ground truth.
"""

from __future__ import annotations

import json
import logging

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from services.core.config import get_settings
from services.core.models import ModelVersion, SensorEvent, SensorFile, SensorWindow
from services.sensor_pipeline.features import MODEL_FEATURES

log = logging.getLogger(__name__)
CLASSES = ["healthy", "outer_race", "inner_race", "rolling_element", "unbalance", "misalignment"]
IF_VERSION = "isoforest-v2"
RF_VERSION = "rf-fault-v2"
TH_VERSION = "threshold-v2"
BASELINE_FRAC = 0.2
IF_QUANTILE = 0.99      # alarm threshold = this quantile of healthy training scores (chosen on validation)
LIMIT_QUANTILE = 0.999  # per-feature limit = this quantile of healthy training log-ratios (chosen on validation)
CORPUS_PER_CLASS = 24


def _models_dir():
    d = get_settings().data_dir / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def relative_matrix(feats: list[dict]) -> np.ndarray:
    """log(feature / median of the run's first 20 %), clipped. Scale-free, so it transfers across machines and rigs."""
    n = max(3, int(len(feats) * BASELINE_FRAC))
    med = {f: float(np.median([w[f] for w in feats[:n]])) for f in MODEL_FEATURES}
    return np.asarray([[np.clip(np.log((max(w[f], 0.0) + 1e-6) / (med[f] + 1e-6)), -5, 8) for f in MODEL_FEATURES]
                       for w in feats], dtype=np.float64)


def feature_matrix(windows: list[SensorWindow]) -> np.ndarray:
    return relative_matrix([w.features for w in windows])


def threshold_flags(windows: list[SensorWindow], limits: np.ndarray | None = None) -> list[bool]:
    """Flag a window when any feature rises above its learned limit relative to the run's own baseline."""
    if limits is None:
        art = _models_dir() / f"{TH_VERSION}.joblib"
        limits = joblib.load(art)["limits"] if art.exists() else np.full(len(MODEL_FEATURES), np.log(3.0))
    X = feature_matrix(windows)
    return [bool(v) for v in (X > limits).any(axis=1)]


def _windows(db: Session, sf: SensorFile) -> list[SensorWindow]:
    return list(db.scalars(select(SensorWindow).where(SensorWindow.sensor_file_id == sf.sensor_file_id)
                           .order_by(SensorWindow.window_index)).all())


def _mlflow_log(name: str, params: dict, metrics: dict, artifact: str | None) -> str | None:
    try:
        import os

        os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
        import mlflow

        mlflow.set_tracking_uri(get_settings().mlflow_uri)
        mlflow.set_experiment("failureintel-sensor-models")
        with mlflow.start_run(run_name=name) as run:
            mlflow.log_params({k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in params.items()})
            mlflow.log_metrics({k: float(v) for k, v in metrics.items() if isinstance(v, (int, float))})
            if artifact:
                mlflow.log_artifact(artifact)
            return run.info.run_id
    except Exception as exc:  # noqa: BLE001
        log.warning("MLflow logging skipped: %s", exc)
        return None


def _binary(y_true, y_flag) -> dict:
    p, r, f1, _ = precision_recall_fscore_support(y_true, y_flag, average="binary", zero_division=0)
    healthy = ~np.asarray(y_true)
    fa = float(np.asarray(y_flag)[healthy].mean()) if healthy.any() else 0.0
    return {"precision": float(p), "recall": float(r), "f1": float(f1), "healthy_window_flag_rate": fa}


def _lead(labels: list[str], flags: list[bool]) -> float | None:
    """Windows between first sustained alarm (3 in a row) and first labelled-fault window (>0 = alarm came first)."""
    first_fault = next((i for i, lab in enumerate(labels) if lab != "healthy"), None)
    alarm = next((i for i in range(len(flags) - 2) if all(flags[i:i + 3])), None)
    if first_fault is None or alarm is None:
        return None
    return float(first_fault - alarm)


def train_all(db: Session) -> dict:
    from ml.training_corpus import build_corpus

    corpus = build_corpus(CORPUS_PER_CLASS)
    fit_runs = [r for i, r in enumerate(corpus) if i % 5 != 4]
    val_runs = [r for i, r in enumerate(corpus) if i % 5 == 4]
    Xfit = np.vstack([relative_matrix(r.features) for r in fit_runs])
    yfit = np.concatenate([r.labels for r in fit_runs])
    Xval = np.vstack([relative_matrix(r.features) for r in val_runs])
    yval = np.concatenate([r.labels for r in val_runs])

    files = list(db.scalars(select(SensorFile).where(SensorFile.provenance == "synthetic")).all())
    data = {f.sensor_file_id: _windows(db, f) for f in files}
    test = [f for f in files if data[f.sensor_file_id] and data[f.sensor_file_id][0].label is not None]
    Xte = np.vstack([feature_matrix(data[f.sensor_file_id]) for f in test])
    yte = np.concatenate([[w.label for w in data[f.sensor_file_id]] for f in test])

    # ---------------- detectors fitted on healthy windows only
    H = Xfit[yfit == "healthy"]
    iso = IsolationForest(n_estimators=300, contamination="auto", random_state=7).fit(H)
    thr = float(np.quantile(-iso.score_samples(H), IF_QUANTILE))
    limits = np.quantile(H, LIMIT_QUANTILE, axis=0)
    iso_path = _models_dir() / f"{IF_VERSION}.joblib"
    th_path = _models_dir() / f"{TH_VERSION}.joblib"
    joblib.dump({"model": iso, "threshold": thr, "features": list(MODEL_FEATURES)}, iso_path)
    joblib.dump({"limits": limits, "features": list(MODEL_FEATURES)}, th_path)

    def det_metrics(X, y, flags_fn, score=None):
        t = y != "healthy"
        out = {k: v for k, v in _binary(t, flags_fn(X)).items()}
        if score is not None and t.any():
            out["pr_auc"] = float(average_precision_score(t, score(X)))
        return out

    iso_flag = lambda X: -iso.score_samples(X) > thr  # noqa: E731
    lim_flag = lambda X: (X > limits).any(axis=1)  # noqa: E731
    iso_score = lambda X: -iso.score_samples(X)  # noqa: E731
    leads_iso, leads_th = [], []
    for f in test:
        ws = data[f.sensor_file_id]
        X = feature_matrix(ws)
        labels = [w.label for w in ws]
        a, b = _lead(labels, list(iso_flag(X))), _lead(labels, list(lim_flag(X)))
        if a is not None:
            leads_iso.append(a)
        if b is not None:
            leads_th.append(b)
    hours = len(yte[yte == "healthy"]) * 24.0
    iso_metrics = {**{f"val_{k}": v for k, v in det_metrics(Xval, yval, iso_flag, iso_score).items()},
                   **{f"test_{k}": v for k, v in det_metrics(Xte, yte, iso_flag, iso_score).items()},
                   "test_false_alarms_per_1000_h": 1000 * float(iso_flag(Xte)[yte == "healthy"].sum()) / max(hours, 1),
                   "test_median_lead_windows": float(np.median(leads_iso)) if leads_iso else None}
    th_metrics = {**{f"val_{k}": v for k, v in det_metrics(Xval, yval, lim_flag).items()},
                  **{f"test_{k}": v for k, v in det_metrics(Xte, yte, lim_flag).items()},
                  "test_false_alarms_per_1000_h": 1000 * float(lim_flag(Xte)[yte == "healthy"].sum()) / max(hours, 1),
                  "test_median_lead_windows": float(np.median(leads_th)) if leads_th else None}

    # ---------------- fault classifier
    rf = RandomForestClassifier(n_estimators=400, min_samples_leaf=2, class_weight="balanced", random_state=7,
                                n_jobs=-1).fit(Xfit, yfit)
    pval, pred = rf.predict(Xval), rf.predict(Xte)
    labels_present = [c for c in CLASSES if c in set(yte) | set(pred)]
    pr, rc, f1c, sup = precision_recall_fscore_support(yte, pred, labels=labels_present, zero_division=0)
    faulty = yte != "healthy"
    rf_metrics = {"val_macro_f1": float(f1_score(yval, pval, average="macro", labels=sorted(set(yval)), zero_division=0)),
                  "test_macro_f1": float(f1_score(yte, pred, average="macro", labels=sorted(set(yte)), zero_division=0)),
                  "test_accuracy": float((pred == yte).mean()),
                  "test_fault_class_accuracy_on_faulty_windows": float((pred[faulty] == yte[faulty]).mean()) if faulty.any() else None}
    per_class = {c: {"precision": float(a), "recall": float(b), "f1": float(cc), "support": int(d)}
                 for c, a, b, cc, d in zip(labels_present, pr, rc, f1c, sup, strict=True)}
    cm = confusion_matrix(yte, pred, labels=labels_present).tolist()
    rf_path = _models_dir() / f"{RF_VERSION}.joblib"
    joblib.dump({"model": rf, "features": list(MODEL_FEATURES), "classes": list(rf.classes_)}, rf_path)

    split = {"train": f"domain-randomized synthetic corpus, {len(fit_runs)} runs ({len(yfit)} windows)",
             "validation": f"{len(val_runs)} held-out corpus runs ({len(yval)} windows), used to choose alarm thresholds",
             "test_assets": sorted(f.asset_id for f in test),
             "policy": "train on randomized simulator corpus; test on casebook runs from a different simulator configuration; "
                       "NASA IMS real data scored only",
             "reserved_for_real_data": ["ZA-2115"]}
    results = {}
    for mid, name, kind, params, metrics, path in (
        (TH_VERSION, "Learned-limit threshold detector", "threshold",
         {"limit_quantile": LIMIT_QUANTILE, "baseline_frac": BASELINE_FRAC, "features": list(MODEL_FEATURES)}, th_metrics, str(th_path)),
        (IF_VERSION, "Isolation Forest", "anomaly",
         {"n_estimators": 300, "threshold_quantile": IF_QUANTILE, "baseline_frac": BASELINE_FRAC, "features": list(MODEL_FEATURES)},
         iso_metrics, str(iso_path)),
        (RF_VERSION, "Random Forest fault classifier", "classifier",
         {"n_estimators": 400, "min_samples_leaf": 2, "class_weight": "balanced"},
         {**rf_metrics, "per_class": per_class, "confusion_matrix": cm, "labels": labels_present}, str(rf_path)),
    ):
        run_id = _mlflow_log(mid, {**params, "split": split["policy"]}, metrics, path)
        for old in (mid, mid.replace("-v2", "-v1")):
            existing = db.get(ModelVersion, old)
            if existing:
                db.delete(existing)
                db.flush()
        db.add(ModelVersion(model_id=mid, name=name, kind=kind, version=mid.split("-")[-1], params=params,
                            metrics=metrics, data_split=split, artifact_path=path, mlflow_run_id=run_id))
        results[mid] = metrics
    db.flush()
    for f in db.scalars(select(SensorFile)).all():
        score_sensor_file(db, f, data.get(f.sensor_file_id))
    return {"split": split, "metrics": results}


def _load_models():
    d = _models_dir()
    iso = joblib.load(d / f"{IF_VERSION}.joblib") if (d / f"{IF_VERSION}.joblib").exists() else None
    rf = joblib.load(d / f"{RF_VERSION}.joblib") if (d / f"{RF_VERSION}.joblib").exists() else None
    return iso, rf


EVENT_TYPES = {"outer_race": "Outer-race defect signature", "inner_race": "Inner-race defect signature",
               "rolling_element": "Rolling-element defect signature", "unbalance": "1x unbalance signature",
               "misalignment": "2x misalignment signature", "healthy": "Unclassified anomaly"}


def score_sensor_file(db: Session, sf: SensorFile, windows: list[SensorWindow] | None = None) -> int:
    ws = windows or _windows(db, sf)
    if not ws:
        return 0
    iso, rf = _load_models()
    th = threshold_flags(ws)
    X = feature_matrix(ws)
    scores = -iso["model"].score_samples(X) if iso else np.zeros(len(ws))
    thr = iso["threshold"] if iso else np.inf
    proba = rf["model"].predict_proba(X) if rf else None
    for i, w in enumerate(ws):
        w.threshold_flag = th[i]
        w.anomaly_score = round(float(scores[i]), 5)
        w.anomaly_flag = bool(scores[i] > thr)
        if proba is not None:
            k = int(np.argmax(proba[i]))
            w.predicted_class = rf["classes"][k]
            w.class_proba = {c: round(float(p), 4) for c, p in zip(rf["classes"], proba[i], strict=True)}
        w.model_version = f"{IF_VERSION}+{RF_VERSION}"
    db.execute(delete(SensorEvent).where(SensorEvent.sensor_file_id == sf.sensor_file_id))
    # contiguous runs of anomaly (IF or threshold) of length >= 2 become events
    n, i = 0, 0
    while i < len(ws):
        if ws[i].anomaly_flag or ws[i].threshold_flag:
            j = i
            while j + 1 < len(ws) and (ws[j + 1].anomaly_flag or ws[j + 1].threshold_flag):
                j += 1
            if j > i:
                seg = ws[i:j + 1]
                classes = [w.predicted_class for w in seg if w.predicted_class and w.predicted_class != "healthy"]
                cls = max(set(classes), key=classes.count) if classes else "healthy"
                peak = max(w.anomaly_score or 0 for w in seg)
                sev = "critical" if peak > thr * 1.6 else "high" if peak > thr * 1.25 else "medium"
                n += 1
                db.add(SensorEvent(event_id=f"SE-{sf.sensor_file_id[3:]}-{n:02d}", asset_id=sf.asset_id,
                                   sensor_file_id=sf.sensor_file_id, t_start=seg[0].t_start, t_end=seg[-1].t_start,
                                   event_type=EVENT_TYPES.get(cls, "Unclassified anomaly"), severity=sev, score=round(float(peak), 4),
                                   detector=f"{IF_VERSION} / {TH_VERSION}",
                                   details={"windows": [w.window_id for w in seg], "predicted_class": cls,
                                            "threshold_windows": sum(w.threshold_flag for w in seg),
                                            "if_windows": sum(w.anomaly_flag for w in seg),
                                            "max_kurtosis": round(max(w.features["kurtosis"] for w in seg), 2),
                                            "max_velocity_mm_s": round(max(w.features["velocity_rms_mm_s"] for w in seg), 2)}))
            i = j + 1
        else:
            i += 1
    return n
