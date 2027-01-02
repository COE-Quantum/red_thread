class_name BoardCard
extends RefCounted
## One discovered clue on the board. Only [member position] is the player's work and gets saved.

var clue_id: String
var title: String
var description: String
var clue_type: String
var source: String
var stage_id: String  ## Empty when the backend did not say.
var suspect_ids: Array[String] = []  ## People the clue's text names.
var position: Vector2


## Copies the clue's texts from one item of [code]GET /sessions/{id}/clues[/code].
func describe(clue: Dictionary) -> void:
	clue_id = clue["clue_id"]
	title = clue.get("title", clue_id)
	description = clue.get("description", "")
	clue_type = clue.get("clue_type", "")
	source = clue.get("source", "")
