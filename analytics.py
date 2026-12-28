"""
analytics.py - Ontology-based analytics over the healthcare knowledge graph.

All statistics are computed with SPARQL queries (Owlready2's native SPARQL
engine) over the reasoned ontology, so inferred facts (defined classes,
SWRL-derived diagnoses, property chains) are included in the analytics.

Run:  python analytics.py      (or option 4 in app.py)
"""

import os
import sys

from owlready2 import World

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = """
PREFIX hc:   <http://test.org/healthcare.owl#>
PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

QUERIES = {
    "diseases_per_class": """
        SELECT ?class (COUNT(DISTINCT ?d) AS ?n) WHERE {
            ?class rdfs:subClassOf* hc:Disease .
            ?sub rdfs:subClassOf* ?class .
            ?d rdf:type ?sub .
        } GROUP BY ?class ORDER BY DESC(?n)""",
    "most_shared_symptoms": """
        SELECT ?s (COUNT(?d) AS ?n) WHERE {
            ?d hc:has_identifying_symptom ?s .
        } GROUP BY ?s ORDER BY DESC(?n) LIMIT 8""",
    "most_recommended_treatments": """
        SELECT ?t (COUNT(?d) AS ?n) WHERE {
            ?d hc:recommends_treatment ?t .
        } GROUP BY ?t ORDER BY DESC(?n) LIMIT 8""",
    "symptoms_per_category": """
        SELECT ?cat (COUNT(?s) AS ?n) WHERE {
            ?cat rdfs:subClassOf hc:Symptom .
            ?s rdf:type ?cat .
        } GROUP BY ?cat ORDER BY DESC(?n)""",
    "contagious_diseases": """
        SELECT ?d ?cause WHERE {
            ?d rdf:type hc:ContagiousDisease .
            ?d hc:caused_by ?cause .
        }""",
    "red_flag_diseases": """
        SELECT ?d (COUNT(?s) AS ?n) WHERE {
            ?d hc:has_identifying_symptom ?s .
            ?s rdf:type hc:RedFlagSymptom .
        } GROUP BY ?d ORDER BY DESC(?n)""",
    "patient_diagnoses": """
        SELECT ?p ?d WHERE {
            ?p rdf:type hc:Patient .
            ?p hc:has_diagnosis ?d .
        }""",
    "patient_risk_classes": """
        SELECT ?class (COUNT(DISTINCT ?p) AS ?n) WHERE {
            ?class rdfs:subClassOf* hc:Patient .
            ?sub rdfs:subClassOf* ?class .
            ?p rdf:type ?sub .
            FILTER(?class != hc:Patient)
        } GROUP BY ?class ORDER BY DESC(?n)""",
}


def _name(x):
    return getattr(x, "name", str(x))


def run(world, key):
    return list(world.sparql(PREFIX + QUERIES[key]))


def jaccard_similarity(onto, top=6):
    """Pairwise disease similarity by shared symptoms (Jaccard index)."""
    ds = list(onto.Disease.instances())
    pairs = []
    for i, a in enumerate(ds):
        sa = set(a.has_identifying_symptom)
        for b in ds[i + 1:]:
            sb = set(b.has_identifying_symptom)
            j = len(sa & sb) / len(sa | sb)
            if j > 0:
                pairs.append((j, a, b, sa & sb))
    pairs.sort(key=lambda x: x[0], reverse=True)
    return pairs[:top]


def _table(rows, headers, width=28):
    print("  " + "".join(h.ljust(width) for h in headers))
    print("  " + "-" * (width * len(headers)))
    for r in rows:
        print("  " + "".join(str(_name(c)).ljust(width) for c in r))


def report(path=None):
    path = path or os.path.join(HERE, "healthcare_inferred.owl")
    if not os.path.exists(path):
        path = os.path.join(HERE, "healthcare.owl")
    world = World()
    onto = world.get_ontology("file://" + path.replace("\\", "/")).load()
    inferred = path.endswith("_inferred.owl")

    print("\n" + "=" * 72)
    print("  ONTOLOGY ANALYTICS REPORT  (" + os.path.basename(path) + ")")
    print("=" * 72)
    if not inferred:
        print("  note: run builder.py with Java installed to include inferred facts.")

    print(f"\n  Knowledge base size: {len(list(onto.classes()))} classes, "
          f"{len(list(onto.individuals()))} individuals, "
          f"{len(list(onto.object_properties()))} object properties, "
          f"{len(list(onto.data_properties()))} data properties, "
          f"{len(list(onto.rules()))} SWRL rules")

    print("\n[1] Diseases per class (includes reasoner-classified classes)")
    _table(run(world, "diseases_per_class"), ["Class", "Diseases"])

    print("\n[2] Symptoms shared by the most diseases (least specific)")
    _table(run(world, "most_shared_symptoms"), ["Symptom", "Diseases"])

    print("\n[3] Most frequently recommended treatments")
    _table(run(world, "most_recommended_treatments"), ["Treatment", "Diseases"])

    print("\n[4] Symptoms per body-system category")
    _table(run(world, "symptoms_per_category"), ["Category", "Symptoms"])

    print("\n[5] Contagious diseases (inferred via defined class ContagiousDisease)")
    _table(run(world, "contagious_diseases"), ["Disease", "Cause"])

    print("\n[6] Diseases by number of red-flag symptoms")
    _table(run(world, "red_flag_diseases"), ["Disease", "Red-flag symptoms"])

    print("\n[7] Most similar disease pairs (Jaccard index over symptoms)")
    for j, a, b, shared in jaccard_similarity(onto):
        print(f"  {a.name:<15} ~ {b.name:<15} {j:.2f}  shared: "
              + ", ".join(s.name for s in shared))

    if inferred:
        print("\n[8] Sample patients - diagnoses inferred by SWRL rules")
        _table(run(world, "patient_diagnoses"), ["Patient", "Diagnosis"])
        print("\n[9] Patient population by inferred risk class")
        _table(run(world, "patient_risk_classes"), ["Class", "Patients"])
    print()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    report()
