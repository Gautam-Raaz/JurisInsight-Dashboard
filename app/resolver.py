# app/resolver.py
from flask import Blueprint, redirect, url_for, abort
from app import db

resolver_bp = Blueprint("resolver", __name__)

def _find_act_parent(doc_id: int):
    """
    If doc_id is a subsection row in document_links(kind='act'), return its parent_doc_id.
    Returns None if no mapping exists.
    """
    link = db.document_links.find_one(
        {"kind": "act", "doc_id": {"$in": [doc_id, str(doc_id)]}},
        {"_id": 0, "parent_doc_id": 1}
    )
    return (link or {}).get("parent_doc_id")

def _has_cycle(child_id: int, parent_id: int) -> bool:
    """
    Detect a simple A <-> B cycle in document_links(kind='act').
    If parent points back to child, treat as cycle.
    """
    return bool(
        db.document_links.find_one(
            {
                "kind": "act",
                "doc_id": {"$in": [parent_id, str(parent_id)]},
                "parent_doc_id": {"$in": [child_id, str(child_id)]},
            },
            {"_id": 1}
        )
    )

@resolver_bp.route("/doc/<int:doc_id>")
def resolve_doc(doc_id: int):
    """
    Universal resolver:
      - Acts: subsection -> parent (+ ?highlight=subsection when parent != child)
      - Top-level Act / Judgment / Tribunal / District: open directly
      - Optional catalog fallback by kind
    """

    # 1) Prefer Act child→parent mapping
    parent_id = _find_act_parent(doc_id)
    if parent_id is not None:
        # If mapping says the child is actually the parent (self-loop), just open the act
        if parent_id == doc_id:
            return redirect(url_for("acts.view_act", doc_id=doc_id))

        # If parent points back to child, avoid ping-pong -> open parent without highlight
        if _has_cycle(doc_id, parent_id):
            return redirect(url_for("acts.view_act", doc_id=parent_id))

        # Normal child -> parent with highlight on the subsection
        return redirect(url_for("acts.view_act", doc_id=parent_id, highlight=doc_id))

    # 2) Top-level Act? Open directly
    if db.acts.find_one({"doc_id": doc_id}, {"_id": 1}):
        return redirect(url_for("acts.view_act", doc_id=doc_id))

    # 3) Judgment / Tribunal / District
    if db.judgments.find_one({"doc_id": doc_id}, {"_id": 1}):
        return redirect(url_for("judgments.view", doc_id=doc_id))

    if db.tribunals.find_one({"doc_id": doc_id}, {"_id": 1}):
        return redirect(url_for("tribunals.view_tribunals", doc_id=doc_id))

    if hasattr(db, "district_court") and db.district_court.find_one({"doc_id": doc_id}, {"_id": 1}):
        return redirect(url_for("districtcourt.view", doc_id=doc_id))

    # 4) Catalog fallback (optional; keep if you maintain a catalog with kinds)
    cat = db.catalog.find_one({"level": "doc", "doc_id": doc_id}, {"kind": 1})
    if cat:
        kind = (cat.get("kind") or "").lower()
        if kind == "act":
            return redirect(url_for("acts.view_act", doc_id=doc_id))
        if kind == "judgment":
            return redirect(url_for("judgments.view", doc_id=doc_id))
        if kind == "tribunal":
            return redirect(url_for("tribunals.view_tribunals", doc_id=doc_id))
        if kind == "district_court":
            return redirect(url_for("districtcourt.view", doc_id=doc_id))

    abort(404, description="Document id not found")
