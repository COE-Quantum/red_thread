# Suspect response contract (RT-024-11): DRAFT for review

Status: **proposal**. Only the parts marked "live" exist in the API today. The current response is documented in
`api_documentation.md`, "NPC dialogue".

## Rules

1. Changes only add fields. Existing fields keep their names, types and meaning.
2. Clients ignore fields they do not know.
3. The streamed `done` event carries the same object as `POST /sessions/{id}/dialogue`.

## Fields a client uses

| Field | Status | Meaning |
|---|---|---|
| `npc_response` | live | Everything the suspect says, including the reaction to evidence. |
| `is_fallback` | live | `true`: a safe deflection line was used, so the evidence was not reacted to and can be presented again. |
| `state.interviewed_suspect_ids` | live | Suspects whose interview is complete. Set by `POST /sessions/{id}/interviews/{suspect_id}/complete`, never by a dialogue turn. |
| `suspect_reaction` | proposed | How the suspect looks this turn. Below. |
| Clue counts and status | open | Owned by RT-024-04 and RT-024-05. |

## `suspect_reaction` (proposed)

```json
"suspect_reaction": { "expression": "defensive", "clue_ids": ["clue_014"] }
```

- `expression`: `neutral`, `guarded`, `defensive`, `frightened`, `controlled`, `sarcastic` or `evasive`. Treat anything else as `neutral`.
- There is no `lying` value: it would tell the player when a suspect lies. A lying suspect shows a normal expression
  such as `controlled`, `guarded` or `evasive`, and truthful suspects can show these too.
- `clue_ids`: the clues presented this turn that caused the reaction. Empty when the suspect is only showing their
  normal expression (`baseline_expression` in `behaviour_profiles.json`).
- On a fallback line: the normal expression and empty `clue_ids`.

**Never sent to the client:** `reaction_type`, `emotional_response`, `stated_position`, `limits` and concealed fact
IDs. A value such as `conceal` would tell the player that the suspect is hiding something.

## Open questions

| Question | For |
|---|---|
| Is this list of seven expressions final, without `lying`? | Interrogation Team (Godot UI) |
| Names and location of per-suspect total, revealed and remaining counts: in this response or a separate endpoint? | Ananya (RT-024-04, 05) |
| Does `remaining` tell the player too much about undiscovered clues? | Ananya, Godot UI |
| Does any conversation progress or contradiction result need to be returned per turn? | Khushi (RT-024-08, 12) |
| Will suspect IDs stay `suspect_001` to `suspect_003`? | Khushi (RT-024-01) |
