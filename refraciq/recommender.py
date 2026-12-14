"""Hybrid ML (Random Forest) + domain-constraint refractory recommendation engine."""

from __future__ import annotations

from functools import lru_cache
from typing import Any
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from refraciq.catalog import serialize_material
from refraciq.knowledge import get_family_knowledge
from refraciq.screening import (
    THERMAL_CYCLING_MIN_CYCLES,
    Requirements,
    assess_risks,
    screen_material,
)


FEATURE_COLUMNS = [
    "max_service_c",
    "bulk_density_g_cm3",
    "open_porosity_pct",
    "ccs_mpa",
    "hmor_mpa",
    "rul_t05_c",
    "thermal_shock_cycles",
    "slag_index",
    "k_1000_w_mk",
    "atm_oxidising",
    "atm_reducing",
    "atm_inert",
]


def _encode_atmosphere_flags(series: pd.Series) -> pd.DataFrame:
    lowered = series.fillna("").astype(str).str.strip().str.lower()
    return pd.DataFrame(
        {
            "atm_oxidising": (lowered == "oxidising").astype(float),
            "atm_reducing": (lowered == "reducing").astype(float),
            "atm_inert": (lowered == "inert").astype(float),
        },
        index=series.index,
    )


def _build_training_matrix(materials: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    atm_flags = _encode_atmosphere_flags(materials["max_service_atmosphere"])
    numeric_cols = [c for c in FEATURE_COLUMNS if not c.startswith("atm_")]
    X = pd.concat([materials[numeric_cols].copy(), atm_flags], axis=1)[FEATURE_COLUMNS]
    y = materials["family"].astype(str)
    return X, y


@lru_cache(maxsize=2)
def _train_family_classifier(catalog_signature: int, data_json_hash: int) -> tuple[Pipeline, list[str], dict[str, float]]:
    # Unused args form cache key; actual training uses fresh load via caller or cached wrapper below.
    raise NotImplementedError


class RefractoryRecommender:
    """Combines a scikit-learn RandomForest family classifier with engineering constraints."""

    def __init__(self, materials: pd.DataFrame):
        self.materials = materials.copy()
        X, y = _build_training_matrix(self.materials)
        self.feature_medians = X.median(numeric_only=True).to_dict()
        self.pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                (
                    "clf",
                    RandomForestClassifier(
                        n_estimators=220,
                        max_depth=8,
                        random_state=42,
                        class_weight="balanced",
                    ),
                ),
            ]
        )
        self.pipeline.fit(X, y)
        self.classes_: list[str] = list(self.pipeline.named_steps["clf"].classes_)

    def _build_target_query(self, req: Requirements) -> pd.DataFrame:
        atm = req.atmosphere.strip().lower()
        target_cycles = float(
            req.min_thermal_shock_cycles
            if req.min_thermal_shock_cycles is not None
            else THERMAL_CYCLING_MIN_CYCLES.get(req.thermal_cycling.lower(), 15)
        )
        target_slag = (
            float(req.max_slag_index)
            if req.max_slag_index is not None
            else (1.0 if req.slag_chemistry == "none" else 4.0)
        )
        target_density = (
            float(req.max_density_g_cm3)
            if req.max_density_g_cm3 is not None
            else float(self.feature_medians["bulk_density_g_cm3"])
        )
        target_ccs = (
            float(req.min_ccs_mpa)
            if req.min_ccs_mpa is not None
            else (10.0 if target_density < 1.5 else float(self.feature_medians["ccs_mpa"]))
        )
        # Estimate target thermal conductivity from furnace / insulation intent
        if "insulat" in req.furnace_type.lower() or target_density < 1.4:
            target_k = 0.6
            target_porosity = 65.0
        elif req.thermal_cycling.lower() == "severe":
            target_k = 8.0
            target_porosity = float(self.feature_medians["open_porosity_pct"])
        else:
            target_k = float(self.feature_medians["k_1000_w_mk"])
            target_porosity = float(self.feature_medians["open_porosity_pct"])

        row = {
            "max_service_c": req.temperature_c + 120.0,
            "bulk_density_g_cm3": target_density,
            "open_porosity_pct": target_porosity,
            "ccs_mpa": target_ccs,
            "hmor_mpa": float(self.feature_medians["hmor_mpa"]),
            "rul_t05_c": req.temperature_c + 60.0,
            "thermal_shock_cycles": target_cycles,
            "slag_index": target_slag,
            "k_1000_w_mk": target_k,
            "atm_oxidising": 1.0 if atm == "oxidising" else 0.0,
            "atm_reducing": 1.0 if atm == "reducing" else 0.0,
            "atm_inert": 1.0 if atm == "inert" else 0.0,
        }
        return pd.DataFrame([row], columns=FEATURE_COLUMNS)

    def _compute_material_score(
        self,
        row: pd.Series,
        req: Requirements,
        family_probs: dict[str, float],
    ) -> dict[str, Any]:
        screening = screen_material(row, req)
        risks = assess_risks(row, req)
        family = str(row["family"])
        knowledge = get_family_knowledge(family)
        ml_prob = family_probs.get(family, 0.0)

        checks = screening["checks"]
        failed_checks = [k for k, (status, _) in checks.items() if status == "Does not meet"]
        unknown_checks = [k for k, (status, _) in checks.items() if status == "Insufficient data"]

        # Base suitability from screening pass ratio + ML family fit
        base_score = 0.50 * screening["score"] + 30.0 * ml_prob

        # Engineering margin bonuses
        max_c = row.get("max_service_c")
        if not pd.isna(max_c) and float(max_c) >= req.temperature_c:
            margin = min(300.0, float(max_c) - req.temperature_c)
            base_score += 10.0 * (margin / 300.0)

        # Furnace affinity bonus
        if req.furnace_type in knowledge["furnace_affinities"]:
            base_score += 10.0

        # Slag compatibility adjustment
        slag = req.slag_chemistry.strip().lower()
        if slag in knowledge["compatible_slags"]:
            base_score += 8.0
        elif slag in knowledge["caution_slags"]:
            base_score -= 6.0
        elif slag in knowledge["incompatible_slags"]:
            base_score -= 28.0

        # Hard constraint penalties for clear engineering mismatches
        if "Operating temperature" in failed_checks:
            base_score -= 35.0
        if "Atmosphere" in failed_checks:
            base_score -= 30.0
        if failed_checks:
            base_score -= 8.0 * max(0, len(failed_checks) - 1)
        if unknown_checks:
            base_score -= 2.5 * len(unknown_checks)

        # Electrical insulation domain filter penalty if non-insulating family
        if req.require_electrical_insulation and family in {"carbon-graphite", "magnesia-carbon", "silicon-carbide"}:
            base_score -= 20.0

        suitability_score = int(round(max(0.0, min(99.0, base_score))))

        reasons = []
        if not pd.isna(max_c) and float(max_c) >= req.temperature_c:
            reasons.append(f"Max service {float(max_c):g} °C covers {req.temperature_c:g} °C (+{float(max_c) - req.temperature_c:g} °C margin)")
        if req.furnace_type in knowledge["furnace_affinities"]:
            reasons.append(f"Proven family affinity for {req.furnace_type}")
        if slag in knowledge["compatible_slags"]:
            reasons.append(f"Compatible with {slag} slag chemistry ({knowledge['chemical_nature']})")
        if not pd.isna(row.get("thermal_shock_cycles")):
            reasons.append(f"Rated for {float(row['thermal_shock_cycles']):g} thermal shock cycles")
        if ml_prob >= 0.08:
            reasons.append(f"ML classifier alignment: {round(ml_prob * 100)}% family feature match")

        concerns = []
        for k in failed_checks:
            concerns.append(f"{k}: {checks[k][1]}")
        if slag in knowledge["caution_slags"] or slag in knowledge["incompatible_slags"]:
            concerns.append(knowledge["chemical_notes"])
        if family == "chrome-bearing":
            concerns.append("Environmental caution: potential hexavalent chromium Cr(VI) formation/disposal risk.")
        if req.require_electrical_insulation:
            concerns.append(knowledge["electrical_insulation_note"])

        return {
            "material": serialize_material(row),
            "suitability_score": suitability_score,
            "ml_family_probability": round(float(ml_prob), 4),
            "overall_status": screening["overall"],
            "checks": {k: {"status": st, "detail": dt} for k, (st, dt) in checks.items()},
            "risks": risks,
            "reasons": reasons[:4],
            "chemical_concerns": list(dict.fromkeys(concerns))[:4],
            "crystal_structure": knowledge["crystal_structure"],
            "family_display_name": knowledge["display_name"],
        }

    def recommend(self, req: Requirements, top_materials: int = 4) -> dict[str, Any]:
        """Return Top 3 candidate refractory families and Top 3-4 specific materials."""
        query_df = self._build_target_query(req)
        probs_arr = self.pipeline.predict_proba(query_df)[0]
        family_probs = {cls: float(prob) for cls, prob in zip(self.classes_, probs_arr)}

        scored_materials = [
            self._compute_material_score(row, req, family_probs)
            for _, row in self.materials.iterrows()
        ]
        scored_materials.sort(
            key=lambda item: (
                0 if item["overall_status"] == "Meets all screened requirements" else (1 if item["overall_status"] == "Insufficient data" else 2),
                -item["suitability_score"],
            )
        )

        # Aggregate Top 3 Refractory Families (Pic 1 output)
        by_family: dict[str, list[dict[str, Any]]] = {}
        for item in scored_materials:
            fam = item["material"]["family"]
            by_family.setdefault(fam, []).append(item)

        top_families = []
        for fam, items in by_family.items():
            best = items[0]
            knowledge = get_family_knowledge(fam)
            avg_top2 = float(np.mean([i["suitability_score"] for i in items[:2]]))
            fam_score = int(round(0.7 * best["suitability_score"] + 0.3 * avg_top2))
            concerns = list(best["chemical_concerns"])
            if not concerns:
                concerns.append(knowledge["chemical_notes"])
            top_families.append(
                {
                    "family": fam,
                    "display_name": knowledge["display_name"],
                    "suitability_score": fam_score,
                    "ml_probability_pct": round(family_probs.get(fam, 0.0) * 100, 1),
                    "representative_material_id": best["material"]["id"],
                    "representative_material_name": best["material"]["name"],
                    "reasons": best["reasons"] or [knowledge["chemical_notes"]],
                    "chemical_compatibility_concerns": concerns[:3],
                    "crystal_structure": knowledge["crystal_structure"],
                }
            )

        top_families.sort(key=lambda f: f["suitability_score"], reverse=True)
        top_3_families = top_families[:3]

        # Select 3 to 4 diverse candidate materials for user comparison
        top_n = max(3, min(4, int(top_materials)))
        selected_candidates: list[dict[str, Any]] = []
        seen_families: set[str] = set()

        # Pass 1: best candidate from each top family (prioritize diversity)
        for item in scored_materials:
            fam = item["material"]["family"]
            if fam not in seen_families:
                selected_candidates.append(item)
                seen_families.add(fam)
            if len(selected_candidates) == top_n:
                break

        # Pass 2: fill remaining slots if needed
        if len(selected_candidates) < top_n:
            chosen_ids = {c["material"]["id"] for c in selected_candidates}
            for item in scored_materials:
                if item["material"]["id"] not in chosen_ids:
                    selected_candidates.append(item)
                if len(selected_candidates) == top_n:
                    break

        return {
            "model_info": {
                "approach": "RandomForestClassifier (220 trees, balanced) + deterministic engineering constraints",
                "training_catalog_size": int(len(self.materials)),
                "families_modeled": len(self.classes_),
            },
            "top_families": top_3_families,
            "recommended_materials": selected_candidates,
        }
