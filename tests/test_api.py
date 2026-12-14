import pytest
from pydantic import ValidationError

import app


def test_health_and_metadata():
    health = app.health()
    assert health["status"] == "ok"
    assert health["catalog_count"] == 120

    meta = app.metadata()
    assert len(meta["families"]) == 11
    assert "oxidising" in meta["atmospheres"]


def test_catalog_search():
    data = app.list_catalog(q="zirconia", family=None, atmosphere=None)
    assert data["count"] >= 4
    assert any(item["family"] == "zirconia-bearing" for item in data["items"])


def test_recommend_returns_top_3_families_and_3_to_4_materials():
    payload = app.RequirementsPayload(
        furnace_type="Steel Ladle / BOF / EAF",
        temperature_c=1650,
        slag_chemistry="basic",
        atmosphere="reducing",
        thermal_cycling="severe",
        top_materials=4,
    )
    data = app.recommend_materials(payload)
    assert len(data["top_families"]) == 3
    assert len(data["recommended_materials"]) == 4
    for mat in data["recommended_materials"]:
        assert 0 <= mat["suitability_score"] <= 100
        assert mat["overall_status"] in {
            "Meets all screened requirements",
            "Insufficient data",
            "Does not meet all requirements",
        }


def test_compare_materials_and_missing_data_audit():
    payload = app.ComparePayload(
        material_ids=["CC-0137", "CC-0253", "CC-0166"],
        requirements=app.RequirementsPayload(
            temperature_c=1600,
            atmosphere="oxidising",
            furnace_type="General Industrial Furnace",
            slag_chemistry="neutral",
            thermal_cycling="moderate",
            require_electrical_insulation=True,
        ),
        use_llm_agent=False,
    )
    data = app.compare_materials(payload)
    assert len(data["items"]) == 3
    assert len(data["property_rows"]) > 10
    for item in data["items"]:
        assert item["crystal_structure"]
        assert isinstance(item["pros"], list)
        assert isinstance(item["cons"], list)
        assert "Electrical insulation" in item["screening"]["checks"]
        assert item["screening"]["checks"]["Electrical insulation"]["status"] == "Insufficient data"
        assert "thermal_shock_risk" in item["risks"]


def test_compare_requires_two_materials():
    with pytest.raises(ValidationError):
        app.ComparePayload(material_ids=["CC-0137"])


def test_pdf_report_generation():
    payload = app.ReportPayload(
        material_ids=["CC-0137", "CC-0253"],
        requirements=app.RequirementsPayload(
            temperature_c=1500,
            atmosphere="oxidising",
            furnace_type="Glass Melting Tank",
            slag_chemistry="acidic",
            thermal_cycling="moderate",
        ),
    )
    resp = app.generate_pdf_report(payload)
    assert resp.media_type == "application/pdf"
    assert resp.body.startswith(b"%PDF-")
