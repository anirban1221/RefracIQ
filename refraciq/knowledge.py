"""Internal engineering knowledge base, missing-data audit, and optional LLM enrichment."""

from __future__ import annotations

import os
from typing import Any
import httpx
import pandas as pd


FAMILY_KNOWLEDGE: dict[str, dict[str, Any]] = {
    "fireclay": {
        "display_name": "Fireclay / Chamotte",
        "crystal_structure": "Mullite (3Al2O3·2SiO2, orthorhombic) + cristobalite/tridymite (SiO2) + glassy aluminosilicate matrix",
        "chemical_nature": "acidic-neutral",
        "electrical_insulation_note": "Electrically insulating at low-to-moderate temperatures; resistivity drops as glassy phase softens at high temperature (not verified by catalog measurements).",
        "compatible_slags": {"acidic", "none"},
        "caution_slags": {"neutral", "alkali_fluoride"},
        "incompatible_slags": {"basic"},
        "furnace_affinities": {
            "General Industrial Furnace",
            "Heat Treatment / Ceramic Kiln",
            "Waste Incinerator / CFB Boiler",
            "Blast Furnace / Ironmaking",
        },
        "chemical_notes": "Resists acidic slags and moderate thermal cycling; attacked by basic CaO/MgO slags and alkali vapors forming low-melting feldspathoids.",
    },
    "silica": {
        "display_name": "Silica (SiO2)",
        "crystal_structure": "Tridymite & cristobalite (polymorphs of SiO2) or vitreous/amorphous fused silica",
        "chemical_nature": "acidic",
        "electrical_insulation_note": "High electrical resistivity up to elevated temperatures; fused silica has strong dielectric strength (not verified by catalog measurements).",
        "compatible_slags": {"acidic", "none"},
        "caution_slags": {"neutral"},
        "incompatible_slags": {"basic", "alkali_fluoride"},
        "furnace_affinities": {"Glass Melting Tank", "General Industrial Furnace", "Heat Treatment / Ceramic Kiln"},
        "chemical_notes": "Excellent acidic slag resistance and high creep/load resistance (RUL) near max temperature, but undergoes disruptive α-β quartz/cristobalite inversions below 600 °C during rapid thermal cycling.",
    },
    "high-alumina": {
        "display_name": "High-Alumina (45–90% Al2O3)",
        "crystal_structure": "Corundum (α-Al2O3, trigonal) + mullite (3Al2O3·2SiO2, orthorhombic); andalusite/bauxite-derived phases",
        "chemical_nature": "amphoteric",
        "electrical_insulation_note": "Generally good electrical insulator at low-to-moderate temperatures; high-temperature resistivity depends on alkali/iron impurities (not measured in catalog).",
        "compatible_slags": {"acidic", "neutral", "none"},
        "caution_slags": {"basic", "alkali_fluoride"},
        "incompatible_slags": set(),
        "furnace_affinities": {
            "General Industrial Furnace",
            "Rotary Cement Kiln",
            "Aluminum Holding / Melting Furnace",
            "Waste Incinerator / CFB Boiler",
            "Steel Ladle / BOF / EAF",
            "Heat Treatment / Ceramic Kiln",
        },
        "chemical_notes": "Versatile amphoteric oxide; higher Al2O3 grades resist neutral and mildly basic slags better than fireclay, though alkali penetration can cause expansive nepheline/β-alumina formation.",
    },
    "corundum": {
        "display_name": "Corundum / Tabular & Fused Alumina (>95% Al2O3)",
        "crystal_structure": "α-Al2O3 (corundum, trigonal/hexagonal-rhombohedral); spinel (MgAl2O4, cubic) in alumina-spinel grades",
        "chemical_nature": "amphoteric",
        "electrical_insulation_note": "Strong electrical insulator even at elevated temperatures (>1000 °C for high-purity α-Al2O3), though no catalog resistivity value is stored.",
        "compatible_slags": {"acidic", "neutral", "none"},
        "caution_slags": {"basic", "alkali_fluoride"},
        "incompatible_slags": set(),
        "furnace_affinities": {
            "Steel Ladle / BOF / EAF",
            "Aluminum Holding / Melting Furnace",
            "Heat Treatment / Ceramic Kiln",
            "Waste Incinerator / CFB Boiler",
            "General Industrial Furnace",
        },
        "chemical_notes": "High refractoriness, abrasion resistance, and slag resistance; alumina-spinel grades improve basic slag penetration resistance, while chrome-bearing grades carry Cr(VI) disposal concerns.",
    },
    "silicon-carbide": {
        "display_name": "Silicon Carbide (SiC)",
        "crystal_structure": "α-SiC (hexagonal/rhombohedral polytypes such as 6H) and/or β-SiC (cubic zinc-blende) with oxide/nitride/clay bond",
        "chemical_nature": "non-oxide",
        "electrical_insulation_note": "Semiconducting / electrically conductive depending on bonding phase and temperature — NOT recommended as a primary electrical insulator.",
        "compatible_slags": {"acidic", "neutral", "none", "alkali_fluoride"},
        "caution_slags": {"basic"},
        "incompatible_slags": set(),
        "furnace_affinities": {
            "Blast Furnace / Ironmaking",
            "Waste Incinerator / CFB Boiler",
            "Aluminum Holding / Melting Furnace",
            "Heat Treatment / Ceramic Kiln",
            "General Industrial Furnace",
        },
        "chemical_notes": "Outstanding thermal conductivity and thermal shock resistance; forms protective SiO2 passive layer in air up to moderate temperatures, but oxidizes rapidly in high-temperature oxidising/steam or basic slag/alkali environments above air_limit_c.",
    },
    "magnesia": {
        "display_name": "Magnesia / Doloma / Magnesia-Spinel (Basic)",
        "crystal_structure": "Periclase (MgO, cubic NaCl-type); spinel (MgAl2O4, cubic) or forsterite (Mg2SiO4, orthorhombic)",
        "chemical_nature": "basic",
        "electrical_insulation_note": "Pure MgO is a good electrical insulator, though hydrated or silicate-bonded grades vary (no catalog resistivity value).",
        "compatible_slags": {"basic", "neutral", "none"},
        "caution_slags": {"alkali_fluoride"},
        "incompatible_slags": {"acidic"},
        "furnace_affinities": {"Steel Ladle / BOF / EAF", "Rotary Cement Kiln", "Glass Melting Tank"},
        "chemical_notes": "Strong resistance to basic CaO/FeO-rich slags; severely attacked by acidic SiO2 slags and prone to hydration in moist environments and poor thermal shock resistance unless spinel-modified.",
    },
    "magnesia-carbon": {
        "display_name": "Magnesia-Carbon (MgO-C)",
        "crystal_structure": "Periclase (MgO, cubic) + flake graphite (hexagonal layered sp2 carbon) + metal antioxidant phases",
        "chemical_nature": "basic-composite",
        "electrical_insulation_note": "Electrically conductive due to continuous graphite network — unsuitable where electrical insulation is required.",
        "compatible_slags": {"basic", "neutral", "none"},
        "caution_slags": {"alkali_fluoride"},
        "incompatible_slags": {"acidic"},
        "furnace_affinities": {"Steel Ladle / BOF / EAF", "Blast Furnace / Ironmaking"},
        "chemical_notes": "Non-wetting graphite provides exceptional basic slag resistance and thermal shock resilience, but requires reducing/inert service or low O2 above air_limit_c (~1200 °C) to avoid carbon burnout.",
    },
    "chrome-bearing": {
        "display_name": "Magnesia-Chrome / Chrome-Bearing",
        "crystal_structure": "Chrome spinel ((Mg,Fe)(Cr,Al)2O4, cubic) + periclase (MgO, cubic) or corundum solid solution",
        "chemical_nature": "basic-neutral",
        "electrical_insulation_note": "Semiconducting transition-metal oxide behavior at elevated temperatures; no catalog resistivity data.",
        "compatible_slags": {"basic", "neutral", "none"},
        "caution_slags": {"acidic", "alkali_fluoride"},
        "incompatible_slags": set(),
        "furnace_affinities": {"Rotary Cement Kiln", "Steel Ladle / BOF / EAF", "Glass Melting Tank"},
        "chemical_notes": "High resistance to corrosive basic/neutral slags, but oxidising + alkali conditions risk toxic hexavalent chromium (Cr(VI)) formation and regulatory disposal constraints.",
    },
    "zirconia-bearing": {
        "display_name": "Zirconia / Zircon / AZS",
        "crystal_structure": "ZrO2 polymorphs (monoclinic baddeleyite, tetragonal, or CaO/MgO/Y2O3-stabilised cubic fluorite); zircon (ZrSiO4, tetragonal)",
        "chemical_nature": "neutral-acidic",
        "electrical_insulation_note": "Zircon (ZrSiO4) is insulating; stabilised ZrO2 becomes an oxygen-ion conductor above ~600–800 °C — unsuitable as a high-temperature electrical insulator.",
        "compatible_slags": {"acidic", "neutral", "none"},
        "caution_slags": {"basic", "alkali_fluoride"},
        "incompatible_slags": set(),
        "furnace_affinities": {"Glass Melting Tank", "Steel Ladle / BOF / EAF", "Heat Treatment / Ceramic Kiln"},
        "chemical_notes": "Very high refractoriness and glass-melt corrosion resistance (AZS); unstabilised/partially stabilised ZrO2 suffers monoclinic-tetragonal volume-change cracking if cycled through ~1000–1170 °C.",
    },
    "carbon-graphite": {
        "display_name": "Carbon & Graphite",
        "crystal_structure": "Hexagonal graphite (sp2 layered) or turbostratic amorphous baked carbon",
        "chemical_nature": "non-oxide",
        "electrical_insulation_note": "Highly electrically conductive — unsuitable where electrical insulation is required.",
        "compatible_slags": {"acidic", "basic", "neutral", "alkali_fluoride", "none"},
        "caution_slags": set(),
        "incompatible_slags": set(),
        "furnace_affinities": {"Blast Furnace / Ironmaking", "General Industrial Furnace"},
        "chemical_notes": "Not wetted by most slags and immune to thermal shock, but oxidizes rapidly in air/oxidising gas above ~500–600 °C (air_limit_c); strictly requires reducing or inert atmosphere.",
    },
    "insulating": {
        "display_name": "Insulating Firebrick / Castable / Ceramic Fiber",
        "crystal_structure": "Porous mullite/aluminosilicate or amorphous/crystalline ceramic fibers & calcium silicate hydrates",
        "chemical_nature": "insulating",
        "electrical_insulation_note": "Typically high electrical resistivity in dry conditions (no catalog resistivity value).",
        "compatible_slags": {"none"},
        "caution_slags": {"acidic"},
        "incompatible_slags": {"basic", "alkali_fluoride"},
        "furnace_affinities": {"Heat Treatment / Ceramic Kiln", "General Industrial Furnace"},
        "chemical_notes": "Designed for low thermal conductivity and backup/clean-gas lining; high porosity (>65%) makes it vulnerable to slag infiltration, mechanical abrasion, and alkali vapor attack.",
    },
}

