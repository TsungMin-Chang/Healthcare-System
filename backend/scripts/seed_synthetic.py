"""Load SYNTHETIC demo data into PostgreSQL, then let the outbox sync it to Neo4j (SY-005).

    docker compose exec backend python scripts/seed_synthetic.py --plan       # show the steps
    docker compose exec backend python scripts/seed_synthetic.py --seed 42    # run them

Inside the backend container this runs as the application role (db/init/30_app_role.sql):
write diagnoses and evidence through the same repositories as the API, after
`set_audit_context` with an admin user, so the access-log triggers have a user.

SYNTHETIC DATA ONLY. Never load real patients, real national IDs, real addresses of
people, or real images/videos of people (course spec section 3). Faker is seeded so
every teammate gets the same dataset. Status: stub; each step raises NotImplementedError.

What the data must cover (SY-005 and the demo queries):
* reference data: processing purposes, a privacy notice, specialties with required equipment
  types (the retention rules are already loaded by db/init/20_reference_data.sql);
* several patrol areas in one city, with clinics, depots and homes (OSM addresses);
* patients across areas, including minors and guardians;
* doctors with weekly availability and generated slots; cars, crew shifts, equipment;
* overlapping patrol schedules, an uncovered area/time (SD-006), conflicting bookings (GFR-009);
* appointments for one demo day per area (SD-003 routing);
* diagnoses about 7 years old so DM-002 lists records expiring within 30 days;
* sample image and video evidence (generated test patterns, not people) with SHA-256 hashes.
"""

import argparse
import os
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from faker import Faker  # noqa: E402


def seed_reference_data(fake: Faker) -> None:
    """processing_purpose, privacy_notice, specialty (retention_rule comes from db/init)."""
    raise NotImplementedError


def seed_places(fake: Faker) -> None:
    """area polygons (patrol + practice), location points for clinics, depots and homes."""
    raise NotImplementedError


def seed_people_and_resources(fake: Faker) -> None:
    """clinic, doctor, patient (+ patient_location, notice_ack), crew_member, equipment, patrol_car, app_user."""
    raise NotImplementedError


def seed_schedules(fake: Faker) -> None:
    """doctor_availability -> doctor_slot, patrol_schedule, car_crew_assignment, car_equipment, unavailability."""
    raise NotImplementedError


def seed_appointments(fake: Faker) -> None:
    """care_request + appointment, including deliberate conflicts and an uncovered time window."""
    raise NotImplementedError


def seed_clinical_records(fake: Faker) -> None:
    """consent, diagnosis (some ~7 years old, some for minors), medication, evidence_file (synthetic media)."""
    raise NotImplementedError


def wait_for_graph_sync() -> None:
    """Poll graph_sync_outbox until no rows are pending (the outbox worker must be running)."""
    raise NotImplementedError


STEPS: list[tuple[str, Callable[..., None]]] = [
    ("reference data", seed_reference_data),
    ("areas and locations", seed_places),
    ("people and resources", seed_people_and_resources),
    ("schedules", seed_schedules),
    ("appointments", seed_appointments),
    ("clinical records", seed_clinical_records),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--locale", default="zh_TW")
    parser.add_argument("--plan", action="store_true", help="print the steps and exit")
    args = parser.parse_args()

    if os.environ.get("APP_ENV") == "production":
        sys.exit("refusing to seed: APP_ENV=production")
    print("SYNTHETIC DATA ONLY - no real patient data.")
    for number, (name, step) in enumerate(STEPS, start=1):
        print(f"{number}. {name}: {(step.__doc__ or '').strip()}")
    print(f"{len(STEPS) + 1}. graph sync: {(wait_for_graph_sync.__doc__ or '').strip()}")
    if args.plan:
        return

    Faker.seed(args.seed)
    fake = Faker(args.locale)
    try:
        for name, step in STEPS:
            print(f"-> {name}")
            step(fake)
        wait_for_graph_sync()
    except NotImplementedError:
        sys.exit(f"seed step '{name}' is not implemented yet")


if __name__ == "__main__":
    main()
