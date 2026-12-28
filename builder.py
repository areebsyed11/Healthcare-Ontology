"""
builder.py - Builds the Healthcare ontology (healthcare.owl) with Owlready2.

Knowledge Representation & Reasoning project: Ontology-based Analytics
(healthcare / personalized diagnostics).

What gets built
---------------
TBox (terminology)
  * Class hierarchy for diseases, symptoms and treatments
  * Object properties (with inverse, transitive and property-chain axioms)
  * Data properties (contagiousness, pathogen type, patient age, ...)
  * Defined classes (OWL equivalent_to) that a DL reasoner uses to
    classify individuals automatically, e.g. ContagiousDisease,
    FebrilePatient, UrgentCarePatient, IsolationRequiredPatient
  * Disjointness axioms
RBox / Rules
  * SWRL rules that infer has_diagnosis from a patient's key symptoms
  * A SWRL rule that propagates specific symptoms to general ones
    (HighFever -> Fever, DryCough -> Cough, ...)
ABox (assertions)
  * 15 diseases, their symptoms and treatments
  * Sample patients whose diagnoses are left for the reasoner to infer

Outputs
  healthcare.owl            - asserted ontology (open it in Protege)
  healthcare_inferred.owl   - same ontology after running the Pellet reasoner

Run:  python builder.py
"""

import os