PROPERTY_LABELS = {
    "al2o3_pct": "Al2O3 (%)",
    "sio2_pct": "SiO2 (%)",
    "mgo_pct": "MgO (%)",
    "cr2o3_pct": "Cr2O3 (%)",
    "c_free_pct": "Free Carbon (%)",
    "max_service_c": "Max Service Temp (°C)",
    "max_service_atmosphere": "Rated Atmosphere",
    "air_limit_c": "Air Oxidation Limit (°C)",
    "k_1000_w_mk": "Thermal Conductivity (W/m·K)",
    "k_ref_c": "k Reference Temp (°C)",
    "k_method": "k Test Method",
    "bulk_density_g_cm3": "Bulk Density (g/cm³)",
    "open_porosity_pct": "Open Porosity (%)",
    "ccs_mpa": "CCS — Cold Crushing Strength (MPa)",
    "hmor_mpa": "Hot Modulus of Rupture (MPa)",
    "rul_t05_c": "Refractoriness Under Load T0.5 (°C)",
    "thermal_shock_cycles": "Thermal Shock Cycles",
    "shock_protocol": "Thermal Shock Protocol",
    "slag_index": "Catalog Slag Index",
}

TESTING_RECOMMENDATIONS = {
    "k_1000_w_mk": "Measure thermal conductivity via hot-wire (ISO 8894) or calorimeter panel at target operating temperature.",
    "bulk_density_g_cm3": "Verify bulk density and apparent porosity per ASTM C20 / ISO 5017.",
    "ccs_mpa": "Conduct cold crushing strength (CCS) testing per ASTM C133 / ISO 10059.",
    "hmor_mpa": "Conduct hot modulus of rupture (HMOR) testing per ASTM C583 at operating temperature.",
    "rul_t05_c": "Determine refractoriness under load (RUL T0.5) per ISO 1893 to confirm creep resistance.",
    "thermal_shock_cycles": "Run water-quench or prism thermal-spalling cycles per ASTM C1171 / DIN 51068.",
    "electrical_insulation": "Measure high-temperature DC volume resistivity and dielectric breakdown strength (no catalog electrical data exists).",
    "slag_corrosion": "Perform rotary slag or static crucible corrosion test using actual furnace slag chemistry before lining selection.",
}


