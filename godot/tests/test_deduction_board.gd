extends BoardTestSuite
## The board scene, driven with real mouse events against the mock data source.

const SCENE: PackedScene = preload("res://board/deduction_board.tscn")

var board: DeductionBoard
var mock: MockBoardDataSource


func open_board(clue_count: int = 3) -> void:
	mock = MockBoardDataSource.new()
	for n: int in range(1, clue_count + 1):
		mock.discover(MockBoardDataSource.placeholder_clue(n))
	await open_with(mock)


func open_with(source: BoardDataSource) -> void:
	board = SCENE.instantiate()
	board.autosave_delay = 0.01
	add_child(board)
	await board.open(source)
	await settle()


## Lets the autosave and the layout finish.
func settle() -> void:
	await get_tree().create_timer(0.05).timeout


func card(n: int) -> ClueCardView:
	return board.card_views["clue_%03d" % n]


func at(view: Control) -> Vector2:
	return view.get_global_transform() * (view.size / 2)


func mouse(position: Vector2, pressed: bool, button := MOUSE_BUTTON_LEFT) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = button
	event.pressed = pressed
	event.position = position
	event.global_position = position
	event.button_mask = MOUSE_BUTTON_MASK_LEFT if pressed else 0
	get_viewport().push_input(event, true)


func click(view: Control) -> void:
	mouse(at(view), true)
	mouse(at(view), false)


func drag(from: Vector2, by: Vector2) -> void:
	mouse(from, true)
	for step: int in range(1, 5):
		var event := InputEventMouseMotion.new()
		event.position = from + by * step / 4.0
		event.global_position = event.position
		event.relative = by / 4.0
		event.button_mask = MOUSE_BUTTON_MASK_LEFT
		get_viewport().push_input(event, true)
	mouse(from + by, false)


func saved_card(id: String) -> Dictionary:
	for item: Dictionary in mock.board["cards"]:
		if item["clue_id"] == id:
			return item
	return {}


# --------------------------------------------------------------------------- cards
func test_shows_one_card_per_discovered_clue() -> void:
	await open_board(3)
	check_equal(board.card_views.keys(), ["clue_001", "clue_002", "clue_003"], "cards")
	check_equal(mock.board["cards"].size(), 3, "the first places are saved too")


func test_reopening_keeps_places_and_adds_the_new_clue() -> void:
	await open_board(2)
	board.model.move_card("clue_001", Vector2(900, 400))
	await settle()
	board.queue_free()
	mock.reparent(self)
	mock.discover(MockBoardDataSource.placeholder_clue(3))
	await open_with(mock)
	check_equal(board.card_views.size(), 3, "cards")
	check_equal(board.model.cards["clue_001"].position, Vector2(900, 400), "place")


func test_refresh_adds_a_clue_found_while_the_board_is_open() -> void:
	await open_board(1)
	board.model.move_card("clue_001", Vector2(500, 300))
	mock.discover(MockBoardDataSource.placeholder_clue(2))
	await board.refresh()
	check_equal(board.card_views.keys(), ["clue_001", "clue_002"], "cards")
	check_equal(board.model.cards["clue_001"].position, Vector2(500, 300), "place")


# --------------------------------------------------------------- drag and selection
func test_dragging_a_card_moves_and_saves_it() -> void:
	await open_board(3)
	var before: Vector2 = board.model.cards["clue_001"].position
	var saves: int = mock.save_count
	drag(at(card(1)), Vector2(0, 200))
	var moved: Vector2 = board.model.cards["clue_001"].position - before
	check(moved.y > 150 and absf(moved.x) < 2, "moved by %s" % moved)
	check_equal(board.model.selection, [], "a drag is not a click")
	await settle()
	check_equal(mock.save_count, saves + 1, "one drag, one save")
	check_equal(saved_card("clue_001")["y"], board.model.cards["clue_001"].position.y, "saved place")


func test_dragging_the_background_moves_the_view_not_the_cards() -> void:
	await open_board(1)
	var place: Vector2 = board.model.cards["clue_001"].position
	var on_screen: Vector2 = at(card(1))
	drag(on_screen + Vector2(0, 250), Vector2(80, 30))
	check(at(card(1)).distance_to(on_screen + Vector2(80, 30)) < 2, "the view moved")
	check_equal(board.model.cards["clue_001"].position, place, "place")


