extends Control
## Opens the board of a real session and prints the saved board, to check saving against a running
## backend. Not part of run_tests: it needs the backend. See godot/README.md.
##   godot --path godot res://tests/live_backend_check.tscn -- --session=<id> [--api=<url>]
##         [--change] [--shot=<file.png>] [--group=<0..3>]
## With --change it first drags a card, makes connections and saves. Run it again without --change
## after a backend restart: the BOARD line must be the same.

@onready var _board: DeductionBoard = %DeductionBoard


func _ready() -> void:
	var options: Dictionary[String, String] = {}
	for argument: String in OS.get_cmdline_user_args():
		var parts: PackedStringArray = argument.trim_prefix("--").split("=", true, 1)
		options[parts[0]] = parts[1] if parts.size() > 1 else ""
	var api: String = options.get("api", "http://127.0.0.1:8000/api/v1")
	var source := HttpBoardDataSource.new(api, options["session"])
	await _board.open(source)
	var ids: Array[String] = _board.model.visible_ids()
	if ids.size() < 6:
		print("The session needs at least 6 discovered clues. Status: ", _board.get_node("%SaveStatus").text)
		get_tree().quit(1)
		return

	if options.has("change"):
		await _drag(_board.card_views[ids[0]], Vector2(30, 60))
		var types: Array[String] = BoardModel.CONNECTION_TYPES
		for index: int in types.size():
			_click(_board.card_views[ids[index]])
			_click(_board.card_views[ids[index + 2]])
			_board.get_node("%Connect_" + types[index]).pressed.emit()
			if index < types.size() - 1:
				_board.get_node("%ClearSelection").pressed.emit()
	if options.has("group"):
		var picker: OptionButton = _board.get_node("%GroupBy")
		picker.select(int(options["group"]))
		picker.item_selected.emit(int(options["group"]))
	if options.has("shot"):
		await get_tree().process_frame
		await RenderingServer.frame_post_draw
		get_viewport().get_texture().get_image().save_png(options["shot"])

	await _board.close()
	var stored: Dictionary = await source.load_board()
	print("BOARD ", JSON.stringify([
		stored["board"]["board_revision"], stored["board"]["cards"], stored["board"]["connections"],
	]))
	get_tree().quit()


func _click(view: Control) -> void:
	var center: Vector2 = view.get_global_transform() * (view.size / 2)
	_mouse_button(center, true)
	_mouse_button(center, false)


func _drag(view: Control, by: Vector2) -> void:
	var start: Vector2 = view.get_global_transform() * (view.size / 2)
	_mouse_button(start, true)
	for step: int in range(1, 6):
		var event := InputEventMouseMotion.new()
		event.position = start + by * step / 5.0
		event.global_position = event.position
		event.button_mask = MOUSE_BUTTON_MASK_LEFT
		get_viewport().push_input(event, true)
		await get_tree().process_frame
	_mouse_button(start + by, false)


func _mouse_button(at: Vector2, pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = pressed
	event.position = at
	event.global_position = at
	get_viewport().push_input(event, true)
