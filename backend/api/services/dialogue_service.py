"""NPC dialogue: one turn (see ``docs/architecture.md``, "One dialogue turn").

1. cheap API checks (NPC, presented clue IDs, client revision) - before the model is touched
2. ``GameStateManager.prepare_dialogue_turn``  - AuthorizationService decides facts, presented
   clues, reactions and concealed secrets, validating the state once
3. ``InterrogationService``                    - prompt -> LLM -> extract -> check (src/llm)
4. commit under one lock: reaction markers (re-checked only if the state moved on while the
   model was answering), then the player and NPC lines

Everything about the reply itself (citations, leaks, retries, fallback) belongs to src/llm
and is not repeated here. A dialogue turn never unlocks stages or clues: those change only
on clue discovery and interview completion.
"""

from __future__ import annotations

import itertools
import json
import logging
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from shared.contracts.dialogue import DialogueMessage
from shared.contracts.errors import ContractValidationError, RedThreadError
from shared.contracts.game_state import GameState
from src.llm import InterrogationResponse, InterrogationService
from src.llm.reply_checks import (
    ReplyGuard, build_reply_guard, load_guard_terms, unusable_reply_guard,
)
from src.llm.prompt_synthesizer import DEFAULT_CASE_DATA_DIR
from src.progression import PreparedDialogueTurn, reaction_marker
from src.progression.question_matcher import (
    load_question_catalogue,
    match_question,
)
from src.progression.evidence_reactions import SuspectExpression

from ..envelope import failure_body, success_body
from ..errors import ApiError, revision_conflict, translate_domain_error
from ..presenters import conversation_id, present_state
from ..schemas.responses import DialogueData, DialogueTurnInfo
from .guards import SessionGuards
from .reply_stream import SafeReplyStream
from .runtime import CaseRuntime, RuntimeRegistry

__all__ = ["DialogueService", "llm_inputs"]

log = logging.getLogger("redthread.api.dialogue")

_ENGINE_UNAVAILABLE = "ENGINE_UNAVAILABLE"


def _unavailable() -> ApiError:
    return ApiError(503, "LLM_UNAVAILABLE", "The dialogue service is temporarily unavailable")


@dataclass(frozen=True, slots=True)
class _Turn:
    """One prepared turn: what the LLM gets plus what the commit needs."""

    runtime: CaseRuntime
    session_id: str
    npc_id: str
    conv_id: str
    message: str
    prepared: PreparedDialogueTurn
    llm_inputs: dict[str, Any]
    started: float


