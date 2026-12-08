"""Temporal knowledge graph (blueprint Section 6).

The graph is a derived index of the canonical store. Every node carries `available_at` (when the fact
became known) and `access_level`; every query takes a clearance and an `as_of` time and only traverses
nodes visible under both — the access filter is applied during traversal, not afterwards.

Lite profile: NetworkX MultiDiGraph rebuilt from the canonical store.
Full profile: the same nodes/edges are written to Neo4j by `Neo4jSync` (MERGE on stable IDs).
"""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime

import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.core.domain import FM_BY_ID, OUTCOME_DISPLAY, symptom_label
from services.core.models import (
    Asset,
    CauseHypothesis,
    Component,
    Document,
    Incident,
    Intervention,
    InterventionOutcome,
    Line,
    SensorEvent,
    Site,
)

EPOCH = "1970-01-01T00:00:00"
NODE_TYPES = ("Location", "Asset", "Component", "Incident", "Symptom", "FailureMode", "CauseHypothesis",
              "Intervention", "Outcome", "Document", "SensorEvent", "TechnicianRole")


def _iso(d: datetime | None) -> str:
    return d.isoformat() if d else EPOCH


class TemporalGraph:
    def __init__(self):
        self.g = nx.MultiDiGraph()
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ building
    def node(self, nid: str, ntype: str, label: str, available_at: str = EPOCH, access_level: str = "internal", **props):
        self.g.add_node(nid, type=ntype, label=label, available_at=available_at, access_level=access_level, **props)

    def edge(self, a: str, b: str, rel: str, available_at: str = EPOCH, **props):
        self.g.add_edge(a, b, key=rel, rel=rel, available_at=available_at, **props)

    def build(self, db: Session) -> None:
        with self._lock:
            self.g.clear()
            for s in db.scalars(select(Site)).all():
                self.node(s.site_id, "Location", s.name, kind="site", provenance=s.provenance)
            for ln in db.scalars(select(Line)).all():
                self.node(ln.line_id, "Location", ln.name, kind="line")
                self.edge(ln.line_id, ln.site_id, "PART_OF")
            for a in db.scalars(select(Asset)).all():
                self.node(a.asset_id, "Asset", f"{a.asset_id} {a.name}", _iso(a.commissioned_at), a.access_level,
                          asset_type=a.asset_type, model=a.model, provenance=a.provenance, criticality=a.criticality)
                self.edge(a.asset_id, a.line_id, "LOCATED_AT")
            for c in db.scalars(select(Component)).all():
                self.node(c.component_id, "Component", f"{c.component_type.replace('_', ' ')} {c.position} {c.part_number}".strip(),
                          _iso(c.valid_from), "internal", component_type=c.component_type, position=c.position,
                          part_number=c.part_number, valid_from=_iso(c.valid_from),
                          valid_to=_iso(c.valid_to) if c.valid_to else None, asset_id=c.asset_id)
                self.edge(c.asset_id, c.component_id, "HAS_COMPONENT", _iso(c.valid_from), valid_from=_iso(c.valid_from),
                          valid_to=_iso(c.valid_to) if c.valid_to else None)
                if c.replaced_by:
                    self.edge(c.component_id, c.replaced_by, "REPLACED_BY", _iso(c.valid_to))
            for fm in FM_BY_ID.values():
                self.node(fm.failure_mode_id, "FailureMode", fm.name, component_type=fm.component_type)
            for (iid,) in db.execute(select(Incident.incident_id)).all():
                self.add_incident(db, iid)
            for (did,) in db.execute(select(Document.document_id)).all():
                self.add_document(db, did)
            for ev in db.scalars(select(SensorEvent)).all():
                self.add_sensor_event(ev)

    def add_incident(self, db: Session, incident_id: str) -> None:
        with self._lock:
            inc = db.get(Incident, incident_id)
            if inc is None:
                return
            at = _iso(inc.reported_at)
            self.node(inc.incident_id, "Incident", f"{inc.incident_id} {inc.title}", at, inc.access_level,
                      observed_at=_iso(inc.observed_at), severity=inc.severity, status=inc.status,
                      retrievable=inc.retrievable, provenance=inc.provenance, asset_id=inc.asset_id,
                      component_type=inc.component_type)
            self.edge(inc.asset_id, inc.incident_id, "EXPERIENCED", at, observed_at=_iso(inc.observed_at))
            if inc.component_id:
                self.edge(inc.incident_id, inc.component_id, "AFFECTED", at)
            for s in inc.symptoms:
                sid = f"SYM:{s}"
                if sid not in self.g:
                    self.node(sid, "Symptom", symptom_label(s))
                self.edge(inc.incident_id, sid, "SHOWED", at, severity=inc.severity)
            if inc.recurrence_of:
                self.edge(inc.incident_id, inc.recurrence_of, "RECURRENCE_OF", at)
            for h in db.scalars(select(CauseHypothesis).where(CauseHypothesis.incident_id == incident_id)).all():
                hat = at
                self.node(h.hypothesis_id, "CauseHypothesis", f"{h.status}: {h.cause_text}", hat, inc.access_level,
                          status=h.status, failure_mode_id=h.failure_mode_id)
                self.edge(inc.incident_id, h.hypothesis_id, "INVESTIGATED_AS", hat, review_status=h.status)
                if h.failure_mode_id:
                    self.edge(h.hypothesis_id, h.failure_mode_id, "CONCERNS", hat)
                    if h.status == "confirmed":
                        self.edge(inc.incident_id, h.failure_mode_id, "INVOLVED", hat, status="confirmed")
            for iv in db.scalars(select(Intervention).where(Intervention.incident_id == incident_id)).all():
                ivat = _iso(iv.performed_at)
                self.node(iv.intervention_id, "Intervention", f"{iv.intervention_id} {iv.action}", ivat, inc.access_level,
                          action_type=iv.action_type, work_order_ref=iv.work_order_ref, performed_at=ivat)
                self.edge(iv.intervention_id, iv.asset_id, "APPLIED_TO", ivat, performed_at=ivat)
                self.edge(iv.intervention_id, inc.incident_id, "ADDRESSED", ivat)
                if iv.component_id:
                    self.edge(iv.intervention_id, iv.component_id, "TARGETED", ivat, action_type=iv.action_type)
                rid = f"ROLE:{iv.performed_by}"
                if rid not in self.g:
                    self.node(rid, "TechnicianRole", iv.performed_by)
                self.edge(iv.intervention_id, rid, "PERFORMED_BY", ivat)
                for o in db.scalars(select(InterventionOutcome).where(InterventionOutcome.intervention_id == iv.intervention_id)).all():
                    oat = _iso(o.observation_end or o.observed_at or iv.performed_at)
                    self.node(o.outcome_id, "Outcome", OUTCOME_DISPLAY.get(o.outcome_label, o.outcome_label), oat,
                              inc.access_level, outcome_label=o.outcome_label, verification_source=o.verification_source,
                              window_days=o.recurrence_window_days, review_status=o.review_status)
                    self.edge(iv.intervention_id, o.outcome_id, "HAD_OUTCOME", oat, verified_at=oat)

    def add_document(self, db: Session, document_id: str) -> None:
        with self._lock:
            d = db.get(Document, document_id)
            if d is None:
                return
            at = _iso(d.authored_at or d.ingested_at)
            self.node(d.document_id, "Document", d.title or d.filename, at, d.access_level, doc_type=d.doc_type,
                      provenance=d.provenance, injection_suspect=bool((d.flags or {}).get("injection_suspect")))
            for iid in d.incident_refs or []:
                if iid in self.g:
                    self.edge(iid, d.document_id, "DOCUMENTED_IN", at)
            for aid in d.asset_ids or []:
                if aid in self.g and not d.incident_refs:
                    self.edge(aid, d.document_id, "DESCRIBED_IN", at)

    def add_sensor_event(self, ev: SensorEvent) -> None:
        with self._lock:
            at = _iso(ev.t_end)
            self.node(ev.event_id, "SensorEvent", f"{ev.event_type} ({ev.detector})", at, "internal",
                      severity=ev.severity, score=ev.score, t_start=_iso(ev.t_start), t_end=at)
            self.edge(ev.event_id, ev.asset_id, "OBSERVED_ON", at, time_window=[_iso(ev.t_start), at])

    # ------------------------------------------------------------------ visibility
    def visible(self, nid: str, clearance: tuple[str, ...], as_of: datetime | None) -> bool:
        d = self.g.nodes.get(nid)
        if d is None or d.get("access_level", "internal") not in clearance:
            return False
        if d.get("type") == "Incident" and not d.get("retrievable", True):
            return False
        return as_of is None or d.get("available_at", EPOCH) <= as_of.isoformat()

    def _neighbors(self, nid: str, clearance, as_of):
        for _, b, data in self.g.out_edges(nid, data=True):
            if self.visible(b, clearance, as_of):
                yield b, data["rel"], "out"
        for a, _, data in self.g.in_edges(nid, data=True):
            if self.visible(a, clearance, as_of):
                yield a, data["rel"], "in"

    # ------------------------------------------------------------------ queries
    def related_incidents(self, seeds: list[str], clearance: tuple[str, ...], as_of: datetime | None,
                          component_type: str | None = None, limit: int = 40) -> dict[str, dict]:
        """Multi-hop expansion from seed incidents/assets to related incidents, with the path that justifies each."""
        out: dict[str, dict] = {}

        def add(iid: str, score: float, why: str, path: list[str]):
            if iid in seeds or not self.visible(iid, clearance, as_of):
                return
            if iid not in out or out[iid]["graph_score"] < score:
                out[iid] = {"graph_score": score, "why": why, "path": path}

        with self._lock:
            for s in seeds:
                if s not in self.g or not self.visible(s, clearance, as_of):
                    continue
                stype = self.g.nodes[s]["type"]
                if stype == "Asset":
                    for b, rel, _ in self._neighbors(s, clearance, as_of):
                        if rel == "EXPERIENCED":
                            same = component_type and self.g.nodes[b].get("component_type") == component_type
                            add(b, 0.85 if same else 0.5, "same asset" + (" and component type" if same else ""), [s, b])
                    continue
                if stype != "Incident":
                    continue
                aid = self.g.nodes[s].get("asset_id")
                ctype = component_type or self.g.nodes[s].get("component_type")
                # recurrence chain (both directions, up to 3 hops)
                q = deque([(s, 0, [s])])
                seen = {s}
                while q:
                    n, depth, path = q.popleft()
                    if depth >= 3:
                        continue
                    for b, rel, _ in self._neighbors(n, clearance, as_of):
                        if rel == "RECURRENCE_OF" and b not in seen:
                            seen.add(b)
                            add(b, 1.0 - 0.1 * depth, "recurrence chain", path + [b])
                            q.append((b, depth + 1, path + [b]))
                # same asset, same component type
                if aid in self.g:
                    for b, rel, _ in self._neighbors(aid, clearance, as_of):
                        if rel == "EXPERIENCED":
                            same = self.g.nodes[b].get("component_type") == ctype
                            add(b, 0.8 if same else 0.4, "same asset" + (" and component type" if same else ""), [s, aid, b])
                # shared confirmed failure mode on same asset type (2 hops via FailureMode)
                atype = self.g.nodes[aid].get("asset_type") if aid in self.g else None
                for fm, rel, _ in self._neighbors(s, clearance, as_of):
                    if rel != "INVOLVED":
                        continue
                    for b, rel2, _ in self._neighbors(fm, clearance, as_of):
                        if rel2 == "INVOLVED" and self.g.nodes[b].get("type") == "Incident":
                            b_aid = self.g.nodes[b].get("asset_id")
                            same_type = b_aid in self.g and self.g.nodes[b_aid].get("asset_type") == atype
                            add(b, 0.6 if same_type else 0.35, f"shared confirmed failure mode {fm}", [s, fm, b])
        return dict(sorted(out.items(), key=lambda kv: -kv[1]["graph_score"])[:limit])

    def neighborhood(self, root: str, clearance, as_of: datetime | None, depth: int = 2, max_nodes: int = 400) -> dict:
        with self._lock:
            if root not in self.g or not self.visible(root, clearance, as_of):
                return {"nodes": [], "edges": []}
            seen = {root}
            q = deque([(root, 0)])
            while q and len(seen) < max_nodes:
                n, d = q.popleft()
                if d >= depth:
                    continue
                for b, _, _ in self._neighbors(n, clearance, as_of):
                    if b not in seen:
                        seen.add(b)
                        q.append((b, d + 1))
            return self._export(seen, clearance, as_of)

    def export(self, clearance, as_of: datetime | None, types: set[str] | None = None) -> dict:
        with self._lock:
            ids = {n for n, d in self.g.nodes(data=True)
                   if self.visible(n, clearance, as_of) and (not types or d["type"] in types)}
            return self._export(ids, clearance, as_of)

    def _export(self, ids: set[str], clearance, as_of) -> dict:
        nodes = [{"id": n, **{k: v for k, v in self.g.nodes[n].items()}} for n in ids]
        edges = []
        for a, b, data in self.g.edges(data=True):
            if a in ids and b in ids:
                edges.append({"source": a, "target": b, **data})
        return {"nodes": nodes, "edges": edges}

    def shortest_path(self, a: str, b: str, clearance, as_of: datetime | None) -> list[dict]:
        with self._lock:
            view = nx.subgraph_view(self.g.to_undirected(as_view=True), filter_node=lambda n: self.visible(n, clearance, as_of))
            try:
                path = nx.shortest_path(view, a, b)
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                return []
            out = []
            for i, n in enumerate(path):
                rel = None
                if i + 1 < len(path):
                    m = path[i + 1]
                    rel = next(iter(self.g.get_edge_data(n, m) or self.g.get_edge_data(m, n) or {}), None)
                out.append({"id": n, "type": self.g.nodes[n]["type"], "label": self.g.nodes[n]["label"], "rel_to_next": rel})
            return out

    def configuration_at(self, asset_id: str, when: datetime) -> list[dict]:
        """Components installed on an asset at a point in time (valid_from <= t < valid_to)."""
        t = when.isoformat()
        out = []
        with self._lock:
            for _, c, data in self.g.out_edges(asset_id, data=True):
                if data["rel"] != "HAS_COMPONENT":
                    continue
                if data["valid_from"] <= t and (data["valid_to"] is None or t < data["valid_to"]):
                    out.append({"component_id": c, **self.g.nodes[c]})
        return out

    def stats(self) -> dict:
        by_type: dict[str, int] = {}
        for _, d in self.g.nodes(data=True):
            by_type[d["type"]] = by_type.get(d["type"], 0) + 1
        return {"nodes": self.g.number_of_nodes(), "edges": self.g.number_of_edges(), "by_type": by_type}


