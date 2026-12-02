"""Build the sample ABDM FHIR bundles shown on docs/hie-cm/care-contexts/fhir.mdx.

Writes snippets/fhir-samples/<hiType>.mdx (the raw bundle as a code block). Pass a directory
to also write the raw <hiType>.json files there, then validate them against NRCES IG 6.5.0:

    python3 scripts/build-fhir-samples.py /tmp/fhir
    java -jar validator_cli.jar /tmp/fhir/*.json  # HL7 validator 7.0.8+ -version 4.0.1 -ig ndhm.in#6.5.0

Every sample must exit 0 with no errors. Never edit the snippets by hand.
"""
import base64, html, json, os, sys, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNIPPETS = os.path.join(ROOT, "snippets", "fhir-samples")
P = "https://nrces.in/ndhm/fhir/r4/StructureDefinition/"
SCT, LOINC, UCUM = "http://snomed.info/sct", "http://loinc.org", "http://unitsofmeasure.org"
TS = "2026-11-20T10:30:00+05:30"
DAY = "2026-11-20"


def uid(name):  # deterministic ids so the published samples never churn
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "eka-abdm-sample/" + name))


def cc(system, code, display, text=None):
    c = {"coding": [{"system": system, "code": code, "display": display}]}
    c["text"] = text or display
    return c


def ref(r):
    return {"reference": "urn:uuid:" + r["id"], "type": r["resourceType"], "display": r.get("_display", r["resourceType"])}


def res(rtype, key, profile, **body):
    r = {"resourceType": rtype, "id": uid(key), "meta": {"profile": [P + profile]}}
    r.update(body)
    return r


def qty(v, unit, code):
    return {"value": v, "unit": unit, "system": UCUM, "code": code}


# Tiny but valid one-page PDF so DocumentReference/Binary samples stay readable.
PDF = base64.b64encode(
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 100]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
).decode()

# ---- shared actors ------------------------------------------------------------
patient = res("Patient", "patient", "Patient",
              identifier=[{"type": cc("http://terminology.hl7.org/CodeSystem/v2-0203", "MR", "Medical record number"),
                           "system": "https://healthid.abdm.gov.in", "value": "91-1111-2222-3333"}],
              name=[{"text": "Asha Sharma"}], telecom=[{"system": "phone", "value": "+919800000000", "use": "home"}],
              gender="female", birthDate="1988-04-12")
patient["_display"] = "Asha Sharma"
doctor = res("Practitioner", "practitioner", "Practitioner",
             identifier=[{"type": cc("http://terminology.hl7.org/CodeSystem/v2-0203", "MD", "Medical License number"),
                          "system": "https://doctor.ndhm.gov.in", "value": "71-0000-0000-0001"}],
             name=[{"text": "Dr. Rohan Mehta"}])
doctor["_display"] = "Dr. Rohan Mehta"
org = res("Organization", "organization", "Organization",
          identifier=[{"type": cc("http://terminology.hl7.org/CodeSystem/v2-0203", "PRN", "Provider number"),
                       "system": "https://facility.ndhm.gov.in", "value": "IN0000000001"}],
          name="Sample Care Clinic", telecom=[{"system": "phone", "value": "+918000000000", "use": "work"}])
org["_display"] = "Sample Care Clinic"


def encounter(name, klass, display, start, end):
    return res("Encounter", name, "Encounter", status="finished",
               **{"class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": klass, "display": display}},
               subject=ref(patient), period={"start": start, "end": end})


def condition(name, code, display, category=None):
    body = dict(clinicalStatus=cc("http://terminology.hl7.org/CodeSystem/condition-clinical", "active", "Active"),
                code=cc(SCT, code, display), subject=ref(patient))
    return res("Condition", name, "Condition", **body)


def obs(name, code, display, value, category="vital-signs", system=LOINC, profile="Observation"):
    body = dict(status="final", code=cc(system, code, display), subject=ref(patient),
                effectiveDateTime=TS, performer=[ref(doctor)])
    if category:
        body["category"] = [cc("http://terminology.hl7.org/CodeSystem/observation-category", category,
                               {"vital-signs": "Vital Signs", "laboratory": "Laboratory",
                                "activity": "Activity", "social-history": "Social History"}[category])]
    if value is not None:
        body["valueCodeableConcept" if "coding" in value else "valueQuantity"] = value
    return res("Observation", name, profile, **body)


