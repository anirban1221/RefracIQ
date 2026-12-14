"""Create a comprehensive engineering PDF screening & comparison report."""

from io import BytesIO
from typing import Any
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from refraciq.knowledge import audit_missing_properties, get_family_knowledge
from refraciq.screening import Requirements, assess_risks, screen_material


def _fmt(value: Any, suffix: str = "") -> str:
    if value is None or pd.isna(value):
        return "Insufficient data"
    return f"{value}{suffix}"


def build_report(
    material_rows: pd.DataFrame,
    ranked: pd.DataFrame | None,
    requirements: Requirements,
) -> bytes:
    """Build a multi-section PDF engineering report for selected materials."""
    stream = BytesIO()
    doc = SimpleDocTemplate(
        stream,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
        title="RefracIQ Engineering Screening & Comparison Report",
    )
    styles = getSampleStyleSheet()
    navy = colors.HexColor("#183153")
    slate = colors.HexColor("#f1f5f9")

    story = [
        Paragraph("RefracIQ — Engineering Screening & Comparison Report", styles["Title"]),
        Paragraph(
            "Evidence-led screening combining catalog measurements, domain mineralogical reference, and rule-based risk flags. "
            "Not a service-life guarantee.",
            styles["BodyText"],
        ),
        Spacer(1, 10),
        Paragraph("1. Application Requirements", styles["Heading2"]),
        Paragraph(
            f"<b>Furnace type:</b> {requirements.furnace_type} &nbsp;|&nbsp; "
            f"<b>Operating temp:</b> {requirements.temperature_c:g} °C &nbsp;|&nbsp; "
            f"<b>Atmosphere:</b> {requirements.atmosphere}<br/>"
            f"<b>Slag chemistry:</b> {requirements.slag_chemistry} &nbsp;|&nbsp; "
            f"<b>Thermal cycling:</b> {requirements.thermal_cycling} &nbsp;|&nbsp; "
            f"<b>Electrical insulation required:</b> {'Yes' if requirements.require_electrical_insulation else 'No'}",
            styles["BodyText"],
        ),
        Spacer(1, 10),
    ]

    # 2. Material Identification & Crystal Structure
    story.append(Paragraph("2. Material Identification, Sources & Crystal Structure", styles["Heading2"]))
    id_rows = [["ID", "Name", "Family", "Crystal Structure / Phases", "Catalog Source IDs"]]
    for _, row in material_rows.iterrows():
        knowledge = get_family_knowledge(str(row["family"]))
        id_rows.append(
            [
                str(row["id"]),
                str(row["name"]),
                str(row["family"]),
                Paragraph(knowledge["crystal_structure"], styles["BodyText"]),
                _fmt(row.get("source_ids")),
            ]
        )
    story.append(
        Table(
            id_rows,
            colWidths=[55, 110, 80, 215, 80],
            repeatRows=1,
            style=TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), navy),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ]
            ),
        )
    )
    story.append(Spacer(1, 10))

    # 3. Side-by-Side Material Properties
    story.append(Paragraph("3. Side-by-Side Available Material Properties", styles["Heading2"]))
    prop_specs = [
        ("Al2O3 (%)", "al2o3_pct"),
        ("SiO2 (%)", "sio2_pct"),
        ("MgO (%)", "mgo_pct"),
        ("Cr2O3 (%)", "cr2o3_pct"),
        ("Free C (%)", "c_free_pct"),
        ("Max Service (°C)", "max_service_c"),
        ("Rated Atmosphere", "max_service_atmosphere"),
        ("Air Oxidation Limit (°C)", "air_limit_c"),
        ("Thermal Cond. k (W/m·K)", "k_1000_w_mk"),
        ("Bulk Density (g/cm³)", "bulk_density_g_cm3"),
        ("Open Porosity (%)", "open_porosity_pct"),
        ("CCS (MPa)", "ccs_mpa"),
        ("HMOR (MPa)", "hmor_mpa"),
        ("RUL T0.5 (°C)", "rul_t05_c"),
        ("Thermal Shock Cycles", "thermal_shock_cycles"),
        ("Catalog Slag Index", "slag_index"),
    ]
    mat_names = [f"{r['id']} — {r['name']}" for _, r in material_rows.iterrows()]
    prop_table_data = [["Property"] + [Paragraph(f"<b>{m}</b>", styles["BodyText"]) for m in mat_names]]
    for label, col in prop_specs:
        row_cells = [label]
        for _, mrow in material_rows.iterrows():
            row_cells.append(_fmt(mrow.get(col)))
        prop_table_data.append(row_cells)

    story.append(
        Table(
            prop_table_data,
            repeatRows=1,
            style=TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), navy),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, slate]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ]
            ),
        )
    )
    story.append(Spacer(1, 10))

    # 4. Engineering Screening & Risk Flags
    story.append(Paragraph("4. Engineering Screening Results & Risk Indicators", styles["Heading2"]))
    for _, mrow in material_rows.iterrows():
        screening = screen_material(mrow, requirements)
        risks = assess_risks(mrow, requirements)
        story.append(
            Paragraph(
                f"<b>{mrow['id']} — {mrow['name']}</b>: {screening['overall']} (Score: {screening['score']}%)",
                styles["BodyText"],
            )
        )
        check_rows = [["Requirement", "Status", "Evidence / Detail"]]
        for req_name, (status, detail) in screening["checks"].items():
            check_rows.append([req_name, status, Paragraph(detail, styles["BodyText"])])
        check_rows.append(
            [
                "Thermal shock risk (rule-based)",
                risks["thermal_shock_risk"]["level"],
                Paragraph(risks["thermal_shock_risk"]["reason"], styles["BodyText"]),
            ]
        )
        check_rows.append(
            [
                "Chemical corrosion risk (rule-based)",
                risks["chemical_corrosion_risk"]["level"],
                Paragraph(risks["chemical_corrosion_risk"]["reason"], styles["BodyText"]),
            ]
        )
        check_rows.append(
            [
                "Mechanical degradation risk (rule-based)",
                risks["mechanical_degradation_risk"]["level"],
                Paragraph(risks["mechanical_degradation_risk"]["reason"], styles["BodyText"]),
            ]
        )
        story.append(
            Table(
                check_rows,
                colWidths=[140, 95, 305],
                repeatRows=1,
                style=TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ]
                ),
            )
        )
        story.append(Spacer(1, 8))

    # 5. Alternative Comparison Summary
    if ranked is not None and not ranked.empty:
        story.append(Paragraph("5. Top Alternatives in Catalog", styles["Heading2"]))
        alt_rows = [["ID", "Material", "Family", "Screening Result", "Score"]]
        for _, r in ranked.head(6).iterrows():
            alt_rows.append([str(r["id"]), str(r["name"]), str(r["family"]), str(r["overall"]), f"{r['score']}%"])
        story.append(
            Table(
                alt_rows,
                repeatRows=1,
                style=TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), navy),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ]
                ),
            )
        )
        story.append(Spacer(1, 10))

    # 6. Data Limitations & Further Testing
    story.append(Paragraph("6. Data Limitations & Recommendations for Further Testing", styles["Heading2"]))
    for _, mrow in material_rows.iterrows():
        audit = audit_missing_properties(mrow, requirements.require_electrical_insulation)
        missing_str = ", ".join(audit["missing_labels"]) if audit["missing_labels"] else "None in core numerical columns"
        tests_str = "; ".join(audit["further_testing"])
        story.append(
            Paragraph(
                f"<b>{mrow['id']} ({mrow['name']})</b> — Completeness: {audit['completeness_pct']}%. "
                f"Missing fields: {missing_str}.<br/><i>Recommended tests:</i> {tests_str}",
                styles["BodyText"],
            )
        )
        story.append(Spacer(1, 4))

    story.append(
        Paragraph(
            "Note: Crystal structures are family-level mineralogical references. Catalog source IDs (e.g., S-001) should be "
            "cross-checked against vendor datasheets and a verified bibliographic register prior to live furnace installation.",
            styles["BodyText"],
        )
    )

    doc.build(story)
    return stream.getvalue()
