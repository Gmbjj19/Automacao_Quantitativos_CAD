"""Multi-CAD Profile Auto-Detection & Organization Custom Layer Mapping Engine (Sprint E3).

Automatically identifies CAD software signatures across major Brazilian & international
structural engineering platforms:
- TQS (numeric layers 1..66 with leading-zero normalization)
- AltoQi Eberick (PILARES, NOMEPIL, VIGAS, NOMEVIG, LAJES, SAPATAS, BLOCOS, ESTACAS, CARGAS)
- CYPECAD (PILARES, VIGAS, FORJADOS, ZAPATAS, ENCEPADOS, CIMENTACION, DESPIECE, MUROS)
- Revit / BIM / AIA CAD (S-COLS, S-BEAM, S-SLAB, S-FNDN, S-WALL, A-STR-*)
- Custom Organization Templates (`criteria["cad_layer_mapping"]`) with highest override priority.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any


PROFILE_TQS = "TQS_NUMERIC"
PROFILE_EBERICK = "EBERICK_ALTOQI"
PROFILE_CYPECAD = "CYPECAD"
PROFILE_REVIT = "REVIT_BIM_CAD"
PROFILE_GENERIC = "NAMED_LAYERS"


_EBERICK_SIGNATURES = (
    "NOMEPIL", "NOMEVIG", "NOMELAJ", "EBERICK", "SECAOPIL", "SECAOVIG", "CONTPIL", "CONTVIG",
    "PILARES", "SAPATAS", "BLOCOS", "ESTACAS", "CARGAS", "ARMADURA", "FERRO",
)
_CYPE_SIGNATURES = (
    "FORJADO", "ZAPATA", "ENCEPADO", "CIMENTACION", "DESPIECE", "PORTICO", "ARMADO", "CYPE",
)
_REVIT_SIGNATURES = (
    "S-COLS", "S-BEAM", "S-SLAB", "S-FNDN", "S-WALL", "S-GRID", "A-STR", "S_COLS", "S_BEAM",
)

_PILLAR_HINTS = (
    "PILAR", "PILARES", "EST-PIL", "ESTR-PIL", "S-COL", "COLUNA", "COLUMN", "COLS", "P_CONC", "PIL_", "CONTPIL",
)
_BEAM_HINTS = (
    "VIGA", "VIGAS", "EST-VIG", "ESTR-VIG", "S-BEAM", "BEAM", "V_CONC", "VIG_", "CONTVIG", "PORTICO",
)
_SLAB_HINTS = (
    "LAJE", "LAJES", "EST-LAJ", "ESTR-LAJ", "S-SLAB", "SLAB", "RAMPA", "RAMP", "LAJ_", "FORJADO",
)
_SLAB_BORDER_HINTS = (
    "BORDA", "CONTORNO", "DEGRAU", "REBAIXO", "JUNTA", "EST-LAJ", "NIVEL",
)
_OPENING_HINTS = (
    "FURO", "ABERTURA", "VAZIO", "SHAFT", "OPENING", "VOID", "HUECO",
)
_FOUNDATION_HINTS = (
    "FUND", "BLOCO", "BLOCOS", "SAPATA", "SAPATAS", "ESTACA", "ESTACAS", "TUBUL",
    "S-FNDN", "FNDN", "FOUND", "FOOTING", "PILE", "ZAPATA", "ENCEPADO", "CIMENT", "BALDRAME",
)
_REBAR_HINTS = (
    "ACO", "AÇO", "ARMAD", "FERRAG", "FERRO", "REBAR", "STEEL", "TABELA_ACO", "QUADRO_ACO",
    "RESUMO_ACO", "DESPIECE", "POSICOES", "BARRAS",
)

TQS_PILLAR_LAYERS = {"2", "3", "4"}
TQS_BEAM_LAYERS = {"1"}
TQS_SLAB_BORDER_LAYERS = {"18", "19"}
TQS_SLAB_POLY_LAYERS = {"64", "66"}
TQS_OPENING_LAYERS = {"40"}
TQS_FOUNDATION_LAYERS = {"5", "6", "20", "21", "22"}
TQS_REBAR_LAYERS = {"14", "15", "16", "17", "25", "26", "50", "51", "52"}


def normalize_layer_key(name: str, is_tqs: bool = False) -> str:
    s = (name or "0").strip()
    if is_tqs and s.isdigit():
        return str(int(s))
    return s


def _clean_custom_set(values: Any) -> set[str]:
    if not values:
        return set()
    if isinstance(values, str):
        items = [v.strip() for v in re.split(r"[,;\n]+", values) if v.strip()]
    elif isinstance(values, (list, tuple, set)):
        items = [str(v).strip() for v in values if str(v).strip()]
    else:
        return set()
    return {it.upper() for it in items}


@dataclass
class CadProfileMatch:
    profile_name: str  # TQS_NUMERIC | EBERICK_ALTOQI | CYPECAD | REVIT_BIM_CAD | NAMED_LAYERS
    is_tqs: bool
    confidence: float
    matched_signatures: list[str] = field(default_factory=list)
    custom_mapping_active: bool = False
    pillar_custom: set[str] = field(default_factory=set)
    beam_custom: set[str] = field(default_factory=set)
    slab_custom: set[str] = field(default_factory=set)
    slab_border_custom: set[str] = field(default_factory=set)
    opening_custom: set[str] = field(default_factory=set)
    foundation_custom: set[str] = field(default_factory=set)
    rebar_custom: set[str] = field(default_factory=set)

    def _matches_custom(self, layer: str, custom_set: set[str]) -> bool:
        if not custom_set:
            return False
        u = (layer or "").strip().upper()
        if u in custom_set:
            return True
        if self.is_tqs and u.isdigit() and str(int(u)) in custom_set:
            return True
        return False

    def is_pillar_layer(self, layer: str) -> bool:
        if self._matches_custom(layer, self.pillar_custom):
            return True
        if self.is_tqs and normalize_layer_key(layer, True) in TQS_PILLAR_LAYERS:
            return True
        u = (layer or "").upper()
        return any(h in u for h in _PILLAR_HINTS)

    def is_beam_layer(self, layer: str) -> bool:
        if self._matches_custom(layer, self.beam_custom):
            return True
        if self.is_tqs and normalize_layer_key(layer, True) in TQS_BEAM_LAYERS:
            return True
        u = (layer or "").upper()
        return any(h in u for h in _BEAM_HINTS)

    def is_slab_layer(self, layer: str) -> bool:
        if self._matches_custom(layer, self.slab_custom):
            return True
        if self.is_tqs and normalize_layer_key(layer, True) in TQS_SLAB_POLY_LAYERS:
            return True
        u = (layer or "").upper()
        return any(h in u for h in _SLAB_HINTS)

    def is_slab_border_layer(self, layer: str) -> bool:
        if self._matches_custom(layer, self.slab_border_custom):
            return True
        if self.is_tqs and normalize_layer_key(layer, True) in TQS_SLAB_BORDER_LAYERS:
            return True
        u = (layer or "").upper()
        return any(h in u for h in _SLAB_BORDER_HINTS)

    def is_opening_layer(self, layer: str) -> bool:
        if self._matches_custom(layer, self.opening_custom):
            return True
        if self.is_tqs and normalize_layer_key(layer, True) in TQS_OPENING_LAYERS:
            return True
        u = (layer or "").upper()
        return any(h in u for h in _OPENING_HINTS)

    def is_foundation_layer(self, layer: str) -> bool:
        if self._matches_custom(layer, self.foundation_custom):
            return True
        u = (layer or "").upper()
        if any(h in u for h in _FOUNDATION_HINTS):
            return True
        # Note: in TQS numeric drawings, Layers 5/6/20/21 are only treated as foundation when named OR explicitly tagged
        return False

    def is_rebar_layer(self, layer: str) -> bool:
        if self._matches_custom(layer, self.rebar_custom):
            return True
        if self.is_tqs and normalize_layer_key(layer, True) in TQS_REBAR_LAYERS:
            return True
        u = (layer or "").upper()
        return any(h in u for h in _REBAR_HINTS)


def detect_cad_profile(
    layers: set[str],
    *,
    is_tqs_detected: bool,
    custom_layer_mapping: dict[str, Any] | None = None,
) -> CadProfileMatch:
    """Detect CAD authoring software profile and overlay company custom layer mapping."""
    mapping = custom_layer_mapping or {}
    p_cust = _clean_custom_set(mapping.get("pillar_layers"))
    b_cust = _clean_custom_set(mapping.get("beam_layers"))
    s_cust = _clean_custom_set(mapping.get("slab_layers"))
    sb_cust = _clean_custom_set(mapping.get("slab_border_layers"))
    o_cust = _clean_custom_set(mapping.get("opening_layers"))
    f_cust = _clean_custom_set(mapping.get("foundation_layers"))
    r_cust = _clean_custom_set(mapping.get("rebar_layers"))
    has_custom = any((p_cust, b_cust, s_cust, sb_cust, o_cust, f_cust, r_cust))

    upper_layers = {(ly or "").upper() for ly in layers}

    if is_tqs_detected:
        return CadProfileMatch(
            profile_name=PROFILE_TQS,
            is_tqs=True,
            confidence=0.98,
            matched_signatures=["TQS_NUMERIC_LAYERS_1_2_3_4_9"],
            custom_mapping_active=has_custom,
            pillar_custom=p_cust,
            beam_custom=b_cust,
            slab_custom=s_cust,
            slab_border_custom=sb_cust,
            opening_custom=o_cust,
            foundation_custom=f_cust,
            rebar_custom=r_cust,
        )

    cype_hits = [sig for sig in _CYPE_SIGNATURES if any(sig in ly for ly in upper_layers)]
    eberick_hits = [sig for sig in _EBERICK_SIGNATURES if any(sig in ly for ly in upper_layers)]
    revit_hits = [sig for sig in _REVIT_SIGNATURES if any(sig in ly for ly in upper_layers)]

    if len(cype_hits) >= 1 and any(k in cype_hits for k in ("FORJADO", "ZAPATA", "ENCEPADO", "CIMENTACION", "DESPIECE", "CYPE")):
        profile = PROFILE_CYPECAD
        conf = min(0.96, 0.78 + 0.06 * len(cype_hits))
        sigs = cype_hits
    elif len(revit_hits) >= 1:
        profile = PROFILE_REVIT
        conf = min(0.96, 0.78 + 0.06 * len(revit_hits))
        sigs = revit_hits
    elif len(eberick_hits) >= 2 or any(k in eberick_hits for k in ("NOMEPIL", "NOMEVIG", "NOMELAJ", "EBERICK", "CONTPIL", "CONTVIG")):
        profile = PROFILE_EBERICK
        conf = min(0.95, 0.75 + 0.05 * len(eberick_hits))
        sigs = eberick_hits
    else:
        profile = PROFILE_GENERIC
        conf = 0.85 if has_custom else 0.75
        sigs = sorted(upper_layers)[:5]

    return CadProfileMatch(
        profile_name=profile,
        is_tqs=False,
        confidence=round(conf, 2),
        matched_signatures=sigs[:8],
        custom_mapping_active=has_custom,
        pillar_custom=p_cust,
        beam_custom=b_cust,
        slab_custom=s_cust,
        slab_border_custom=sb_cust,
        opening_custom=o_cust,
        foundation_custom=f_cust,
        rebar_custom=r_cust,
    )
