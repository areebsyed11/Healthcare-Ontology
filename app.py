"""
app.py - Ontology-based Medical Diagnosis & Analytics System (CLI).

Combines two kinds of reasoning over healthcare.owl:
  1. Symbolic / logical reasoning: the user becomes a Patient individual, the
     Pellet DL reasoner applies the ontology's SWRL rules, property chain and
     defined classes to infer has_diagnosis, risk classes and treatments.
  2. Weighted evidence scoring: every disease is ranked by how well its
     symptoms match, with rare (more specific) symptoms weighted higher (IDF).

Usage
  python app.py                               interactive menu
  python app.py --symptoms "Fever, Cough" --age 30   one-shot diagnosis
  python app.py --patients                    reasoned sample patients
  python app.py --analytics                   SPARQL analytics report
  python app.py --no-reasoner ...             skip Pellet (no Java needed)

DISCLAIMER: educational project only - not a medical device.
"""

import argparse
import difflib
import math
import os
import sys

from owlready2 import World, sync_reasoner_pellet

import analytics

HERE = os.path.dirname(os.path.abspath(__file__))
ASSERTED_FILE = os.path.join(HERE, "healthcare.owl")
INFERRED_FILE = os.path.join(HERE, "healthcare_inferred.owl")

DISCLAIMER = (
    "DISCLAIMER: This is an educational Knowledge Representation & Reasoning\n"
    "project, NOT a medical device. Results are not a diagnosis. Always consult\n"
    "a qualified doctor. In an emergency, contact your local emergency services."
)
LINE = "=" * 72
THIN = "-" * 72

# Credit for a symptom that is related (variant/generalisation) but not exact.
RELATED_CREDIT = 0.5
RULE_BONUS = 0.15


# ---------------------------------------------------------------------------
# Ontology loading
# ---------------------------------------------------------------------------
def ensure_ontology():
    if not os.path.exists(ASSERTED_FILE):
        print("healthcare.owl not found - building it now (python builder.py)...")
        import builder
        builder.main()


def load(path=ASSERTED_FILE):
    """Load an ontology into its own World so repeated runs don't interfere."""
    world = World()
    onto = world.get_ontology("file://" + path.replace("\\", "/")).load()
    return world, onto


def patient_classes(onto, p):
    """Every Patient subclass p belongs to, including implied superclasses.

    Pellet's results only list the most specific classes, so a HighRiskPatient
    would otherwise not show up as IsolationRequiredPatient or DiagnosedPatient.
    """
    found = set()
    for c in p.is_a:
        found |= c.ancestors()
    return sorted((c for c in found if c is not onto.Patient and onto.Patient in c.ancestors()),
                  key=lambda c: c.name)


def parse_age(value):
    """Returns an int in 0-120, or None if blank. Raises ValueError otherwise."""
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if not (text.isascii() and text.isdigit() and int(text) <= 120):
        raise ValueError("Age must be a whole number from 0 to 120.")
    return int(text)


def label(entity):
    return entity.label[0] if entity.label else entity.name


# ---------------------------------------------------------------------------
# Symptom input parsing
# ---------------------------------------------------------------------------
def _norm(text):
    return "".join(ch for ch in text.lower() if ch.isalnum())


def build_lookup(onto):
    symptoms = sorted(onto.Symptom.instances(), key=lambda s: s.name)
    lookup = {}
    for s in symptoms:
        lookup[_norm(s.name)] = s
        for l in s.label:
            lookup[_norm(l)] = s
    return symptoms, lookup


def parse_symptoms(text, symptoms, lookup):
    """Accepts names, labels or list numbers; fuzzy-matches typos."""
    found, notes = [], []
    for raw in [t.strip() for t in text.split(",") if t.strip()]:
        if raw.isdigit() and 1 <= int(raw) <= len(symptoms):
            s = symptoms[int(raw) - 1]
        elif _norm(raw) in lookup:
            s = lookup[_norm(raw)]
        else:
            close = difflib.get_close_matches(_norm(raw), lookup.keys(), n=1, cutoff=0.75)
            if close:
                s = lookup[close[0]]
                notes.append(f"Interpreted '{raw}' as {s.name}")
            else:
                notes.append(f"Unknown symptom '{raw}' - ignored")
                continue
        if s not in found:
            found.append(s)
    return found, notes


