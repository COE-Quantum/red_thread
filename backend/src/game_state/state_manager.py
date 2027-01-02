from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from shared.contracts.suspect_state import SuspectState
from shared.contracts.dialogue import DialogueMessage
from shared.contracts.errors import (
    ContractValidationError,
    PermissionDeniedError,
    ResourceNotFoundError,
    StateConflictError,
)
from shared.contracts.game_state import GameState
from src.case_engine import CaseEngine
from src.progression import PreparedDialogueTurn, ProgressionManager, reaction_marker

from .state_repository import GameSession, InMemoryGameStateRepository
from shared.contracts.accusation import ResolutionDebrief

# How much past conversation the LLM gets. One turn = player message + suspect reply.
RECENT_TURNS = 5


@dataclass(frozen=True, slots=True)
class StateChange:
    """What a mutation returns. `changed` is False when nothing needed to happen."""

    state: GameState
    changed: bool
    newly_unlocked_stage_ids: tuple[str, ...] = ()


class GameStateManager:
    """Creates game sessions and moves them from one valid state to the next.

    IDs are checked with the Case Engine; stage, clue and fact rules come from the
    ProgressionManager. Every change is saved once and bumps the revision by one;
    a no-op or a failure does not touch the revision.
    """

    def __init__(
        self,
        engine: CaseEngine,
        repository: InMemoryGameStateRepository,
        progression: ProgressionManager,
    ) -> None:
        if progression.authorization.engine is not engine:
            raise ContractValidationError(
                "Progression manager was built on a different Case Engine.",
                code="PROGRESSION_ENGINE_MISMATCH",
            )
        self._engine = engine
        self._repository = repository
        self._progression = progression
        self._authorization = progression.authorization
        self._lock = threading.RLock()

    # ---------------------------------------------------------------- sessions

    def create_game_session(
        self, case_id: str | None = None, game_id: str | None = None
    ) -> GameState:
        """Start a new game (for the loaded case unless another case_id is given)."""
        case_id = self._engine.case_id if case_id is None else case_id
        if case_id != self._engine.case_id:
            raise ResourceNotFoundError(f"Unknown case: {case_id!r}.", code="CASE_NOT_FOUND")

        game_id = uuid.uuid4().hex if game_id is None else game_id
        try:
            state = self._progression.initial_state(game_id)
        except (TypeError, ValueError) as exc:
            raise ContractValidationError(
                "Game session could not be created.",
                details=(str(exc),),
                code="GAME_SESSION_INVALID",
            ) from exc

        with self._lock:
            self._repository.create(GameSession(state=state))
        return state

    def get_game_state(self, game_id: str) -> GameState:
        return self._repository.get(game_id).state

    # ---------------------------------------------------------------- accusation and resolution

    def resolve_game_session(
        self,
        game_id: str,
        resolution: ResolutionDebrief,
        status: str,
        expected_revision: int | None = None,
        accusation_attempts: int | None = None,
    ) -> StateChange:
        with self._lock:
            session = self._load(game_id, expected_revision)
            self._require_active(session.state)

            new_state = self._save(
                session,
                replace(session.state, status=status),
                resolution=resolution,
                accusation_attempts=accusation_attempts,
            )

            return StateChange(new_state, True)

    def get_resolution(self, game_id: str) -> ResolutionDebrief:
        resolution = self._repository.get(game_id).resolution

        if resolution is None:
            raise ResourceNotFoundError(
                "No resolution is available for this session.",
                code="RESOLUTION_NOT_FOUND",
            )

        return resolution
#------------------------------------------------------
    def delete_game_session(self, game_id: str) -> None:
        with self._lock:
            self._repository.delete(game_id)

