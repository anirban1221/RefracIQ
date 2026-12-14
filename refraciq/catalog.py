"""Load, normalize, and serialize the refractory materials catalog."""

from pathlib import Path
from typing import Any
import math
import pandas as pd


DATA_PATH = Path(__file__).resolve().parent.parent / "materials.csv"

NUMERIC_COLUMNS = [
    "al2o3_pct",
    "sio2_pct",
    "mgo_pct",
    "cr2o3_pct",
    "c_free_pct",
    "max_service_c",
    "air_limit_c",
    "k_1000_w_mk",
    "k_ref_c",
    "bulk_density_g_cm3",
    "open_porosity_pct",
    "ccs_mpa",
    "hmor_mpa",
    "rul_t05_c",
    "thermal_shock_cycles",
    "slag_index",
]

FURNACE_TYPES = [
    "General Industrial Furnace",
    "Blast Furnace / Ironmaking",
    "Steel Ladle / BOF / EAF",
    "Rotary Cement Kiln",
    "Glass Melting Tank",
    "Aluminum Holding / Melting Furnace",
    "Waste Incinerator / CFB Boiler",
    "Heat Treatment / Ceramic Kiln",
]

SLAG_CHEMISTRIES = [
    {"id": "acidic", "label": "Acidic slag (high SiO₂)"},
    {"id": "basic", "label": "Basic slag (high CaO / MgO)"},
    {"id": "neutral", "label": "Neutral / Alumina-rich slag"},
    {"id": "alkali_fluoride", "label": "Alkali / Fluoride / Chloride vapors"},
    {"id": "none", "label": "No molten slag (clean gas / dry contact)"},
]

THERMAL_CYCLING_LEVELS = [
    {"id": "low", "label": "Low (continuous steady-state operation)"},
    {"id": "moderate", "label": "Moderate (periodic batch / scheduled stops)"},
    {"id": "severe", "label": "Severe (rapid heating/cooling or thermal shock)"},
]


def load_materials(path: Path = DATA_PATH) -> pd.DataFrame:
    """Load materials, preserving blank values as missing evidence."""
    data = pd.read_csv(path)
    for column in NUMERIC_COLUMNS:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    return data


def _clean_value(value: Any) -> Any:
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def serialize_material(row: pd.Series) -> dict[str, Any]:
    """Convert a catalog DataFrame row to a JSON-safe dictionary."""
    return {col: _clean_value(row[col]) for col in row.index}


def get_catalog_metadata(materials: pd.DataFrame) -> dict[str, Any]:
    """Return filter options and summary metadata for the UI."""
    families = sorted(materials["family"].dropna().unique().tolist())
    atmospheres = sorted(materials["max_service_atmosphere"].dropna().unique().tolist())
    return {
        "total_materials": int(len(materials)),
        "families": families,
        "atmospheres": atmospheres,
        "furnace_types": FURNACE_TYPES,
        "slag_chemistries": SLAG_CHEMISTRIES,
        "thermal_cycling_levels": THERMAL_CYCLING_LEVELS,
        "max_catalog_temp_c": float(materials["max_service_c"].max()),
        "min_catalog_temp_c": float(materials["max_service_c"].min()),
    }
