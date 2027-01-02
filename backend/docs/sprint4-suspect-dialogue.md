# Sprint 4 suspect dialogue contract

The JSON dialogue endpoint and the final SSE `done` event return the same dialogue data. Send the existing free-text `message`, `npc_id`, optional discovered `presented_clue_ids` and optional `expected_revision`. Render `npc_response` as the suspect's line.

| Field | Meaning |
| --- | --- |
| `expression` | Always one of `neutral`, `happy`, `nervous`, `sad`, `confused` or `angry`. Use it for the portrait. Fallback and ordinary conversation use `neutral`. For multiple clues, the first eligible presented reaction in request order supplies the expression. |
| `evidence_reaction_consumed` | True when this turn newly records at least one one-time reaction for this suspect. |
| `consumed_clue_ids` | The presented IDs whose one-time reactions were newly recorded, in request order. Track these per suspect. A clue remains available as evidence. |
| `is_fallback` | A safe deflection. Consumption is false and the ID list is empty. |

A valid model reply can have an empty consumption list. Examples include ordinary conversation, an unrelated clue, a stage-gated reaction, repeatable evidence and a previously delivered one-time reaction. The signal records a game-state transition. The model may phrase an admission differently from its authored prompt.

## Case 001 handoff

Progression owns eligibility. The playable case uses Anaya's phone record (`clue_017`), Kabir's Monday visit and dinner time (`clue_014`, `clue_016`), and Nisha's thread discrepancy (`clue_018`) to qualify their earlier accounts. The backend passes the current position, authorised facts and recent conversation to the dialogue generator. Committed admissions remain available in later conversations. Portraits use the authored expression on the eligible reaction. A case without portrait metadata defaults to neutral.

The current case marks Anaya unavailable on entering Stage 5, when the death event occurs. Both dialogue routes return HTTP 409 with `SUSPECT_GONE`. Her earlier messages remain accessible through session history.

Question hints have no backend transport in this contract. The UI can submit an editable, spoiler-free local prompt as ordinary free text. Dynamic hints, refresh timing and catalogue matching require coordination with the disclosure owner and Integration through F-026-01 / F-026-04. The response additions above are proposed for that review.

Run the contract checks from the repository root with `python -m pytest backend/tests/api/test_dialogue.py backend/tests/api/test_red_thread_playthrough.py backend/tests/unit/test_authored_lies.py -q`. The playthrough tests use the playable case and a deterministic model stand-in.