# ---------------------------------------------------------------- dialogue

    def get_dialogue_history(self, game_id: str) -> tuple[DialogueMessage, ...]:
        """Every stored message of the game, oldest first."""
        return self._repository.get(game_id).dialogue_history

    def append_dialogue_message(
        self,
        game_id: str,
        message: DialogueMessage,
        expected_revision: int | None = None,
    ) -> StateChange:
        """Add a message. Sending the exact same message again is a no-op."""
        with self._lock:
            session = self._load(game_id, expected_revision)
            state = session.state
            self._require_active(state)

            if message.case_id != state.case_id:
                raise ContractValidationError(
                    "Message belongs to a different case.",
                    details=(f"message={message.case_id!r}, game={state.case_id!r}",),
                    code="DIALOGUE_MESSAGE_CASE_MISMATCH",
                )
            if message.speaker_type == "suspect":
                self._engine.get_suspect(message.speaker_id)  # type: ignore[arg-type]

            same_id = next(
                (m for m in session.dialogue_history if m.message_id == message.message_id), None
            )
            if same_id is not None:
                if same_id == message:
                    return StateChange(state, False)
                raise StateConflictError(
                    "A different message with this ID already exists.",
                    details=(message.message_id,),
                    code="DIALOGUE_MESSAGE_ID_CONFLICT",
                )

            last_sequence = max(
                (
                    m.sequence_number
                    for m in session.dialogue_history
                    if m.session_id == message.session_id
                ),
                default=None,
            )
            if last_sequence is not None and message.sequence_number <= last_sequence:
                raise StateConflictError(
                    "Message is out of order for its dialogue session.",
                    details=(f"sequence {message.sequence_number} after {last_sequence}",),
                    code="DIALOGUE_MESSAGE_OUT_OF_ORDER",
                )

            chats = state.dialogue_session_ids
            if message.session_id not in chats:
                chats += (message.session_id,)
            new_state = self._save(
                session,
                replace(state, dialogue_session_ids=chats),
                history=session.dialogue_history + (message,),
            )
            return StateChange(new_state, True)

    def prepare_dialogue_turn(
        self,
        game_id: str,
        *,
        request_id: str,
        suspect_id: str,
        player_message: str,
        dialogue_session_id: str,
        presented_clue_ids: tuple[str, ...] = (),
    ) -> PreparedDialogueTurn:
        """Build the authorized LLM request plus evidence reactions. Stores nothing.

        The LLM gets the last ``RECENT_TURNS`` turns of this conversation as context.
        """
        session = self._repository.get(game_id)
        this_chat = tuple(m for m in session.dialogue_history if m.session_id == dialogue_session_id)
        history = this_chat[-RECENT_TURNS * 2 :]
        state = session.state
        return self._authorization.prepare_dialogue_turn(
            state,
            request_id=request_id,
            suspect_id=suspect_id,
            player_message=player_message,
            presented_clue_ids=presented_clue_ids,
            dialogue_history=history,
        )

    def complete_dialogue_turn(
        self,
        game_id: str,
        turn: PreparedDialogueTurn,
        expected_revision: int | None = None,
    ) -> StateChange:
        """Finish a turn once the LLM reply is back and save new one-time reactions.

        The reply's citations were already checked against ``turn.request`` by the LLM
        layer (``FactExtractor``), so only the game state is checked here. If the state is
        still at the revision the turn was prepared from, nothing can have changed. If it
        moved on (a clue or interview landed while the model was answering), the request
        and reactions are worked out again; differing reactions make the turn stale.
        """
        authorization = self._authorization
        with self._lock:
            session = self._load(game_id, expected_revision)
            state = session.state
            self._require_active(state)

            reactions = turn.reactions
            if state.revision != turn.state_revision:
                authorization.validate_dialogue_request(state, turn.request)
                reactions = authorization.resolve_evidence_reactions(
                    state, turn.request.suspect_id, turn.request.presented_clue_ids
                )
                presented_reactions = tuple(
                    r for r in turn.reactions
                    if r.clue_id in turn.request.presented_clue_ids and not r.ongoing_account
                )
                if reactions != presented_reactions:
                    raise StateConflictError(
                        "Evidence reactions no longer match the game state.",
                        code="DIALOGUE_TURN_STALE",
                    )

            # Only one-time reactions that were not already shown get a marker.
            markers = tuple(
                reaction_marker(r.suspect_id, r.clue_id)
                for r in reactions
                if not r.repeatable and not r.is_repeat
            )
            if not markers:
                return StateChange(state, False)

            new_state = self._save(
                session, replace(state, completed_objective_ids=state.completed_objective_ids + markers)
            )
            return StateChange(new_state, True)

    # ----------------------------------------------------------- investigation

    def discover_clue(
        self, game_id: str, clue_id: str, expected_revision: int | None = None
    ) -> StateChange:
        """Record a found clue. Unknown or locked clues fail; a repeat is a no-op."""
        with self._lock:
            session = self._load(game_id, expected_revision)
            state = session.state
            self._require_active(state)

            self._engine.get_clue(clue_id)  # raises for unknown / other-case clue IDs
            if clue_id in state.discovered_clue_ids:
                return StateChange(state, False)
            self._authorization.require_clue_discoverable(state, clue_id)

            return self._advance(
                session, replace(state, discovered_clue_ids=state.discovered_clue_ids + (clue_id,))
            )


    def record_interview(
        self, game_id: str, suspect_id: str, expected_revision: int | None = None
    ) -> StateChange:
        """Mark an interview as finished (opening a chat does not count)."""
        with self._lock:
            session = self._load(game_id, expected_revision)
            state = session.state
            self._require_active(state)

            self._engine.get_suspect(suspect_id)
            if suspect_id in state.interviewed_suspect_ids:
                return StateChange(state, False)
            self._authorization.require_interview_open(state, suspect_id)

            return self._advance(
                session,
                replace(state, interviewed_suspect_ids=state.interviewed_suspect_ids + (suspect_id,)),
            )


    def add_suspect_clue(
        self,
        game_id: str,
        suspect_id: str,
        clue_id: str,
        expected_revision: int,
    ) -> StateChange:
        """Add an already-discovered clue to a suspect's state."""
        self._require_expected_revision(expected_revision)

        with self._lock:
            session = self._load(game_id, expected_revision)
            state = session.state
            self._require_active(state)
            self._authorization.validate_state(state)

            self._engine.get_suspect(suspect_id)
            self._engine.get_clue(clue_id)

            if clue_id not in state.discovered_clue_ids:
                raise PermissionDeniedError(
                    "Clue has not been discovered.",
                    details=(clue_id,),
                    code="CLUE_NOT_DISCOVERED",
                )

            existing = next(
                (item for item in state.suspect_states
                if item.suspect_id == suspect_id),
                None,
            )

            if existing is None:
                updated = SuspectState(
                    suspect_id=suspect_id,
                    discovered_clue_ids=(clue_id,),
                )
            else:
                if clue_id in existing.discovered_clue_ids:
                    return StateChange(state, False)

                updated = replace(
                    existing,
                    discovered_clue_ids=existing.discovered_clue_ids + (clue_id,),
                )

            return self._store_suspect_state(session, state, updated)


    def reveal_suspect_fact(
        self,
        game_id: str,
        suspect_id: str,
        fact_id: str,
        expected_revision: int,
    ) -> StateChange:
        """Record a fact disclosed by a suspect."""
        self._require_expected_revision(expected_revision)

        with self._lock:
            session = self._load(game_id, expected_revision)
            state = session.state
            self._require_active(state)
            self._authorization.validate_state(state)

            self._engine.get_suspect(suspect_id)
            self._engine.get_fact(fact_id)

            self._authorization.require_suspect_available(state, suspect_id)

            authorized_fact_ids = (
                self._authorization.authorize_facts(
                    state, suspect_id
                ).authorized_fact_ids
            )

            if fact_id not in authorized_fact_ids:
                raise PermissionDeniedError(
                    "This fact is not currently authorized for this suspect.",
                    details=(fact_id, suspect_id),
                    code="FACT_NOT_AUTHORIZED",
                )

            existing = next(
                (item for item in state.suspect_states
                if item.suspect_id == suspect_id),
                None,
            )

            if existing is None:
                updated = SuspectState(
                    suspect_id=suspect_id,
                    revealed_fact_ids=(fact_id,),
                )
            else:
                if fact_id in existing.revealed_fact_ids:
                    return StateChange(state, False)

                updated = replace(
                    existing,
                    revealed_fact_ids=existing.revealed_fact_ids + (fact_id,),
                )

            return self._store_suspect_state(session, state, updated)


    def increment_interrogation_count(
        self,
        game_id: str,
        suspect_id: str,
        expected_revision: int,
    ) -> StateChange:
        """Record one completed interrogation interaction."""
        self._require_expected_revision(expected_revision)

        with self._lock:
            session = self._load(game_id, expected_revision)
            state = session.state
            self._require_active(state)
            self._authorization.validate_state(state)

            self._authorization.require_suspect_available(state, suspect_id)

            existing = next(
                (item for item in state.suspect_states
                if item.suspect_id == suspect_id),
                None,
            )

            if existing is None:
                updated = SuspectState(
                    suspect_id=suspect_id,
                    interrogation_count=1,
                )
            else:
                updated = replace(
                    existing,
                    interrogation_count=existing.interrogation_count + 1,
                )

            return self._store_suspect_state(session, state, updated)


    def _store_suspect_state(
        self,
        session: GameSession,
        state: GameState,
        suspect_state: SuspectState,
    ) -> StateChange:
        existing = next(
            (item for item in state.suspect_states
            if item.suspect_id == suspect_state.suspect_id),
            None,
        )

        if existing == suspect_state:
            return StateChange(state, False)

        if existing is None:
            updated_states = state.suspect_states + (suspect_state,)
        else:
            updated_states = tuple(
                suspect_state if item.suspect_id == suspect_state.suspect_id else item
                for item in state.suspect_states
            )

        new_state = self._save(
            session,
            replace(state, suspect_states=updated_states),
        )

        return StateChange(new_state, True)
    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _require_expected_revision(expected_revision: int) -> None:
        if isinstance(expected_revision, bool) or not isinstance(
            expected_revision, int
        ):
            raise TypeError("'expected_revision' must be an int.")

    def _advance(self, session: GameSession, candidate: GameState) -> StateChange:
        """Let progression unlock any stages the change completes, then save."""
        result = self._progression.evaluate(candidate)
        return StateChange(
            self._save(session, result.state), True, result.newly_unlocked_stage_ids
        )

    def _save(
        self,
        session: GameSession,
        new_state: GameState,
        history: tuple[DialogueMessage, ...] | None = None,
        resolution: ResolutionDebrief | None = None,
        accusation_attempts: int | None = None,
    ) -> GameState:
        """Save new state as revision + 1 and return it."""

        new_state = replace(
            new_state,
            revision=session.revision + 1,
        )

        if history is None:
            history = session.dialogue_history

        if accusation_attempts is None:
            accusation_attempts = session.accusation_attempts

        self._repository.save(
            GameSession(
                state=new_state,
                dialogue_history=history,
                resolution=(
                    resolution
                    if resolution is not None
                    else session.resolution
                ),
                accusation_attempts=accusation_attempts,
            ),
            session.revision,
        )

        return new_state

    def _load(self, game_id: str, expected_revision: int | None) -> GameSession:
        session = self._repository.get(game_id)
        if session.state.case_id != self._engine.case_id:
            raise ContractValidationError(
                "Stored session belongs to a different case.", code="GAME_STATE_CASE_MISMATCH"
            )
        if expected_revision is not None and expected_revision != session.revision:
            raise StateConflictError(
                "Game session was modified concurrently.",
                details=(
                    f"expected revision {expected_revision}, stored revision {session.revision}",
                ),
                code="REVISION_CONFLICT",
            )
        return session

    @staticmethod
    def _require_active(state: GameState) -> None:
        if state.status != "active":
            raise StateConflictError(
                "Game is not active.", details=(f"status={state.status}",), code="GAME_NOT_ACTIVE"
            )
