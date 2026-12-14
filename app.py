"""RefracIQ FastAPI backend for React UI: ML recommendation, comparison, enrichment, and PDF reports."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from refraciq.catalog import get_catalog_metadata, load_materials, serialize_material
from refraciq.knowledge import (
    PROPERTY_LABELS,
    audit_missing_properties,
    enrich_materials_with_agent,
    format_source_register,
    get_family_knowledge,
)
from refraciq.recommender import RefractoryRecommender
from refraciq.reporting import build_report
from refraciq.screening import Requirements, assess_risks, rank_materials, screen_material


load_dotenv()

app = FastAPI(
    title="RefracIQ API",
    description="Explainable refractory recommendation, comparison, screening, and engineering report backend.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MATERIALS_DF = load_materials()
RECOMMENDER = RefractoryRecommender(MATERIALS_DF)


class RequirementsPayload(BaseModel):
    temperature_c: float = Field(1400, ge=0, le=3000)
    atmosphere: str = Field("oxidising", min_length=1)
    furnace_type: str = Field("General Industrial Furnace", min_length=1)
    slag_chemistry: str = Field("neutral", min_length=1)
    thermal_cycling: str = Field("moderate", min_length=1)
    max_density_g_cm3: float | None = Field(None, gt=0, le=20)
    min_ccs_mpa: float | None = Field(None, ge=0, le=2000)
    min_thermal_shock_cycles: float | None = Field(None, ge=0, le=500)
    max_slag_index: float | None = Field(None, ge=0, le=10)
    require_electrical_insulation: bool = False
    top_materials: int = Field(4, ge=3, le=4)


class ComparePayload(BaseModel):
    material_ids: list[str] = Field(..., min_length=2, max_length=6)
    requirements: RequirementsPayload | None = None
    use_llm_agent: bool = False


class ReportPayload(BaseModel):
    material_ids: list[str] = Field(..., min_length=1, max_length=10)
    requirements: RequirementsPayload


def _to_requirements(payload: RequirementsPayload | None) -> Requirements:
    if payload is None:
        return Requirements(temperature_c=1400.0, atmosphere="oxidising")
    return Requirements(
        temperature_c=float(payload.temperature_c),
        atmosphere=payload.atmosphere,
        furnace_type=payload.furnace_type,
        slag_chemistry=payload.slag_chemistry,
        thermal_cycling=payload.thermal_cycling,
        max_density_g_cm3=float(payload.max_density_g_cm3) if payload.max_density_g_cm3 is not None else None,
        min_ccs_mpa=float(payload.min_ccs_mpa) if payload.min_ccs_mpa is not None else None,
        min_thermal_shock_cycles=(
            float(payload.min_thermal_shock_cycles) if payload.min_thermal_shock_cycles is not None else None
        ),
        max_slag_index=float(payload.max_slag_index) if payload.max_slag_index is not None else None,
        require_electrical_insulation=bool(payload.require_electrical_insulation),
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "catalog_count": int(len(MATERIALS_DF)),
        "llm_agent_configured": bool(
            os.getenv("GEMINI_API_KEY") or os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY")
        ),
    }


@app.get("/api/metadata")
def metadata() -> dict[str, Any]:
    return get_catalog_metadata(MATERIALS_DF)


@app.get("/api/catalog")
def list_catalog(
    q: str | None = Query(None, description="Search by ID, name, family, or alias"),
    family: str | None = Query(None),
    atmosphere: str | None = Query(None),
) -> dict[str, Any]:
    df = MATERIALS_DF
    if family:
        df = df[df["family"].str.lower() == family.strip().lower()]
    if atmosphere:
        df = df[df["max_service_atmosphere"].fillna("").str.lower() == atmosphere.strip().lower()]
    if q and q.strip():
        needle = q.strip().lower()
        mask = (
            df["id"].astype(str).str.lower().str.contains(needle, na=False)
            | df["name"].astype(str).str.lower().str.contains(needle, na=False)
            | df["family"].astype(str).str.lower().str.contains(needle, na=False)
            | df["aliases"].fillna("").astype(str).str.lower().str.contains(needle, na=False)
        )
        df = df[mask]

    return {
        "count": int(len(df)),
        "items": [serialize_material(row) for _, row in df.iterrows()],
    }


@app.post("/api/recommend")
def recommend_materials(payload: RequirementsPayload) -> dict[str, Any]:
    req = _to_requirements(payload)
    return RECOMMENDER.recommend(req, top_materials=payload.top_materials)


@app.post("/api/compare")
def compare_materials(payload: ComparePayload) -> dict[str, Any]:
    unique_ids = list(dict.fromkeys(payload.material_ids))
    if len(unique_ids) < 2:
        raise HTTPException(status_code=400, detail="Select at least 2 distinct materials to compare.")

    subset = MATERIALS_DF[MATERIALS_DF["id"].isin(unique_ids)]
    if len(subset) != len(unique_ids):
        found = set(subset["id"].tolist())
        missing = [mid for mid in unique_ids if mid not in found]
        raise HTTPException(status_code=404, detail=f"Material IDs not found: {', '.join(missing)}")

    # Preserve requested order
    by_id = {row["id"]: row for _, row in subset.iterrows()}
    ordered_rows = [by_id[mid] for mid in unique_ids]
    req = _to_requirements(payload.requirements)

    enriched_items: list[dict[str, Any]] = []
    agent_input: list[dict[str, Any]] = []

    for row in ordered_rows:
        mat = serialize_material(row)
        knowledge = get_family_knowledge(str(row["family"]))
        screening = screen_material(row, req)
        risks = assess_risks(row, req)
        missing_audit = audit_missing_properties(row, req.require_electrical_insulation)
        sources = format_source_register(row.get("source_ids"))

        pros: list[str] = []
        cons: list[str] = []
        for check_name, (status, detail) in screening["checks"].items():
            if status == "Meets":
                pros.append(f"{check_name}: {detail}")
            elif status == "Does not meet":
                cons.append(f"{check_name}: {detail}")
            else:
                cons.append(f"{check_name} (Insufficient data): {detail}")
        for risk_key, risk_label in [
            ("thermal_shock_risk", "Thermal shock risk"),
            ("chemical_corrosion_risk", "Corrosion risk"),
            ("mechanical_degradation_risk", "Mechanical risk"),
        ]:
            r_obj = risks[risk_key]
            if r_obj["level"] == "Low":
                pros.append(f"Low {risk_label.lower()}: {r_obj['reason']}")
            elif r_obj["level"] in {"High", "Medium"}:
                cons.append(f"{r_obj['level']} {risk_label.lower()}: {r_obj['reason']}")

        enriched_items.append(
            {
                "material": mat,
                "family_display_name": knowledge["display_name"],
                "crystal_structure": knowledge["crystal_structure"],
                "chemical_nature": knowledge["chemical_nature"],
                "electrical_insulation_note": knowledge["electrical_insulation_note"],
                "chemical_notes": knowledge["chemical_notes"],
                "sources": sources,
                "pros": pros[:5],
                "cons": cons[:5],
                "screening": {
                    "overall": screening["overall"],
                    "score": screening["score"],
                    "checks": {k: {"status": st, "detail": dt} for k, (st, dt) in screening["checks"].items()},
                },
                "risks": risks,
                "missing_audit": missing_audit,
            }
        )
        agent_input.append({**mat, "missing_labels": missing_audit["missing_labels"]})

    # Build side-by-side comparison matrix for every property
    property_rows = []
    for key, label in PROPERTY_LABELS.items():
        values = {}
        missing_count = 0
        for item in enriched_items:
            mid = item["material"]["id"]
            val = item["material"].get(key)
            if val is None:
                missing_count += 1
            values[mid] = val
        property_rows.append(
            {
                "key": key,
                "label": label,
                "values": values,
                "has_missing_data": missing_count > 0,
            }
        )

    req_summary = (
        f"Furnace={req.furnace_type}, Temp={req.temperature_c:g}°C, Atmosphere={req.atmosphere}, "
        f"Slag={req.slag_chemistry}, ThermalCycling={req.thermal_cycling}"
    )
    enrichment = enrich_materials_with_agent(
        agent_input,
        requirements_summary=req_summary,
        use_llm_agent=payload.use_llm_agent,
    )

    return {
        "material_ids": unique_ids,
        "items": enriched_items,
        "property_rows": property_rows,
        "enrichment": enrichment,
    }


@app.post("/api/report")
def generate_pdf_report(payload: ReportPayload) -> Response:
    unique_ids = list(dict.fromkeys(payload.material_ids))
    subset = MATERIALS_DF[MATERIALS_DF["id"].isin(unique_ids)]
    if subset.empty:
        raise HTTPException(status_code=404, detail="No matching material IDs found for report.")

    req = _to_requirements(payload.requirements)
    ranked = rank_materials(MATERIALS_DF, req)
    pdf_bytes = build_report(subset, ranked, req)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="refraciq-engineering-report.pdf"'},
    )


# Serve built React frontend if available (production build)
FRONTEND_DIST = Path(__file__).resolve().parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