func test_the_wheel_zooms_around_the_mouse() -> void:
	await open_board(3)
	var spot: Vector2 = at(card(2))
	mouse(spot, true, MOUSE_BUTTON_WHEEL_DOWN)
	check(card(2).get_global_transform().get_scale().x < 1.0, "smaller")
	check(at(card(2)).distance_to(spot) < 2, "the card under the mouse stays there")


func test_small_cards_show_only_a_large_title() -> void:
	await open_board(1)
	check(card(1).get_node("%Source").visible, "all texts at full size")
	for step: int in 8:
		mouse(at(card(1)), true, MOUSE_BUTTON_WHEEL_DOWN)
	check(not card(1).get_node("%Source").visible, "only the title when zoomed out")


# --------------------------------------------------------------------- connections
func test_clicking_cards_and_a_type_connects_them() -> void:
	await open_board(3)
	click(card(1))
	click(card(3))
	check_equal(board.model.selection, ["clue_001", "clue_003"], "selection")
	board.get_node("%Connect_contradicts").pressed.emit()
	await settle()
	check_equal(mock.board["connections"], [{"from": "clue_001", "to": "clue_003", "type": "contradicts"}], "saved")


func test_connecting_needs_two_cards() -> void:
	await open_board(2)
	check(board.get_node("%Connect_supports").disabled, "nothing selected")
	click(card(1))
	check(board.get_node("%Connect_supports").disabled, "one card")
	click(card(2))
	check(not board.get_node("%Connect_supports").disabled, "two cards")


func test_a_connection_can_be_removed_from_the_details() -> void:
	await open_board(2)
	click(card(1))
	click(card(2))
	board.get_node("%Connect_supports").pressed.emit()
	var rows: Control = board.get_node("%DetailConnections")
	check_equal(rows.get_child_count(), 1, "listed for the selected card")
	rows.get_child(0).find_children("*", "Button", true, false)[0].pressed.emit()
	await settle()
	check_equal(mock.board["connections"], [], "saved")


## Godot skips a layer without a size as soon as its origin is off screen, and all threads vanish.
func test_the_thread_layer_covers_all_cards() -> void:
	await open_board(3)
	board.model.move_card("clue_001", Vector2(-900, -400))
	board.model.move_card("clue_003", Vector2(2500, 1200))
	await board.close()
	await board.open(mock)
	var layer: Rect2 = board.get_node("%Links").get_rect()
	for view: ClueCardView in board.card_views.values():
		check(layer.encloses(view.get_rect()), "%s is outside %s" % [view.get_rect(), layer])


func test_a_thread_goes_around_a_card_in_between() -> void:
	var left := Rect2(0, 0, 220, 132)
	var middle := Rect2(248, 0, 220, 132)
	var right := Rect2(496, 0, 220, 132)
	var straight := ConnectionLayer.thread_path(left, right, Vector2.ZERO, [])
	check_equal(straight.size(), 2, "straight when nothing is in the way")
	var bent := ConnectionLayer.thread_path(left, right, Vector2.ZERO, [middle])
	check(not middle.has_point(bent[bent.size() / 2]), "the label is not on the card in between")


# ---------------------------------------------------------------- filters and groups
func test_a_filter_hides_the_other_cards() -> void:
	await open_board(8)
	var filter: OptionButton = board.get_node("%FilterStage")
	filter.select(1)
	filter.item_selected.emit(1)
	var shown: Array = board.card_views.values().filter(func(v: Control) -> bool: return v.visible)
	check(shown.size() > 0 and shown.size() < 8, "%d of 8 shown" % shown.size())
	check_equal(shown.size(), board.model.visible_ids().size(), "same as the model")


func test_grouping_does_not_change_saved_places() -> void:
	await open_board(8)
	var before: Dictionary = board.model.to_document()
	var saves: int = mock.save_count
	var group: OptionButton = board.get_node("%GroupBy")
	group.select(2)
	group.item_selected.emit(2)
	await settle()
	drag(at(card(1)), Vector2(0, 150))
	await settle()
	check_equal(board.model.to_document(), before, "places")
	check_equal(mock.save_count, saves, "saves")
	group.select(0)
	group.item_selected.emit(0)
	check_equal(card(1).position, board.model.cards["clue_001"].position, "back to the player's layout")


