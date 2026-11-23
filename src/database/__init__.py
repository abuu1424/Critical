"""
src/database
Module quan ly CSDL SQLite 1-N (road_master, routing_edges, tide_schedule, user_feedback)
va tien ich xu ly du lieu OpenStreetMap (OSMnx).
Phu trach boi: Nguyen Van Hai (Data Engineer)
"""

from src.database.osm_downloader import OSMNetworkDownloader, DEFAULT_Q7_NHABE_BBOX
from src.database.osm_cleaner import OSMAttributeCleaner
from src.database.db_manager import (
    DatabaseManager,
    DEFAULT_DB_PATH,
    DEFAULT_SUBDIVIDED_GRAPH_PATH,
    DEFAULT_PROCESSED_DIR,
)
from src.database.tide_lookup import (
    TideScheduleManager,
    TideRecord,
    TideLookupResult,
    classify_warning_level,
    convert_hon_dau_to_egm2008,
    DEFAULT_TIDE_CSV_PATH,
    HON_DAU_TO_EGM2008_OFFSET,
)
from src.database.google_maps_service import GoogleMapsService
from src.database.osm_places_ingestor import OSMPlacesIngestor

_DEMO_SCENARIO_EXPORTS = {
    "DemoScenarioSpec",
    "DemoScenarioManager",
    "REPRESENTATIVE_DEMO_SCENARIOS",
    "SCENARIO_1_DRY_WEATHER",
    "SCENARIO_2_HEAVY_RAIN",
    "SCENARIO_3_HEAVY_RAIN_HIGH_TIDE",
}


def __getattr__(name: str):
    if name in _DEMO_SCENARIO_EXPORTS:
        from src.database import demo_scenarios

        return getattr(demo_scenarios, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "OSMNetworkDownloader",
    "DEFAULT_Q7_NHABE_BBOX",
    "OSMAttributeCleaner",
    "DatabaseManager",
    "DEFAULT_DB_PATH",
    "DEFAULT_SUBDIVIDED_GRAPH_PATH",
    "DEFAULT_PROCESSED_DIR",
    "TideScheduleManager",
    "TideRecord",
    "TideLookupResult",
    "classify_warning_level",
    "convert_hon_dau_to_egm2008",
    "DEFAULT_TIDE_CSV_PATH",
    "HON_DAU_TO_EGM2008_OFFSET",
    "GoogleMapsService",
    "OSMPlacesIngestor",
    "DemoScenarioSpec",
    "DemoScenarioManager",
    "REPRESENTATIVE_DEMO_SCENARIOS",
    "SCENARIO_1_DRY_WEATHER",
    "SCENARIO_2_HEAVY_RAIN",
    "SCENARIO_3_HEAVY_RAIN_HIGH_TIDE",
]