def print_symptom_menu(symptoms):
    print("\n--- AVAILABLE SYMPTOMS (type names or numbers) ---")
    cells = [f"{i:>2}. {s.name}" for i, s in enumerate(symptoms, 1)]
    for i in range(0, len(cells), 3):
        print("".join(c.ljust(25) for c in cells[i:i + 3]))
    print(THIN)


# ---------------------------------------------------------------------------
# Weighted evidence scoring
# ---------------------------------------------------------------------------
def _ancestors(s):
    """All more-general forms of s (transitive closure of is_variant_of)."""
    seen, stack = set(), list(s.is_variant_of)
    while stack:
        g = stack.pop()
        if g not in seen:
            seen.add(g)
            stack.extend(g.is_variant_of)
    return seen


def related_symptoms(onto, s):
    """Symptoms linked to s through is_variant_of in either direction."""
    down = {x for x in onto.Symptom.instances() if s in _ancestors(x)}
    return _ancestors(s) | down


def score_diseases(onto, user_symptoms):
    diseases = list(onto.Disease.instances())
    n = len(diseases)
    df = {}
    for d in diseases:
        for s in d.has_identifying_symptom:
            df[s] = df.get(s, 0) + 1
    weight = {s: 1 + math.log(n / c) for s, c in df.items()}

    user = set(user_symptoms)
    related = {u: related_symptoms(onto, u) for u in user}
    results = []
    for d in diseases:
        d_syms = list(d.has_identifying_symptom)
        total_w = sum(weight[s] for s in d_syms)
        got_w, exact, partial, explained = 0.0, [], [], set()
        for s in d_syms:
            if s in user:
                got_w += weight[s]; exact.append(s); explained.add(s)
            else:
                hits = [u for u in user if s in related[u]]
                if hits:
                    got_w += RELATED_CREDIT * weight[s]
                    partial.append((s, hits[0])); explained.update(hits)
        if not exact and not partial:
            continue
        coverage = got_w / total_w
        precision = len(explained) / len(user)
        results.append({
            "disease": d, "coverage": coverage, "precision": precision,
            "confidence": 0.6 * coverage + 0.4 * precision,
            "exact": exact, "partial": partial,
            "missing": [s for s in d_syms if s not in exact and s not in [p[0] for p in partial]],
        })
    results.sort(key=lambda r: r["confidence"], reverse=True)
    return results


# ---------------------------------------------------------------------------
# Logical reasoning (Pellet + SWRL)
# ---------------------------------------------------------------------------
def reason_about_patient(world, onto, user_symptoms, age):
    with onto:
        p = onto.Patient("CurrentUser", label=["You"])
        p.has_symptom = list(user_symptoms)
        if age is not None:
            p.has_age = age
        sync_reasoner_pellet(world, infer_property_values=True, debug=0)
    return {
        "diagnoses": list(p.has_diagnosis),
        "classes": patient_classes(onto, p),
        "treatments": list(p.suggested_treatment),
        "derived_symptoms": [s for s in p.has_symptom if s not in user_symptoms],
    }


CLASS_MESSAGES = {
    "UrgentCarePatient": "URGENT: one or more red-flag symptoms - seek medical care promptly.",
    "HighRiskPatient": "HIGH RISK: age group + contagious diagnosis - see a doctor soon.",
    "IsolationRequiredPatient": "Contagious condition suspected - limit contact with others.",
    "ChronicCarePatient": "Possible chronic condition - needs long-term follow-up with a doctor.",
    "ElderlyPatient": "Age 65+ - complications are more likely.",
    "PediatricPatient": "Child patient - dosing must be decided by a pediatrician.",
    "FebrilePatient": "Fever present.",
    "RespiratoryPatient": "Respiratory symptoms present.",
    "DiagnosedPatient": "Reasoner derived at least one rule-based diagnosis.",
}


