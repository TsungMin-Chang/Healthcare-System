# Functional Requirements v3: proposed changes (diff)

Based on `functional_requirements_v3.md` (2026-12-08). Each item shows only the passages that change: `-` is the v3 text, `+` is the proposed text. Passages not listed stay as they are.

Confirmed rules (2026-12-08):
- Patients can request and book all three services, including home care visits, but they never choose the patrol car. The car comes from the doctor's home-visit hours, which the administrator sets (ADM-002, item 7).
- In an emergency a patient can ask for a home visit, but only by phone; the administrator enters the alert in the system.

---

## A. Changes for the confirmed rules


### 1. GFR-010 and GFR-011 (car hidden from patients, set by the system)

GFR-010 requirement
```diff
- Given a new request, the system shall show all feasible options, each a combination of doctor, time slot, and (for home care visits) patrol car.
+ Given a new request, the system shall show all feasible options, each a combination of doctor, time slot, and (for home care visits) patrol car. The patient sees only the doctor and time slot; the patrol car is shown to the administrator.
```

GFR-011 draft (also covers the emergency appointment in item 4)
```diff
- Database: insert `appointment` (and `patrol_car_id` for home visits, and the hospital system's `video_link` for remote diagnoses); check that the slot's `setting` matches the modality;
+ Database: insert `appointment` (and, for home visits, `patrol_car_id` taken from the slot, never from the request; and the hospital system's `video_link` for remote diagnoses); check that the slot's `setting` matches the modality (emergency appointments created by GFR-013 have no slot and skip this check);
```

### 2. RT-005 (patients report emergencies by phone)

Requirement
```diff
- A patient (or guardian), doctor, or administrator shall be able to raise an emergency alert (the patient needs a doctor at their location now) with an urgency level (1 critical / 2 urgent / 3 normal), the patient's location (home or elsewhere), and a short description. Alerts received by phone are entered by the administrator.
+ A doctor or the administrator shall be able to raise an emergency alert (the patient needs a doctor at their location now) with an urgency level (1 critical / 2 urgent / 3 normal), the patient's location (home or elsewhere), and a short description. A patient (or guardian) reports an emergency by phone, and the administrator enters the alert, recording the caller's name and relationship to the patient.
```

Draft
```diff
- Database: `emergency_alert` row (`urgency_level` 1–3).
+ Database: `emergency_alert` row (`urgency_level` 1–3, `source` phone/doctor, `caller_name`, `caller_relationship`).
- Frontend: alert form in the patient, doctor, and admin views.
+ Frontend: alert form in the doctor and admin views. The patient view shows the hospital's emergency phone number.
```

---

## B. Design conflicts

### 3. GFR-013 (emergency appointment has no slot; order for handling delayed visits)

Requirement
```diff
- If the attending doctor has bookings in the meantime, the system shall propose moving them to alternative slots (GFR-010), notify those patients, and log the change (SY-001). The emergency is recorded as an urgent home-visit appointment (triage level = the alert's urgency level).
+ If the attending doctor has bookings in the meantime, the system shall first propose moving them to another car with a doctor (RT-007, RT-010); bookings that cannot be moved are offered alternative slots (GFR-010, RT-012). Those patients are notified and the change is logged (SY-001). The emergency is recorded as an urgent home-visit appointment (triage level = the alert's urgency level) with no time slot.
```

Draft
```diff
- its `appointment_id` points to the urgent appointment;
+ its `appointment_id` points to the urgent appointment, whose `slot_id` is NULL (allowed only for emergency appointments);
```

### 4. RT-007 (move to another car with a doctor first, reschedule only if that fails)

Requirement
```diff
- propose moving delayed visits to another car (RT-010) when the delay exceeds the RT-011 threshold; if no car can take a delayed visit, the system offers the patient alternatives and notifies them (RT-012).
+ propose moving delayed visits to another car that carries a doctor with the required specialty and is free at that time (RT-010) when the delay exceeds the RT-011 threshold; if no car can take a delayed visit, the system offers the patient alternatives and notifies them (RT-012). This is the only rule for delayed visits; GFR-013 refers to it.
```

### 5. GFR-007 (area check for home care visits only)

Requirement
```diff
- the system shall traverse the graph to return doctors who have the required specialty, practice in the patient's area, and have a free time slot in the window in the setting the modality needs (home_visit slots for home care visits, hospital slots for hospital appointments and remote diagnoses).
+ the system shall traverse the graph to return doctors who have the required specialty and a free time slot in the window in the setting the modality needs (home_visit slots for home care visits, hospital slots for hospital appointments and remote diagnoses). For home care visits only, the doctor must also practice in the patient's area.
```

Draft
```diff
- Database: Cypher from the Patient node through LIVES_AT → Location → IN_AREA → Area ← PRACTICES_IN Doctor → HAS_SLOT free TimeSlot within the window with the matching `setting`
+ Database: for HomeVisit, Cypher from the Patient node through LIVES_AT → Location → IN_AREA → Area ← PRACTICES_IN Doctor → HAS_SLOT free TimeSlot within the window with `setting='home_visit'`; for Hospital and Remote, Doctor → HAS_SLOT free TimeSlot with `setting='hospital'`, without the area path
```

### 6. Doctor and patrol car pairing (ADM-002, GFR-008, GFR-009, SD-003)

ADM-002 requirement
```diff
- and each doctor's weekly hours with their setting: hospital (hospital appointments and remote diagnoses) or home visit (the doctor rides in a patrol car).
+ and each doctor's weekly hours with their setting: hospital (hospital appointments and remote diagnoses) or home visit (the doctor rides in a patrol car named on those hours).
```

ADM-002 draft
```diff
- `doctor_availability` (new column `setting` hospital / home_visit, copied to each `doctor_slot`).
+ `doctor_availability` (new column `setting` hospital / home_visit, and `patrol_car_id`, required when the setting is home_visit; both copied to each `doctor_slot`). A car carries at most one doctor at a time.
```

GFR-008 requirement
```diff
- For home care visit requests, the system shall identify patrol cars eligible for each candidate slot based on status, schedule, assigned area, current location, and the availability of assigned crew members and required equipment. The doctor travels in the car.
+ For home care visit requests, the patrol car of each candidate slot is the car the doctor rides in during that slot (ADM-002). The system shall check that this car is eligible based on status, schedule, assigned area, and the availability of assigned crew members and required equipment, and drop the slot if it is not.
```

GFR-009 requirement
```diff
- The system shall detect when a proposed doctor, time slot, patrol car, crew member, or required equipment is unavailable or already committed during the requested interval, and exclude that combination from results.
+ The system shall detect when a proposed doctor, time slot, patrol car, crew member, or required equipment is unavailable or already committed during the requested interval, and exclude that combination from results. A patrol car may not carry two doctors at overlapping times.
```

SD-003 requirement
```diff
- Given a date, a service area, the home care visit appointments in that area, and a departure point, the system shall calculate a visit order and driving route
+ Given a date, a patrol car (and so the doctor riding in it), that car's home care visit appointments, and a departure point, the system shall calculate a visit order and driving route
```

---