def docref(name, title, type_cc):
    return res("DocumentReference", name, "DocumentReference", status="current", docStatus="final",
               type=type_cc, subject=ref(patient),
               content=[{"attachment": {"contentType": "application/pdf", "language": "en-IN",
                                        "data": PDF, "title": title, "creation": TS}}])


def section(title, code_cc, entries):
    s = {"title": title}
    if code_cc:
        s["code"] = code_cc
    s["entry"] = [ref(e) for e in entries]
    return s


def narrate(r):
    """dom-6: give every resource a one-line generated narrative, placed right after meta."""
    label = r.get("title") or r.get("_display") or next(
        (r[k]["text"] for k in ("code", "vaccineCode", "medicationCodeableConcept", "type") if isinstance(r.get(k), dict) and "text" in r[k]),
        r.get("name") if isinstance(r.get("name"), str) else (r.get("name") or [{}])[0].get("text", r["resourceType"]))
    lang = ' lang="{0}" xml:lang="{0}"'.format(r["language"]) if "language" in r else ""
    div = '<div xmlns="http://www.w3.org/1999/xhtml"%s>%s: %s</div>' % (lang, r["resourceType"], html.escape(str(label)))
    out = {}
    for k, v in r.items():
        out[k] = v
        if k == "meta":
            out["text"] = {"status": "generated", "div": div}
    return out


def bundle(hi_type, profile, type_cc, title, sections, extra, enc=None):
    comp = res("Composition", hi_type + "-composition", profile,
               language="en-IN",
               identifier={"system": "https://ndhm.in/phr", "value": uid(hi_type + "-doc")},
               status="final", type=type_cc, subject=ref(patient), date=TS,
               author=[ref(doctor)], title=title,
               custodian=ref(org), section=sections)
    if enc:
        comp["encounter"] = ref(enc)
    resources = [comp, patient, doctor, org] + ([enc] if enc else []) + extra
    seen, entries = set(), []
    for r in resources:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        r = {k: v for k, v in r.items() if not k.startswith("_")}
        r = narrate(r)
        entries.append({"fullUrl": "urn:uuid:" + r["id"], "resource": r})
    return {"resourceType": "Bundle", "id": hi_type + "-sample",
            "meta": {"versionId": "1", "lastUpdated": TS, "profile": [P + "DocumentBundle"],
                     "security": [{"system": "http://terminology.hl7.org/CodeSystem/v3-Confidentiality",
                                   "code": "V", "display": "very restricted"}]},
            "identifier": {"system": "http://hip.in", "value": uid(hi_type + "-bundle")},
            "type": "document", "timestamp": TS, "entry": entries}


def medreq(name, code, display, dose_text, reason):
    return res("MedicationRequest", name, "MedicationRequest", status="active", intent="order",
               medicationCodeableConcept=cc(SCT, code, display), subject=ref(patient), authoredOn=DAY,
               requester=ref(doctor), reasonReference=[ref(reason)],
               dosageInstruction=[{"text": dose_text}])


B = {}

# ---- OPConsultation -------------------------------------------------------------
enc = encounter("op-encounter", "AMB", "ambulatory", "2026-11-20T10:00:00+05:30", "2026-11-20T10:30:00+05:30")
fever = condition("op-fever", "386661006", "Fever")
htn = condition("op-htn", "38341003", "Hypertensive disorder, systemic arterial")
allergy = res("AllergyIntolerance", "op-allergy", "AllergyIntolerance",
              clinicalStatus=cc("http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical", "active", "Active"),
              verificationStatus=cc("http://terminology.hl7.org/CodeSystem/allergyintolerance-verification", "confirmed", "Confirmed"),
              code=cc(SCT, "91936005", "Allergy to penicillin"), patient=ref(patient), recordedDate=TS, recorder=ref(doctor))