# ---------------------------------------------------------------------------
# Diagnosis flow
# ---------------------------------------------------------------------------
def diagnose(user_text, age=None, use_reasoner=True, top=5):
    world, onto = load()
    symptoms, lookup = build_lookup(onto)
    user_symptoms, notes = parse_symptoms(user_text, symptoms, lookup)
    for n in notes:
        print("  note:", n)
    if not user_symptoms:
        print("\nNo recognised symptoms entered.")
        return

    print(f"\nSymptoms: {', '.join(s.name for s in user_symptoms)}"
          + (f" | Age: {age}" if age is not None else ""))

    scored = score_diseases(onto, user_symptoms)

    logic = None
    if use_reasoner:
        print("Running Pellet reasoner over the ontology + SWRL rules...")
        try:
            logic = reason_about_patient(world, onto, user_symptoms, age)
        except Exception as e:
            print(f"  (Reasoner unavailable: {e.__class__.__name__}. Is Java installed? "
                  f"Showing scoring results only.)")

    rule_dx = set(logic["diagnoses"]) if logic else set()
    for r in scored:
        if r["disease"] in rule_dx:
            r["confidence"] = min(1.0, r["confidence"] + RULE_BONUS)
    scored.sort(key=lambda r: (r["disease"] in rule_dx, r["confidence"]), reverse=True)

    print("\n" + LINE)
    print("  RESULTS")
    print(LINE)

    if logic:
        print("\n[Logical inference - Pellet reasoner]")
        if logic["derived_symptoms"]:
            print("  Derived symptoms (SWRL generalisation): "
                  + ", ".join(s.name for s in logic["derived_symptoms"]))
        if logic["diagnoses"]:
            print("  Rule-based diagnosis (has_diagnosis): "
                  + ", ".join(d.name for d in logic["diagnoses"]))
        else:
            print("  No SWRL diagnosis rule fired (key symptom combination not met).")
        for c in logic["classes"]:
            if c.name in CLASS_MESSAGES:
                print(f"  - {c.name}: {CLASS_MESSAGES[c.name]}")
        if logic["treatments"]:
            print("  Suggested care (property chain has_diagnosis o recommends_treatment):")
            print("    " + ", ".join(label(t) for t in logic["treatments"]))

    if not scored:
        print("\nNo disease in the knowledge base matches these symptoms.")
    else:
        print(f"\n[Ranked differential - weighted symptom matching, top {min(top, len(scored))}]")
        for i, r in enumerate(scored[:top], 1):
            d = r["disease"]
            tag = "  <- rule-confirmed" if d in rule_dx else ""
            bar = "#" * round(r["confidence"] * 20)
            print(f"\n {i}. {d.name:<16} {r['confidence']*100:5.1f}%  {bar}{tag}")
            if d.comment:
                print(f"    {d.comment[0]}")
            types = [c.name for c in d.is_a if c.name not in ("Disease",)]
            print(f"    Type: {', '.join(types)}")
            print(f"    Matched: {', '.join(s.name for s in r['exact']) or '-'}")
            if r["partial"]:
                print("    Related: " + ", ".join(f"{s.name} (~{u.name})" for s, u in r["partial"]))
            if r["missing"]:
                print(f"    Not reported: {', '.join(s.name for s in r['missing'])}")
            print(f"    Treatments: {', '.join(label(t) for t in d.recommends_treatment)}")

    print("\n" + THIN)
    print(DISCLAIMER)
    print(THIN)


# ---------------------------------------------------------------------------
# Sample patients
# ---------------------------------------------------------------------------
def show_patients(use_reasoner=True):
    path = INFERRED_FILE
    if not os.path.exists(path):
        path = ASSERTED_FILE
    world, onto = load(path)
    if use_reasoner and path == ASSERTED_FILE:
        try:
            with onto:
                sync_reasoner_pellet(world, infer_property_values=True, debug=0)
        except Exception as e:
            print(f"(Reasoner unavailable: {e.__class__.__name__}. Is Java installed? "
                  f"Showing asserted facts only.)")
    print("\n" + LINE)
    print("  SAMPLE PATIENTS - facts inferred by the reasoner")
    print(LINE)
    for p in onto.Patient.instances():
        print(f"\n {label(p)} (age {p.has_age})")
        print(f"   Symptoms   : {', '.join(s.name for s in p.has_symptom)}")
        print(f"   Diagnosis  : {', '.join(d.name for d in p.has_diagnosis) or '-'}")
        print(f"   Classified : {', '.join(c.name for c in patient_classes(onto, p)) or '-'}")
        print(f"   Treatments : {', '.join(label(t) for t in p.suggested_treatment) or '-'}")
    print("\n" + DISCLAIMER)


