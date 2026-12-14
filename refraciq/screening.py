"""Explainable, rule-based material screening and risk flags. Not a service-life model."""

from dataclasses import dataclass
from typing import Any
import pandas as pd

from refraciq.knowledge import get_family_knowledge


@dataclass(frozen=True)
class Requirements:
    temperature_c: float
    atmosphere: str
    furnace_type: str = "General Industrial Furnace"
    slag_chemistry: str = "neutral"
    thermal_cycling: str = "moderate"
    max_density_g_cm3: float | None = None
    min_ccs_mpa: float | None = None
    min_thermal_shock_cycles: float | None = None
    max_slag_index: float | None = None
    require_electrical_insulation: bool = False


THERMAL_CYCLING_MIN_CYCLES = {
    "low": 5,
    "moderate": 12,
    "severe": 25,
}


def _check(value, predicate, description: str) -> tuple[str, str]:
    if pd.isna(value):
        return "Insufficient data", f"{description}: no catalog value"
    passed, detail = predicate(value)
    return ("Meets" if passed else "Does not meet"), detail


def _check_atmosphere(material: pd.Series, req: Requirements) -> tuple[str, str]:
    known_atmosphere = material.get("max_service_atmosphere")
    if pd.isna(known_atmosphere) or not str(known_atmosphere).strip():
        return ("Insufficient data", "No catalog atmosphere")

    cat = str(known_atmosphere).strip().lower()
    target = req.atmosphere.strip().lower()

    if cat == target:
        return ("Meets", f"Catalog: {known_atmosphere}; required: {req.atmosphere}")

    # Oxidising-rated oxide refractories generally tolerate inert/reducing gases unless specified otherwise,
    # whereas reducing/inert-only grades oxidize in air above air_limit_c.
    if cat == "oxidising" and target in {"inert", "reducing"}:
        return (
            "Meets",
            f"Oxide-rated ({known_atmosphere}) typically usable in {req.atmosphere}; verify carbon/oxide stability",
        )

    if target == "oxidising" and cat in {"reducing", "inert"}:
        air_limit = material.get("air_limit_c")
        if not pd.isna(air_limit):
            if req.temperature_c <= float(air_limit):
                return (
                    "Meets",
                    f"Within air oxidation limit ({float(air_limit):g} °C vs {req.temperature_c:g} °C operating)",
                )
            return (
                "Does not meet",
                f"Rated {known_atmosphere}; exceeds air oxidation limit ({float(air_limit):g} °C vs {req.temperature_c:g} °C)",
            )
        return ("Does not meet", f"Rated {known_atmosphere}; oxidising atmosphere requires oxidation protection")

    if cat == "reducing" and target == "inert":
        return ("Meets", "Rated reducing; compatible with inert gas")

    return ("Does not meet", f"Catalog: {known_atmosphere}; required: {req.atmosphere}")


def screen_material(material: pd.Series, req: Requirements) -> dict[str, Any]:
    """Return per-requirement evidence statuses and a transparent rank score."""
    checks: dict[str, tuple[str, str]] = {}
    checks["Operating temperature"] = _check(
        material.get("max_service_c"),
        lambda value: (
            value >= req.temperature_c,
            f"{value:g} °C max service vs {req.temperature_c:g} °C required",
        ),
        "Maximum service temperature",
    )
    checks["Atmosphere"] = _check_atmosphere(material, req)

    family = str(material.get("family", ""))
    knowledge = get_family_knowledge(family)
    slag = req.slag_chemistry.strip().lower()
    if slag in knowledge["compatible_slags"]:
        checks["Slag chemistry"] = (
            "Meets",
            f"{knowledge['display_name']} ({knowledge['chemical_nature']}) aligns with {slag} slag",
        )
    elif slag in knowledge["caution_slags"]:
        checks["Slag chemistry"] = (
            "Insufficient data",
            f"Conditional fit for {slag} slag — verify corrosion rate via crucible/rotary slag test",
        )
    elif slag in knowledge["incompatible_slags"]:
        checks["Slag chemistry"] = (
            "Does not meet",
            f"{knowledge['display_name']} ({knowledge['chemical_nature']}) is chemically incompatible with {slag} slag",
        )

    cycling = req.thermal_cycling.strip().lower()
    target_cycles = THERMAL_CYCLING_MIN_CYCLES.get(cycling, 12)
    checks["Thermal cycling resilience"] = _check(
        material.get("thermal_shock_cycles"),
        lambda value: (
            value >= target_cycles,
            f"{value:g} catalog cycles ({material.get('shock_protocol') or 'protocol unspecified'}) vs ≥{target_cycles} for {cycling} cycling",
        ),
        "Thermal shock cycles",
    )

    optional = [
        ("Density", req.max_density_g_cm3, "bulk_density_g_cm3", "g/cm³", lambda v, r: v <= r),
        ("Cold crushing strength", req.min_ccs_mpa, "ccs_mpa", "MPa", lambda v, r: v >= r),
        ("Thermal shock cycles", req.min_thermal_shock_cycles, "thermal_shock_cycles", "cycles", lambda v, r: v >= r),
        ("Slag index", req.max_slag_index, "slag_index", "", lambda v, r: v <= r),
    ]
    for label, limit, column, unit, predicate in optional:
        if limit is None:
            continue
        checks[label] = _check(
            material.get(column),
            lambda value, limit=limit, predicate=predicate, unit=unit: (
                predicate(value, limit),
                f"{value:g}{(' ' + unit) if unit else ''} vs limit {limit:g}{(' ' + unit) if unit else ''}",
            ),
            label,
        )

    if req.require_electrical_insulation:
        checks["Electrical insulation"] = (
            "Insufficient data",
            f"No catalog electrical resistivity value. Family note: {knowledge['electrical_insulation_note']}",
        )

    statuses = [status for status, _ in checks.values()]
    passed = statuses.count("Meets")
    score = round(100 * passed / len(statuses)) if statuses else 0
    if "Does not meet" in statuses:
        overall = "Does not meet all requirements"
    elif "Insufficient data" in statuses:
        overall = "Insufficient data"
    else:
        overall = "Meets all screened requirements"
    return {"checks": checks, "score": score, "overall": overall}


