# Graph (Neo4j) issues — to fix together later

Everything we hit while testing on 17 Dec that traces back to Neo4j / the PostgreSQL→Neo4j sync.
Backend runs locally: `docker compose --env-file .env.v2 -f docker-compose.aura.yml -f docker-compose.local.yml up -d backend`

## Root causes

| # | Problem | Evidence | Who fixes | Status |
|---|---------|----------|-----------|--------|
| G1 | **Graph never synced.** No outbox worker running: 59,703 events pending, 0 ever synced. Neo4j is missing most nodes/relationships. | Setup & sync status page; backend log warnings: relationship types `IN_CAR`, `ASSIGNED_TO` don't exist | Neo4j person confirms no other worker is running, then Sandra starts one: `docker compose --env-file .env.v2 -f docker-compose.aura.yml -f docker-compose.local.yml --profile workers up -d outbox-worker` | ⏳ waiting on teammate |
| G2 | **Neo4j connect timeout too short from Taiwan.** Default `db_connect_timeout_seconds` = 3 s → `SessionExpired: Failed to obtain connection towards 'READ' server`. | backend log | Worked around locally: `docker-compose.local.yml` sets `DB_CONNECT_TIMEOUT_SECONDS=20` (not committed). Backend team: raise the default or make it configurable in the main compose file. | ✅ worked around locally |
| G3 | **Constraints/indexes may be missing** → neighbourhood queries take >30 s. | Graph explorer slow | Run `neo4j-init` (only `CREATE CONSTRAINT IF NOT EXISTS`); image pull was slow. | ⏳ not finished |
| G4 | **Aura free instance pauses** when idle → DNS NXDOMAIN, every graph call fails. | `nslookup` NXDOMAIN on 16 Dec | Neo4j person resumes it before testing / demo day. | ⚠️ recurring |

## Features blocked by the graph (skip until G1–G3 are fixed)

| Where | What happens | Seen |
|-------|--------------|------|
| Admin → Setup & sync status → **Compare PostgreSQL and Neo4j** | `ServiceUnavailable` error | 17 Dec |
| Admin → **Graph explorer**; Crew → Route → **Show my car in the graph**; Admin → Live map → **Show graph** | Slow / empty / error | 17 Dec |
| Patient → Book visit → **Find options** | Hangs or no options | — |
| Patient/Doctor → notification → **Choose another time** | Needs alternatives from the graph | — |
| Admin → Dispatch → Emergency → **3. Doctor**: assigning a doctor who has **bookings to move** | Moving the bookings asks the graph for new times → request hangs; it also holds a lock on the alert, so **✓ Mark emergency resolved** hangs too. Next.js proxy gives up after ~30 s: `Failed to proxy …/emergency-alerts/6/doctor-assignment Error: socket hang up (ECONNRESET)` and the same for `PATCH …/emergency-alerts/6`. | 17 Dec, alert #6 |

**Workaround meanwhile:** in step 3 pick a doctor marked **free now**. If something hangs, restart the backend:
`docker compose --env-file .env.v2 -f docker-compose.aura.yml -f docker-compose.local.yml restart backend`

## Retest list once the graph is synced
1. Setup & sync status → Compare PostgreSQL and Neo4j → counts match, no error.
2. Graph explorer → open a patient → neighbourhood loads in a few seconds.
3. Crew → Route → Show my car in the graph.
4. Patient → Book visit → Find options → options listed → book one.
5. Notification → Choose another time → options listed.
6. Dispatch → new test alert → Send car → assign a doctor **with** bookings → bookings moved, patients notified → 4. Finish → resolved.
7. Round 2 of TEST_CHECKLIST.md (booking + graph).
