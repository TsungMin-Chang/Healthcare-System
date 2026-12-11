# Frontend test checklist (test all at once)

Start: `cd frontend && npm run dev`, open http://localhost:3000. Mock data; refresh resets it.

## Batch 1: built 12/11 (not yet tested)

| # | Feature | Steps | Pass if |
|---|---|---|---|
| 1 | Login page | Open the site | Lands on Login with the Ignis & Terra logo |
| 2 | Demo accounts | Click `dr01` (or type `pt01` / `demo1234`) | Lands on that role's home page; name + "Log out" top right |
| 3 | Wrong password | Type `admin` / `wrong` | Red "Wrong username or password." |
| 4 | Log out | Click Log out | Back to Login; refresh stays logged out |
| 5 | New look | Look around | Teal buttons/menu, Figtree font, logo in header, no "role switcher" |
| 6 | 14-day booking | Admin → Book for a patient → pick a date > 14 days ahead (or type one) | Red message, "Find options" disabled; picker stops at day 14 |
| 7 | Department | Same page | "Department *" dropdown with 6 departments; "Find options" disabled until chosen |
| 8 | Video link | Remote (video) → Find options → Book row 1 | Blue box "Join video call" with a meet.google.com link |
| 9 | Video link in wizard | Doctor → New remote diagnosis → pick an appointment | "📹 Join video call" in the appointment bar |
| 10 | Car hidden from patients | Log in as `pt01` → Request care → Home visit → Find options | No "Patrol car" column |
| 11 | Emergency number | `pt01` → Request care | "Emergency? Call the hospital at 03-5326151" |
| 12 | Show graph (booking) | Admin → Find options → "🕸 Show graph" | Graph appears beside the table; button hides it |
| 13 | Show graph (booked) | Admin → book an option | "Show this appointment in the graph" button works |
| 14 | Show graph (doctor) | `dr01` → Medical records → "Show this patient in the graph" | Graph of that patient |
| 15 | Show graph (patient) | `pt01` → My records → "Show my connections" | Graph appears |
| 16 | Graph explorer menu | Compare `admin` and `dr01` menus | Only admin has "Graph explorer" |
| 17 | Record card IDs | `dr01` → Medical records | Each card shows Record #, Patient #, patient name |
| 18 | Collapsed cards | Same page | Only top 3 lines; "Show details ▾" expands, "Hide details ▴" collapses |
| 19 | Search by record ID | Search by "Medical record ID" = 3 | Only record #3, already expanded; "Show all of this patient's records" restores |
| 20 | Search by patient ID | Search by "Patient ID" = 4 | Switches to patient #4 |
| 21 | Bad search | Record ID = 99 | Red "No medical record #99." |
| 22 | Custodian name column | `custodian` → Expiring records | "Patient ID" and "Patient name" columns |
| 23 | Custodian search | Search by name "Chang" / patient ID 4 / record ID 41 | Table narrows to matches |
| 24 | Delete all of one patient | Search Patient ID = 2 → "Request destruction for all N" | Confirm box names the patient; rows become "pending" |
| 25 | Confirm shows name | Request / Approve on any row | Confirm box includes the patient's name |
| 26 | Renamed menu | `dr01` menu | "Medical records" (was "Patient timeline") |

## Batch 2: built 12/11 (not yet tested)