def get_family_knowledge(family: str) -> dict[str, Any]:
    return FAMILY_KNOWLEDGE.get(
        family,
        {
            "display_name": family,
            "crystal_structure": "Crystal structure data not specified in catalog.",
            "chemical_nature": "unknown",
            "electrical_insulation_note": "No electrical resistivity data in catalog.",
            "compatible_slags": {"none"},
            "caution_slags": set(),
            "incompatible_slags": set(),
            "furnace_affinities": set(),
            "chemical_notes": "Verify chemical compatibility with vendor datasheet.",
        },
    )


def format_source_register(source_ids_raw: Any) -> list[dict[str, str]]:
    if source_ids_raw is None or pd.isna(source_ids_raw):
        return []
    ids = [part.strip() for part in str(source_ids_raw).split(";") if part.strip()]
    return [
        {
            "source_id": sid,
            "status": "Catalog reference ID (full bibliographic source register pending verification)",
        }
        for sid in ids
    ]


def audit_missing_properties(row: pd.Series, require_electrical_insulation: bool = False) -> dict[str, Any]:
    """Identify missing catalog properties and recommend targeted laboratory tests."""
    check_cols = [
        "max_service_c",
        "max_service_atmosphere",
        "k_1000_w_mk",
        "bulk_density_g_cm3",
        "open_porosity_pct",
        "ccs_mpa",
        "hmor_mpa",
        "rul_t05_c",
        "thermal_shock_cycles",
        "slag_index",
    ]
    missing = [col for col in check_cols if pd.isna(row.get(col))]
    completeness_pct = round(100 * (len(check_cols) - len(missing)) / len(check_cols))

    recommendations = []
    for col in missing:
        if col in TESTING_RECOMMENDATIONS:
            recommendations.append(TESTING_RECOMMENDATIONS[col])
    if require_electrical_insulation:
        recommendations.append(TESTING_RECOMMENDATIONS["electrical_insulation"])
    recommendations.append(TESTING_RECOMMENDATIONS["slag_corrosion"])

    return {
        "missing_fields": missing,
        "missing_labels": [PROPERTY_LABELS.get(col, col) for col in missing],
        "completeness_pct": completeness_pct,
        "further_testing": recommendations,
    }