sr = res("ServiceRequest", "op-cbc", "ServiceRequest", status="active", intent="order",
         code=cc(SCT, "26604007", "Complete blood count"), subject=ref(patient),
         occurrenceDateTime=DAY, requester=ref(doctor))
para = medreq("op-paracetamol", "322236009", "Paracetamol 500 mg oral tablet",
              "1 tablet every 6 hours if temperature above 38.5 C, max 4 a day", fever)
appt = res("Appointment", "op-followup", "Appointment", status="booked",
           serviceCategory=[cc(SCT, "408443003", "General medical practice")],
           start="2026-11-27T10:00:00+05:30", end="2026-11-27T10:15:00+05:30",
           participant=[{"actor": ref(patient), "status": "accepted"}, {"actor": ref(doctor), "status": "accepted"}])
B["OPConsultation"] = bundle("OPConsultation", "OPConsultRecord", cc(SCT, "371530004", "Clinical consultation report"),
    "Consultation Report", [
        section("Chief complaints", cc(SCT, "422843007", "Chief complaint section"), [fever]),
        section("Allergies", cc(SCT, "722446000", "Allergy record"), [allergy]),
        section("Medical History", cc(SCT, "371529009", "History and physical report"), [htn]),
        section("Investigation Advice", cc(SCT, "721963009", "Order document"), [sr]),
        section("Medications", cc(SCT, "721912009", "Medication summary document"), [para]),
        section("Follow Up", cc(SCT, "390906007", "Follow-up encounter"), [appt]),
    ], [fever, allergy, htn, sr, para, appt], enc)

# ---- Prescription ---------------------------------------------------------------
dm = condition("rx-dm", "44054006", "Diabetes mellitus type 2")
metf = medreq("rx-metformin", "325278007", "Metformin hydrochloride 500 mg oral tablet",
              "1 tablet twice a day after meals for 30 days", dm)
B["Prescription"] = bundle("Prescription", "PrescriptionRecord", cc(SCT, "440545006", "Prescription record"),
    "Prescription record",
    [section("Prescription record", cc(SCT, "440545006", "Prescription record"), [metf])],
    [metf, dm])

# ---- DiagnosticReport -------------------------------------------------------------
hb = obs("dr-hb", "718-7", "Hemoglobin [Mass/volume] in Blood", qty(11.2, "g/dL", "g/dL"), "laboratory")
glu = obs("dr-glucose", "1558-6", "Fasting glucose [Mass/volume] in Serum or Plasma", qty(132, "mg/dL", "mg/dL"), "laboratory")
lab_sr = res("ServiceRequest", "dr-order", "ServiceRequest", status="completed", intent="order",
             code=cc(SCT, "26604007", "Complete blood count"), subject=ref(patient), requester=ref(doctor))
dr = res("DiagnosticReport", "dr-report", "DiagnosticReportLab", basedOn=[ref(lab_sr)], status="final",
         category=[cc(SCT, "708196005", "Hematology service")],
         code=cc(LOINC, "58410-2", "CBC panel - Blood by Automated count"),
         subject=ref(patient), issued=TS, performer=[ref(org)], resultsInterpreter=[ref(doctor)],
         result=[ref(hb), ref(glu)], conclusion="Mild anaemia; fasting glucose above reference range.")
B["DiagnosticReport"] = bundle("DiagnosticReport", "DiagnosticReportRecord", cc(SCT, "721981007", "Diagnostic studies report"),
    "Diagnostic Report- Lab",
    [section("Hematology report", cc(SCT, "4321000179101", "Hematology report"), [dr])],
    [dr, lab_sr, hb, glu])