def assess_risks(material: pd.Series, req: Requirements) -> dict[str, dict[str, str]]:
    """Rule-based risk assessment (Pic 3 placeholder until failure-labelled data is available)."""
    family = str(material.get("family", ""))
    knowledge = get_family_knowledge(family)
    cycling = req.thermal_cycling.strip().lower()
    cycles = material.get("thermal_shock_cycles")

    # 1. Thermal shock risk
    if pd.isna(cycles):
        shock_risk = {
            "level": "Insufficient data",
            "reason": "Thermal shock cycle count is missing from catalog; spalling resistance unverified.",
        }
    else:
        c_val = float(cycles)
        if family == "silica" and cycling in {"moderate", "severe"}:
            shock_risk = {
                "level": "High",
                "reason": "Silica polymorphs undergo volume inversion below 600 °C during thermal cycling.",
            }
        elif (cycling == "severe" and c_val < 20) or (cycling == "moderate" and c_val < 10):
            shock_risk = {
                "level": "High",
                "reason": f"Only {c_val:g} catalog shock cycles under {cycling} thermal cycling.",
            }
        elif (cycling == "severe" and c_val < 35) or (cycling == "moderate" and c_val < 18):
            shock_risk = {
                "level": "Medium",
                "reason": f"Moderate thermal shock margin ({c_val:g} cycles for {cycling} cycling).",
            }
        else:
            shock_risk = {
                "level": "Low",
                "reason": f"{c_val:g} catalog shock cycles supports {cycling} cycling.",
            }

    # 2. Chemical corrosion risk
    slag = req.slag_chemistry.strip().lower()
    atm_status, atm_detail = _check_atmosphere(material, req)
    slag_idx = material.get("slag_index")
    if atm_status == "Does not meet" or slag in knowledge["incompatible_slags"]:
        corrosion_risk = {
            "level": "High",
            "reason": atm_detail if atm_status == "Does not meet" else f"Chemical incompatibility with {slag} slag.",
        }
    elif slag in knowledge["caution_slags"] or (not pd.isna(slag_idx) and float(slag_idx) <= 2 and slag != "none"):
        corrosion_risk = {
            "level": "Medium",
            "reason": knowledge["chemical_notes"],
        }
    elif pd.isna(slag_idx):
        corrosion_risk = {
            "level": "Insufficient data",
            "reason": "Catalog slag index is missing; verify slag attack experimentally.",
        }
    else:
        corrosion_risk = {
            "level": "Low",
            "reason": f"Catalog slag index {float(slag_idx):g} and compatible {knowledge['chemical_nature']} chemistry.",
        }

    # 3. Mechanical degradation risk
    ccs = material.get("ccs_mpa")
    hmor = material.get("hmor_mpa")
    rul = material.get("rul_t05_c")
    max_t = material.get("max_service_c")
    if pd.isna(ccs) and pd.isna(hmor) and pd.isna(rul):
        mech_risk = {
            "level": "Insufficient data",
            "reason": "CCS, HMOR, and RUL are all missing in catalog.",
        }
    elif (not pd.isna(rul) and req.temperature_c > float(rul)) or (
        not pd.isna(max_t) and req.temperature_c > float(max_t)
    ):
        mech_risk = {
            "level": "High",
            "reason": f"Operating temp ({req.temperature_c:g} °C) approaches/exceeds RUL ({rul if not pd.isna(rul) else 'N/A'} °C) or max service ({max_t} °C).",
        }
    elif (not pd.isna(ccs) and float(ccs) < 20) or (not pd.isna(hmor) and float(hmor) < 4):
        mech_risk = {
            "level": "Medium",
            "reason": f"Lower structural strength (CCS={ccs if not pd.isna(ccs) else 'N/A'} MPa, HMOR={hmor if not pd.isna(hmor) else 'N/A'} MPa); suited to low-load/backup zones.",
        }
    else:
        mech_risk = {
            "level": "Low",
            "reason": f"Adequate load/strength margin (CCS={ccs if not pd.isna(ccs) else 'N/A'} MPa, RUL={rul if not pd.isna(rul) else 'N/A'} °C).",
        }

    return {
        "thermal_shock_risk": shock_risk,
        "chemical_corrosion_risk": corrosion_risk,
        "mechanical_degradation_risk": mech_risk,
    }


def rank_materials(materials: pd.DataFrame, req: Requirements) -> pd.DataFrame:
    results = []
    for _, row in materials.iterrows():
        outcome = screen_material(row, req)
        results.append(
            {
                "id": row["id"],
                "name": row["name"],
                "family": row["family"],
                "score": outcome["score"],
                "overall": outcome["overall"],
                "source_ids": row["source_ids"],
                "confidence": row["confidence"],
                "_checks": outcome["checks"],
            }
        )
    order = {
        "Meets all screened requirements": 0,
        "Insufficient data": 1,
        "Does not meet all requirements": 2,
    }
    result = pd.DataFrame(results)
    result["_order"] = result["overall"].map(order)
    return result.sort_values(["_order", "score"], ascending=[True, False]).drop(columns="_order")