# -------------------------------------------------------------------------- saving
func test_a_failed_save_is_shown_and_can_be_retried() -> void:
	await open_board(1)
	mock.next_error = {"ok": false, "code": "NETWORK_ERROR", "message": "No connection"}
	board.model.move_card("clue_001", Vector2(333, 44))
	await settle()
	check(board.get_node("%Retry").visible, "retry is offered")
	board.get_node("%Retry").pressed.emit()
	await settle()
	check_equal(saved_card("clue_001")["x"], 333, "saved after all")
	check(not board.get_node("%Retry").visible, "retry is gone")


func test_a_board_changed_elsewhere_is_reloaded() -> void:
	await open_board(1)
	var other: Dictionary = {"cards": [{"clue_id": "clue_001", "x": 777, "y": 55}], "connections": []}
	await mock.save_board(other, mock.board["board_revision"])
	board.model.move_card("clue_001", Vector2(1, 1))
	await settle()
	check_equal(board.model.cards["clue_001"].position, Vector2(777, 55), "the other version won")
	board.model.move_card("clue_001", Vector2(10, 10))
	await settle()
	check_equal(saved_card("clue_001")["x"], 10, "saving works again")


func test_changes_made_during_a_save_are_saved_next() -> void:
	await open_board(1)
	mock.delay = 0.03
	board.model.move_card("clue_001", Vector2(100, 0))
	await get_tree().create_timer(0.02).timeout
	board.model.move_card("clue_001", Vector2(200, 0))
	await get_tree().create_timer(0.15).timeout
	check_equal(saved_card("clue_001")["x"], 200, "last place")


func test_closing_saves_first() -> void:
	await open_board(1)
	board.autosave_delay = 60.0
	var closed: Array[bool] = [false]
	board.closed.connect(func() -> void: closed[0] = true)
	board.model.move_card("clue_001", Vector2(640, 1))
	await board.close()
	check(closed[0], "closed")
	check_equal(saved_card("clue_001")["x"], 640, "saved")


func test_closing_with_unsaved_work_asks_once_more() -> void:
	await open_board(1)
	board.autosave_delay = 60.0
	var closed: Array[int] = [0]
	board.closed.connect(func() -> void: closed[0] += 1)
	mock.next_error = {"ok": false, "code": "NETWORK_ERROR", "message": "No connection"}
	board.model.move_card("clue_001", Vector2(640, 1))
	await board.close()
	check_equal(closed[0], 0, "still open")
	mock.next_error = {"ok": false, "code": "NETWORK_ERROR", "message": "No connection"}
	await board.close()
	check_equal(closed[0], 1, "the second time closes")


func test_a_board_that_cannot_load_offers_a_retry() -> void:
	mock = MockBoardDataSource.new()
	mock.discover(MockBoardDataSource.placeholder_clue(1))
	mock.next_error = {"ok": false, "code": "NETWORK_ERROR", "message": "No connection"}
	await open_with(mock)
	check_equal(board.card_views.size(), 0, "nothing loaded")
	check(board.get_node("%LoadError").visible, "the problem is shown")
	board.get_node("%Reload").pressed.emit()
	await settle()
	check_equal(board.card_views.size(), 1, "loaded")
	check(not board.get_node("%LoadError").visible, "the message is gone")


# ---------------------------------------------------------------------- submitting
func test_submitting_only_emits_the_payload() -> void:
	await open_board(3)
	var payloads: Array[Dictionary] = []
	board.deduction_submitted.connect(func(payload: Dictionary) -> void: payloads.append(payload))
	var submit: Button = board.get_node("%Submit")
	click(card(1))
	click(card(2))
	check(submit.disabled, "no conclusions known yet")
	board.set_conclusions([{"conclusion_id": "conclusion_x", "text": "Somebody lied"}])
	check(submit.disabled, "a conclusion must be chosen")
	board.get_node("%Conclusion").select(1)
	board.get_node("%Conclusion").item_selected.emit(1)
	check(not submit.disabled, "two cards and a conclusion")
	board.get_node("%Connect_supports").pressed.emit()
	submit.pressed.emit()
	check_equal(payloads, [{
		"conclusion_id": "conclusion_x", "clue_ids": ["clue_001", "clue_002"],
		"connections": [{"from": "clue_001", "to": "clue_002", "type": "supports"}], "expected_revision": 3,
	}], "payload")
