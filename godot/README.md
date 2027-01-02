# Red Thread: Godot client

So far this holds one screen: the deduction board (RT-019-01 to 04 and RT-019-10). It needs Godot 4.7.2.

The project's place (`godot/`, with the board in `godot/board/`) is an assumption until the teams agree on one
client project. The board uses no autoload and no input map. Its scripts load files by `res://board/…`, so keep
the folder at that path when you move it.

## Run

`godot` stands for your Godot 4.7.2 executable. Run from the repository root. The first time, import the project:

```powershell
godot --headless --path godot --import
```

Placeholder clues, no backend, nothing saved:

```powershell
godot --path godot
```

A real session (the backend must be running; board data survives its restart only with `API_SESSION_STORE=sqlite`):

```powershell
godot --path godot -- --session=<session_id> --api=http://127.0.0.1:8000/api/v1
```

## Test

```powershell
godot --headless --path godot res://tests/run_tests.tscn
```

The exit code is 1 if a test fails. Headless tests cannot see what is drawn, so look at the demo after changing
how cards or threads are drawn.

`tests/live_backend_check.tscn` checks saving against a running backend. The session needs at least 6 discovered
clues. Run it with `--change`, restart the backend, and run it without: the `BOARD` line must be the same.

```powershell
godot --path godot res://tests/live_backend_check.tscn -- --session=<session_id> --change
```

## How to use the board

| Player action | Result |
|---|---|
| Drag a card | Moves it; saved shortly after |
| Click cards, then a connection button | Connects every selected card to the one selected last |
| Click one card | Shows its full text and its connections, which can be removed there |
| Drag the background, turn the wheel | Moves the view, zooms |
| "Show" lists | Filter by stage, clue type and person |
| "Group by" | Sorts the cards into groups. Only a view: the player's own layout is kept |

## For the other teams

**Team A, opening the board.** Add `res://board/deduction_board.tscn` to your scene:

```gdscript
board.closed.connect(_on_board_closed)
await board.open(HttpBoardDataSource.new(api_url, session_id))
```

`closed` is emitted after the board was saved, or when the player chose to leave without saving. Call `open()`
again to reopen it. Call `refresh()` if the player finds a clue while the board is open.

**Team E, art.** Set `type_art` on the board: one `Texture2D` per clue type, such as `"document"`. A type without a
picture shows a coloured block. The look of the cards is in `board/ui/clue_card.tscn` and `board/ui/board_style.gd`.

**Team F, backend layer.** Extend `BoardDataSource` (`load_board()` and `save_board()`) and pass that to `open()`.
`HttpBoardDataSource` is only a small stand-in for the board's own calls.

**Submitting (RT-019-05 to 09).** Pass the choices with `set_conclusions([{"conclusion_id", "text"}])`. The board then
emits `deduction_submitted` and does nothing else with it. The format is a proposal, not agreed yet:

```json
{
  "conclusion_id": "…",
  "clue_ids": ["clue_008", "clue_016"],
  "connections": [{"from": "clue_008", "to": "clue_016", "type": "supports"}],
  "expected_revision": 12
}
```

`clue_ids` are the selected cards, and `connections` those between them. `expected_revision` is the game revision,
not the board revision. Submitted deductions are not stored yet; see the
[proposal](docs/submitted_deductions_proposal.md).