from owlready2 import (
    AllDisjoint, ConstrainedDatatype, DataProperty, FunctionalProperty, Imp,
    ObjectProperty, PropertyChain, Thing, TransitiveProperty, get_ontology,
    sync_reasoner_pellet,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ONTO_IRI = "http://test.org/healthcare.owl"
ASSERTED_FILE = os.path.join(HERE, "healthcare.owl")
INFERRED_FILE = os.path.join(HERE, "healthcare_inferred.owl")

# ---------------------------------------------------------------------------
# KNOWLEDGE BASE (15 diseases)
#   symptoms   : typical symptoms (used for weighted scoring in app.py)
#   key        : list of symptom combinations; each combination becomes one
#                SWRL diagnosis rule (all symptoms in it must be present)
#   categories : disease classes the individual belongs to
#   contagious : spreads person-to-person
#   cause      : pathogen type
# ---------------------------------------------------------------------------
KNOWLEDGE_BASE = {
    # Respiratory & viral
    "Flu": {
        "symptoms": ["Fever", "Cough", "BodyAche", "Fatigue", "SoreThroat"],
        "treatments": ["Rest", "Fluids", "Paracetamol", "Antiviral_Meds"],
        "key": [["Fever", "Cough", "BodyAche"]],
        "categories": ["RespiratoryDisease"], "contagious": True, "cause": "Virus",
        "description": "Influenza: an acute viral infection of the respiratory tract.",
    },
    "CommonCold": {
        "symptoms": ["RunnyNose", "Sneezing", "SoreThroat", "MildCough"],
        "treatments": ["Warm_Fluids", "Rest", "Decongestants"],
        "key": [["RunnyNose", "Sneezing"]],
        "categories": ["RespiratoryDisease"], "contagious": True, "cause": "Virus",
        "description": "A mild viral infection of the nose and throat.",
    },
    "COVID19": {
        "symptoms": ["Fever", "DryCough", "LossOfTaste", "LossOfSmell", "ShortnessOfBreath"],
        "treatments": ["Isolation", "Monitor_Oxygen", "Antivirals"],
        "key": [["Fever", "LossOfTaste"], ["Fever", "LossOfSmell"]],
        "categories": ["RespiratoryDisease"], "contagious": True, "cause": "Virus",
        "description": "Infection caused by the SARS-CoV-2 coronavirus.",
    },
    "Pneumonia": {
        "symptoms": ["HighFever", "Chills", "CoughWithPhlegm", "ChestPain", "ShortnessOfBreath"],
        "treatments": ["Antibiotics", "Oxygen_Therapy", "Fluids"],
        "key": [["CoughWithPhlegm", "HighFever"], ["CoughWithPhlegm", "ChestPain"]],
        "categories": ["RespiratoryDisease"], "contagious": True, "cause": "Bacteria",
        "description": "Infection that inflames the air sacs of the lungs.",
    },
    "Asthma": {
        "symptoms": ["Wheezing", "ShortnessOfBreath", "ChestTightness", "CoughAtNight"],
        "treatments": ["Inhaler", "Avoid_Triggers", "Steroids"],
        "key": [["Wheezing", "ShortnessOfBreath"], ["Wheezing", "ChestTightness"]],
        "categories": ["RespiratoryDisease", "ChronicDisease"], "contagious": False, "cause": "NonInfectious",
        "description": "Chronic inflammation and narrowing of the airways.",
    },
    # Vector-borne & tropical
    "Malaria": {
        "symptoms": ["HighFever", "Chills", "Sweating", "Headache", "Nausea"],
        "treatments": ["Antimalarial_Drugs", "Hydration"],
        "key": [["HighFever", "Chills", "Sweating"]],
        "categories": ["VectorBorneDisease"], "contagious": False, "cause": "Parasite",
        "description": "Mosquito-borne parasitic infection (Plasmodium).",
    },
    "Dengue": {
        "symptoms": ["HighFever", "SevereJointPain", "PainBehindEyes", "Rash", "Vomiting"],
        "treatments": ["Hydration", "Pain_Relief_No_Aspirin", "Rest"],
        "key": [["HighFever", "SevereJointPain"], ["HighFever", "PainBehindEyes"]],
        "categories": ["VectorBorneDisease"], "contagious": False, "cause": "Virus",
        "description": "Mosquito-borne viral infection, also called break-bone fever.",
    },
    "Typhoid": {
        "symptoms": ["ProlongedFever", "AbdominalPain", "Weakness", "Headache"],
        "treatments": ["Antibiotics", "Hydration", "Rest"],
        "key": [["ProlongedFever", "AbdominalPain"]],
        "categories": ["GastrointestinalDisease"], "contagious": True, "cause": "Bacteria",
        "description": "Salmonella Typhi infection spread through contaminated food or water.",
    },
    # Digestive
    "FoodPoisoning": {
        "symptoms": ["Nausea", "Vomiting", "Diarrhea", "StomachCramps", "Fever"],
        "treatments": ["Oral_Rehydration", "Rest", "Bland_Diet"],
        "key": [["Diarrhea", "Vomiting"], ["Diarrhea", "StomachCramps"]],
        "categories": ["GastrointestinalDisease"], "contagious": False, "cause": "Bacteria",
        "description": "Illness from eating contaminated food.",
    },
    "Gastritis": {
        "symptoms": ["BurningStomachPain", "Nausea", "Bloating", "Indigestion"],
        "treatments": ["Antacids", "Dietary_Changes", "Avoid_Spicy_Food"],
        "key": [["BurningStomachPain", "Indigestion"], ["BurningStomachPain", "Bloating"]],
        "categories": ["GastrointestinalDisease"], "contagious": False, "cause": "NonInfectious",
        "description": "Inflammation of the stomach lining.",
    },
    # Skin & general
    "Chickenpox": {
        "symptoms": ["Fever", "ItchyRash", "Fatigue", "LossOfAppetite"],
        "treatments": ["CalamineLotion", "Isolation", "Antihistamines"],
        "key": [["ItchyRash", "Fever"]],
        "categories": ["SkinDisease"], "contagious": True, "cause": "Virus",
        "description": "Highly contagious varicella-zoster virus infection with itchy blisters.",
    },
    "Measles": {
        "symptoms": ["HighFever", "Cough", "RunnyNose", "FullBodyRash", "RedEyes"],
        "treatments": ["VitaminA", "Rest", "Fluids"],
        "key": [["FullBodyRash", "HighFever"], ["FullBodyRash", "RedEyes"]],
        "categories": ["SkinDisease"], "contagious": True, "cause": "Virus",
        "description": "Highly contagious viral disease with a full-body rash.",
    },
    # Chronic / neurological
    "Migraine": {
        "symptoms": ["SevereHeadache", "Nausea", "SensitivityToLight", "VisualAura"],
        "treatments": ["DarkRoomRest", "Painkillers", "Anti_Nausea_Meds"],
        "key": [["SevereHeadache", "SensitivityToLight"], ["SevereHeadache", "VisualAura"]],
        "categories": ["NeurologicalDisease", "ChronicDisease"], "contagious": False, "cause": "NonInfectious",
        "description": "Recurrent, often one-sided, throbbing headaches.",
    },
    "Diabetes_Type2": {
        "symptoms": ["ExcessiveThirst", "FrequentUrination", "ExtremeHunger", "BlurredVision", "SlowHealingSores"],
        "treatments": ["Insulin_or_Metformin", "Diet_Control", "Exercise"],
        "key": [["ExcessiveThirst", "FrequentUrination"]],
        "categories": ["MetabolicDisease", "ChronicDisease"], "contagious": False, "cause": "NonInfectious",
        "description": "Chronic condition affecting how the body regulates blood sugar.",
    },
    "Hypertension": {
        "symptoms": ["HighBloodPressure", "SevereHeadache", "Fatigue", "VisionProblems", "ChestPain"],
        "treatments": ["Lifestyle_Changes", "ACE_Inhibitors", "Low_Salt_Diet"],
        "key": [["HighBloodPressure"]],
        "categories": ["CardiovascularDisease", "ChronicDisease"], "contagious": False, "cause": "NonInfectious",
        "description": "Persistently elevated blood pressure in the arteries.",
    },
}

# Symptom taxonomy (class -> symptom individuals). Cough, Headache and Rash
# are general symptoms that specific variants roll up to.
SYMPTOM_CATEGORIES = {
    "FeverSymptom": ["Fever", "HighFever", "ProlongedFever"],
    "RespiratorySymptom": ["Cough", "MildCough", "DryCough", "CoughWithPhlegm", "CoughAtNight",
                           "ShortnessOfBreath", "Wheezing", "ChestTightness", "RunnyNose",
                           "Sneezing", "SoreThroat"],
    "GastrointestinalSymptom": ["Nausea", "Vomiting", "Diarrhea", "StomachCramps", "AbdominalPain",
                                "BurningStomachPain", "Bloating", "Indigestion", "LossOfAppetite"],
    "SkinSymptom": ["Rash", "ItchyRash", "FullBodyRash", "SlowHealingSores"],
    "NeurologicalSymptom": ["Headache", "SevereHeadache", "SensitivityToLight", "VisualAura",
                            "LossOfTaste", "LossOfSmell"],
    "CardiovascularSymptom": ["ChestPain", "HighBloodPressure"],
    "MetabolicSymptom": ["ExcessiveThirst", "FrequentUrination", "ExtremeHunger"],
    "EyeSymptom": ["PainBehindEyes", "RedEyes", "BlurredVision", "VisionProblems"],
    "GeneralSymptom": ["BodyAche", "Fatigue", "Weakness", "SevereJointPain",
                       "Chills", "Sweating"],
}

# Symptoms that should trigger an "urgent care" warning.
RED_FLAG_SYMPTOMS = ["ChestPain", "ShortnessOfBreath", "ChestTightness", "HighFever",
                     "ProlongedFever", "VisionProblems"]

# specific symptom -> more general symptom (is_variant_of, transitive)
SYMPTOM_VARIANTS = {
    "HighFever": "Fever", "ProlongedFever": "Fever",
    "DryCough": "Cough", "MildCough": "Cough", "CoughWithPhlegm": "Cough", "CoughAtNight": "Cough",
    "SevereHeadache": "Headache",
    "ItchyRash": "Rash", "FullBodyRash": "Rash",
    "BurningStomachPain": "AbdominalPain", "StomachCramps": "AbdominalPain",
    "BlurredVision": "VisionProblems",
}

TREATMENT_CATEGORIES = {
    "Medication": ["Paracetamol", "Antiviral_Meds", "Antivirals", "Antibiotics", "Inhaler",
                   "Steroids", "Antimalarial_Drugs", "Pain_Relief_No_Aspirin", "Antacids",
                   "Antihistamines", "CalamineLotion", "VitaminA", "Painkillers",
                   "Anti_Nausea_Meds", "Insulin_or_Metformin", "ACE_Inhibitors", "Decongestants"],
    "SupportiveCare": ["Rest", "Fluids", "Warm_Fluids", "Hydration", "Oral_Rehydration",
                       "Monitor_Oxygen", "Oxygen_Therapy", "Isolation", "DarkRoomRest"],
    "LifestyleChange": ["Avoid_Triggers", "Bland_Diet", "Dietary_Changes", "Avoid_Spicy_Food",
                        "Diet_Control", "Exercise", "Lifestyle_Changes", "Low_Salt_Diet"],
}

# Sample patients. Diagnoses are NOT asserted; the reasoner infers them.
SAMPLE_PATIENTS = {
    "Patient_Ali":    {"age": 34, "symptoms": ["Fever", "Cough", "BodyAche", "Fatigue"]},
    "Patient_Sara":   {"age": 70, "symptoms": ["HighFever", "CoughWithPhlegm", "ChestPain", "ShortnessOfBreath"]},
    "Patient_Ahmed":  {"age": 8,  "symptoms": ["Fever", "ItchyRash", "Fatigue"]},
    "Patient_Fatima": {"age": 45, "symptoms": ["ExcessiveThirst", "FrequentUrination", "BlurredVision"]},
    "Patient_Bilal":  {"age": 27, "symptoms": ["HighFever", "SevereJointPain", "PainBehindEyes", "Rash"]},
    "Patient_Zara":   {"age": 30, "symptoms": ["SevereHeadache", "SensitivityToLight", "Nausea"]},
    "Patient_Usman":  {"age": 52, "symptoms": ["DryCough", "Fever", "LossOfSmell", "ShortnessOfBreath"]},
}


def camel_to_label(name):
    """'ShortnessOfBreath' -> 'Shortness Of Breath', 'Anti_Nausea_Meds' -> 'Anti Nausea Meds'."""
    out = ""
    for i, ch in enumerate(name.replace("_", " ")):
        if ch.isupper() and i > 0 and name[i - 1] not in " _" and not name[i - 1].isupper():
            out += " "
        out += ch
    return " ".join(out.split())


def build_ontology(world=None):
    onto = (world.get_ontology(ONTO_IRI) if world else get_ontology(ONTO_IRI))

    with onto:
        # ------------------------------------------------------------------
        # TBox: core classes
        # ------------------------------------------------------------------
        class Disease(Thing): pass
        class Symptom(Thing): pass
        class Treatment(Thing): pass
        class Patient(Thing): pass
        AllDisjoint([Disease, Symptom, Treatment, Patient])

        Disease.comment = ["A medical condition that affects the normal functioning of the body."]
        Symptom.comment = ["An observable sign or complaint indicating a possible disease."]
        Treatment.comment = ["A medication, therapy or lifestyle change used to manage a disease."]
        Patient.comment = ["A person presenting with one or more symptoms."]

        # Disease hierarchy
        class InfectiousDisease(Disease): pass
        class NonCommunicableDisease(Disease): pass
        class RespiratoryDisease(Disease): pass
        class VectorBorneDisease(InfectiousDisease): pass
        class GastrointestinalDisease(Disease): pass
        class SkinDisease(Disease): pass
        class NeurologicalDisease(NonCommunicableDisease): pass
        class ChronicDisease(Disease): pass
        class MetabolicDisease(NonCommunicableDisease): pass
        class CardiovascularDisease(NonCommunicableDisease): pass
        AllDisjoint([InfectiousDisease, NonCommunicableDisease])

        # Symptom hierarchy
        for cat in SYMPTOM_CATEGORIES:
            type(cat, (Symptom,), {"namespace": onto})
        class RedFlagSymptom(Symptom):
            comment = ["A symptom that warrants prompt medical attention."]

        # Treatment hierarchy
        for cat in TREATMENT_CATEGORIES:
            type(cat, (Treatment,), {"namespace": onto})

        # ------------------------------------------------------------------
        # TBox: object properties
        # ------------------------------------------------------------------
        class has_symptom(ObjectProperty):
            domain = [Patient]; range = [Symptom]

        class has_diagnosis(ObjectProperty):
            domain = [Patient]; range = [Disease]

        class recommends_treatment(ObjectProperty):
            domain = [Disease]; range = [Treatment]

        class has_identifying_symptom(ObjectProperty):
            domain = [Disease]; range = [Symptom]

        class is_symptom_of(ObjectProperty):
            domain = [Symptom]; range = [Disease]
            inverse_property = has_identifying_symptom

        class is_treatment_for(ObjectProperty):
            domain = [Treatment]; range = [Disease]
            inverse_property = recommends_treatment

        class is_variant_of(ObjectProperty, TransitiveProperty):
            """A more specific form of a symptom (HighFever is_variant_of Fever)."""
            domain = [Symptom]; range = [Symptom]

        # Property chain:  has_diagnosis o recommends_treatment -> suggested_treatment
        class suggested_treatment(ObjectProperty):
            domain = [Patient]; range = [Treatment]
        suggested_treatment.property_chain.append(PropertyChain([has_diagnosis, recommends_treatment]))

        # ------------------------------------------------------------------
        # TBox: data properties
        # ------------------------------------------------------------------
        class is_contagious(DataProperty, FunctionalProperty):
            domain = [Disease]; range = [bool]

        class caused_by(DataProperty, FunctionalProperty):
            domain = [Disease]; range = [str]

        class has_age(DataProperty, FunctionalProperty):
            domain = [Patient]; range = [int]

        # ------------------------------------------------------------------
        # TBox: defined classes (necessary & sufficient conditions)
        # The reasoner places individuals into these automatically.
        # ------------------------------------------------------------------
        class ContagiousDisease(Disease):
            equivalent_to = [Disease & is_contagious.value(True)]
        class ViralDisease(InfectiousDisease):
            equivalent_to = [Disease & caused_by.value("Virus")]
        class BacterialDisease(InfectiousDisease):
            equivalent_to = [Disease & caused_by.value("Bacteria")]
        class ParasiticDisease(InfectiousDisease):
            equivalent_to = [Disease & caused_by.value("Parasite")]

        class FebrilePatient(Patient):
            equivalent_to = [Patient & has_symptom.some(onto.FeverSymptom)]
        class RespiratoryPatient(Patient):
            equivalent_to = [Patient & has_symptom.some(onto.RespiratorySymptom)]
        class UrgentCarePatient(Patient):
            equivalent_to = [Patient & has_symptom.some(RedFlagSymptom)]
        class DiagnosedPatient(Patient):
            equivalent_to = [Patient & has_diagnosis.some(Disease)]
        class IsolationRequiredPatient(Patient):
            equivalent_to = [Patient & has_diagnosis.some(ContagiousDisease)]
        class ChronicCarePatient(Patient):
            equivalent_to = [Patient & has_diagnosis.some(ChronicDisease)]
        class PediatricPatient(Patient):
            equivalent_to = [Patient & has_age.some(ConstrainedDatatype(int, max_inclusive=12))]
        class ElderlyPatient(Patient):
            equivalent_to = [Patient & has_age.some(ConstrainedDatatype(int, min_inclusive=65))]
        class HighRiskPatient(Patient):
            comment = ["Elderly or pediatric patient diagnosed with a contagious disease."]
            equivalent_to = [(ElderlyPatient | PediatricPatient) & IsolationRequiredPatient]

        # ------------------------------------------------------------------
        # ABox: symptoms, treatments, diseases
        # ------------------------------------------------------------------
        symptoms = {}

        def get_symptom(name):
            if name not in symptoms:
                symptoms[name] = Symptom(name, label=[camel_to_label(name)])
            return symptoms[name]

        for cat, names in SYMPTOM_CATEGORIES.items():
            for n in names:
                get_symptom(n).is_a.append(onto[cat])
        for n in RED_FLAG_SYMPTOMS:
            get_symptom(n).is_a.append(RedFlagSymptom)
        for specific, general in SYMPTOM_VARIANTS.items():
            get_symptom(specific).is_variant_of.append(get_symptom(general))

        treatments = {}
        for cat, names in TREATMENT_CATEGORIES.items():
            for n in names:
                treatments[n] = onto[cat](n, label=[camel_to_label(n)])

        for d_name, data in KNOWLEDGE_BASE.items():
            d = Disease(d_name, label=[camel_to_label(d_name)], comment=[data["description"]])
            for c in data["categories"]:
                d.is_a.append(onto[c])
            if data["cause"] in ("Virus", "Bacteria", "Parasite"):
                d.is_a.append(InfectiousDisease)
            else:
                d.is_a.append(NonCommunicableDisease)
            d.is_contagious = data["contagious"]
            d.caused_by = data["cause"]
            for s in data["symptoms"]:
                d.has_identifying_symptom.append(get_symptom(s))
            for t in data["treatments"]:
                if t not in treatments:  # safety net
                    treatments[t] = Treatment(t, label=[camel_to_label(t)])
                d.recommends_treatment.append(treatments[t])

        # Unclassified symptom individuals should still be plain Symptoms;
        # remove the redundant root type where a subclass is present.
        for s in symptoms.values():
            if len(s.is_a) > 1 and Symptom in s.is_a:
                s.is_a.remove(Symptom)

        # ------------------------------------------------------------------
        # SWRL rules
        # ------------------------------------------------------------------
        # 1. A specific symptom implies its general form.
        Imp(comment=["Symptom generalisation"]).set_as_rule(
            "Patient(?p), has_symptom(?p, ?s), is_variant_of(?s, ?g) -> has_symptom(?p, ?g)")

        # 2. Diagnosis rules from key symptom combinations.
        for d_name, data in KNOWLEDGE_BASE.items():
            for combo in data["key"]:
                body = ", ".join(f"has_symptom(?p, {s})" for s in combo)
                Imp(comment=[f"Diagnosis rule for {d_name}: {' + '.join(combo)}"]).set_as_rule(
                    f"Patient(?p), {body} -> has_diagnosis(?p, {d_name})")

        # ------------------------------------------------------------------
        # ABox: sample patients (diagnosis left to the reasoner)
        # ------------------------------------------------------------------
        for p_name, info in SAMPLE_PATIENTS.items():
            p = Patient(p_name, label=[p_name.replace("Patient_", "")])
            p.has_age = info["age"]
            for s in info["symptoms"]:
                p.has_symptom.append(symptoms[s])

    return onto


def main():
    onto = build_ontology()
    onto.save(file=ASSERTED_FILE, format="rdfxml")
    n_rules = len(list(onto.rules()))
    print(f"[1/2] Saved asserted ontology -> {os.path.basename(ASSERTED_FILE)}")
    print(f"      {len(list(onto.Disease.instances()))} diseases, "
          f"{len(list(onto.Symptom.instances()))} symptoms, "
          f"{len(list(onto.Treatment.instances()))} treatments, "
          f"{len(list(onto.Patient.instances()))} sample patients, {n_rules} SWRL rules")

    print("[2/2] Running Pellet reasoner (needs Java)...")
    try:
        with onto:
            sync_reasoner_pellet(infer_property_values=True, infer_data_property_values=False, debug=0)
    except Exception as e:  # Java missing etc.
        print(f"      Reasoner failed: {e}\n      healthcare.owl is still usable.")
        if os.path.exists(INFERRED_FILE):
            print("      Warning: the existing healthcare_inferred.owl was NOT updated.")
        return
    onto.save(file=INFERRED_FILE, format="rdfxml")
    print(f"      Saved inferred ontology -> {os.path.basename(INFERRED_FILE)}")
    print("\nInferred diagnoses for sample patients:")
    for p in onto.Patient.instances():
        dx = ", ".join(d.name for d in p.has_diagnosis) or "-"
        print(f"  {p.name:<16} -> {dx}")


if __name__ == "__main__":
    main()
