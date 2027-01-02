class_name BoardDataSource
extends Node
## Where the board gets its data. The board knows only these two calls, so Team F's shared
## backend layer (RT-026-02) can replace [HttpBoardDataSource] by extending this class.
##
## Both are awaited. A failure is [code]{"ok": false, "code": String, "message": String}[/code].


## [code]{"ok": true, "clues": Array, "revision": int, "board": Dictionary}[/code]: the discovered
## clues, the game revision, and the answer of [code]GET /sessions/{id}/board[/code].
func load_board() -> Dictionary:
	return {"ok": false, "code": "NOT_IMPLEMENTED", "message": "This data source cannot load a board."}


## Saves the whole board. [code]{"ok": true, "board": Dictionary}[/code], or the error code
## [code]BOARD_REVISION_CONFLICT[/code] if the stored board is not at [param expected_board_revision].
func save_board(_document: Dictionary, _expected_board_revision: int) -> Dictionary:
	return {"ok": false, "code": "NOT_IMPLEMENTED", "message": "This data source cannot save a board."}