# ---- DischargeSummary -------------------------------------------------------------
ip = encounter("ds-encounter", "IMP", "inpatient encounter", "2026-11-15T09:00:00+05:30", "2026-11-20T11:00:00+05:30")
ip["hospitalization"] = {"dischargeDisposition": cc("http://terminology.hl7.org/CodeSystem/discharge-disposition", "home", "Home")}
pneu = condition("ds-pneumonia", "233604007", "Pneumonia")
ds_hist = condition("ds-dm", "44054006", "Diabetes mellitus type 2")
xray_obs = obs("ds-wbc", "6690-2", "Leukocytes [#/volume] in Blood by Automated count", qty(13.4, "10*3/uL", "10*3/uL"), "laboratory")
ds_dr = res("DiagnosticReport", "ds-report", "DiagnosticReportLab", status="final",
            code=cc(LOINC, "58410-2", "CBC panel - Blood by Automated count"), subject=ref(patient), issued=TS,
            performer=[ref(org)], resultsInterpreter=[ref(doctor)], result=[ref(xray_obs)],
            conclusion="Raised white cell count consistent with bacterial infection.")
proc = res("Procedure", "ds-procedure", "Procedure", status="completed",
           code=cc(SCT, "399208008", "Plain chest X-ray"), subject=ref(patient), performedDateTime="2026-11-15T10:00:00+05:30")
amox = medreq("ds-amox", "323509004", "Amoxicillin 250 mg oral capsule", "2 capsules three times a day for 5 days", pneu)
plan = res("CarePlan", "ds-careplan", "CarePlan", status="active", intent="plan",
           category=[cc(SCT, "736353004", "Inpatient care plan")], title="Post-discharge care",
           description="Complete oral antibiotics, review in OPD after 7 days with repeat CBC.", subject=ref(patient))
B["DischargeSummary"] = bundle("DischargeSummary", "DischargeSummaryRecord", cc(SCT, "373942005", "Discharge summary"),
    "Discharge Summary", [
        section("Chief complaints", cc(SCT, "422843007", "Chief complaint section"), [pneu]),
        section("Medical History", cc(SCT, "1003642006", "Past medical history section"), [ds_hist]),
        section("Investigations", cc(SCT, "721981007", "Diagnostic studies report"), [ds_dr]),
        section("Procedures", cc(SCT, "1003640003", "History of past procedure section"), [proc]),
        section("Medications", cc(SCT, "1003606003", "Medication history section"), [amox]),
        section("Care Plan", cc(SCT, "734163000", "Care plan"), [plan]),
    ], [pneu, ds_hist, ds_dr, xray_obs, proc, amox, plan], ip)

# ---- ImmunizationRecord -----------------------------------------------------------
imm = res("Immunization", "imm-dose", "Immunization", status="completed",
          vaccineCode=cc(SCT, "1119305005", "COVID-19 antigen vaccine"), patient=ref(patient),
          occurrenceDateTime=DAY, primarySource=True, lotNumber="LOT-0001",
          performer=[{"actor": ref(doctor)}], protocolApplied=[{"doseNumberPositiveInt": 1}])
B["ImmunizationRecord"] = bundle("ImmunizationRecord", "ImmunizationRecord", cc(SCT, "41000179103", "Immunization record"),
    "Immunization record",
    [section("Immunization record", cc(SCT, "41000179103", "Immunization record"), [imm])],
    [imm])

# ---- WellnessRecord -----------------------------------------------------------------
bp = obs("wr-bp", "85354-9", "Blood pressure panel with all children optional", None, profile="ObservationVitalSigns")
bp["component"] = [
    {"code": cc(LOINC, "8480-6", "Systolic blood pressure"), "valueQuantity": qty(128, "mmHg", "mm[Hg]")},
    {"code": cc(LOINC, "8462-4", "Diastolic blood pressure"), "valueQuantity": qty(84, "mmHg", "mm[Hg]")}]
hr = obs("wr-hr", "8867-4", "Heart rate", qty(76, "beats/minute", "/min"), profile="ObservationVitalSigns")
wt = obs("wr-weight", "29463-7", "Body weight", qty(64, "kg", "kg"), profile="ObservationBodyMeasurement")
ht = obs("wr-height", "8302-2", "Body height", qty(162, "cm", "cm"), profile="ObservationBodyMeasurement")
steps = obs("wr-steps", "55423-8", "Number of steps in unspecified time Pedometer", qty(8200, "steps/day", "/d"), "activity", profile="ObservationPhysicalActivity")
smoke = obs("wr-smoking", "365981007", "Finding of tobacco smoking behavior",
            cc(SCT, "266919005", "Never smoked tobacco"), "social-history", SCT, profile="ObservationLifestyle")
