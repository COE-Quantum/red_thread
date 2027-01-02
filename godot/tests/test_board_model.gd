extends BoardTestSuite
## The board's rules, without any UI.


static func clue(id: String, type: String = "document") -> Dictionary:
	return {
		"clue_id": id, "title": "Title " + id, "description": "Text " + id, "clue_type": type, "source": "Desk",
	}


static func groups() -> Dictionary:
	return {
		"stages": [
			{"stage_id": "s1", "title": "The Study", "index": 1},
			{"stage_id": "s2", "title": "Forensics", "index": 2},
		],
		"suspects": [{"suspect_id": "p1", "name": "Anaya"}, {"suspect_id": "p2", "name": "Kabir"}],
		"clues": [
			{"clue_id": "a", "stage_id": "s1", "suspect_ids": []},
			{"clue_id": "b", "stage_id": "s1", "suspect_ids": ["p1"]},
			{"clue_id": "c", "stage_id": "s2", "suspect_ids": ["p1", "p2"]},
		],
	}


static func three_cards() -> BoardModel:
	var model := BoardModel.new()
	model.load_state([clue("a"), clue("b", "witness_statement"), clue("c")], {"groups": groups()})
	return model


## Counts how often the model says "the player's work changed".
func count_changes(model: BoardModel) -> Array[int]:
	var count: Array[int] = [0]
	model.changed.connect(func() -> void: count[0] += 1)
	return count


# ------------------------------------------------------------------ cards (RT-019-02)
func test_one_card_per_discovered_clue() -> void:
	var model := three_cards()
	check_equal(model.cards.keys(), ["a", "b", "c"], "card ids")
	check_equal(model.cards["a"].title, "Title a", "title")
	check_equal(model.cards["c"].stage_id, "s2", "stage")
	check_equal(model.cards["c"].suspect_ids, ["p1", "p2"], "people")


func test_saved_positions_are_used_and_new_cards_get_a_free_place() -> void:
	var model := BoardModel.new()
	var added := model.load_state([clue("a"), clue("b")], {"cards": [{"clue_id": "a", "x": 40, "y": 40}]})
	check_equal(added, ["b"], "only b had no saved place")
	check_equal(model.cards["a"].position, Vector2(40, 40), "saved position")
	check(not model.card_rect("a").intersects(model.card_rect("b")), "the new card does not cover the old one")


func test_reopening_adds_new_clues_without_moving_or_duplicating() -> void:
	var model := three_cards()
	model.move_card("a", Vector2(700, 500))
	var before: Dictionary = model.to_document()
	var added := model.sync_clues([clue("a"), clue("b"), clue("c"), clue("d")], groups())
	check_equal(added, ["d"], "added")
	check_equal(model.cards.size(), 4, "no duplicates")
	check_equal(model.to_document()["cards"].slice(0, 3), before["cards"], "old cards stayed put")
	check_equal(model.sync_clues([clue("a"), clue("b"), clue("c"), clue("d")], groups()), [], "nothing new")


func test_the_same_clue_twice_in_one_answer_makes_one_card() -> void:
	var model := BoardModel.new()
	check_equal(model.load_state([clue("a"), clue("a")], {}), ["a"], "added")


func test_fifty_three_cards_never_overlap() -> void:
	var clues: Array = []
	for n: int in 53:
		clues.append(clue("clue_%03d" % n))
	var model := BoardModel.new()
	model.load_state(clues, {})
	var ids: Array = model.cards.keys()
	var overlaps: int = 0
	for i: int in ids.size():
		for j: int in range(i + 1, ids.size()):
			if model.card_rect(ids[i]).intersects(model.card_rect(ids[j])):
				overlaps += 1
	check_equal(overlaps, 0, "overlapping pairs")


func test_a_few_cards_make_a_block_not_a_long_row() -> void:
	var clues: Array = []
	for n: int in 9:
		clues.append(clue("c%d" % n))
	var model := BoardModel.new()
	model.load_state(clues, {})
	var area: Rect2 = model.card_rect("c0")
	for id: String in model.cards:
		area = area.merge(model.card_rect(id))
	check(area.size.x / area.size.y < 2.5, "shape is %s" % area.size)


func test_moving_a_card() -> void:
	var model := three_cards()
	var changes := count_changes(model)
	model.move_card("b", Vector2(12.4, -7.6))
	check_equal(model.cards["b"].position, Vector2(12, -8), "whole pixels")
	model.move_card("b", Vector2(12, -8))
	check_equal(changes[0], 1, "no change, no save")
	model.move_card("b", Vector2(1e9, 0))
	check_equal(model.cards["b"].position.x, 20000, "kept inside what the backend accepts")


