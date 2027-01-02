# Proposal: storing submitted deductions

The open part of RT-019-10. **Nothing here is implemented.** It waits for the validation endpoint (RT-019-06).

## What would be stored

A new field on `GameSession`, next to `board` and `notes`:

```python
deductions: tuple[SubmittedDeduction, ...] = ()
```

| `SubmittedDeduction` field | Meaning |
|---|---|
| `conclusion_id` | What the player concluded |
| `clue_ids` | The clues they used |
| `connections` | `BoardConnection`s between those clues, copied as they were at that moment |
| `submitted_at` | Time, set by the server |
| `result` | The validation result; its shape comes from RT-019-06 |

## Why it is not part of the board

- `PUT /sessions/{id}/board` replaces the whole board with what the client sends. If deductions were in it, a client
  could write its own "correct" result.
- The player can move cards and remove connections later. A submitted deduction must not change with them.

## How it would be written

1. The validation endpoint checks the payload: `expected_revision`, only discovered clues, a known conclusion.
2. It calls one new `GameStateManager` method, which adds the deduction **and** its effects on the game in one write,
   inside the lock. A crash can then never leave a result without its effects.
3. That write raises the game revision, because a deduction changes the game. Saving the board does not.

The field has a default and gets an entry in `session_codec`, so existing saved games still load and
`RECORD_VERSION` stays the same.

## Needed from Anshul (RT-019-05 to 09)

1. Is the payload in [the README](../README.md) right? Are connections part of the check, or only `clue_ids`?
2. The conclusions a player can choose, with IDs and texts, and which endpoint returns them. The list must not
   reveal conclusions the player should not know about yet.
3. The shape of the validation result, and which parts the player may see.
4. Can the same conclusion be submitted again? Are wrong attempts kept, and is there a limit?
5. Who writes the storage part: Anshul with the endpoint, or Pushparaj once 1 to 4 are answered?
