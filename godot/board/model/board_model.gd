class_name BoardModel
extends RefCounted
## The deduction board: cards, connections, selection and filters. No UI and no network.
##
## A connection is a Dictionary [code]{"from", "to", "type"}[/code], exactly as the backend stores it.

signal changed  ## The player's work changed (a position or a connection) and needs saving.

const CONNECTION_TYPES: Array[String] = ["supports", "contradicts", "same_source", "related_to"]
const MAX_CONNECTIONS: int = 120  ## Limits of PUT /sessions/{id}/board.
const MAX_COORDINATE: float = 20000.0

const CARD_SIZE := Vector2(220, 132)
const GAP: float = 28.0  ## Space between cards the board places itself.
const HEADER_HEIGHT: float = 84.0  ## Room for two lines.
const NOBODY: String = "-"  ## Filter value: cards that name no one, or whose stage is unknown.
const _SEVERAL: String = "+"

var cards: Dictionary[String, BoardCard] = {}  ## In the order the clues were discovered.
var connections: Array[Dictionary] = []
var selection: Array[String] = []  ## In the order the player picked the cards.

var _stages: Array = []
var _suspects: Array = []
var _filters: Dictionary[String, String] = {}  ## "stage", "type" or "person" to the wanted value.


# ------------------------------------------------------------------------------ cards
## Replaces everything with a saved board. Returns the clues that had no saved place yet.
func load_state(clues: Array, board: Dictionary) -> Array[String]:
	cards.clear()
	connections.clear()
	selection.clear()
	var places: Dictionary = {}
	for item: Dictionary in board.get("cards", []):
		places[item["clue_id"]] = Vector2(item["x"], item["y"])
	# Saved cards first, so that a new card is never placed on top of one.
	for clue: Dictionary in clues:
		if places.has(clue["clue_id"]):
			_add_card(clue, places[clue["clue_id"]])
	var added := sync_clues(clues, board.get("groups", {}))
	for link: Dictionary in board.get("connections", []):
		if cards.has(link["from"]) and cards.has(link["to"]):
			connections.append({"from": link["from"], "to": link["to"], "type": link["type"]})
	return added


## Adds a card for every clue that has none. Existing cards keep their place.
func sync_clues(clues: Array, groups: Dictionary) -> Array[String]:
	var added: Array[String] = []
	# About as wide as the screen's shape for this many cards, so a few cards stay large.
	var columns: int = clampi(ceili(sqrt(clues.size()) * 1.2), 3, 9)
	for clue: Dictionary in clues:
		var id: String = clue["clue_id"]
		if cards.has(id):
			cards[id].describe(clue)
		else:
			_add_card(clue, _free_place(columns))
			added.append(id)
	_stages = groups.get("stages", [])
	_suspects = groups.get("suspects", [])
	for item: Dictionary in groups.get("clues", []):
		if cards.has(item["clue_id"]):
			var card: BoardCard = cards[item["clue_id"]]
			card.stage_id = item["stage_id"]
			card.suspect_ids.assign(item["suspect_ids"])
	return added


func move_card(clue_id: String, to: Vector2) -> void:
	var limit := Vector2(MAX_COORDINATE, MAX_COORDINATE)
	var place := to.round().clamp(-limit, limit)
	if cards[clue_id].position == place:
		return
	cards[clue_id].position = place
	changed.emit()


func card_rect(clue_id: String) -> Rect2:
	return Rect2(cards[clue_id].position, CARD_SIZE)


func _add_card(clue: Dictionary, place: Vector2) -> void:
	var card := BoardCard.new()
	card.describe(clue)
	card.position = place
	cards[card.clue_id] = card


## The first place in a grid, row by row, that touches no card.
func _free_place(columns: int) -> Vector2:
	var slot: int = 0
	while true:
		var place := _slot(slot % columns, slot / columns)
		var wanted := Rect2(place, CARD_SIZE)
		if not cards.keys().any(func(id: String) -> bool: return card_rect(id).intersects(wanted)):
			return place
		slot += 1
	return Vector2.ZERO


static func _slot(column: int, row: int) -> Vector2:
	return Vector2(GAP, GAP) + Vector2(column, row) * (CARD_SIZE + Vector2(GAP, GAP))


# ---------------------------------------------------------- selection and connections
func toggle_selected(clue_id: String) -> void:
	if selection.has(clue_id):
		selection.erase(clue_id)
	elif cards.has(clue_id):
		selection.append(clue_id)


func clear_selection() -> void:
	selection.clear()


## Connects every selected card to the one selected last ("these support that").
## Returns how many connections were added or turned around.
func connect_selected(type: String) -> int:
	if type not in CONNECTION_TYPES or selection.size() < 2:
		return 0
	var target: String = selection.back()
	var count: int = 0
	for source: String in selection.slice(0, -1):
		var link: Dictionary = {"from": source, "to": target, "type": type}
		var turned: Dictionary = {"from": target, "to": source, "type": type}
		if connections.has(link):
			continue
		if connections.has(turned):
			if type != "supports":
				continue  # Only "supports" has a direction that means something.
			connections.erase(turned)
		elif connections.size() >= MAX_CONNECTIONS:
			break
		connections.append(link)
		count += 1
	if count > 0:
		changed.emit()
	return count