# ------------------------------------------------------------- selection and connections (RT-019-04)
func test_selection_keeps_the_order_and_toggles() -> void:
	var model := three_cards()
	for id: String in ["c", "a", "b", "a"]:
		model.toggle_selected(id)
	check_equal(model.selection, ["c", "b"], "selection")
	model.toggle_selected("unknown")
	check_equal(model.selection, ["c", "b"], "unknown cards are ignored")
	model.clear_selection()
	check_equal(model.selection, [], "cleared")


func test_two_cards_are_connected_with_each_type() -> void:
	var model := three_cards()
	model.toggle_selected("a")
	model.toggle_selected("b")
	for type: String in ["supports", "contradicts", "same_source", "related_to"]:
		check_equal(model.connect_selected(type), 1, type)
	check_equal(model.connections[0], {"from": "a", "to": "b", "type": "supports"}, "first to second")
	check_equal(model.connections.size(), 4, "different types may join the same two cards")
	check_equal(model.connect_selected("proves"), 0, "unknown type")


func test_more_cards_are_each_connected_to_the_last_one() -> void:
	var model := three_cards()
	for id: String in ["a", "b", "c"]:
		model.toggle_selected(id)
	check_equal(model.connect_selected("supports"), 2, "added")
	check_equal(model.connections, [
		{"from": "a", "to": "c", "type": "supports"}, {"from": "b", "to": "c", "type": "supports"},
	], "a and b support c")


func test_one_card_cannot_be_connected() -> void:
	var model := three_cards()
	var changes := count_changes(model)
	model.toggle_selected("a")
	check_equal(model.connect_selected("supports"), 0, "added")
	check_equal(changes[0], 0, "changes")


func test_a_connection_is_not_repeated() -> void:
	var model := three_cards()
	model.toggle_selected("a")
	model.toggle_selected("b")
	model.connect_selected("contradicts")
	model.clear_selection()
	model.toggle_selected("b")
	model.toggle_selected("a")
	check_equal(model.connect_selected("contradicts"), 0, "the same link turned around")
	check_equal(model.connections.size(), 1, "connections")


func test_supports_can_be_turned_around() -> void:
	var model := three_cards()
	model.toggle_selected("a")
	model.toggle_selected("b")
	model.connect_selected("supports")
	model.clear_selection()
	model.toggle_selected("b")
	model.toggle_selected("a")
	check_equal(model.connect_selected("supports"), 1, "changed")
	check_equal(model.connections, [{"from": "b", "to": "a", "type": "supports"}], "now b supports a")


func test_removing_a_connection() -> void:
	var model := three_cards()
	model.toggle_selected("a")
	model.toggle_selected("b")
	model.connect_selected("supports")
	model.connect_selected("related_to")
	model.remove_connection({"from": "a", "to": "b", "type": "supports"})
	check_equal(model.connections, [{"from": "a", "to": "b", "type": "related_to"}], "left")


func test_connections_stop_at_the_backend_limit() -> void:
	var clues: Array = []
	for n: int in 60:
		clues.append(clue("c%d" % n))
	var model := BoardModel.new()
	model.load_state(clues, {})
	for n: int in 60:
		model.toggle_selected("c%d" % n)
	for type: String in BoardModel.CONNECTION_TYPES:
		model.connect_selected(type)
	check_equal(model.connections.size(), BoardModel.MAX_CONNECTIONS, "connections")


# ---------------------------------------------------------- filters and groups (RT-019-03)
func test_filters_by_stage_type_and_person() -> void:
	var model := three_cards()
	model.set_filter("stage", "s1")
	check_equal(model.visible_ids(), ["a", "b"], "stage")
	model.set_filter("type", "witness_statement")
	check_equal(model.visible_ids(), ["b"], "stage and type together")
	model.clear_filters()
	model.set_filter("person", "p1")
	check_equal(model.visible_ids(), ["b", "c"], "a card can be about several people")
	model.set_filter("person", BoardModel.NOBODY)
	check_equal(model.visible_ids(), ["a"], "names nobody")
	model.set_filter("person", "")
	check_equal(model.visible_ids(), ["a", "b", "c"], "all")


func test_filter_options_come_from_the_cards() -> void:
	var model := three_cards()
	check_equal(model.filter_options("stage"), [
		{"value": "s1", "label": "1. The Study", "count": 2}, {"value": "s2", "label": "2. Forensics", "count": 1},
	], "stages")
	check_equal(model.filter_options("type"), [
		{"value": "document", "label": "Document", "count": 2},
		{"value": "witness_statement", "label": "Witness Statement", "count": 1},
	], "types")
	check_equal(model.filter_options("person"), [
		{"value": "p1", "label": "Anaya", "count": 2}, {"value": "p2", "label": "Kabir", "count": 1},
		{"value": BoardModel.NOBODY, "label": "No one named", "count": 1},
	], "people")


