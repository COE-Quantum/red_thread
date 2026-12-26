
# Case Data

## 1. Purpose

`case_data/<case_id>/` is the authored, case-specific content store.

The Case Engine loads the canonical case records. Progression separately loads `progression.json` and `npc_knowledge.json`.

These files are data, not Python logic.

Current example: `case_data/case_001/` (The Silent Witness).
It has 3 suspects, 44 facts, 23 clues, 16 timeline events and 5 progression stages.

## 2. Files

| File | Consumer | Contents |
|---|---|---|
| `case.json` | Case Engine | Case metadata and canonical lists of suspect, fact, clue and timeline IDs. |
| `suspects.json` | Case Engine | Suspect profiles and dialogue-relevant characterization. |
| `facts.json` | Case Engine + Progression/LLM context | Canonical facts and entity relationships. |
| `clues.json` | Case Engine + Progression | Evidence records and links to related facts. |
| `timeline.json` | Case Engine | Events and their time/temporal metadata. |
| `progression.json` | Progression | Ordered stages, prerequisites, and clue/fact unlock declarations. |
| `npc_knowledge.json` | Progression | Per-suspect known, unknown and secret facts, notes and clue reaction mappings. |
| `resolution.json` | Accusation evaluator | The answer: culprit, motive options, accepted motives, essential clues and the facts revealed at the end. Never shown before the game ends, except the motive options. |
| `guard_terms.json` | Reply checks (`API_REPLY_VALIDATION`) | Per fact, words a suspect must not say while that fact is hidden. |
| `behaviour_profiles.json` | Dialogue prompt | Per suspect, how they act under questioning. Optional; tone only, never facts. |
| `fallback_lines.json` | Reply checks (`API_REPLY_VALIDATION`) | Per suspect, in-character lines used when a reply is rejected. |

The Case Engine's required file set is currently the first five files.

The Progression Gate additionally expects valid progression rules and NPC knowledge for the loaded case.

## 3. Record shapes

The exact required fields are enforced by the dataclasses in `shared/contracts/`.

The following is a field-level guide. Check those contract classes before changing the schema.

### `case.json` — one object

Fields:

- `case_id`
- `title`
- `description`
- `victim_id`
- `suspect_ids`
- `fact_ids`
- `clue_ids`
- `timeline_event_ids`
- `schema_version`

The ID arrays are the case's declared membership lists.

Keep them synchronized with the records in the other files.

### `suspects.json` — array of objects

Each record contains:

- `suspect_id`
- `name`
- `occupation`
- `background`
- `public_description`
- `relationship_to_victim`
- `speech_style`
- Optional `age`
- `personality_traits`
- `schema_version`

### `facts.json` — array of objects

Each record contains:

- `fact_id`
- `case_id`
- `statement`
- `category`
- `importance`
- `related_entity_ids`
- `schema_version`

Facts should be atomic, traceable statements.

Do not put dialogue instructions, unlock policy or unsupported interpretation into the canonical fact statement.

### `clues.json` — array of objects

Each record contains:

- `clue_id`
- `case_id`
- `title`
- `description`
- `clue_type`
- `source`
- `related_fact_ids`
- `source_entity_id` (nullable)
- `reliability`
- `schema_version`

`related_fact_ids` must refer to facts in this case.

`reliability` is validated by the `Clue` contract.

A clue's existence does not mean it has been discovered in a particular game.

### `timeline.json` — array of timeline records

Each record (`TimelineEvent` in `src/case_engine/timeline.py`) contains:

- `timeline_event_id`
- `case_id`
- `timestamp`: free text that **must end in a certainty tag**, e.g. `"approx. 7 years before Day 1 [approximate]"`. Allowed tags: `[approximate]`, `[estimated]`, `[unverified]`, `[undetermined]`. A timestamp without a tag is rejected.
- `event_description`
- `involved_entity_ids` (may be empty when the people involved are unknown)
- `related_fact_ids`
- `schema_version`

Ordering is derived only from what the timestamp text states (`src/case_engine/temporal.py`); events on the same day, or with unanchored text, remain unordered.
The API publishes an event only if **all** its `related_fact_ids` are public baseline facts, so link crime events to gated facts to keep them hidden.

### Entity IDs

IDs in `related_entity_ids`, `source_entity_id` and `involved_entity_ids` must be one of the following:
- a suspect ID
- the case's `victim_id`
- an external reference with the prefix `entity_`, `object_`, `location_` or `player_`; these need no record

An ID with a reserved prefix (`suspect_`, `victim_`, `fact_`, `clue_`, `event_`) that matches no record is an error. So is any other prefix.

### `progression.json` — one object

Root shape:

```json
{
  "stages": []
}
```

Each stage supports:

- `stage_id`
- `title`
- `description`
- `required_clue_ids`: clues that must already be discovered before this stage can unlock.
- `required_interviewed_suspect_ids`: suspects whose interviews must be recorded.
- `required_objective_ids`: other objective markers required.
- `unlocks_clue_ids`: clues that become discoverable at this stage.
- `unlocks_fact_ids`: facts that become stage-unlocked at this stage.
- `schema_version` (defaults to `"1.0"` in the runtime rule parser).

Rules:

1. The initial stage must have no requirements.
2. Stage order in the array is meaningful.
3. A later stage cannot be skipped.
4. A clue/fact must not be declared as unlocked by multiple stages.
5. Every referenced ID must exist in the case.
6. Avoid circular or deadlocked requirements.

Example of a deadlock:

A stage requires a clue that is only unlocked by that same stage or a later stage.