class DialogueService:
    """Runs NPC turns with one shared LLM engine.

    ``engine`` is a ``LocalLLMEngine`` (or a test fake with ``check_health`` and
    ``stream_generate``); ``None`` means its configuration was invalid, and dialogue then
    answers 503 ``LLM_NOT_CONFIGURED``. Creating the engine never contacts the model server.
    """

    def __init__(
        self,
        registry: RuntimeRegistry,
        guards: SessionGuards,
        engine: Any | None,
        timeout_s: float,
        concurrency: int = 2,
        reply_validation: bool = True,
    ) -> None:
        self._registry = registry
        self._guards = guards
        self._engine = engine
        self._timeout_s = timeout_s
        # API_REPLY_VALIDATION: Sprint 3 groundedness / hidden-knowledge checks on every reply.
        self._reply_validation = reply_validation
        # One limit for both paths: at most `concurrency` generations hit the model at once.
        self._slots = threading.BoundedSemaphore(concurrency)
        self._executor = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="dialogue")
        self._llm_service: InterrogationService | None = (
            InterrogationService(engine=engine, case_fallback_lines=reply_validation)
            if engine is not None
            else None
        )
        self._warmup_lock = threading.Lock()
        self._warming = False

    def close(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------ model state
    def llm_problem(self) -> str | None:
        """For ``/health/ready``: ``None`` when the model server answers, else a short reason."""
        if self._engine is None:
            return "not configured"
        try:
            if self._engine.check_health():
                return None
        except Exception:  # noqa: BLE001 - a failing probe simply means "not available"
            log.warning("LLM health probe raised", exc_info=True)
        return "model server unreachable"

    def start_warmup(self) -> None:
        """Load the model in the background (1-token request) so the next question is not a
        cold start. Never blocks, never raises; a warm-up already running is not repeated."""
        warmup = getattr(self._engine, "warmup", None)
        if not callable(warmup):
            return
        with self._warmup_lock:
            if self._warming:
                return
            self._warming = True

        def run() -> None:
            try:
                result = warmup()
                log.info("LLM model ready in %s ms", (result or {}).get("elapsed_ms"))
            except Exception as exc:  # noqa: BLE001 - a failed warm-up only costs the next turn
                log.warning("LLM warm-up failed; the next question will load the model: %s", exc)
            finally:
                with self._warmup_lock:
                    self._warming = False

        threading.Thread(target=run, name="llm-warmup", daemon=True).start()

    # ------------------------------------------------------------------- JSON turn
    def take_turn(
        self,
        *,
        session_id: str,
        npc_id: str,
        message: str,
        presented_clue_ids: list[str],
        expected_revision: int | None,
        request_id: str,
    ) -> DialogueData:
        with self._guards.turn(session_id):
            turn = self._prepare(
                session_id, npc_id, message, presented_clue_ids, expected_revision, request_id
            )
            future = self._executor.submit(self._generate, turn)
            try:
                result = future.result(timeout=self._timeout_s)
            except FutureTimeout:
                future.cancel()
                log.warning("dialogue %s timed out after %.1fs", request_id, self._timeout_s)
                # Nothing is committed: no history lines, no reactions, no revision bump.
                raise ApiError(
                    503, "LLM_TIMEOUT", "The NPC took too long to answer. Please try again"
                ) from None
            if _engine_down(result):
                raise _unavailable()
            return self._commit(turn, result)

    # -------------------------------------------------------------- streamed turn
    def stream_turn(
        self,
        *,
        session_id: str,
        npc_id: str,
        message: str,
        presented_clue_ids: list[str],
        expected_revision: int | None,
        request_id: str,
    ) -> Iterator[str]:
        """Validate and prepare now (errors become normal JSON responses), then return an
        SSE event stream: ``start``, ``delta`` events with checked text, then one ``done``
        event with the same envelope ``POST /dialogue`` returns, or one ``error`` event."""
        self._guards.begin_turn(session_id)
        try:
            turn = self._prepare(
                session_id, npc_id, message, presented_clue_ids, expected_revision, request_id
            )
        except BaseException:
            self._guards.end_turn(session_id)
            raise
        events = self._stream_events(turn, request_id)
        # Taking the first event enters the generator's try block, so its `finally` releases
        # the turn even if the client disconnects before reading anything.
        return itertools.chain((next(events),), events)

    def _stream_events(self, turn: _Turn, request_id: str) -> Iterator[str]:
        try:
            yield _sse("start", {"npc_id": turn.npc_id})
            hidden = turn.llm_inputs["hidden_statements"]
            guard = turn.llm_inputs.get("reply_guard")
            safe = SafeReplyStream(hidden, guard)
            result: InterrogationResponse | None = None
            with self._slots:
                assert self._llm_service is not None  # checked in _prepare
                for event in self._llm_service.stream_reply(turn.prepared.request, **turn.llm_inputs):
                    kind = event["type"]
                    if kind == "token":
                        text = safe.feed(event["token"])
                        if text:
                            yield _sse("delta", {"text": text})
                    elif kind == "retry":
                        # The LLM layer rejected the attempt and retries: discard shown text.
                        safe = SafeReplyStream(hidden, guard)
                        yield _sse("reset", {"attempt": event["attempt"]})
                    elif kind == "done":
                        result = event["response"]
            if result is None or _engine_down(result):
                raise _unavailable()
            if result.is_fallback:
                log.warning(
                    "dialogue %s used fallback after %d attempt(s): %s",
                    request_id, result.attempts, result.reason_codes,
                )
            yield _sse("done", success_body(request_id, self._commit(turn, result)))
        except ApiError as exc:
            if exc.status_code >= 500:  # sent inside a 200 stream, so nothing else reports it
                log.error("dialogue stream %s failed: %s", request_id, exc.code)
            yield _sse("error", failure_body(request_id, exc.code, exc.message, exc.details))
        except RedThreadError as exc:
            err = translate_domain_error(exc)
            yield _sse("error", failure_body(request_id, err.code, err.message, err.details))
        except Exception:  # noqa: BLE001 - the stream has started; report, never leak details
            log.exception("dialogue stream %s failed", request_id)
            yield _sse("error", failure_body(request_id, "INTERNAL_ERROR", "An unexpected error occurred"))
        finally:
            self._guards.end_turn(turn.session_id)

    # ------------------------------------------------------------------- internals
    def _prepare(
        self,
        session_id: str,
        npc_id: str,
        message: str,
        presented_clue_ids: list[str],
        expected_revision: int | None,
        request_id: str,
    ) -> _Turn:
        started = time.perf_counter()
        runtime, state = self._registry.find_session(session_id)
        case = runtime.engine.case
        if not case.has_suspect(npc_id):
            raise ApiError(404, "NPC_NOT_FOUND", "The requested NPC does not exist")
        if expected_revision is not None and expected_revision != state.revision:
            raise revision_conflict(expected_revision, state.revision)
        if state.status == "active":  # a finished game is reported as such further down
            runtime.authorization.require_suspect_available(state, npc_id)
        # Anything not discovered gets the SAME answer, whether or not the clue exists, so a client
        # cannot use this endpoint to find out which clue IDs are real.
        if any(c not in state.discovered_clue_ids for c in presented_clue_ids):
            raise ApiError(403, "CLUE_NOT_DISCOVERED", "Only clues you have discovered can be presented")
        if self._llm_service is None:
            raise ApiError(503, "LLM_NOT_CONFIGURED", "The dialogue service is not configured")

        conv_id = conversation_id(npc_id)
        prepared = runtime.manager.prepare_dialogue_turn(
            session_id,
            request_id=request_id,
            suspect_id=npc_id,
            player_message=message,
            dialogue_session_id=conv_id,
            presented_clue_ids=tuple(presented_clue_ids),
        )

        question_context = None

        data_root = runtime.data_root or DEFAULT_CASE_DATA_DIR
        catalogue_path = data_root / runtime.case_id / "question_catalogue.json"

        if catalogue_path.is_file():
            try:
                catalogue = load_question_catalogue(
                    catalogue_path,
                    suspect_ids=set(runtime.engine.case.suspect_ids),
                    clue_ids=set(runtime.engine.case.clue_ids),
                    fact_ids=set(runtime.engine.case.fact_ids),
                )
                matched = match_question(message, npc_id, catalogue)

                if matched is not None:
                    authorization = runtime.authorization.authorize_facts(
                        state, npc_id
                    )

                    current_stage_number = int(
                        authorization.stage_id.removeprefix("stage_")
                    )

                    required_stage_number = int(
                        matched["required_stage"].removeprefix("stage_")
                    )

                    if (
                        required_stage_number <= current_stage_number
                        and all(
                            clue_id in state.discovered_clue_ids
                            for clue_id in matched["clue_ids"]
                        )
                    ):
                        authorized_ids = set(
                            prepared.request.authorized_fact_ids
                        )

                        matched_fact_ids = tuple(
                            fact_id
                            for fact_id in matched["fact_ids"]
                            if fact_id in authorized_ids and fact_id not in prepared.concealed_fact_ids
                        )

                        if matched_fact_ids:
                            question_context = {
                                "intent": matched.get("intent", ""),
                                "authorized_fact_ids": matched_fact_ids,
                            }

            except (OSError, ValueError, TypeError) as exc:
                log.warning(
                    "Question catalogue could not be loaded or validated: %s",
                    exc,
                )

        llm_context = llm_inputs(
            runtime,
            prepared,
            state if self._reply_validation else None,
        )

        if question_context is not None:
            llm_context["question_context"] = question_context

        return _Turn(
            runtime,
            session_id,
            npc_id,
            conv_id,
            message,
            prepared,
            llm_context,
            started,
        )

    def _generate(self, turn: _Turn) -> InterrogationResponse:
        assert self._llm_service is not None  # checked in _prepare
        with self._slots:
            result = self._llm_service.generate_reply(turn.prepared.request, **turn.llm_inputs)
        if result.is_fallback and not _engine_down(result):
            log.warning(
                "dialogue %s used fallback after %d attempt(s): %s",
                turn.prepared.request.request_id, result.attempts, result.reason_codes,
            )
        return result

    def _commit(self, turn: _Turn, result: InterrogationResponse) -> DialogueData:
        runtime, session_id, conv_id = turn.runtime, turn.session_id, turn.conv_id
        manager = runtime.manager
        with self._guards.commit():
            current = manager.get_game_state(session_id)
            consumed = []
            expression = SuspectExpression.neutral
            if not result.is_fallback:
                # Records one-time reactions. A fallback line delivered none, so it must not
                # consume them.
                before = current.completed_objective_ids
                current = manager.complete_dialogue_turn(
                    session_id, turn.prepared, expected_revision=current.revision
                ).state
                current = manager.increment_interrogation_count(
                    session_id,
                    turn.npc_id,
                    expected_revision=current.revision,
                ).state

                new_markers = set(current.completed_objective_ids).difference(before)
                presented = turn.prepared.request.presented_clue_ids
                consumed = [clue for clue in presented if reaction_marker(turn.npc_id, clue) in new_markers]
                expression = next(
                    (r.expression for r in turn.prepared.reactions if r.clue_id in presented),
                    SuspectExpression.neutral,
                )
            elif current.revision != turn.prepared.state_revision:
                runtime.authorization.validate_dialogue_request(current, turn.prepared.request)
            history = manager.get_dialogue_history(session_id)
            last = max(
                (m.sequence_number for m in history if m.session_id == conv_id),
                default=0,
            )

            player_msg = _message(
                conv_id, current.case_id, "player", None, turn.message, last + 1
            )
            npc_msg = _message(
                conv_id,
                current.case_id,
                "suspect",
                turn.npc_id,
                result.draft.content,
                last + 2,
            )

            change = manager.append_dialogue_message(
                session_id, player_msg, expected_revision=current.revision
            )
            final = manager.append_dialogue_message(
                session_id, npc_msg, expected_revision=change.state.revision
            ).state

        turn_number = (npc_msg.sequence_number + 1) // 2
        return DialogueData(
            npc_id=turn.npc_id,
            npc_response=npc_msg.content,
            expression=expression,
            evidence_reaction_consumed=bool(consumed),
            consumed_clue_ids=consumed,
            turn=DialogueTurnInfo(
                turn_id=f"{conv_id}:{turn_number}",
                turn_number=turn_number,
                conversation_id=conv_id,
                player_message_id=player_msg.message_id,
                npc_message_id=npc_msg.message_id,
            ),
            is_fallback=result.is_fallback,
            response_time_ms=int((time.perf_counter() - turn.started) * 1000),
            newly_unlocked_stages=[],
            newly_collectable_clues=[],
            revision=final.revision,
            state=present_state(runtime, final),
        )


def llm_inputs(
    runtime: CaseRuntime, prepared: PreparedDialogueTurn, state: GameState | None = None
) -> dict[str, Any]:
    """Keyword arguments for ``InterrogationService``: case records for exactly the IDs the
    authorized request lists, plus the statements the reply must not repeat.

    With ``state`` (the session the turn was prepared from) a ``reply_guard`` is added: the
    Sprint 3 groundedness and hidden-knowledge checks for this NPC at this stage.
    """
    engine = runtime.engine
    request = prepared.request
    revealable = set(request.authorized_fact_ids) - set(prepared.concealed_fact_ids)
    inputs = {
        "suspect": engine.get_suspect(request.suspect_id),
        "knowledge": tuple(engine.get_fact(f) for f in request.authorized_fact_ids),
        "clues": tuple(engine.get_clue(c) for c in request.presented_clue_ids),
        "revision": prepared.state_revision,
        "reactions": prepared.reactions,
        "concealed_fact_ids": prepared.concealed_fact_ids,
        # Every fact this NPC may not say this turn; a reply copying one is rejected.
        "hidden_statements": tuple(
            f.statement for f in engine.list_facts() if f.fact_id not in revealable
        ),
    }
    if state is not None:
        inputs["reply_guard"] = _reply_guard(runtime, prepared, state, revealable)
    return inputs


def _reply_guard(
    runtime: CaseRuntime, prepared: PreparedDialogueTurn, state: GameState, revealable: set[str]
) -> ReplyGuard:
    """S3-VAL-02 / S3-VAL-03 context for one turn.

    Grounding (what the NPC may say): its revealable facts, the presented clues, its evidence
    reaction, its profile and the public case brief with the name of everyone met so far. Hidden (what
    must not surface): facts the player has not unlocked at this stage plus the NPC's still
    concealed secrets. A missing or invalid ``guard_terms.json`` gives an unusable guard: the
    turn ends in a fallback line with ``VALIDATION_ERROR`` and no reply goes unchecked.
    """
    engine = runtime.engine
    case = engine.case
    request = prepared.request
    suspect = engine.get_suspect(request.suspect_id)
    facts = engine.list_facts()
    unlocked = set(runtime.authorization.unlocked_fact_ids(state))
    hidden = {f.fact_id for f in facts if f.fact_id not in unlocked} | set(prepared.concealed_fact_ids)
    try:
        terms = load_guard_terms(runtime.case_id, case.fact_ids, runtime.data_root)
    except ContractValidationError as exc:
        log.error("Guard terms for %s unusable: %s", runtime.case_id, exc)
        return unusable_reply_guard(f"guard terms unusable: {exc}")
    clues = tuple(engine.get_clue(c) for c in request.presented_clue_ids)
    profile = (
        suspect.name, suspect.occupation, suspect.background, suspect.public_description,
        suspect.relationship_to_victim,
    )
    allowed = (
        *profile,
        case.title,
        case.description,
        *(engine.get_suspect(s).name for s in runtime.authorization.met_suspect_ids(state)),
        *(f.statement for f in facts if f.fact_id in revealable),
        *(text for c in clues for text in (c.title, c.description)),
        *(text for r in prepared.reactions for text in (r.stated_position, r.statement_change)),
    )
    return build_reply_guard(
        allowed_texts=allowed,
        known_texts=tuple(f.statement for f in facts if f.fact_id not in hidden),
        case_texts=(
            case.description,
            *(f.statement for f in facts),
            *(c.description for c in engine.list_clues()),
            *(text for s in engine.list_suspects() for text in (s.name, s.background)),
        ),
        hidden_terms=tuple(t for fact_id in sorted(hidden) for t in terms.get(fact_id, ())),
        critical_statements=tuple(
            f.statement for f in facts if f.fact_id in hidden and f.importance == "critical"
        ),
        player_question=request.player_message,
    )


def _engine_down(result: InterrogationResponse) -> bool:
    """The LLM layer falls back on engine errors; an unreachable server is a 503 instead."""
    return result.is_fallback and any(p.startswith(f"{_ENGINE_UNAVAILABLE}:") for p in result.problems)


def _message(conv_id, case_id, speaker_type, speaker_id, content, sequence) -> DialogueMessage:
    return DialogueMessage(
        message_id=f"msg_{uuid.uuid4().hex}",
        session_id=conv_id,
        case_id=case_id,
        speaker_type=speaker_type,
        speaker_id=speaker_id,
        content=content,
        sequence_number=sequence,
        created_at=datetime.now(timezone.utc),
    )


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
