"""Progression: stages, clue/fact authorization, NPC knowledge and evidence reactions."""

from .authorization import (
    AuthorizationService,
    FactAuthorization,
    PreparedDialogueTurn,
)
from .evidence_reactions import EvidenceReaction, ResolvedReaction, reaction_marker
from .knowledge import NpcKnowledge, load_npc_knowledge
from .progression_manager import ProgressionManager, ProgressionResult
from .progression_rules import (
    ProgressionRules,
    StageRule,
    current_stage,
    load_progression_rules,
    stage_marker,
    unlocked_stage_ids,
)

__all__ = [
    "AuthorizationService",
    "FactAuthorization",
    "PreparedDialogueTurn",
    "EvidenceReaction",
    "ResolvedReaction",
    "reaction_marker",
    "NpcKnowledge",
    "load_npc_knowledge",
    "ProgressionManager",
    "ProgressionResult",
    "ProgressionRules",
    "StageRule",
    "current_stage",
    "load_progression_rules",
    "stage_marker",
    "unlocked_stage_ids",
]