B["WellnessRecord"] = bundle("WellnessRecord", "WellnessRecord", {"text": "Wellness Record"}, "Wellness Record", [
        section("Vital Signs", None, [bp, hr]),
        section("Body Measurement", None, [wt, ht]),
        section("Physical Activity", None, [steps]),
        section("Lifestyle", None, [smoke]),
    ], [bp, hr, wt, ht, steps, smoke])

# ---- HealthDocumentRecord -----------------------------------------------------------
hd = docref("hd-docref", "Old lab report (scanned)", cc(SCT, "4241000179101", "Laboratory report"))
B["HealthDocumentRecord"] = bundle("HealthDocumentRecord", "HealthDocumentRecord", cc(SCT, "419891008", "Record artifact"),
    "Health Document", [section("Health Document", cc(SCT, "419891008", "Record artifact"), [hd])], [hd])

# ---- Invoice ----------------------------------------------------------------------
# A pharmacy bill for the Prescription sample's metformin: 30 tablets at Rs 2.00.
BILLING = "https://nrces.in/ndhm/fhir/r4/CodeSystem/ndhm-billing-codes"
PRICE = "https://nrces.in/ndhm/fhir/r4/CodeSystem/ndhm-price-components"


def inr(v):
    return {"value": v, "currency": "INR"}


def price(kind, code, display, amount):
    return {"type": kind, "code": cc(PRICE, code, display), "amount": inr(amount)}


med = res("Medication", "inv-metformin", "Medication",
          identifier=[{"type": cc("https://nrces.in/ndhm/fhir/r4/CodeSystem/ndhm-identifier-type-code", "HSN",
                                  "Harmonized System of Nomenclature"), "value": "30049099"}],
          code=cc(SCT, "325278007", "Metformin hydrochloride 500 mg oral tablet"),
          batch={"lotNumber": "MF2611", "expirationDate": "2028-05-31"})
charge = res("ChargeItem", "inv-charge", "ChargeItem", status="billed",
             code=cc(BILLING, "05", "Medicines"), subject=ref(patient), performer=[{"actor": ref(doctor)}],
             quantity={"value": 30, "unit": "Tablet"}, productReference=ref(med))
invoice = res("Invoice", "inv-invoice", "Invoice",
              identifier=[{"value": "PH/2026/0001"}], status="issued",
              type=cc(BILLING, "01", "Pharmacy"), subject=ref(patient), date=TS,
              participant=[{"actor": ref(doctor)}], issuer=ref(org),
              lineItem=[{"sequence": 1, "chargeItemReference": ref(charge), "priceComponent": [
                  price("base", "01", "Rate", 60),
                  price("informational", "00", "MRP", 75),
                  price("discount", "02", "Discount", 0),
                  price("tax", "03", "CGST", 1.5),
                  price("tax", "04", "SGST", 1.5)]}],
              totalNet=inr(60), totalGross=inr(63))
invoice["_display"] = "Invoice PH/2026/0001"
B["Invoice"] = bundle("Invoice", "InvoiceRecord", {"text": "Invoice Record"}, "Pharmacy Invoice Record",
    [section("Pharmacy Invoice Details", None, [invoice])], [invoice, charge, med])

os.makedirs(SNIPPETS, exist_ok=True)
raw_dir = sys.argv[1] if len(sys.argv) > 1 else None
for k, b in B.items():
    raw = json.dumps(b, indent=2, ensure_ascii=False) + "\n"
    with open(os.path.join(SNIPPETS, k + ".mdx"), "w") as f:
        f.write("{/* Generated by scripts/build-fhir-samples.py. Do not edit. */}\n\n"
                f"```json {k}.json expandable\n{raw}```\n")
    if raw_dir:
        os.makedirs(raw_dir, exist_ok=True)
        open(os.path.join(raw_dir, k + ".json"), "w").write(raw)
    print(k, len(raw), "bytes")
