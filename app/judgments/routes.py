# app/judgments/routes.py
from flask import Blueprint, render_template, abort, request, jsonify
from app import db
import os

judgments_bp = Blueprint("judgments", __name__, template_folder="../templates")

# ---------- helpers ----------------------------------------------------------

def _all_years():
    try:
        if (
            "catalog" in db.list_collection_names()
            and db.catalog.count_documents({"kind": "judgment", "level": "year"}) > 0
        ):
            yrs = [
                d.get("year")
                for d in db.catalog.find(
                    {"kind": "judgment", "level": "year"}, {"_id": 0, "year": 1}
                )
                if d.get("year") is not None
            ]
        else:
            yrs = [y for y in db.judgments.distinct("year") if y is not None]
        return sorted(set(yrs))
    except Exception as e:
        print(f"[judgments._all_years] error: {e}")
        return []

def _safe_year_for_clear(preferred_year, results):
    if isinstance(preferred_year, int):
        return preferred_year
    for r in results or []:
        if isinstance(r.get("year"), int):
            return r["year"]
    yrs = _all_years()
    return yrs[-1] if yrs else 1950

def _read_text_file(path: str) -> str | None:
    if not path or path.startswith(("http://", "https://")):
        return None
    try:
        with open(path, "rb") as f:
            data = f.read()
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"[judgments._read_text_file] failed to read {path}: {e}")
        return None

def _html_from_doc(j: dict) -> str | None:
    """
    Pull HTML in this order:
      1) NER/HTML fields (when available)
      2) 'content_html' (legacy) or **'content'** (your DB)
      3) file contents at 'path'
    """
    for k in (
        "content_ner_html", "ner_html",
        "content_html", "html", "raw_html", "body_html",
        "content"   # <-- your field
    ):
        v = j.get(k)
        if isinstance(v, str) and v.strip():
            return v
    p = j.get("path") or j.get("file_path") or j.get("local_path")
    if p and os.path.exists(p):
        html = _read_text_file(p)
        if isinstance(html, str) and html.strip():
            return html
    return None

# ---------- Years ------------------------------------------------------------

@judgments_bp.route("/")
def years():
    try:
        use_catalog = (
            "catalog" in db.list_collection_names()
            and db.catalog.count_documents({"kind": "judgment", "level": "year"}) > 0
        )
        if use_catalog:
            years = sorted(
                d["year"]
                for d in db.catalog.find(
                    {"kind": "judgment", "level": "year"}, {"_id": 0, "year": 1}
                )
                if "year" in d and d["year"] is not None
            )
        else:
            years = sorted(y for y in db.judgments.distinct("year") if y is not None)
        return render_template("sc_years.html", years=years or [])
    except Exception as e:
        print(f"[judgments.years] DB error: {e}")
        abort(500)

# ---------- List by year (filters + search) ---------------------------------

@judgments_bp.route("/<int:year>/")
def list_by_year(year: int):
    try:
        q = (request.args.get("q") or "").strip()
        month = (request.args.get("month") or "").strip()
        day = (request.args.get("day") or "").strip()

        mongo_query = {"year": year}
        if month.isdigit():
            mongo_query["month"] = int(month)
        if day.isdigit():



            mongo_query["day"] = int(day)
        if q:
            ors = []
            if q.isdigit():
                ors.append({"doc_id": int(q)})
            ors.append({"title": {"$regex": q, "$options": "i"}})
            ors.append({"full_title": {"$regex": q, "$options": "i"}})
            mongo_query["$or"] = ors

        use_catalog = (
            "catalog" in db.list_collection_names()
            and db.catalog.count_documents(
                {"kind": "judgment", "level": "doc", "year": year}
            ) > 0
        )

        results = []
        if use_catalog:
            docs = list(
                db.catalog.find(
                    {"kind": "judgment", "level": "doc", "year": year},
                    {"_id": 0, "doc_id": 1, "full_title": 1, "title": 1,
                     "year": 1, "month": 1, "day": 1},
                )
            )

            def _matches(d):
                if month.isdigit() and d.get("month") != int(month): return False
                if day.isdigit() and d.get("day") != int(day):       return False
                if not q: return True
                if q.isdigit() and d.get("doc_id") == int(q): return True
                text = (d.get("full_title") or d.get("title") or "")
                return q.lower() in text.lower()

            docs = [d for d in docs if _matches(d)]
            ids = [d.get("doc_id") for d in docs if d.get("doc_id") is not None]
            exist_ids = set(
                r["doc_id"] for r in db.judgments.find(
                    {"doc_id": {"$in": ids}}, {"_id": 0, "doc_id": 1}
                )
            )
            for d in docs:
                results.append({
                    "doc_id": d.get("doc_id"),
                    "title": d.get("full_title") or d.get("title"),
                    "full_title": d.get("full_title"),
                    "year": d.get("year"),
                    "month": d.get("month"),
                    "day": d.get("day"),
                    "exists": d.get("doc_id") in exist_ids,
                })
        else:
            fields = {"_id": 0, "doc_id": 1, "full_title": 1, "title": 1,
                      "year": 1, "month": 1, "day": 1}
            for it in db.judgments.find(mongo_query, fields):
                results.append({
                    "doc_id": it.get("doc_id"),
                    "title": it.get("full_title") or it.get("title"),
                    "full_title": it.get("full_title"),
                    "year": it.get("year"),
                    "month": it.get("month"),
                    "day": it.get("day"),
                    "exists": True,   # present in judgments collection
                })

        results.sort(key=lambda x: (x.get("month") or 0,
                                    x.get("day") or 0,
                                    (x.get("title") or "").lower()))
        return render_template("sc_list.html", judgments=results, year=year, q=q)
    except Exception as e:
        print(f"[judgments.list_by_year] error: {e}")
        abort(500)

