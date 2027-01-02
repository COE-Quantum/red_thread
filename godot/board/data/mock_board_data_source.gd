class_name MockBoardDataSource
extends BoardDataSource
## Stands in for the backend in tests and the demo. Follows the rules of the real board endpoint.
## Its clues are placeholders, not case data.

const TYPES: Array[String] = [
	"physical_evidence", "document", "witness_statement", "digital_evidence", "forensic_evidence",
	"financial_record", "circumstantial_evidence",
]
const STAGE_SIZE: int = 6  ## Placeholder clues per stage.

var clues: Array[Dictionary] = []
var revision: int = 0  ## The game revision.
var board: Dictionary = {"board_revision": 0, "cards": [], "connections": []}
var save_count: int = 0
var delay: float = 0.0  ## Seconds each save takes.
var next_error: Dictionary = {}  ## Returned once, instead of the next answer.


static func placeholder_clue(number: int) -> Dictionary:
	return {
		"clue_id": "clue_%03d" % number,
		"title": "Placeholder clue %d" % number,
		"description": "The text of placeholder clue %d. The real text comes from the backend." % number,
		"clue_type": TYPES[number % TYPES.size()],
		"source": "Somewhere in the case",
	}


func discover(clue: Dictionary) -> void:
	clues.append(clue)
	revision += 1


func load_board() -> Dictionary:
	if next_error:
		return _take_error()
	var answer: Dictionary = board.duplicate(true)
	answer["groups"] = _groups()
	return {"ok": true, "clues": clues.duplicate(true), "revision": revision, "board": answer}


func save_board(document: Dictionary, expected_board_revision: int) -> Dictionary:
	if delay > 0:
		await get_tree().create_timer(delay).timeout
	if next_error:
		return _take_error()
	if expected_board_revision != board["board_revision"]:
		return {"ok": false, "code": "BOARD_REVISION_CONFLICT", "message": "The board was saved elsewhere."}
	var known: Array = clues.map(func(clue: Dictionary) -> String: return clue["clue_id"])
	for card: Dictionary in document["cards"]:
		if card["clue_id"] not in known:
			return {"ok": false, "code": "CLUE_NOT_DISCOVERED", "message": "Only discovered clues."}
	save_count += 1
	board = document.duplicate(true)
	board["board_revision"] = expected_board_revision + 1
	return {"ok": true, "board": board.duplicate(true)}


func _take_error() -> Dictionary:
	var error := next_error
	next_error = {}
	return error


func _groups() -> Dictionary:
	var stages: Array[Dictionary] = []
	var items: Array[Dictionary] = []
	for index: int in clues.size():
		var stage: int = index / STAGE_SIZE + 1
		if index % STAGE_SIZE == 0:
			stages.append({"stage_id": "stage_%d" % stage, "title": "Placeholder stage", "index": stage})
		var people: Array = [[], ["person_1"], ["person_2"], ["person_1", "person_2"]][index % 4]
		items.append({"clue_id": clues[index]["clue_id"], "stage_id": "stage_%d" % stage, "suspect_ids": people})
	var suspects: Array[Dictionary] = [
		{"suspect_id": "person_1", "name": "First Person"}, {"suspect_id": "person_2", "name": "Second Person"},
	]
	return {"stages": stages, "suspects": suspects, "clues": items}