def explore_disease(name):
    world, onto = load(INFERRED_FILE if os.path.exists(INFERRED_FILE) else ASSERTED_FILE)
    diseases = {_norm(d.name): d for d in onto.Disease.instances()}
    key = _norm(name)
    if key not in diseases:
        close = difflib.get_close_matches(key, diseases.keys(), n=1, cutoff=0.6)
        if not close:
            print("Unknown disease. Options: " + ", ".join(d.name for d in diseases.values()))
            return
        key = close[0]
    d = diseases[key]
    print(f"\n{d.name}: {d.comment[0] if d.comment else ''}")
    print(f"  Classes    : {', '.join(c.name for c in d.is_a)}")
    print(f"  Cause      : {d.caused_by} | Contagious: {d.is_contagious}")
    print(f"  Symptoms   : {', '.join(s.name for s in d.has_identifying_symptom)}")
    print(f"  Treatments : {', '.join(label(t) for t in d.recommends_treatment)}")
    rules = [r for r in onto.rules() if r.comment and f"for {d.name}:" in r.comment[0]]
    for r in rules:
        print(f"  SWRL rule  : {str(r).replace(onto.name + '.', '')}")


# ---------------------------------------------------------------------------
# Interactive menu
# ---------------------------------------------------------------------------
def ask_age():
    while True:
        try:
            return parse_age(input("Age (optional, press Enter to skip): "))
        except ValueError as e:
            print(e)


def interactive(use_reasoner):
    print(LINE)
    print("      ONTOLOGY-BASED MEDICAL DIAGNOSIS & ANALYTICS SYSTEM")
    print(LINE)
    print(DISCLAIMER)
    while True:
        print("\n  1. Diagnose my symptoms")
        print("  2. View sample patients (reasoned)")
        print("  3. Explore a disease")
        print("  4. Ontology analytics (SPARQL)")
        print("  5. Exit")
        choice = input("\nChoose an option: ").strip()
        if choice == "1":
            _, onto = load()
            symptoms, _ = build_lookup(onto)
            print_symptom_menu(symptoms)
            text = input("Enter your symptoms (comma-separated): ")
            diagnose(text, ask_age(), use_reasoner)
        elif choice == "2":
            show_patients(use_reasoner)
        elif choice == "3":
            explore_disease(input("Disease name: "))
        elif choice == "4":
            analytics.report(INFERRED_FILE if os.path.exists(INFERRED_FILE) else ASSERTED_FILE)
        elif choice == "5":
            print("Goodbye. Stay healthy!")
            return
        else:
            print("Please choose 1-5.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Ontology-based medical diagnosis (educational).")
    ap.add_argument("--symptoms", help="comma-separated symptoms for a one-shot diagnosis")
    ap.add_argument("--age", help="patient age (enables Pediatric/Elderly reasoning)")
    ap.add_argument("--patients", action="store_true", help="show reasoned sample patients")
    ap.add_argument("--analytics", action="store_true", help="print the SPARQL analytics report")
    ap.add_argument("--disease", help="explore one disease")
    ap.add_argument("--no-reasoner", action="store_true", help="skip Pellet (no Java needed)")
    args = ap.parse_args()
    try:
        age = parse_age(args.age)
    except ValueError as e:
        ap.error(str(e))

    ensure_ontology()
    use_reasoner = not args.no_reasoner
    if args.symptoms:
        diagnose(args.symptoms, age, use_reasoner)
    elif args.patients:
        show_patients(use_reasoner)
    elif args.analytics:
        analytics.report(INFERRED_FILE if os.path.exists(INFERRED_FILE) else ASSERTED_FILE)
    elif args.disease:
        explore_disease(args.disease)
    else:
        try:
            interactive(use_reasoner)
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye.")


if __name__ == "__main__":
    main()
