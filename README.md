# Ontology-based Analytics: Healthcare Diagnosis System

**Knowledge Representation & Reasoning, semester project**

Syed Areeb Hussain (22k-4042), Moosa Memon (22k-4067)

An OWL 2 ontology of diseases, symptoms, treatments and patients, built with
Owlready2 and reasoned over with the Pellet DL reasoner and SWRL rules. On top
of the knowledge base sit a diagnosis assistant and a SPARQL analytics report.
It follows the proposal (`krr_PP.docx`): ontologies used for semantic reasoning,
inference and analytics in healthcare / personalized diagnostics.

> **Disclaimer:** this is an educational project, not a medical device. Its output
> is not a diagnosis. Always consult a qualified doctor.

## Files

| File | Purpose |
|---|---|
| `builder.py` | Builds the ontology (TBox, rules, ABox), saves `healthcare.owl`, runs Pellet and saves `healthcare_inferred.owl` |
| `app.py` | CLI diagnosis assistant (interactive menu or command-line flags) |
| `analytics.py` | SPARQL analytics report over the reasoned ontology |
| `webapp.py` + `templates/index.html` | Interactive web UI (Flask) |
| `start_web.bat` | Double-click to start the web UI and open it in your browser |
| `healthcare.owl` | Asserted ontology (open it in Protégé) |
| `healthcare_inferred.owl` | The ontology plus everything the reasoner inferred |
| `krr_PP.docx` | Project proposal |

## Setup and running

You need Python 3.8+ and **Java** (Pellet runs on the JVM; any JDK/JRE 8+ works).

```powershell
pip install -r requirements.txt
python builder.py
python app.py
```

### Web UI

```powershell
python webapp.py
```

Then open http://127.0.0.1:5000 (or double-click `start_web.bat`). The page has four tabs:
- **Diagnose:** click symptoms (red-flag ones are marked with `!`), optionally enter an age,
  and press Diagnose. The page shows the reasoner's rule-based diagnosis, risk warnings,
  derived symptoms and suggested care, then a ranked list with confidence bars. One-click
  example cases are included.
- **Sample patients:** what Pellet inferred for each sample patient.
- **Knowledge base:** every disease with its classes, symptoms, treatments and SWRL rules,
  with a filter box.
- **Analytics:** the SPARQL analytics as bar charts and tables.

### Command line

Running `python app.py` opens the interactive menu, which has five options: diagnose,
sample patients, explore a disease, analytics, and exit. You can also use these flags:

```powershell
python app.py --symptoms "HighFever, Chills, Sweating" --age 70
python app.py --patients
python app.py --disease Dengue
python app.py --analytics
python app.py --no-reasoner --symptoms "Wheezing, ShortnessOfBreath"
```

You can type symptoms by name (`ShortnessOfBreath`), by label (`shortness of breath`)
or by their number in the list. Small typos are fuzzy-matched (for example,
`headake` becomes Headache).

## Knowledge representation

### TBox (classes)
- **Disease** splits into InfectiousDisease (with VectorBorneDisease under it) and
  NonCommunicableDisease (with NeurologicalDisease, MetabolicDisease and
  CardiovascularDisease under it). RespiratoryDisease, GastrointestinalDisease,
  SkinDisease and ChronicDisease are further subclasses of Disease.
- **Symptom** has these subclasses: FeverSymptom, RespiratorySymptom,
  GastrointestinalSymptom, SkinSymptom, NeurologicalSymptom, CardiovascularSymptom,
  MetabolicSymptom, EyeSymptom, GeneralSymptom and RedFlagSymptom.
- **Treatment** has three subclasses: Medication, SupportiveCare and LifestyleChange.
- **Patient**.
- Disjointness: Disease, Symptom, Treatment and Patient are pairwise disjoint, and so
  are InfectiousDisease and NonCommunicableDisease.

### Properties
| Property | Type | Notes |
|---|---|---|
| `has_symptom` | Patient → Symptom | |
| `has_diagnosis` | Patient → Disease | inferred by SWRL rules |
| `has_identifying_symptom` / `is_symptom_of` | Disease ↔ Symptom | inverse pair |
| `recommends_treatment` / `is_treatment_for` | Disease ↔ Treatment | inverse pair |
| `is_variant_of` | Symptom → Symptom | **transitive** (HighFever → Fever) |
| `suggested_treatment` | Patient → Treatment | **property chain**: `has_diagnosis ∘ recommends_treatment` |
| `is_contagious`, `caused_by` | Disease → bool / string | functional data properties |
| `has_age` | Patient → int | functional data property |