### `npc_knowledge.json` — array of per-suspect objects

Each entry contains:

- `suspect_id`
- `known_fact_ids`
- `unknown_fact_ids`
- `secret_fact_ids`
- Optional `knowledge_notes`
- `evidence_reactions`
- `schema_version`

#### Knowledge fields

`known_fact_ids`:

Facts the NPC may know and discuss when those facts are unlocked.

`unknown_fact_ids`:

Facts explicitly outside the NPC's knowledge. They must not be supplied to that NPC.

`secret_fact_ids`:

Facts the NPC knows but conceals. They are only eligible for dialogue context once unlocked and authorized.

A fact may appear in **at most one** of the three lists for a suspect.

Unlisted facts are not automatically known.

The authorization service only permits the suspect's explicitly permitted known/secret facts.

#### Evidence reactions

`evidence_reactions` contains mappings from a presented clue to the suspect's reaction and permitted reveal/conceal behavior.

Each reaction may include:

- `clue_id`
- `reaction_type`
- `emotional_response`
- `reveals_fact_ids`
- `conceals_fact_ids`
- `stated_position`
- `limits`
- `statement_change`
- `alters_alibi`
- `required_stage_id`
- `repeatable`

Required: `clue_id`, `reaction_type`, `emotional_response`. Allowed `reaction_type`: `acknowledge`, `deflect`, `conceal`, `no_recognition`. Allowed `statement_change`: `none` (default), `acknowledges_discrepancy`. `repeatable` defaults to `true`; set it to `false` for a reaction whose revelations happen only once.

The runtime validates suspect IDs, clue IDs, fact IDs and required stages. A reaction may only reveal facts that the suspect is permitted to know **and** that the clue's `related_fact_ids` include, and there may be at most one reaction per clue per suspect.

Keep reaction claims within the canonical case source.

The LLM must not expand `limits` into invented facts.

### `behaviour_profiles.json` — array of per-suspect objects

Optional file. When present it must have exactly one entry per suspect, or the case does not load.

- `suspect_id`
- `baseline_expression`: `neutral`, `guarded`, `defensive`, `frightened`, `controlled`, `sarcastic` or `evasive`. Not sent to the model or the client yet.
- `demeanour`, `under_pressure`, `when_evading`: one or two sentences each, always in the prompt.
- `sensitive_topics` (optional): `{topic, keywords, behaviour}`. When the question contains one of the `keywords` (whole words, any case), `topic` and `behaviour` are added to that turn's prompt. Only the first matching topic is used, so order them by importance.
- `schema_version` (optional)

Everything here except `keywords` can reach the model while facts are still locked. Do not put facts, names, dates or words from `guard_terms.json` in it. `tests/unit/test_behaviour_profiles.py` checks this for `case_001`.

## 4. Important distinctions

1. **Case record vs player discovery:** A clue in `clues.json` exists in the case; it is not necessarily discovered by a player.
2. **Fact relationship vs fact authorization:** A clue may relate to a fact, but the fact is not automatically authorized for every NPC.
3. **Known vs unlocked:** NPC knowledge says who may know a fact; progression rules say when a stage-gated fact becomes available. Both checks apply.
4. **Secret vs unknown:** A secret is known-but-concealed; unknown means the NPC must not claim knowledge.
5. **Authored stage order:** The order of `stages` is the progression order. Do not sort stages alphabetically.

## 5. Adding a new case

1. Create `case_data/<new_case_id>/`.
2. Author `case.json` and all five Case Engine files: suspects, facts, clues and timeline.
3. Ensure every ID referenced in `case.json` matches exactly one record and every cross-reference resolves.
4. Author `progression.json`; define a reachable initial stage and non-deadlocking prerequisites.
5. Author `npc_knowledge.json` with one entry for every suspect in the case.
6. Author `resolution.json`; without it the case loads but cannot be solved. Add `guard_terms.json` and `fallback_lines.json` for `API_REPLY_VALIDATION`; without valid guard terms every reply is a fallback line when it is on.
7. Be explicit about known, unknown and secret facts.
8. Add evidence reactions only when the case narrative supports the reaction.
9. Define strict reaction limits to prevent invention.
10. Load with `CaseEngine.load(new_case_id)`.
11. Build `ProgressionManager.from_engine(engine)` to validate the progression and NPC knowledge files too.
12. Add tests for data loading, stage unlocks, NPC authorization and clue confrontation behavior.

## 6. Authoring and review checklist

- [ ] IDs are unique, stable and consistently referenced.
- [ ] `case.json` ID lists match the record arrays.
- [ ] No unknown JSON fields or duplicate object keys.
- [ ] Every clue-to-fact, fact-to-entity, stage-to-clue/fact/suspect and reaction reference resolves.
- [ ] Initial stage has no prerequisites.
- [ ] Later stages are reachable in order.
- [ ] Each suspect has an NPC knowledge entry.
- [ ] Unknown facts are not accidentally placed in known/secret lists.
- [ ] Reactions do not reveal facts outside the suspect's knowledge or stage authorization.
- [ ] New schema fields are implemented in shared contracts and loaders before data starts using them.
- [ ] Spoiler facts are gated (by a stage, a clue link or an NPC secret). Any un-gated fact counts as public and is shown by `GET /cases/{id}/facts`.
- [ ] Every timeline timestamp ends with a certainty tag.

### Quick validation

```powershell
cd backend
python -c "from src.case_engine import CaseEngine; from src.progression import ProgressionManager; e = CaseEngine.load('case_001'); ProgressionManager.from_engine(e); print(e)"
```