def enrich_materials_with_agent(
    materials_data: list[dict[str, Any]],
    requirements_summary: str,
    use_llm_agent: bool = False,
) -> dict[str, Any]:
    """Enrich selected materials from the internal DB and optionally an external LLM agent."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")

    if not use_llm_agent:
        return {
            "mode": "internal_db",
            "note": "Enriched from RefracIQ internal engineering knowledge base and catalog records.",
            "llm_insights": {},
        }

    if not gemini_key and not groq_key and not openai_key:
        return {
            "mode": "internal_db_fallback",
            "note": (
                "External LLM agent requested, but none of GEMINI_API_KEY, GROQ_API_KEY, or OPENAI_API_KEY "
                "is configured. Using internal engineering knowledge base without fabricated claims."
            ),
            "llm_insights": {},
        }

    material_briefs = []
    for item in materials_data:
        material_briefs.append(
            f"- {item['id']} ({item['name']}, family={item['family']}): "
            f"max_service={item.get('max_service_c')}°C, atm={item.get('max_service_atmosphere')}, "
            f"density={item.get('bulk_density_g_cm3')} g/cm³, porosity={item.get('open_porosity_pct')}%, "
            f"k={item.get('k_1000_w_mk')} W/mK, CCS={item.get('ccs_mpa')} MPa, "
            f"HMOR={item.get('hmor_mpa')} MPa, shock_cycles={item.get('thermal_shock_cycles')}, "
            f"missing={item.get('missing_labels', [])}"
        )

    prompt = (
        "You are a senior refractory materials engineer. Compare these candidate refractories for the "
        f"stated operating profile: {requirements_summary}.\n"
        "Catalog facts:\n" + "\n".join(material_briefs) + "\n\n"
        "For each material ID, provide concise, factual engineering notes covering: "
        "(1) key microstructural/phase stability considerations, (2) failure-mode watchouts, and "
        "(3) what lab verification is needed for missing data. Do NOT invent numeric datasheet values. "
        "Keep the answer under 250 words."
    )

    try:
        with httpx.Client(timeout=18.0) as client:
            if gemini_key:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"gemini-2.5-flash:generateContent?key={gemini_key}"
                )
                resp = client.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                )
                resp.raise_for_status()
                body = resp.json()
                text = (
                    body.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                if text:
                    return {
                        "mode": "llm_agent_gemini",
                        "note": "Supplementary engineering commentary generated by Gemini agent (verify against vendor datasheets).",
                        "llm_summary": text,
                    }
            elif groq_key:
                resp = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq_key}"},
                    json={
                        "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.2,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                text = body["choices"][0]["message"]["content"].strip()
                if text:
                    return {
                        "mode": "llm_agent_groq",
                        "note": "Supplementary engineering commentary generated by Groq agent (verify against vendor datasheets).",
                        "llm_summary": text,
                    }
            elif openai_key:
                resp = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.2,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                text = body["choices"][0]["message"]["content"].strip()
                if text:
                    return {
                        "mode": "llm_agent_openai",
                        "note": "Supplementary engineering commentary generated by OpenAI agent (verify against vendor datasheets).",
                        "llm_summary": text,
                    }
    except Exception as exc:
        return {
            "mode": "internal_db_fallback",
            "note": f"LLM agent call failed ({exc}); fell back to internal engineering knowledge base.",
            "llm_insights": {},
        }

    return {
        "mode": "internal_db_fallback",
        "note": "LLM agent returned no text; using internal engineering knowledge base.",
        "llm_insights": {},
    }