### Defined classes (the reasoner classifies individuals into these)
- `ContagiousDisease ≡ Disease ⊓ is_contagious value true`
- `ViralDisease / BacterialDisease / ParasiticDisease ≡ Disease ⊓ caused_by value "..."`
- `FebrilePatient ≡ Patient ⊓ ∃has_symptom.FeverSymptom`
- `RespiratoryPatient ≡ Patient ⊓ ∃has_symptom.RespiratorySymptom`
- `UrgentCarePatient ≡ Patient ⊓ ∃has_symptom.RedFlagSymptom`
- `DiagnosedPatient ≡ Patient ⊓ ∃has_diagnosis.Disease`
- `IsolationRequiredPatient ≡ Patient ⊓ ∃has_diagnosis.ContagiousDisease`
- `ChronicCarePatient ≡ Patient ⊓ ∃has_diagnosis.ChronicDisease`
- `PediatricPatient ≡ Patient ⊓ ∃has_age.int[≤ 12]`, `ElderlyPatient ≡ Patient ⊓ ∃has_age.int[≥ 65]`
- `HighRiskPatient ≡ (ElderlyPatient ⊔ PediatricPatient) ⊓ IsolationRequiredPatient`

### SWRL rules (24 in total)
- Symptom generalisation:
  `Patient(?p) ∧ has_symptom(?p, ?s) ∧ is_variant_of(?s, ?g) → has_symptom(?p, ?g)`
- 23 diagnosis rules, one for each key-symptom combination. For example:
  `Patient(?p) ∧ has_symptom(?p, HighFever) ∧ has_symptom(?p, Chills) ∧ has_symptom(?p, Sweating) → has_diagnosis(?p, Malaria)`

### ABox
The ABox holds 15 diseases, 48 symptoms and 34 treatments. It also has 7 sample patients
(Ali, Sara, Ahmed, Fatima, Bilal, Zara and Usman). Their diagnoses are **not asserted**:
the reasoner infers each one (for example, Sara is 70 and has pneumonia, so the reasoner
classifies her as HighRiskPatient and UrgentCarePatient).

## How a diagnosis works

1. **Logical inference.** The user becomes a `Patient` individual in a fresh copy of the
   ontology. Pellet then does four things: it applies the SWRL rules, derives general
   symptoms from specific ones, fills in `suggested_treatment` through the property
   chain, and classifies the patient into the defined risk classes.
2. **Weighted evidence scoring.** Every disease is ranked as a differential. Each symptom
   is weighted by its specificity, using IDF: `w = 1 + ln(N / df)`, so a rare symptom
   such as LossOfSmell counts for more than Fever.
   - `coverage` is the weighted share of the disease's symptoms that the user reported.
     A related symptom (a variant or a generalisation) earns half credit.
   - `precision` is the share of the user's symptoms that the disease explains.
   - `confidence = 0.6·coverage + 0.4·precision`, plus a +15% bonus when a SWRL
     rule confirms the disease.
3. The output shows the reasoner's findings, the risk warnings, a ranked list with
   matched, related and missing symptoms, the treatments, and the disclaimer.

## Analytics (`analytics.py`)

These SPARQL queries run over the reasoned graph, so they include inferred facts:
- diseases per class, including the classes that only the reasoner fills
- the symptoms shared by the most diseases, the most-recommended treatments, and the
  number of symptoms per body system
- the contagious diseases, using the inferred `ContagiousDisease` class
- each disease's count of red-flag symptoms
- patient diagnoses and patient risk classes, both inferred
- disease-similarity pairs, using the Jaccard index over symptom sets

## What changed from the original

The original had a flat class model, symptom matching by count only, and no reasoning.
This version adds the following:
- a class hierarchy and disjointness axioms
- inverse, transitive and property-chain axioms
- data properties
- defined classes
- SWRL rules
- sample patients whose diagnoses the reasoner infers
- Pellet reasoning
- IDF-weighted scoring
- fuzzy input
- SPARQL analytics
- a menu-driven CLI
- the medical disclaimer
