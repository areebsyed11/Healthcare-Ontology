"""
webapp.py - Interactive web UI for the ontology-based diagnosis system.

Run:   python webapp.py      then open http://127.0.0.1:5000

The web UI reuses the same logic as app.py:
  * Pellet reasoner + SWRL rules over healthcare.owl (logical diagnosis)
  * IDF-weighted symptom scoring (ranked differential)
  * SPARQL analytics from analytics.py
"""

import os
import threading

from flask import Flask, jsonify, render_template, request

import analytics
import app as core

HERE = os.path.dirname(os.path.abspath(__file__))
web = Flask(__name__, template_folder=os.path.join(HERE, "templates"))
LOCK = threading.Lock()  # Owlready2 and the reasoner are not thread-safe


def reasoned_path():
    return core.INFERRED_FILE if os.path.exists(core.INFERRED_FILE) else core.ASSERTED_FILE


def disease_info(d):
    return {
        "name": d.name,
        "label": core.label(d),
        "description": d.comment[0] if d.comment else "",
        "classes": [c.name for c in d.is_a if c.name != "Disease"],
        "cause": d.caused_by,
        "contagious": d.is_contagious,
        "symptoms": [s.name for s in d.has_identifying_symptom],
        "treatments": [core.label(t) for t in d.recommends_treatment],
    }


@web.route("/")
def index():
    return render_template("index.html", disclaimer=core.DISCLAIMER)


@web.route("/api/meta")
def meta():
    with LOCK:
        _, onto = core.load()
        groups = {}
        for s in sorted(onto.Symptom.instances(), key=lambda s: s.name):
            cats = [c.name for c in s.is_a if c.name not in ("Symptom", "RedFlagSymptom")]
            cat = cats[0] if cats else "Other"
            groups.setdefault(cat, []).append({
                "name": s.name,
                "label": core.label(s),
                "red_flag": onto.RedFlagSymptom in s.is_a,
            })
        return jsonify({
            "symptom_groups": groups,
            "diseases": [d.name for d in onto.Disease.instances()],
        })


@web.route("/api/diagnose", methods=["POST"])
def diagnose():
    body = request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Expected a JSON object."}), 400
    names = body.get("symptoms") or []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        return jsonify({"error": "'symptoms' must be a list of names."}), 400
    try:
        age = core.parse_age(body.get("age"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    use_reasoner = body.get("reasoner", True)

    with LOCK:
        world, onto = core.load()
        symptoms, lookup = core.build_lookup(onto)
        user_symptoms, notes = core.parse_symptoms(",".join(names), symptoms, lookup)
        if not user_symptoms:
            return jsonify({"error": "Select at least one symptom."}), 400

        scored = core.score_diseases(onto, user_symptoms)
        logic, reasoner_error = None, None
        if use_reasoner:
            try:
                logic = core.reason_about_patient(world, onto, user_symptoms, age)
            except Exception as e:
                reasoner_error = f"Reasoner unavailable ({e.__class__.__name__}). Is Java installed?"

        rule_dx = set(logic["diagnoses"]) if logic else set()
        for r in scored:
            if r["disease"] in rule_dx:
                r["confidence"] = min(1.0, r["confidence"] + core.RULE_BONUS)
        scored.sort(key=lambda r: (r["disease"] in rule_dx, r["confidence"]), reverse=True)

        result = {
            "symptoms": [s.name for s in user_symptoms],
            "age": age,
            "notes": notes,
            "reasoner_error": reasoner_error,
            "ranked": [{
                **disease_info(r["disease"]),
                "confidence": round(r["confidence"] * 100, 1),
                "rule_confirmed": r["disease"] in rule_dx,
                "matched": [s.name for s in r["exact"]],
                "related": [f"{s.name} (~{u.name})" for s, u in r["partial"]],
                "missing": [s.name for s in r["missing"]],
            } for r in scored[:6]],
        }
        if logic:
            result["logic"] = {
                "diagnoses": [d.name for d in logic["diagnoses"]],
                "derived_symptoms": [s.name for s in logic["derived_symptoms"]],
                "classes": [{"name": c.name, "message": core.CLASS_MESSAGES.get(c.name, "")}
                            for c in logic["classes"]],
                "treatments": [core.label(t) for t in logic["treatments"]],
            }
        return jsonify(result)


@web.route("/api/patients")
def patients():
    with LOCK:
        _, onto = core.load(reasoned_path())
        return jsonify([{
            "name": core.label(p),
            "age": p.has_age,
            "symptoms": [s.name for s in p.has_symptom],
            "diagnoses": [d.name for d in p.has_diagnosis],
            "classes": [c.name for c in core.patient_classes(onto, p)],
            "treatments": [core.label(t) for t in p.suggested_treatment],
        } for p in onto.Patient.instances()])


@web.route("/api/diseases")
def diseases():
    with LOCK:
        _, onto = core.load(reasoned_path())
        out = []
        for d in onto.Disease.instances():
            info = disease_info(d)
            info["rules"] = [str(r).replace(onto.name + ".", "") for r in onto.rules()
                             if r.comment and f"for {d.name}:" in r.comment[0]]
            out.append(info)
        return jsonify(out)


@web.route("/api/analytics")
def analytics_api():
    with LOCK:
        world, onto = core.load(reasoned_path())
        name = lambda x: getattr(x, "name", str(x))
        q = {k: [[name(c) for c in row] for row in analytics.run(world, k)]
             for k in analytics.QUERIES}
        q["similarity"] = [[a.name, b.name, round(j, 2), [s.name for s in shared]]
                           for j, a, b, shared in analytics.jaccard_similarity(onto, top=8)]
        q["size"] = {
            "classes": len(list(onto.classes())),
            "individuals": len(list(onto.individuals())),
            "object_properties": len(list(onto.object_properties())),
            "data_properties": len(list(onto.data_properties())),
            "rules": len(list(onto.rules())),
        }
        return jsonify(q)


if __name__ == "__main__":
    core.ensure_ontology()
    print("Open http://127.0.0.1:5000 in your browser (Ctrl+C to stop).")
    web.run(host="127.0.0.1", port=5000, debug=False, threaded=False)
