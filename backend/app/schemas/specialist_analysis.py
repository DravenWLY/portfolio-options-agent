"""Closed reader vocabulary for specialist-analysis availability."""

from dataclasses import dataclass
from typing import Literal


SpecialistAnalysisState = Literal["pending", "available", "limited", "unavailable"]
SpecialistAnalysisNotice = Literal[
    "Some specialist analysis was not included.",
    "Specialist analysis was limited by the available evidence.",
    "Specialist analysis unavailable.",
    "Specialist analysis did not complete.",
    "Specialist analysis could not start.",
]
DeterministicEvidenceLabel = Literal["Deterministic evidence only"]


@dataclass(frozen=True)
class SpecialistAnalysisProjection:
    """The only specialist truth allowed across backend reader boundaries."""

    state: SpecialistAnalysisState | None
    notice: SpecialistAnalysisNotice | None
    deterministic_evidence_label: DeterministicEvidenceLabel | None
