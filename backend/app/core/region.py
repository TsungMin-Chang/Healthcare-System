"""The study region (Hsinchu City) and address geocoding (SD-001, PAT-001).

Locations must lie inside the study region: the same box the road network was built for
(`db/roads/osm_to_pgrouting.py`). A point outside it could not be routed.
"""

import json
import logging
import urllib.parse
import urllib.request

from app.core.errors import ApiError

log = logging.getLogger(__name__)

# west, south, east, north (WGS 84 longitude/latitude)
STUDY_REGION = (120.86, 24.715, 121.04, 24.86)
STUDY_REGION_NAME = "Hsinchu City"


def check_in_region(lon: float, lat: float) -> None:
    west, south, east, north = STUDY_REGION
    if not (west <= lon <= east and south <= lat <= north):
        raise ApiError(
            422,
            "outside_study_region",
            f"The point ({lon}, {lat}) is outside the study region ({STUDY_REGION_NAME}: "
            f"longitude {west}..{east}, latitude {south}..{north}).",
        )


def geocode(address: str) -> tuple[float, float]:
    """Address -> (lon, lat) with OpenStreetMap Nominatim, limited to the study region.

    Free service, max ~1 request per second, needs internet from the backend container.
    When it fails, the user can pick the point on the map instead (send `geometry`).
    """
    west, south, east, north = STUDY_REGION
    query = urllib.parse.urlencode(
        {"q": address, "format": "jsonv2", "limit": 1, "viewbox": f"{west},{north},{east},{south}", "bounded": 1}
    )
    request = urllib.request.Request(
        f"https://nominatim.openstreetmap.org/search?{query}",
        headers={"User-Agent": "adb-healthcare-student-project/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            results = json.load(response)
    except Exception as exc:  # network down, timeout, rate limit ...
        log.warning("geocoding failed for %r: %s", address, exc)
        raise ApiError(
            422, "geocoding_failed", "The address could not be geocoded right now; pick the point on the map instead."
        ) from exc
    if not results:
        raise ApiError(
            422, "address_not_found", f"No place in {STUDY_REGION_NAME} matches this address; pick the point on the map."
        )
    return float(results[0]["lon"]), float(results[0]["lat"])
