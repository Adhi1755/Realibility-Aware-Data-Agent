"""Provenance graph generated from a stored execution record (never decorative)."""

from __future__ import annotations

from typing import Any


def build_graph(record: dict[str, Any]) -> dict[str, Any]:
    """Dataset → columns → filters → transforms → calculation → result → chart/validation, from record['steps']."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []

    def node(nid: str, ntype: str, label: str, detail: dict[str, Any] | None = None) -> str:
        nodes.append({"id": nid, "type": ntype, "label": label, "detail": detail or {}})
        return nid

    ds = record["dataset"]
    root = node("dataset", "dataset", ds.get("filename") or "Dataset",
                {"id": ds.get("id"), "fingerprint": ds.get("fingerprint"), "rows": record["accounting"]["rows_total"], "version": ds.get("version")})
    col_ids = []
    for c in record.get("columns_used", []):
        cid = node(f"col:{c['name']}", "column", c["name"], {"type": c["type"]})
        edges.append({"source": root, "target": cid})
        col_ids.append(cid)
    prev: list[str] = col_ids or [root]
    for s in record["steps"]:
        if s["kind"] in ("dataset", "columns"):
            continue
        ntype = {"filter": "filter", "transform": "transform", "calculation": "calculation", "result": "result"}.get(s["kind"], "transform")
        nid = node(s["id"], ntype, s["label"], {**s.get("detail", {}), "rows_in": s.get("rows_in"), "rows_out": s.get("rows_out")})
        for p in prev:
            edges.append({"source": p, "target": nid})
        prev = [nid]
    result_id = prev[0]
    chart = (record.get("result") or {}).get("chart")
    if chart:
        cid = node("chart", "chart", f"{chart['type']} chart", {"points": len(chart["labels"])})
        edges.append({"source": result_id, "target": cid})
    val = record.get("validation", {})
    checks = val.get("checks", [])
    vid = node("validation", "validation", f"Validation: {val.get('status', 'unknown')}",
               {"passed": sum(1 for c in checks if c["passed"]), "total": len(checks)})
    edges.append({"source": result_id, "target": vid})
    return {"nodes": nodes, "edges": edges}
