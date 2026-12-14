"""RT-001 check: how far are the TDX detectors in the Hsinchu map area from our roads?

    docker compose exec scheduler python scripts/tdx_check.py

Prints, per feed, how many detectors lie in the map area, how many have a live reading, are already
linked to roads and would be linked now, and for up to 5 of them the distance to the nearest motorway
segment and to the nearest road of any kind. Makes 6 TDX requests (slowly). Prints no secrets.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine  # noqa: E402
from app.workers.jobs import tdx_fetch  # noqa: E402

settings = get_settings()
engine = create_db_engine(settings)
with Session(engine) as session:
    box = session.execute(text("SELECT ST_XMin(e), ST_YMin(e), ST_XMax(e), ST_YMax(e) FROM "
                               "(SELECT ST_Extent(the_geom) e FROM ways) x")).one()
    print("road map area:", [round(v, 3) for v in box])
    print("road types:", session.execute(text(
        "SELECT string_agg(highway || ' ' || n, ', ' ORDER BY n DESC) FROM "
        "(SELECT highway, count(*) n FROM ways GROUP BY highway) x")).scalar_one())
    token = tdx_fetch._access_token(settings)
    from app.repositories.postgres.routing_repository import RoutingRepository
    mapped = set(session.execute(text("SELECT DISTINCT tdx_section_id FROM tdx_section_map")).scalars())
    for feed, motorway in tdx_fetch.FEEDS:
        live_ids = {v.get("VDID") for v in tdx_fetch._get(f"Live/VD/{feed}", token)}
        vds = [v for v in tdx_fetch._get(f"VD/{feed}", token)
               if isinstance(v.get("PositionLon"), int | float) and isinstance(v.get("PositionLat"), int | float)
               and box[0] <= v["PositionLon"] <= box[2] and box[1] <= v["PositionLat"] <= box[3]]
        print(f"\n{feed}: {len(vds)} detectors in the map area")
        pairs = RoutingRepository(session).match_detectors(
            [(v["VDID"], v["PositionLon"], v["PositionLat"]) for v in vds], tdx_fetch.MATCH_METERS, motorway)
        ids = [v["VDID"] for v in vds]
        print(f"  with a live reading: {sum(i in live_ids for i in ids)}; already linked: {sum(i in mapped for i in ids)}; "
              f"would be linked now: {len({d for d, _ in pairs})}")
        for vd in vds[:5]:
            row = session.execute(text("""
                SELECT (SELECT round(min(ST_Distance(the_geom::geography, p::geography))) FROM ways
                         WHERE highway IN ('motorway', 'motorway_link') AND ST_DWithin(the_geom, p, 0.02)) AS motorway_m,
                       (SELECT round(ST_Distance(the_geom::geography, p::geography)) || ' m, ' || highway FROM ways
                         ORDER BY the_geom <-> p LIMIT 1) AS nearest
                  FROM (SELECT ST_SetSRID(ST_MakePoint(:x, :y), 4326) p) q
            """), {"x": vd["PositionLon"], "y": vd["PositionLat"]}).one()
            print(f"  {vd['VDID']} ({vd['PositionLon']:.5f}, {vd['PositionLat']:.5f}): "
                  f"nearest motorway {row.motorway_m} m; nearest road {row.nearest}")
engine.dispose()