func test_a_filter_does_not_leave_hidden_cards_selected() -> void:
	var model := three_cards()
	model.toggle_selected("a")
	model.toggle_selected("c")
	model.set_filter("stage", "s1")
	check_equal(model.selection, ["a"], "selection")


func test_grouping_is_a_view_that_never_changes_the_saved_board() -> void:
	var model := three_cards()
	var before: Dictionary = model.to_document()
	var changes := count_changes(model)
	var view: Dictionary = model.grouped_view("person")
	var titles: Array = view["headers"].map(func(h: Dictionary) -> String: return h["title"])
	check_equal(titles, ["Anaya", "Several people", "No one named"], "columns; c names two people")
	check_equal(view["positions"].size(), 3, "every card has a place")
	check_equal(model.to_document(), before, "saved board")
	check_equal(changes[0], 0, "changes")


func test_many_groups_wrap_instead_of_one_endless_row() -> void:
	var clues: Array = []
	for n: int in 24:
		clues.append(clue("c%d" % n, "type_%02d" % (n / 2)))
	var model := BoardModel.new()
	model.load_state(clues, {})
	var view: Dictionary = model.grouped_view("type")
	var places: Array = view["positions"].values()
	var area := Rect2(places[0], BoardModel.CARD_SIZE)
	for place: Vector2 in places:
		area = area.merge(Rect2(place, BoardModel.CARD_SIZE))
	check(area.size.x / area.size.y < 3.0, "shape is %s" % area.size)
	for a: int in places.size():
		for b: int in a:
			check(not Rect2(places[a], BoardModel.CARD_SIZE).intersects(Rect2(places[b], BoardModel.CARD_SIZE)), "overlap")
	check_equal(view["headers"].size(), 12, "headers")
	check_equal(view["headers"][0]["width"], BoardModel.CARD_SIZE.x, "a header is as wide as its group")


func test_grouping_shows_only_filtered_cards() -> void:
	var model := three_cards()
	model.set_filter("stage", "s2")
	check_equal(model.grouped_view("stage")["positions"].keys(), ["c"], "cards")


func test_unknown_stage_still_shows_the_card() -> void:
	var model := BoardModel.new()
	model.load_state([clue("a")], {})
	check_equal(model.filter_options("stage"), [
		{"value": BoardModel.NOBODY, "label": "Unknown stage", "count": 1},
	], "options")
	check_equal(model.grouped_view("stage")["positions"].keys(), ["a"], "cards")


# ------------------------------------------------------------ saving and submitting
func test_saved_board_round_trips() -> void:
	var model := three_cards()
	model.move_card("a", Vector2(900, 33))
	model.toggle_selected("a")
	model.toggle_selected("c")
	model.connect_selected("same_source")
	var document: Dictionary = JSON.parse_string(JSON.stringify(model.to_document()))
	var copy := BoardModel.new()
	check_equal(copy.load_state([clue("a"), clue("b"), clue("c")], document), [], "nothing needed a new place")
	check_equal(copy.to_document(), model.to_document(), "copy")


func test_saved_items_for_unknown_clues_are_dropped() -> void:
	var model := BoardModel.new()
	model.load_state([clue("a")], {
		"cards": [{"clue_id": "ghost", "x": 0, "y": 0}],
		"connections": [{"from": "a", "to": "ghost", "type": "supports"}],
	})
	check_equal(model.cards.keys(), ["a"], "cards")
	check_equal(model.connections, [], "connections")


func test_loading_replaces_the_old_board() -> void:
	var model := three_cards()
	model.toggle_selected("a")
	model.load_state([clue("b")], {"cards": [{"clue_id": "b", "x": 5, "y": 6}]})
	check_equal(model.cards.keys(), ["b"], "cards")
	check_equal(model.selection, [], "selection")


func test_submission_has_the_selected_clues_and_only_their_connections() -> void:
	var model := three_cards()
	for id: String in ["a", "b", "c"]:
		model.toggle_selected(id)
	model.connect_selected("supports")
	model.toggle_selected("b")
	check_equal(model.submission("conclusion_1", 12), {
		"conclusion_id": "conclusion_1", "clue_ids": ["a", "c"],
		"connections": [{"from": "a", "to": "c", "type": "supports"}], "expected_revision": 12,
	}, "payload")