_graph: TemporalGraph | None = None
_glock = threading.Lock()


def get_graph(rebuild: bool = False) -> TemporalGraph:
    global _graph
    with _glock:
        if _graph is None or rebuild:
            from services.core.db import session_scope

            g = TemporalGraph()
            with session_scope() as db:
                g.build(db)
            _graph = g
        return _graph


class Neo4jSync:  # pragma: no cover - requires docker-compose full profile
    """Writes the derived graph into Neo4j with MERGE on stable IDs (idempotent)."""

    def __init__(self, uri: str, user: str, password: str):
        from neo4j import GraphDatabase

        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def sync(self, tg: TemporalGraph, batch: int = 500) -> None:
        nodes = [{"id": n, **{k: v for k, v in d.items() if isinstance(v, (str, int, float, bool)) or v is None}}
                 for n, d in tg.g.nodes(data=True)]
        with self.driver.session() as s:
            for t in NODE_TYPES:
                s.run(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{t}) REQUIRE n.id IS UNIQUE")
            for i in range(0, len(nodes), batch):
                for t in NODE_TYPES:
                    rows = [n for n in nodes[i:i + batch] if n["type"] == t]
                    if rows:
                        s.run(f"UNWIND $rows AS r MERGE (n:{t} {{id: r.id}}) SET n += r", rows=rows)
            edges = [{"a": a, "b": b, "rel": d["rel"], "available_at": d.get("available_at")} for a, b, d in tg.g.edges(data=True)]
            for rel in {e["rel"] for e in edges}:
                rows = [e for e in edges if e["rel"] == rel]
                s.run(f"UNWIND $rows AS r MATCH (a {{id: r.a}}), (b {{id: r.b}}) MERGE (a)-[e:{rel}]->(b) "
                      "SET e.available_at = r.available_at", rows=rows)

    def asset_history(self, asset_id: str, clearance: list[str], as_of: str) -> list[dict]:
        q = ("MATCH (a:Asset {id: $asset_id})-[:EXPERIENCED]->(i:Incident) "
             "WHERE i.access_level IN $clearance AND i.available_at <= $as_of "
             "OPTIONAL MATCH (iv:Intervention)-[:ADDRESSED]->(i) "
             "OPTIONAL MATCH (iv)-[:HAD_OUTCOME]->(o:Outcome) WHERE o.available_at <= $as_of "
             "RETURN i.id AS incident_id, i.observed_at AS observed_at, "
             "collect({intervention: iv.label, outcome: o.outcome_label, performed_at: iv.performed_at}) AS history "
             "ORDER BY observed_at DESC")
        with self.driver.session() as s:
            return [r.data() for r in s.run(q, asset_id=asset_id, clearance=clearance, as_of=as_of)]
