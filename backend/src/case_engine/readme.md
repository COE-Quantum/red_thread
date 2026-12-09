
# Case Engine

## 1. Purpose and responsibility

`src/case_engine/` loads a case's canonical records, validates their consistency, builds indexed lookup structures and exposes a **read-only** API for querying them.

It is the source of truth for what exists in a case.

It does not:
- Manage player progress.
- Decide what an NPC may reveal.
- Call an LLM.
- Persist a game session.

The engine turns the JSON files under `case_data/<case_id>/` into typed contract objects and an immutable `CaseRegistry` snapshot.

## 2. Files and responsibilities

| File | Responsibility |
|---|---|
| `loader.py` | Reads required JSON files, rejects duplicate keys, constructs contract objects and reports malformed data. |
| `engine.py` | `CaseEngine`, immutable registry, indexed lookup and relationship queries. |
| `entities.py` | Entity references and entity-ID classification. |
| `timeline.py` | Typed timeline event record. |
| `temporal.py` | Timestamp interpretation, certainty, ordering relations and optional ordering assumptions. |
| `validation.py` | Cross-record validation and structured validation report. |
| `accusation_evaluator.py` | `AccusationEvaluator`: judges a final accusation against an authored `CanonicalResolution` (see section 8). |
| `proposals.py` | `PROPOSED_ORDERING_ASSUMPTIONS`: 4 proposed event-order assumptions. Exported but **not applied anywhere**; pass them to `CaseEngine.load(..., ordering_assumptions=...)` only after they are approved. |
| `__init__.py` | Public exports of the package. |

## 3. Loading a case

```python
from src.case_engine import CaseEngine

engine = CaseEngine.load("case_001")

# Or supply a different case-data root:
# engine = CaseEngine.load("case_001", data_root="./case_data")

case = engine.case
victim_id = engine.victim_id
report = engine.validation_report
```

`CaseEngine.load(case_id="case_001", data_root=None, ordering_assumptions=())`:

1. calls `load_case_data` (files → typed records)
2. checks that `case.json` declares the requested ID (`CASE_ID_MISMATCH`)
3. runs `validate_case_data` (cross-record checks)
4. builds the indexes and freezes the engine

Note that `case_id` defaults to `"case_001"`, so always pass it explicitly.

`data_root` defaults to `DEFAULT_DATA_ROOT`, which is `backend/case_data`, found from the module's own location.

`CaseEngine.from_case_data(data, ordering_assumptions=())` builds an engine from an already-loaded `CaseData` object. This is useful for tests and tooling.

The loader requires:

- `case.json`
- `suspects.json`
- `facts.json`
- `clues.json`
- `timeline.json`

Progression and NPC knowledge files are consumed by the Progression module, not by the Case Engine loader.

### Load-time failure behavior

The loader rejects:

- Invalid case IDs.
- Missing directories or files.
- Malformed JSON.
- Duplicate JSON object keys.
- Missing contract fields.
- Unknown fields.
- Invalid record values.

Problems are **collected, not raised one by one**: each stage raises a single error listing everything it found (`CASE_JSON_INVALID`, `CASE_DATA_MALFORMED`), with labels such as `clues.json[4] (clue_005): ...`.

Cross-record validation (`validate_case_data`) reports `ERROR`, `WARNING` and `INFO` issues.
**Any ERROR stops the load** with `ContractValidationError` `CASE_DATA_INVALID`.
A loaded engine's `validation_report` therefore contains only warnings and INFO items.
For `case_001`, it currently has 29 INFO items and no errors or warnings.

ERROR codes include:
- `UNKNOWN_FACT_REFERENCE`, `UNKNOWN_EVENT_REFERENCE`
- `DUPLICATE_ID`, `MISSING_RECORD`, `RECORD_NOT_LISTED_IN_CASE`
- `CASE_ID_MISMATCH`, `UNSUPPORTED_SCHEMA_VERSION`
- `VICTIM_LISTED_AS_SUSPECT`, `INVALID_ENTITY_REFERENCE`
- `TIMESTAMP_INVALID`
- ordering-assumption cycles and conflicts

Errors use the shared exception types in `shared/contracts/errors.py`.

The engine is read-only: setting or deleting an attribute raises `PermissionDeniedError` (`CASE_ENGINE_READ_ONLY`), and its internal lookup tables are `MappingProxyType` views.

## 4. Public API

### Case identity and snapshot

- `engine.case` — typed `Case` record.
- `engine.case_id` — loaded case identifier.
- `engine.victim_id` — victim entity identifier.
- `engine.registry()` — **a method**; returns the immutable `CaseRegistry` containing case, suspects, facts, clues, timeline events and entity references.
- `engine.validation_report` — structured validation result.
- `engine.ordering_assumptions` — assumptions supplied to temporal ordering.

### Direct lookup (raises if missing)

- `get_suspect(suspect_id)`
- `get_fact(fact_id)`
- `get_clue(clue_id)`
- `get_timeline_event(event_id)`
- `get_entity_reference(entity_id)`

These are strict lookups. Do not treat a missing record as an empty result. Handle the relevant `ResourceNotFoundError` or contract exception.

### Listing and relationship queries