# ---------- View -------------------------------------------------------------

@judgments_bp.route("/view/<int:doc_id>")
def view(doc_id: int):
    """
    Render a single judgment.
    Templates expect 'content_html', so we source it from:
      j['content'] (your DB) OR j['content_html'] OR file at j['path'].
    """
    try:
        j = db.judgments.find_one({"doc_id": doc_id}, {"_id": 0})
        if not j:
            abort(404)

        # Title fallback
        if not j.get("title"):
            j["title"] = j.get("full_title")

        # Pull HTML from your 'content' field (or other fallbacks)
        html = _html_from_doc(j)

        return render_template("sc_view.html", judgment=j, content_html=html)
    except Exception as e:
        print(f"[judgments.view] error: {e}")
        abort(500)

# ---------- Search (reuses sc_list.html) ------------------------------------

@judgments_bp.route("/search")
def search():
    try:
        q = (request.args.get("q") or "").strip()
        month = (request.args.get("month") or "").strip()
        day = (request.args.get("day") or "").strip()
        year_param = request.args.get("year")
        preferred_year = int(year_param) if year_param and year_param.isdigit() else None

        query = {}
        if preferred_year is not None: query["year"] = preferred_year
        if month.isdigit():            query["month"] = int(month)
        if day.isdigit():              query["day"] = int(day)
        if q:
            ors = []
            if q.isdigit(): ors.append({"doc_id": int(q)})
            ors += [
                {"title": {"$regex": q, "$options": "i"}},
                {"full_title": {"$regex": q, "$options": "i"}},
            ]
            query["$or"] = ors

        fields = {"_id": 0, "doc_id": 1, "full_title": 1, "title": 1,
                  "year": 1, "month": 1, "day": 1}

        results = []
        for it in db.judgments.find(query, fields).limit(300):
            results.append({
                "doc_id": it.get("doc_id"),
                "title": it.get("full_title") or it.get("title"),
                "full_title": it.get("full_title"),
                "year": it.get("year"),
                "month": it.get("month"),
                "day": it.get("day"),
                "exists": True,
            })

        year_for_clear = _safe_year_for_clear(preferred_year, results)
        return render_template("sc_list.html", judgments=results, q=q, year=year_for_clear)
    except Exception as e:
        print(f"[judgments.search] error: {e}")
        abort(500)

# ---------- NER HTML API -----------------------------------------------------

@judgments_bp.route("/api/ner/<int:doc_id>")
def api_ner_html(doc_id: int):
    """
    Return annotated HTML if available, else raw HTML.
    Uses your 'content' field as a fallback to keep the template unchanged.
    """
    try:
        j = db.judgments.find_one(
            {"doc_id": doc_id},
            {"_id": 0, "content_ner_html": 1, "ner_html": 1,
             "content_html": 1, "html": 1, "raw_html": 1, "body_html": 1,
             "content": 1, "path": 1}
        )
        if not j:
            return jsonify({"error": "not found"}), 404

        html = j.get("content_ner_html") or j.get("ner_html") or _html_from_doc(j) or ""
        return jsonify({"html": html})
    except Exception as e:
        print(f"[judgments.api_ner_html] error: {e}")
        return jsonify({"error": "server error"}), 500
