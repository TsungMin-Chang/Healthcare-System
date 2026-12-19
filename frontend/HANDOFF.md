# Frontend handoff: Ignis & Terra Health (ADB final project, group 5)

Paste this file into a new chat to continue. Last updated 2026-12-15 (evening).

## Who / what
- Sandra (張宗旻) owns the **frontend / UI & UX** of the group's healthcare system. Teammates: Sylvie (spatial + Neo4j), Tria (Supabase / demo data, wrote FR v3), 鍾昀恩 (repo owner; remote diagnosis + system reqs), Juan (compliance / DM; colour palette + logo).
- Sandra prefers concise answers, bullet points, plain language, and click-by-click test steps (what it is / how to use / how to judge / why it matters).
- Deadlines: 12/14 connect frontend + backend and test (slipped, backend not hosted yet), **12/18 system done**, **12/20 report, poster, video due**, 12/21 demo day.

## Where the code is
- Repo: `github.com/yun206000/Healthcare-System`, local copy `~/Downloads/ADB/Final Project/code/Healthcare-System`.
- Sandra's branch: **`sandra/frontend`**. 12/15: Real-Time pages, `main` merged in, v4 updates and missing features are **committed locally, not pushed yet** (Sandra runs `git push`). Frontend lives in `frontend/`.
- `main` has all backend work (PRs #2-#4, FR v4, 12/15) and is merged into `sandra/frontend` (main has no `frontend/`, so no conflicts). FR v4 = `docs/functional_requirements_v4.md`.
- Older backend branches (now all in main):
  - `feat/fr-v3-booking-rules` (Sylvie/Tria, newest; includes `database-postgresql-v2`): spatial, graph, booking, login, v3 rules, Hospital modality, emergency doctor. Its `docs/openapi.json` is what the frontend types are generated from.
  - `system-requirements` (鍾昀恩, includes `remote-diagnosis`): RD-001..009 (RD-005 status history done via DB trigger) + SY.
  - `diagnosis-management` (Juan): DM-001..012.
- Databases are online (Supabase PostgreSQL + Neo4j Aura). **The backend is only run locally with Docker** (`docker-compose.aura.yml` + private `.env.v2`). Sandra does NOT want to run Docker; she asked the team to **host the backend online** (Render / Railway) and send a URL. Still waiting.
- Never put database passwords in the frontend or GitHub.

## Frontend stack and structure
- Next.js 16 (App Router) + TypeScript, Tailwind v4 + shadcn/ui (base-ui variant: `Button` uses `render` + `nativeButton={false}` for links), react-leaflet, react-force-graph-2d, sonner.
- `next.config.ts`: Tailwind turbopack loader **and** a rewrite `/api/*` → `BACKEND_URL` (default `http://127.0.0.1:8001`, the team's local Docker backend `docker-compose.aura.yml`). Hosted later: set `BACKEND_URL` in `.env.local`.
- `src/lib/api-types.ts`: generated from main's `docs/openapi.json` (12/15) (`npx openapi-typescript <openapi.json> -o src/lib/api-types.ts`). `src/lib/types.ts`: short type names.
- `src/lib/api.ts`: one function per endpoint; `NEXT_PUBLIC_USE_MOCK` (default true) returns mock data from `src/mocks/handlers.ts` + `src/mocks/data.ts` (Hsinchu sample data, demo day = tomorrow). Set `NEXT_PUBLIC_USE_MOCK=false` in `.env.local` for the real backend.
- Login (`/login`): real mode = `POST /api/auth/login`, token in localStorage (`src/lib/session.ts`); mock accepts the team's demo accounts `admin`, `custodian`, `dr01`-`dr03`, `crew01`, `pt01`-`pt06`, password `demo1234` (real seed has dr01-12, crew01-15, pt01-40).
- `src/lib/modality.ts`: 3 types of care, v4 final: `Hospital`, `Offline` (home visit), `Remote`. Times shown with `src/lib/time.ts` (Taipei), never by cutting the ISO text.
- Branding: "Ignis & Terra Health", Juan's palette (teal `#0F6B63` primary, ember `#B5442A` brand-only accent, status colours success/warning/danger/info), Figtree font, logo in `components/layout/logo.tsx`; tokens in `src/app/globals.css`.
- Checks: `node node_modules/typescript/bin/tsc --noEmit -p tsconfig.json` and `node node_modules/eslint/bin/eslint.js src` (both clean).

## Pages built
| Role | Page | Requirements |
|---|---|---|
| all | Login, role-based menus, log out | SY-002 |
| admin | Live map: coverage query, route in morning/afternoon blocks with booked time vs ETA + traffic delays, coverage gaps, traffic layer + feed badge | SD-002..006, RT-004, RT-013 |
| admin / patient | Book: 3 care types, 14-day limit, required department, options table + "Show graph", double-booking "just taken", video link for remote, car hidden from patients, emergency phone for patients | PAT-002, GFR-007..011 |
| admin | Register patient: privacy notice first, map picker for home, guardian required for minors | PAT-001, DM-008 |
| admin | Graph explorer (admin only) | GFR-012 |
| admin | Day visits | ADM-001 |
| admin | Setup & sync status: doctors, cars, crew & shifts, graph sync + reconciliation, backups | ADM-002, GFR-004..006, DM-009 |
| doctor | Medical records: search by record ID / patient ID, collapsible cards with Record #/Patient #/name, filters, sign, status history, who opened record / video, integrity verify, Show graph | RD-001, RD-005, RD-009, DM-001, DM-005, DM-010 |
| doctor | New diagnosis wizard for all 3 services (identity in person vs video, telemedicine consent only for remote, recording consent for uploads, ICD-10 check, medication rows must be complete, sign) | RD-002..004, DM-007 |
| patient | My records: records, my consents (give/withdraw), send photos to my doctor (blocked without recording consent) | RD-006..008 |
| crew | My route: next stop + road travel time, blocks with addresses only | SD-003, SD-005 |
| custodian | Expiring records: filters, search by record ID / patient ID / name, request destruction (per record or all of one patient), approve (locked before retention date), destruction log | DM-002..004 |
| admin | Dispatch & reassign (12/15): phone alert form (home or map point), nearest cars by road with "doctor on board", send car → new route + delayed visits (+notify), move delayed visits, doctor for the emergency (rides in car / free / bookings to move), resolve; car unavailable + move its visits; change log old vs new | RT-005..007, RT-009, RT-010, GFR-013, SY-001 |
| doctor | My schedule (12/15): half-hour slots per day, per-slot "Unavailable" / "Make available", whole-period form, affected patients; raise an emergency | RT-008, RT-005 |
| patient / doctor / crew | Notifications (12/15): ETA changes, doctor unavailable / no car → accept proposed time, choose another, cancel; crew acknowledge dispatch | RT-011, RT-012, RT-006 |

No placeholders left. Real-Time mocks: `src/mocks/realtime.ts` (demo clock = demo day 09:40; HC-1201 carries Dr. Wang). New helpers: `src/lib/time.ts`, `src/components/realtime-bits.tsx`, `src/components/notifications-list.tsx`.
- Not done for RT: crew marking a road blocked (RT-002), live car positions moving (RT-013 simulator), unread badge in the menu.
- Mock quirk: Dr. Wang has two 15:00 bookings (#107 home visit, #110 video) in the old mock data.

### 12/15 evening: v4 updates + missing features (committed)
- v4 / main: regenerated types; consent `proof` (doctor wizard box, patient checkbox text); doctor on each dispatch car and on reassignment buttons; video link on records; Taipei times everywhere; trips removed (never used); mock 15:00 double booking fixed (video calls now 15:30/16:00/16:30).
- New: My details for patients (PAT-001), Setup forms: doctor weekly hours with car, register car, weekly area schedule, equipment, crew shifts (ADM-002, SD-001), Unsigned records for admin + doctor (DM-005), area filter on Day visits (ADM-001), change-log filters (SY-001), report a blocked/slow road from admin map + crew route (RT-002), live car positions every 5 s (RT-013), crew "Show my car in the graph" (GFR-012), unread badge in the menu.
- Mocks for these: `src/mocks/setup.ts`. Forms: `src/components/setup-forms.tsx`.
- Checked: tsc + eslint clean, `next build` OK, headless click-through 43/43.

### 12/15 afternoon: Real-Time pages
Checked: tsc + eslint clean, `next build` OK, headless click-through of the whole emergency → doctor → crew → patient flow (22/24 checks, the 2 misses were wrong test expectations). Files: `src/mocks/realtime.ts`, `src/lib/{api,types,time,roles}.ts`, `src/mocks/handlers.ts` (listRoutes honours active_only), `src/app/admin/dispatch`, `src/app/doctor/schedule`, `src/app/{patient,doctor,crew}/notifications`, `src/components/{realtime-bits,notifications-list}.tsx`, admin map + crew route (emergency stop label), TEST_CHECKLIST (Batch 5), this file.

## 19 Dec: team feedback round (Tria's 7 changes + members 1 and 2)
- Booking (admin + patient): no pre-filled times (Morning / Afternoon / All day buttons), "General check-up / not sure" = the General department (GEN); compact list (doctor once per date + half-day, best matches, max 3 "Other times", ✅/🕒 symbols, grey count); **Book** opens a pop-up with that half-day's 30-min slots. `components/booking-options.tsx`.
- Dashboards: patient **My visits** (`/patient/home`, today + upcoming, Cancel with confirm, Reschedule pop-up from `/appointments/{id}/alternatives` → PATCH), doctor **Today** (`/doctor/home`), admin **Dashboard** (renamed Day visits). Landing pages changed in `lib/roles.ts`; admin menu in Tria's order + **Accounts**.
- Privacy notice: full text from the DB, Accept only after scrolling to the end (Register patient), and a first-login pop-up for patients (`components/privacy-notice.tsx`). No GET for acknowledgements exists, so the pop-up is remembered per browser; a repeat POST returns 409, treated as OK.
- Required fields: all patient details on Register and My details (guardian for minors).
- Live map rebuilt as a car control screen (crew on shift, doctor on board, next stop + ETA, Morning/Afternoon route, visit time + ETA, 5 s / 10 s polling, TDX badge, hospital marker, coverage checks below).
- Doctor schedule: unavailable slots stay (red) with **✓ Available** to undo; reasons start empty and are required (also car breakdown on Dispatch).
- New **Accounts** page (admin): logins for doctors, crew, patients (`POST /api/users`). Self sign-up needs a public backend endpoint; asked the team.

## Status (17 Dec, night)
- **Real-data testing done** for rounds 1, 3–7 (admin map/visits/setup, doctor, patient, crew, dispatch, custodian). All fixes committed and pushed (`69911a9`, `9750660`). Round 2 (booking + graph) and other graph features are blocked: see `GRAPH_ISSUES.md`.
- 107-item `TEST_CHECKLIST.md` not re-run on real data; the rounds above covered the same pages.

## Hosting (live since 17 Dec)
| | URL | Platform | Source | Updates |
|---|---|---|---|---|
| Frontend | https://healthcare-system-frontend.vercel.app | Vercel (Hobby, Sandra's account) | **Sandra's fork** `TsungMin-Chang/Healthcare-System`, default branch `sandra/frontend`, root `frontend/` | Auto on push |
| Backend | https://healthcare-system-production-fbd8641d.up.railway.app | Railway (Free plan, Sandra's account, project `pure-stillness`, Southeast Asia) | Team repo `yun206000/Healthcare-System` (public), branch `main`, root `/backend`, Dockerfile, watch path `/backend/**` | Auto on push to `main` |
- Vercel env: `BACKEND_URL` = the Railway URL, `NEXT_PUBLIC_USE_MOCK=false`. Next.js rewrites `/api/*` and `/health` to Railway, so no CORS.
- Railway variables: everything from `.env.v2` + `PORT=8000`, `DB_CONNECT_TIMEOUT_SECONDS=20`, `APP_TIMEZONE`/`TZ=Asia/Taipei`, `EVIDENCE_KEY_ID=kek-team-2026` + `EVIDENCE_ENCRYPTION_KEY` (from Juan). Volume `/data/evidence` keeps uploads.
- Sandra's `git push` goes to **both** repos (origin has 2 push URLs: yun206000 + TsungMin-Chang), so one push updates the team repo and Vercel.
- Railway Free plan sleeps when idle: open the site a few minutes before the demo. No outbox worker on Railway (see GRAPH_ISSUES.md G1).
- Seeded evidence files use key `kek-synthetic-2026` and aren't on Railway: Verify on old records fails; new uploads work. Ask Juan for that key + the `.enc` files if needed.

## Local dev
- `frontend/.env.local`: `NEXT_PUBLIC_USE_MOCK=false`, `BACKEND_URL=` the Railway URL (or `http://127.0.0.1:8001` for local Docker). `npm run dev` → http://localhost:3000.
- Local Docker backend is now only a fallback: `docker compose --env-file .env.v2 -f docker-compose.aura.yml -f docker-compose.local.yml up -d backend` from `Healthcare-System/` (`docker-compose.local.yml` = 20 s Neo4j timeout, not committed). Stop with `... down`.

## Waiting on the team
1. Graph: outbox worker / neo4j-init / Aura pausing → `GRAPH_ISSUES.md`.
2. Backend: `dispatch_id` in the crew's `dispatch` notification payload (crew can't acknowledge from Notifications yet).
3. Backend: occasional HTTP 500 on `/patients/{id}` under parallel load (frontend retries + toasts).
4. Evidence key `kek-synthetic-2026` + seeded files (Juan).

## Next steps
1. Fix the graph issues with the team, then retest Round 2 (booking, Find options, Show graph, Compare) — list in `GRAPH_ISSUES.md`.
2. Demo script, 4-minute video, poster, report (due 12/20); demo 12/21. System done 12/18.
3. Before the demo: open the live site (wakes Railway), check `/health`.

## Graph issues
All Neo4j / sync problems and the features they block are tracked in `GRAPH_ISSUES.md`.