| # | Feature | Steps | Pass if |
|---|---|---|---|
| 27 | 3 types of care in booking | Admin → Book for a patient | 3 buttons: 🏥 Hospital, 🚑 Home visit, 📹 Remote (video), each with a one-line hint below |
| 28 | Hospital booking | Hospital → Find options → Book | No patrol car column; booked page shows the hospital's address and no video link |
| 29 | Home visit booking | Home visit → Find options | Patrol car column (admin only) |
| 30 | Timeline filter | `dr01` → Medical records → Type | 3 choices; "Hospital only" shows the diabetes record (#5) |
| 31 | Card label + dot colour | Same page | Each card says 🏥/🚑/📹; dots: teal home visit, ember hospital, indigo remote |
| 32 | Wizard for all 3 services | `dr01` → New diagnosis | 5 appointments: 🏥 09:30 Huang, 🚑 10:30 Chang, 📹 15:00/15:30/16:00 |
| 33 | In-person identity | Pick 🏥 09:30 → Identity | "Confirm who is in front of you"; methods say "checked in person" |
| 34 | In-person consent | Next → Consent | Diagnosis consent shows "✓ not needed separately"; Next works without recording consent |
| 35 | Remote consent | Pick 📹 15:00 → Identity → Consent | "Telemedicine consent (required…)"; Next blocked without it (try 16:00 Wang, the minor) |
| 36 | Menu name | `dr01` menu | "New diagnosis" (was "New remote diagnosis") |
| 37 | Route blocks | Admin → Live map → Route → HC-1201 | Stops under ☀️ Morning (1–2) and 🌇 Afternoon (3–4); each shows booked time + ETA |
| 38 | Traffic delay | Same | Stop 2: ETA 10:06, booked 10:00, amber "+6 min · traffic"; an amber dashed segment on the map, tooltip "Slow traffic" |
| 39 | No waiting inside a block | Same | Stop 4: booked 15:00, ETA 14:42, "early: no waiting in a block" |
| 40 | Traffic source badge | Route panel header | "traffic: simulated" (green), tooltip "Road speeds refresh every 5 min" |

## Batch 3: new pages A–E, built 12/11 (not yet tested)

| # | Feature | Steps | Pass if |
|---|---|---|---|
| 41 | A. Register patient: notice first | `admin` → Register patient | Privacy notice (version 1) on top; the form below is greyed out until "has read" is ticked |
| 42 | A. Required fields | Fill nothing | "Still needed: full name, birth date, home location on the map" and the button is disabled |
| 43 | A. Minor needs guardian | Birth date in 2015 | Guardian gets "*", amber note about 7 years after 18; still needed lists the guardian |
| 44 | A. Pick home on map | Click the map | Orange dot + "Picked: lat, lon" |
| 45 | A. Register | Fill name, birth date, map point → Register | "Patient registered ✅" with new patient #7, "National ID stored as a fingerprint only" if given |
| 46 | A. New patient appears | Book for a patient → Patient list | #7 is in the list |
| 47 | B. Tabs | `pt01` → My records | 3 tabs: My records / My consents / Send photos to my doctor |
| 48 | B. Consents | My consents | Remote diagnosis ✓, Recording ✓, Sharing "not given"; history lines under each |
| 49 | B. Withdraw | Withdraw Recording → OK | Becomes "not given"; history shows "withdrawn <time>"; confirm text says kept records are not deleted |
| 50 | B. Upload blocked | Send photos tab (after #49) | Red box "needs your recording consent", link jumps to My consents |
| 51 | B. Give + upload | Give Recording again → Send photos → drop a photo | Row with size, "sent <time>", integrity ok |
| 52 | B. Wizard sees it | `dr01` → New diagnosis → 15:00 Lin → Consent | Recording consent status matches what pt01 just did |
| 53 | C. Crew route | `crew01` → My route | Car HC-1201, "Next stop" box with address, booked/planned times, km + minutes by road |
| 54 | C. Blocks + privacy | Same page | Morning/Afternoon list shows **addresses**, not patient names; note "addresses and times only" |
| 55 | C. Map | Same page | Route line, only crew's own car, amber slow-traffic segment |
| 56 | D. Day visits | `admin` → Day visits | 7 visits sorted by time; counts per type; car + crew (Lai Chun-hung, Tsai Mei-ling) on home visits |
| 57 | D. Filter | Type → 🏥 Hospital | Only the 09:30 Huang visit |
| 58 | E. Graph sync | `admin` → Setup & sync status | Opens on Graph sync: "needs attention", 2 waiting, 1 failed with the Neo4j timeout error |
| 59 | E. Reconcile | "Compare PostgreSQL and Neo4j" | Report table: Appointment and Route each 1 missing; "Compare and fix" says 2 re-queued |
| 60 | E. Lists | Doctors / Patrol cars / Crew & shifts tabs | 3 doctors; 4 cars with status; 5 crew, 4 on shift, 1 inactive "off" |
| 61 | E. Backups | Backups tab → Back up now | New row #4 on top, status ok |

## Batch 4: waiting on the team (real backend URL, HomeVisit value, patient name)