func remove_connection(link: Dictionary) -> void:
	if connections.has(link):
		connections.erase(link)
		changed.emit()


# ------------------------------------------------------------------ filters and groups
## [param key] is "stage", "type" or "person"; an empty [param value] shows all.
func set_filter(key: String, value: String) -> void:
	_filters.erase(key)
	if value != "":
		_filters[key] = value
	selection = selection.filter(is_visible)


func clear_filters() -> void:
	_filters.clear()


func is_visible(clue_id: String) -> bool:
	for key: String in _filters:
		if _filters[key] not in _values(cards[clue_id], key):
			return false
	return true


func visible_ids() -> Array[String]:
	return cards.keys().filter(is_visible)


## Every value the cards have for [param key]: [code][{"value", "label", "count"}][/code].
func filter_options(key: String) -> Array[Dictionary]:
	var counts: Dictionary[String, int] = {}
	for card: BoardCard in cards.values():
		for value: String in _values(card, key):
			counts[value] = counts.get(value, 0) + 1
	var options: Array[Dictionary] = []
	for value: String in _ordered(counts.keys(), key):
		options.append({"value": value, "label": _label(value, key), "count": counts[value]})
	return options


## Where to show the visible cards when they are grouped, one block of columns per group:
## [code]{"positions": {clue_id: Vector2}, "headers": [{"title", "position", "width"}]}[/code].
## Only a view: the places the player chose are not touched.
func grouped_view(key: String) -> Dictionary:
	var members: Dictionary[String, Array] = {}
	for id: String in visible_ids():
		var values := _values(cards[id], key)
		var group: String = values[0] if values.size() == 1 else _SEVERAL
		members.get_or_add(group, []).append(id)
	# Rows of groups, about as wide as the screen's shape for this many cards.
	var row_width: int = clampi(ceili(sqrt(visible_ids().size()) * 1.4), 4, 11)
	var positions: Dictionary[String, Vector2] = {}
	var headers: Array[Dictionary] = []
	var column: int = 0
	var top: float = 0.0
	var tallest: int = 0  ## Of the groups in this row, in cards.
	for group: String in _ordered(members.keys(), key):
		# Big groups get more columns, so that no column is endless.
		var width: int = ceili(members[group].size() / 4.0)
		if column > 0 and column + width > row_width:
			top += HEADER_HEIGHT + tallest * (CARD_SIZE.y + GAP) + GAP
			column = 0
			tallest = 0
		headers.append({
			"title": _label(group, key), "position": _slot(column, 0) + Vector2(0, top),
			"width": width * (CARD_SIZE.x + GAP) - GAP,
		})
		for index: int in members[group].size():
			positions[members[group][index]] = (
				_slot(column + index % width, index / width) + Vector2(0, top + HEADER_HEIGHT)
			)
		tallest = maxi(tallest, ceili(members[group].size() / float(width)))
		column += width
	return {"positions": positions, "headers": headers}


func _values(card: BoardCard, key: String) -> Array[String]:
	match key:
		"stage":
			return [card.stage_id if card.stage_id else NOBODY]
		"type":
			return [card.clue_type]
	if card.suspect_ids.is_empty():
		return [NOBODY]
	return card.suspect_ids


## Stages and people in the order the backend lists them, clue types by name; special groups last.
func _ordered(values: Array, key: String) -> Array:
	if key == "type":
		values.sort()
		return values
	var order: Array = []
	if key == "stage":
		order = _stages.map(func(stage: Dictionary) -> String: return stage["stage_id"])
	else:
		order = _suspects.map(func(suspect: Dictionary) -> String: return suspect["suspect_id"])
	var known: Array = order.filter(func(value: String) -> bool: return value in values)
	for value: String in [_SEVERAL, NOBODY]:
		if value in values:
			known.append(value)
	return known + values.filter(func(value: String) -> bool: return value not in known)


func _label(value: String, key: String) -> String:
	match key:
		"type":
			return value.capitalize()
		"stage":
			for stage: Dictionary in _stages:
				if stage["stage_id"] == value:
					return "%d. %s" % [stage["index"], stage["title"]]
			return "Unknown stage"
	for suspect: Dictionary in _suspects:
		if suspect["suspect_id"] == value:
			return suspect["name"]
	return {NOBODY: "No one named", _SEVERAL: "Several people"}.get(value, value)


# -------------------------------------------------------------- saving and submitting
## The part of the board that is saved: the body of [code]PUT /sessions/{id}/board[/code].
func to_document() -> Dictionary:
	var saved_cards: Array[Dictionary] = []
	for card: BoardCard in cards.values():
		saved_cards.append({"clue_id": card.clue_id, "x": int(card.position.x), "y": int(card.position.y)})
	return {"cards": saved_cards, "connections": connections.duplicate(true)}


## The proposed deduction payload: the selected clues and the connections between them.
func submission(conclusion_id: String, expected_revision: int) -> Dictionary:
	return {
		"conclusion_id": conclusion_id,
		"clue_ids": selection.duplicate(),
		"connections": connections.filter(
			func(link: Dictionary) -> bool: return link["from"] in selection and link["to"] in selection
		),
		"expected_revision": expected_revision,
	}
