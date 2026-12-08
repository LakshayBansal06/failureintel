"""Hybrid, temporal, graph-expanded and outcome-aware retrieval (blueprint Section 7).

Pipeline per query:
  1 parse question → asset / component / symptom / time / intent
  2 access-control + as-of visibility filter, pushed into every store (pre-filter)
  3 dense + BM25 candidates
  4 structured incident candidates from the canonical store (SQL)            [B4+]
  5 graph expansion over the temporal knowledge graph                        [B4+]
  6 temporal/configuration compatibility (drops superseded guidance)          [B4+]
  7 cross-encoder rerank of the top candidates                               [B3+]
  8 outcome-aware ranking (outcome relevance + evidence quality)             [B5]
  9 explainable evidence bundle (per-feature contributions, why-retrieved)
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import lru_cache

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.core.config import REPO_ROOT, get_settings
from services.core.domain import FM_BY_ID, NEGATIVE_OUTCOMES, OUTCOME_DISPLAY, symptom_label
from services.core.logging import trace_span
from services.core.models import Asset, Component, Incident
from services.graph.store import get_graph
from services.retrieval.index import get_indexes
from services.retrieval.models import get_embedder, get_reranker
from services.retrieval.query import month_window, parse_query
from services.retrieval.stores import Filter, IndexItem

FEATURES = ("sem", "lex", "rerank", "asset", "comp", "time", "context", "graph", "outcome", "evidence")
N_CANDIDATES = 60
N_RERANK = 25


@dataclass
class RetrievalConfig:
    name: str
    label: str
    bm25: bool = True
    dense: bool = True
    rerank: bool = True
    graph: bool = True
    temporal: bool = True
    structured: bool = True
    outcome: bool = True
    verifier: bool = True
    weights: dict = field(default_factory=dict)
    weights_version: str = "v1"

    def enabled(self) -> set[str]:
        f = set()
        if self.dense:
            f.add("sem")
        if self.bm25:
            f.add("lex")
        if self.rerank:
            f.add("rerank")
        if self.structured or self.graph or self.temporal:
            f |= {"asset", "comp", "context"}
        if self.temporal:
            f.add("time")
        if self.graph:
            f.add("graph")
        if self.outcome:
            f |= {"outcome", "evidence"}
        return f


def _weights_file() -> dict:
    return yaml.safe_load(get_settings().retrieval_weights.read_text(encoding="utf-8"))


def weights(version: str | None = None) -> tuple[str, dict]:
    wf = _weights_file()
    v = version or wf["active"]
    return v, dict(wf["versions"][v]["weights"])


def experiments() -> dict:
    return yaml.safe_load((REPO_ROOT / "config" / "retrieval" / "experiments.yaml").read_text(encoding="utf-8"))


def load_config(name: str = "B5", weights_version: str | None = None, overrides: dict | None = None) -> RetrievalConfig:
    ex = experiments()
    if name in ex["baselines"]:
        spec = dict(ex["baselines"][name])
    elif name in ex["ablations"]:
        ab = dict(ex["ablations"][name])
        spec = {**ex["baselines"][ab.pop("base")], **ab}
    else:
        raise KeyError(f"unknown retrieval config {name}")
    v, w = weights(weights_version)
    if overrides:
        w.update(overrides)
    label = spec.pop("label")
    return RetrievalConfig(name=name, label=label, weights=w, weights_version=v, **spec)


# ----------------------------------------------------------------------------------- helpers
@lru_cache(maxsize=1)
def _asset_cache_key() -> float:
    return time.time()


class _Context:
    """Per-query lookups over the canonical store and catalog."""

    def __init__(self, db: Session, as_of: datetime):
        self.db = db
        self.as_of = as_of
        self.as_of_iso = as_of.isoformat()
        self.catalog = get_indexes().catalog
        self.assets = {a.asset_id: a for a in db.scalars(select(Asset)).all()}
        self._inc_items: dict[str, list[IndexItem]] | None = None

    def incident_items(self) -> dict[str, list[IndexItem]]:
        if self._inc_items is None:
            m: dict[str, list[IndexItem]] = {}
            for it in self.catalog.items.values():
                if it.kind in ("case", "intervention", "outcome"):
                    for r in it.incident_refs:
                        m.setdefault(r, []).append(it)
            self._inc_items = m
        return self._inc_items

    def case_meta(self, incident_id: str) -> dict:
        it = self.catalog.get(incident_id)
        return it.meta if it else {}

    def outcome_known(self, incident_id: str) -> dict | None:
        best = None
        for it in self.incident_items().get(incident_id, []):
            if it.kind == "outcome" and it.available_at <= self.as_of_iso and it.retrievable:
                best = it.meta
        return best

    def confirmed_known(self, incident_id: str) -> str | None:
        for it in self.incident_items().get(incident_id, []):
            if it.kind == "intervention" and it.available_at <= self.as_of_iso:
                return it.meta.get("confirmed_failure_mode")
        return None


def _minmax(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    lo, hi = min(scores.values()), max(scores.values())
    if hi - lo < 1e-9:
        return {k: 1.0 for k in scores}
    return {k: (v - lo) / (hi - lo) for k, v in scores.items()}


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def outcome_relevance(label: str | None, intent: str) -> float:
    if intent == "failure":
        return {"no_improvement": 1.0, "recurrence": 1.0, "worsened": 1.0, "temporary_improvement": 0.75,
                "verified_successful": 0.05, "unknown": 0.15}.get(label or "", 0.0)
    if intent == "success":
        return {"verified_successful": 1.0, "temporary_improvement": 0.35, "unknown": 0.15}.get(label or "", 0.0 if label else 0.0)
    return {"verified_successful": 0.8, "worsened": 0.9, "recurrence": 0.85, "no_improvement": 0.8,
            "temporary_improvement": 0.75, "unknown": 0.3}.get(label or "", 0.2)


# ----------------------------------------------------------------------------------- engine
def search(db: Session, query: str, *, as_of: datetime | None = None, clearance: tuple[str, ...] = ("internal",),
           k: int = 10, config: RetrievalConfig | None = None, context: dict | None = None,
           kinds: tuple[str, ...] | None = None) -> dict:
    cfg = config or load_config("B5")
    as_of = as_of or datetime.utcnow()
    context = context or {}
    timings: dict[str, float] = {}
    t_all = time.perf_counter()
    with trace_span("retrieval.search", config=cfg.name) as span:
        pq = parse_query(query)
        cx = _Context(db, as_of)
        flt = Filter(clearance=tuple(clearance), as_of=as_of, kinds=kinds)
        bundle = get_indexes()

        # resolve query entities
        q_assets = set(pq.asset_ids) | ({context["asset_id"]} if context.get("asset_id") else set())
        for iid in pq.incident_ids:
            m = cx.case_meta(iid)
            it = cx.catalog.get(iid)
            if it and it.asset_ids:
                q_assets |= set(it.asset_ids)
            if m.get("component_type") and m["component_type"] not in pq.component_types:
                pq.component_types.append(m["component_type"])
        q_atypes = set(pq.asset_types) | {cx.assets[a].asset_type for a in q_assets if a in cx.assets}
        q_models = {cx.assets[a].model for a in q_assets if a in cx.assets}
        if context.get("component_type") and context["component_type"] not in pq.component_types:
            pq.component_types.append(context["component_type"])
        q_symptoms = set(pq.symptoms) | set(context.get("symptoms", []))
        outcome_intent = pq.outcome_intent if pq.outcome_intent != "any" else ("any" if pq.intent == "investigate" else "neutral")

        feats: dict[str, dict[str, float]] = {}
        why: dict[str, list[str]] = {}

        def cand(iid: str) -> dict[str, float]:
            return feats.setdefault(iid, {})

        # 3. dense + lexical candidates -----------------------------------------------------------
        t = time.perf_counter()
        if cfg.dense:
            qv = get_embedder().embed_query(query)
            dense = dict(bundle.vector_search(qv, 1000, flt))
            norm = _minmax(dense)
            for iid, _ in sorted(dense.items(), key=lambda kv: -kv[1])[:N_CANDIDATES]:
                cand(iid)
            dense_all = norm
        else:
            dense_all = {}
        timings["dense_ms"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        if cfg.bm25:
            lex = dict(bundle.bm25_search(query, 1000, flt))
            mx = max(lex.values()) if lex else 1.0
            lex_all = {k2: v / mx for k2, v in lex.items()}
            for iid, _ in sorted(lex.items(), key=lambda kv: -kv[1])[:N_CANDIDATES]:
                cand(iid)
        else:
            lex_all = {}
        timings["bm25_ms"] = (time.perf_counter() - t) * 1000

        # 4. structured candidates (canonical store) ------------------------------------------------
        t = time.perf_counter()
        inc_items = cx.incident_items()
        if cfg.structured and (q_atypes or pq.component_types or q_assets):
            stmt = select(Incident.incident_id).join(Asset, Asset.asset_id == Incident.asset_id).where(
                Incident.reported_at <= as_of, Incident.access_level.in_(clearance), Incident.retrievable.is_(True))
            if q_atypes:
                stmt = stmt.where(Asset.asset_type.in_(q_atypes))
            if pq.component_types:
                stmt = stmt.where(Incident.component_type.in_(pq.component_types))
            if q_assets and not q_atypes:
                stmt = stmt.where(Incident.asset_id.in_(q_assets))
            for (iid,) in db.execute(stmt.order_by(Incident.observed_at.desc()).limit(80)).all():
                for it in inc_items.get(iid, []):
                    if flt.match(it):
                        cand(it.item_id)["structured"] = 1.0
        timings["structured_ms"] = (time.perf_counter() - t) * 1000

        # 5. graph expansion -----------------------------------------------------------------------
        t = time.perf_counter()
        graph_info: dict[str, dict] = {}
        if cfg.graph:
            pre = sorted(feats, key=lambda i: -(dense_all.get(i, 0) + lex_all.get(i, 0)))
            seed_incs: list[str] = list(pq.incident_ids)
            for iid in pre:
                it = cx.catalog.get(iid)
                for r in (it.incident_refs if it else []):
                    if r not in seed_incs:
                        seed_incs.append(r)
                if len(seed_incs) >= 5 + len(pq.incident_ids):
                    break
            seeds = seed_incs + sorted(q_assets)
            ctype = pq.component_types[0] if pq.component_types else None
            graph_info = get_graph().related_incidents(seeds, tuple(clearance), as_of, component_type=ctype)
            for inc_id in seed_incs[: len(pq.incident_ids)]:
                graph_info.setdefault(inc_id, {"graph_score": 1.0, "why": "named in question", "path": [inc_id]})
            for inc_id in graph_info:
                for it in inc_items.get(inc_id, []):
                    if flt.match(it):
                        cand(it.item_id)
        timings["graph_ms"] = (time.perf_counter() - t) * 1000

        # feature computation ----------------------------------------------------------------------
        t = time.perf_counter()
        mw = month_window(pq)
        excluded = []
        for iid in list(feats):
            it = cx.catalog.get(iid)
            if it is None or not flt.match(it):
                feats.pop(iid)
                continue
            f = feats[iid]
            f["sem"] = dense_all.get(iid, 0.0)
            f["lex"] = lex_all.get(iid, 0.0)
            refs = it.incident_refs
            meta = cx.case_meta(refs[0]) if refs else {}
            reasons = why.setdefault(iid, [])
            # asset compatibility
            a_ids = set(it.asset_ids)
            if a_ids & q_assets:
                f["asset"] = 1.0
                reasons.append(f"same asset {', '.join(sorted(a_ids & q_assets))}")
            else:
                types = {cx.assets[a].asset_type for a in a_ids if a in cx.assets}
                models = {cx.assets[a].model for a in a_ids if a in cx.assets}
                if models & q_models:
                    f["asset"] = 0.7
                    reasons.append(f"same equipment model {', '.join(sorted(models & q_models))}")
                elif types & q_atypes:
                    f["asset"] = 0.5
                    reasons.append(f"same asset type {', '.join(sorted(types & q_atypes))}")
                else:
                    f["asset"] = 0.0
            # component compatibility
            ctype = meta.get("component_type") or it.meta.get("component_type")
            if ctype and ctype in pq.component_types:
                f["comp"] = 1.0 if (not pq.positions or meta.get("position") in pq.positions) else 0.8
                reasons.append(f"same component type ({ctype.replace('_', ' ')})")
            else:
                f["comp"] = 0.0
            # context: symptoms + operating context
            syms = set(meta.get("symptoms") or [])
            jac = len(syms & q_symptoms) / len(syms | q_symptoms) if syms and q_symptoms else 0.0
            if syms & q_symptoms:
                reasons.append("shared symptoms: " + ", ".join(symptom_label(s) for s in sorted(syms & q_symptoms)))
            op = 0.0
            oc = meta.get("operating_context") or {}
            if context.get("load_pct") is not None and oc.get("load_pct") is not None:
                op = 1 - min(abs(oc["load_pct"] - context["load_pct"]) / 50.0, 1.0)
            f["context"] = 0.7 * jac + 0.3 * op
            # temporal / configuration compatibility
            comp_ok = 1.0
            app = it.meta.get("applicability") or {}
            if cfg.temporal and app:
                vf, vt = app.get("valid_from"), app.get("valid_to")
                if (vf and as_of < datetime.fromisoformat(vf)) or (vt and as_of > datetime.fromisoformat(vt)):
                    excluded.append({"item_id": iid, "reason": f"guidance not applicable at {as_of:%Y-%m-%d} "
                                                               f"(valid {vf or '…'} to {vt or '…'})"})
                    feats.pop(iid)
                    continue
                models = set(app.get("asset_models") or [])
                if models and q_models and not (models & q_models):
                    comp_ok = 0.3
                    reasons.append("guidance written for a different equipment model")
                elif models & q_models:
                    reasons.append("guidance applies to this equipment model")
            if meta.get("component_id") and a_ids & q_assets:
                c = db.get(Component, meta["component_id"])
                if c is not None and c.valid_to is not None and c.valid_to <= as_of:
                    comp_ok = min(comp_ok, 0.6)
                    reasons.append(f"component {c.component_id} replaced on {c.valid_to:%Y-%m-%d}")
            time_match = comp_ok
            if mw and meta.get("observed_at"):
                obs = datetime.fromisoformat(meta["observed_at"])
                time_match = 1.0 if mw[0] <= obs < mw[1] else 0.2
                if time_match == 1.0:
                    reasons.append(f"observed in {mw[0]:%B %Y}")
            f["time"] = 0.5 * comp_ok + 0.5 * time_match
            # graph
            gi = next((graph_info[r] for r in refs if r in graph_info), None)
            f["graph"] = gi["graph_score"] if gi else 0.0
            if gi:
                reasons.append(f"graph: {gi['why']}")
            # outcome + evidence quality (only facts known at query time)
            out_meta = cx.outcome_known(refs[0]) if refs else None
            label = out_meta.get("outcome_label") if out_meta else None
            f["outcome"] = outcome_relevance(label, outcome_intent) if outcome_intent != "neutral" else 0.5
            ev = 0.0
            if out_meta:
                ev += 0.4 if out_meta.get("verification_source", "none") != "none" else 0.0
                ev += 0.2 if out_meta.get("window_days") else 0.0
            if refs and cx.confirmed_known(refs[0]):
                ev += 0.2
            ev += 0.2 if it.kind == "chunk" else 0.0
            f["evidence"] = min(ev, 1.0)
            if f.get("structured"):
                reasons.append("matched structured filters (asset type / component)")
        timings["features_ms"] = (time.perf_counter() - t) * 1000

        enabled = cfg.enabled()
        w = cfg.weights

        def pre_score(f: dict[str, float]) -> float:
            return sum(w[n] * f.get(n, 0.0) for n in enabled if n != "rerank")

        # 7. rerank ---------------------------------------------------------------------------------
        t = time.perf_counter()
        ranked = sorted(feats, key=lambda i: -pre_score(feats[i]))
        if cfg.rerank and ranked:
            top = ranked[:N_RERANK]
            texts = [cx.catalog.get(i).text[:700] for i in top]
            scores = get_reranker().score(query, texts)
            for i, s_ in zip(top, scores, strict=True):
                feats[i]["rerank"] = _sigmoid(s_) if get_reranker().name != "lexical-overlap (deterministic fallback)" else min(s_ / 3, 1.0)
        timings["rerank_ms"] = (time.perf_counter() - t) * 1000

        def final(f):
            return sum(w[n] * f.get(n, 0.0) for n in enabled)

        order = sorted(feats, key=lambda i: (-final(feats[i]), i))
        results = []
        for rank, iid in enumerate(order[:k], 1):
            it = cx.catalog.get(iid)
            f = feats[iid]
            refs = it.incident_refs
            meta = cx.case_meta(refs[0]) if refs else {}
            out_meta = cx.outcome_known(refs[0]) if refs else None
            contributions = {n: round(w[n] * f.get(n, 0.0), 4) for n in sorted(enabled)}
            results.append({
                "rank": rank, "item_id": iid, "kind": it.kind, "score": round(final(f), 4),
                "incident_refs": refs, "document_id": it.document_id, "doc_type": it.doc_type,
                "asset_ids": it.asset_ids, "provenance": it.provenance, "access_level": it.access_level,
                "available_at": it.available_at, "text": it.text[:900],
                "locator": {"page_no": it.meta.get("page_no"), "span": it.meta.get("span")} if it.kind == "chunk" else None,
                "injection_suspect": bool(it.meta.get("injection_suspect")),
                "explanation": {
                    "matched_asset_type": sorted({cx.assets[a].asset_type for a in it.asset_ids if a in cx.assets} & q_atypes),
                    "matched_symptoms": [symptom_label(s) for s in sorted(set(meta.get("symptoms") or []) & q_symptoms)],
                    "matched_component": meta.get("component_type") if meta.get("component_type") in pq.component_types else None,
                    "outcome": ({"label": out_meta["outcome_label"], "display": OUTCOME_DISPLAY.get(out_meta["outcome_label"]),
                                 "window_days": out_meta.get("window_days"), "verification_source": out_meta.get("verification_source"),
                                 "negative": out_meta["outcome_label"] in NEGATIVE_OUTCOMES} if out_meta else None),
                    "confirmed_cause": (FM_BY_ID[c].name if (c := (cx.confirmed_known(refs[0]) if refs else None)) in FM_BY_ID else None),
                    "features": {n: round(f.get(n, 0.0), 4) for n in FEATURES},
                    "contributions": contributions,
                    "why": why.get(iid, []) or ["text similarity"],
                },
            })
        timings["total_ms"] = (time.perf_counter() - t_all) * 1000
        span["attrs"].update(n_candidates=len(feats), k=k)
    return {
        "query": query, "as_of": as_of.isoformat(), "config": {"name": cfg.name, "label": cfg.label,
                                                               "weights_version": cfg.weights_version,
                                                               "enabled_features": sorted(enabled)},
        "parsed": pq.to_dict(), "results": results, "excluded": excluded[:20],
        "n_candidates": len(feats), "timings": {k2: round(v, 2) for k2, v in timings.items()},
        "incident_ranking": incident_ranking(results),
    }


def incident_ranking(results: list[dict]) -> list[str]:
    seen: list[str] = []
    for r in results:
        for i in r["incident_refs"]:
            if i not in seen:
                seen.append(i)
    return seen


def with_flags(cfg: RetrievalConfig, **kw) -> RetrievalConfig:
    return replace(cfg, **kw)