- `list_suspects()`
- `list_facts()`
- `list_clues()`
- `list_timeline_events()`
- `list_entity_references()`
- `unregistered_entity_ids()`
- `facts_by_category(category)`
- `facts_by_importance(importance)`
- `clues_by_type(clue_type)`
- `testimony_clues()`
- `clues_for_fact(fact_id)`
- `facts_for_clue(clue_id)`
- `facts_for_suspect(suspect_id)`
- `facts_for_entity(entity_id)`
- `events_for_fact(fact_id)`
- `facts_for_event(event_id)`
- `events_for_entity(entity_id)`
- `clues_sourced_from(entity_id)`
- `temporal_descriptor(event_id)`
- `events_by_certainty(certainty)`
- `compare_events(first_event_id, second_event_id)`
- `unresolved_ordering_pairs()`

Canonical order is the ID order in `case.json`, not the order of records inside each file.

In the running API, mainly `get_clue`, `get_suspect`, `get_fact`, `list_*` and `temporal_descriptor` are used. The relationship indexes and the ordering functions (`compare_events`, `unresolved_ordering_pairs`) are used by validation, tests and tooling.

Query methods are read-only. They never mark clues as discovered or change player state.

## 5. Data and temporal semantics

A `Fact` is a canonical statement.

A `Clue` is evidence that can be linked to one or more facts.

`related_fact_ids` on a clue and `related_entity_ids` on a fact establish relationships. They do not themselves grant player or NPC authorization.

A `TimelineEvent` may have uncertain timing.

Every timestamp ends in a certainty tag: `[approximate]`, `[estimated]`, `[unverified]` or `[undetermined]`. A timestamp without a tag is rejected.
`parse_timestamp` places each event `PRE_DAY_1` (with a numeric offset when the text gives one), `DAY_1`, `DAY_1_TO_DAY_4` or `UNANCHORED`.

`compare_events` returns `BEFORE`, `AFTER` or `UNDETERMINED`, together with its basis, rather than inventing a definitive order. For `case_001`, 56 of the 120 event pairs are undetermined.

Entity IDs are classified by `classify_entity_id`:
- a suspect ID
- the victim ID
- an external reference with an `entity_`, `object_`, `location_` or `player_` prefix, which is allowed without a record
- otherwise an error, e.g. `suspect_009` with no matching record

Explicit `OrderingAssumption` values are assumptions and must remain distinguishable from source-established chronology.

`TESTIMONY_CLUE_TYPE` is exported as `"witness_statement"`.

## 6. Boundary with other modules

- Case Engine answers: **What records exist, and how are they related?**
- Progression answers: **What is currently unlocked, and what may this suspect know or react to?**
- Game State answers: **What has this player discovered/interviewed, and what is the current session state?**
- LLM integration answers: **How should the authorized context be rendered into a natural-language response?**

Never use a direct Case Engine lookup as proof that a clue is unlocked or that a suspect is allowed to know a fact.

Those decisions belong to Progression authorization.

## 7. Extension rules

When adding case content:

1. Update the relevant JSON records.
2. Update the top-level ID lists in `case.json`.
3. Keep IDs unique and stable.
4. Validate every referenced clue, fact, suspect and timeline event.
5. Do not add runtime progression policy or player-specific state to this module.

## 8. Accusation evaluation (S3-ENG-01)

`AccusationEvaluator` (`accusation_evaluator.py`, contracts in `shared/contracts/accusation.py`) turns a player's final accusation into a structured, deterministic result. It uses no model or randomness.

```python
from shared.contracts.accusation import AccusationSubmission
from src.case_engine import AccusationEvaluator, CaseEngine

engine = CaseEngine.load("case_001")
evaluator = AccusationEvaluator.from_case_files(engine)  # reads case_data/<case_id>/resolution.json
result = evaluator.evaluate(AccusationSubmission("<suspect_id>", "<motive text>", ("<clue_id>",)))
```

**Ground truth is `resolution.json`, not `case.json`.** The loader rejects unknown fields in `case.json`, so the resolution lives in its own optional file, like `progression.json`. `case_001` has one (culprit `suspect_003`). A case with no `resolution.json` makes `from_case_files` raise `CASE_RESOLUTION_MISSING`, and no verdict is produced.

```json
{
  "case_id": "case_001",
  "culprit_suspect_id": "<a suspect_id from case.json>",
  "accepted_motives": ["<an officially valid motive phrase>"],
  "essential_clue_ids": ["<clue_id>", "<clue_id>"],
  "revealed_fact_ids": ["<fact_id>", "<fact_id>"],
  "schema_version": "1.0"
}
```

The evaluator validates it against the case before use (`CASE_RESOLUTION_INVALID` lists every problem). The culprit **must be one of the case's suspects**, otherwise nobody could ever be convicted.

Verdicts: wrong suspect → `wrongful_accusation`; right suspect with an accepted motive and every essential clue → `perfect_conviction`; right suspect otherwise → `incomplete_case`. A motive matches only if it equals an accepted phrase after case-folding and whitespace collapsing (no substring matching). Extra, non-essential clues are ignored.

Score (max 100): 0 for a wrong suspect; otherwise 40 for the suspect, +20 for an accepted motive, +40 scaled by the share of essential clues submitted (rounded down).

Errors: `ACCUSATION_UNKNOWN_SUSPECT`, `ACCUSATION_UNKNOWN_CLUE` (`ResourceNotFoundError`) and `ACCUSATION_CLUE_DUPLICATE` (`ContractValidationError`).

The debrief timeline comes from `compare_events`. Entries are in a display order that never contradicts established order, **not** necessarily `case.json` order; each entry separates stated-earlier, assumption-only-earlier and unordered events.

The evaluator checks the accusation against the *case* only. The caller must still check that the game is active and that the submitted clues were discovered in the session.
