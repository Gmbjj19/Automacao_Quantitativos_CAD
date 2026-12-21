"""Multimodal AI Assistant Interface (Stage 05 Contract).

Strict Engineering Governance:
- AI assists with OCR, visual element classification, title block reading and discrepancy detection.
- AI NEVER invents missing dimensions or bypasses the deterministic Math Engine.
- Any uncertain output MUST carry validation_status='PENDING_VALIDATION'.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class AIAssistSuggestion:
    element_ref: str
    suggested_type: str | None
    suggested_tag: str | None
    extracted_text: str | None
    confidence: float
    rationale: str
    requires_human_validation: bool = True


class MultimodalAIAssistant(Protocol):
    """Contract implemented by future Stage 05 Vision/OCR providers."""

    def classify_ambiguous_region(
        self,
        image_bytes: bytes,
        context_metadata: dict[str, Any],
    ) -> AIAssistSuggestion:
        ...

    def extract_technical_annotations_ocr(
        self,
        image_bytes: bytes,
        region_hint: str | None = None,
    ) -> list[dict[str, Any]]:
        ...


def assert_no_fabricated_dimensions(suggestion: dict[str, Any]) -> None:
    """Guardrail ensuring AI payloads cannot inject unverified numeric dimensions into math calculations."""
    forbidden = {"concrete_volume_m3", "formwork_area_m2", "steel_weight_kg"}
    overlap = forbidden.intersection(suggestion.keys())
    if overlap:
        raise ValueError(
            f"AI governance violation: AI layer cannot directly supply calculated quantities ({sorted(overlap)})."
        )
