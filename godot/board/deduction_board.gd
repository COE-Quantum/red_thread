class_name DeductionBoard
extends Control
## The deduction board screen (RT-019-01 to 04, RT-019-10).
##
## To use it, add the scene, connect [signal closed] and call
## [code]await board.open(HttpBoardDataSource.new(base_url, session_id))[/code].
## It needs no autoload and changes nothing outside itself.

signal closed  ## The player left the board. Their work was saved, or they chose to leave without.

## The player submitted a deduction. The board does nothing else with it: checking and storing a
## deduction is RT-019-05 to 09. Proposed shape:
## [code]{"conclusion_id", "clue_ids", "connections": [{"from", "to", "type"}], "expected_revision"}[/code]
signal deduction_submitted(payload: Dictionary)

const CARD_SCENE: PackedScene = preload("res://board/ui/clue_card.tscn")
const MIN_ZOOM: float = 0.25
const MAX_ZOOM: float = 1.6
const ZOOM_STEP: float = 1.12
const COMPACT_ZOOM: float = 0.7  ## Below this the cards show only their title.
const _FILTERS: Dictionary[String, String] = {"stage": "All stages", "type": "All types", "person": "Everyone"}
const _GROUPINGS: Array[String] = ["", "stage", "type", "person"]  ## The items of %GroupBy.

@export var autosave_delay: float = 0.8  ## Seconds without a change before the board is saved.
## Team E: one picture per clue type, e.g. "document". Types without one get a coloured block.
@export var type_art: Dictionary[String, Texture2D] = {}

var model := BoardModel.new()
var card_views: Dictionary[String, ClueCardView] = {}

var _source: BoardDataSource
var _game_revision: int = 0
var _board_revision: int = 0
var _group_by: String = ""
var _dirty: bool = false
var _saving: bool = false
var _leave_unsaved: bool = false  ## The player was already told that the work is not saved.
var _load_number: int = 0  ## Tells an answer to an old request from the current one.
var _panning: bool = false

@onready var _canvas: Control = %Canvas
@onready var _content: Control = %Content
@onready var _links: ConnectionLayer = %Links
@onready var _autosave: Timer = %Autosave
@onready var _filter_buttons: Dictionary[String, OptionButton] = {
	"stage": %FilterStage, "type": %FilterType, "person": %FilterPerson,
}


func _ready() -> void:
	model.changed.connect(_on_model_changed)
	_autosave.timeout.connect(_save)
	_canvas.gui_input.connect(_on_canvas_input)
	for key: String in _filter_buttons:
		_filter_buttons[key].item_selected.connect(_on_filter_selected.bind(key))
	for type: String in BoardModel.CONNECTION_TYPES:
		var button: Button = get_node("%Connect_" + type)
		button.add_theme_color_override("font_color", BoardStyle.CONNECTIONS[type]["color"])
		button.pressed.connect(_on_connect_pressed.bind(type))
	%GroupBy.item_selected.connect(_on_group_selected)
	%ClearFilters.pressed.connect(_on_clear_filters_pressed)
	%Fit.pressed.connect(fit_view)
	%ClearSelection.pressed.connect(_clear_selection)
	%Conclusion.item_selected.connect(func(_index: int) -> void: _update_actions())
	%Submit.pressed.connect(_on_submit_pressed)
	%Retry.pressed.connect(_save)
	%Reload.pressed.connect(_load)
	%Close.pressed.connect(close)
	set_conclusions([])
	_refresh_view()


func _unhandled_key_input(event: InputEvent) -> void:
	# Escape clears the selection; with nothing selected it is left to whoever opened the board.
	if event.is_action_pressed(&"ui_cancel") and is_visible_in_tree() and not model.selection.is_empty():
		get_viewport().set_input_as_handled()
		_clear_selection()


# ------------------------------------------------------------------------- public API
## Shows the board of [param source]. Can be awaited; can be called again to reopen.
func open(source: BoardDataSource) -> void:
	_source = source
	if source.get_parent() == null:
		add_child(source)
	await _load()


## Adds cards for clues found since the board was opened. Existing cards stay where they are.
func refresh() -> void:
	var answer: Dictionary = await _source.load_board()
	if not answer["ok"]:
		_show_status(answer["message"], true)
		return
	_game_revision = answer["revision"]
	var added := model.sync_clues(answer["clues"], answer["board"].get("groups", {}))
	_refresh_filters()
	_refresh_view()
	if not added.is_empty():
		_on_model_changed()


## The conclusions a player can choose from: [code][{"conclusion_id", "text"}][/code].
func set_conclusions(conclusions: Array) -> void:
	var picker: OptionButton = %Conclusion
	picker.clear()
	picker.add_item("No conclusions yet" if conclusions.is_empty() else "Choose a conclusion")
	for conclusion: Dictionary in conclusions:
		picker.add_item(conclusion["text"])
		picker.set_item_metadata(-1, conclusion["conclusion_id"])
	picker.disabled = conclusions.is_empty()
	_update_actions()


## Saves and emits [signal closed]. If saving fails, the first call warns and stays open.
func close() -> void:
	_autosave.stop()
	await _save()
	if _dirty and not _leave_unsaved:
		_leave_unsaved = true
		_show_status("Not saved. Close again to leave without saving.", true)
		return
	_load_number += 1
	closed.emit()


## Zooms and moves the view so that every visible card is on screen.
func fit_view() -> void:
	var area := Rect2()
	for view: ClueCardView in card_views.values():
		if view.visible:
			var card_area := Rect2(view.position, view.size)
			area = area.merge(card_area) if area.has_area() else card_area
	if not area.has_area():
		return
	area = area.grow(BoardModel.GAP)
	if _group_by != "":
		area = area.grow_side(SIDE_TOP, BoardModel.HEADER_HEIGHT)
	var zoom: float = clampf(minf(_canvas.size.x / area.size.x, _canvas.size.y / area.size.y), MIN_ZOOM, 1.0)
	_set_zoom(zoom)
	_content.position = _canvas.size / 2 - area.get_center() * zoom


# ------------------------------------------------------------------ loading and saving
func _load() -> void:
	_load_number += 1
	var this_load: int = _load_number
	_autosave.stop()
	_dirty = false
	_leave_unsaved = false
	%LoadError.hide()
	_show_status("Loading…")
	var answer: Dictionary = await _source.load_board()
	if this_load != _load_number:
		return
	if not answer["ok"]:
		%LoadErrorText.text = "The board could not be loaded.\n" + answer["message"]
		%LoadError.show()
		_show_status("")
		return
	_game_revision = answer["revision"]
	_board_revision = int(answer["board"]["board_revision"])
	var added := model.load_state(answer["clues"], answer["board"])
	_refresh_filters()
	_refresh_view()
	_show_status("Saved" if _board_revision > 0 else "")
	if not added.is_empty():
		_on_model_changed()  # The places given to new cards are kept from now on.
	await get_tree().process_frame  # The canvas has its final size only after the layout.
	fit_view()


func _save() -> void:
	while _saving:
		await get_tree().process_frame
	if not _dirty:
		return
	_saving = true
	_dirty = false
	_show_status("Saving…")
	var this_load: int = _load_number
	var answer: Dictionary = await _source.save_board(model.to_document(), _board_revision)
	_saving = false
	if this_load != _load_number:
		return
	if answer["ok"]:
		_board_revision = int(answer["board"]["board_revision"])
		_show_status("Unsaved changes" if _dirty else "Saved")
	elif answer["code"] == "BOARD_REVISION_CONFLICT":
		await _load()
		if not %LoadError.visible:
			_show_status("The board was changed elsewhere. This is the newer version.")
	else:
		_dirty = true
		_show_status("Not saved: " + answer["message"], true)


func _on_model_changed() -> void:
	_dirty = true
	_leave_unsaved = false
	_show_status("Unsaved changes")
	_autosave.start(autosave_delay)


func _show_status(text: String, can_retry: bool = false) -> void:
	%SaveStatus.text = text
	%Retry.visible = can_retry and _dirty


# --------------------------------------------------------------------- drawing the board
func _refresh_view() -> void:
	for id: String in card_views.keys():
		if not model.cards.has(id):
			card_views[id].queue_free()
			card_views.erase(id)
	for id: String in model.cards:
		if not card_views.has(id):
			_add_card_view(id)
		card_views[id].show_card(model.cards[id], type_art.get(model.cards[id].clue_type))
	_place_cards()
	_refresh_selection()


func _add_card_view(id: String) -> void:
	var view: ClueCardView = CARD_SCENE.instantiate()
	%Cards.add_child(view)
	card_views[id] = view
	view.set_compact(_content.scale.x < COMPACT_ZOOM)
	view.clicked.connect(_on_card_clicked)
	view.drag_started.connect(func(_id: String) -> void: view.move_to_front())
	view.dragged.connect(func(_id: String) -> void: _refresh_links())
	view.dropped.connect(func(clue_id: String) -> void: model.move_card(clue_id, view.position))


## Puts every card where the player left it, or in its group's columns.
func _place_cards() -> void:
	for header: Node in %Headers.get_children():
		header.queue_free()
	var positions: Dictionary[String, Vector2] = {}
	if _group_by == "":
		for id: String in model.visible_ids():
			positions[id] = model.cards[id].position
	else:
		var grouped: Dictionary = model.grouped_view(_group_by)
		positions = grouped["positions"]
		for header: Dictionary in grouped["headers"]:
			var label := Label.new()
			label.text = header["title"]
			label.position = header["position"]
			label.size = Vector2(header["width"], BoardModel.HEADER_HEIGHT - 6)
			label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			label.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
			label.clip_text = true
			label.add_theme_constant_override("line_spacing", -6)
			label.add_theme_font_size_override("font_size", 28)
			%Headers.add_child(label)
	for id: String in card_views:
		var view: ClueCardView = card_views[id]
		view.visible = positions.has(id)
		view.can_drag = _group_by == ""
		if view.visible:
			view.position = positions[id]
	_refresh_links()
	var count: String = "%d of %d cards" % [positions.size(), model.cards.size()]
	%Count.text = count if _group_by == "" else count + " · grouped, so cards cannot be moved"


func _refresh_links() -> void:
	var rects: Dictionary[String, Rect2] = {}
	for id: String in card_views:
		if card_views[id].visible:
			rects[id] = Rect2(card_views[id].position, BoardModel.CARD_SIZE)
	_links.show_links(model.connections, rects, model.selection)


func _refresh_filters() -> void:
	for key: String in _filter_buttons:
		var button: OptionButton = _filter_buttons[key]
		var chosen: String = _chosen_value(button)
		button.clear()
		button.add_item(_FILTERS[key])
		button.set_item_metadata(0, "")
		for option: Dictionary in model.filter_options(key):
			button.add_item("%s (%d)" % [option["label"], option["count"]])
			button.set_item_metadata(-1, option["value"])
			if option["value"] == chosen:
				button.select(button.item_count - 1)
		model.set_filter(key, _chosen_value(button))


static func _chosen_value(button: OptionButton) -> String:
	return "" if button.selected < 0 else str(button.get_selected_metadata())


func _refresh_selection() -> void:
	for id: String in card_views:
		card_views[id].mark_selected(
			model.selection.find(id) + 1, model.selection.size() > 1 and id == model.selection.back()
		)
	_refresh_links()
	_refresh_details()
	_update_actions()


## The side panel: the text of the card selected last, and its connections.
func _refresh_details() -> void:
	for row: Node in %DetailConnections.get_children():
		%DetailConnections.remove_child(row)
		row.queue_free()
	var is_empty: bool = model.selection.is_empty()
	%DetailMeta.visible = not is_empty
	%ConnectionsTitle.visible = false
	if is_empty:
		%DetailTitle.text = "No card selected"
		%DetailText.text = "Click a card to read it. Click more cards to connect them."
		return
	var card: BoardCard = model.cards[model.selection.back()]
	%DetailTitle.text = card.title
	%DetailMeta.text = "%s\n%s" % [card.clue_type.capitalize(), card.source]
	%DetailText.text = card.description
	for link: Dictionary in model.connections:
		if card.clue_id in [link["from"], link["to"]]:
			%ConnectionsTitle.show()
			%DetailConnections.add_child(_connection_row(link))


func _connection_row(link: Dictionary) -> Control:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = "%s %s %s" % [
		model.cards[link["from"]].title, BoardStyle.CONNECTIONS[link["type"]]["verb"], model.cards[link["to"]].title,
	]
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.add_theme_color_override("font_color", BoardStyle.CONNECTIONS[link["type"]]["color"])
	var remove := Button.new()
	remove.text = "Remove"
	remove.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	remove.pressed.connect(func() -> void:
		model.remove_connection(link)
		_refresh_selection())
	row.add_child(label)
	row.add_child(remove)
	return row


func _update_actions() -> void:
	var count: int = model.selection.size()
	for type: String in BoardModel.CONNECTION_TYPES:
		get_node("%Connect_" + type).disabled = count < 2
	%ClearSelection.disabled = count == 0
	%Submit.disabled = count < 2 or %Conclusion.selected < 1
	match count:
		0:
			%SelectionHint.text = "Select two or more cards to connect them."
		1:
			%SelectionHint.text = "1 card selected. Select another one."
		2:
			%SelectionHint.text = "%s  →  %s" % [
				model.cards[model.selection[0]].title, model.cards[model.selection[1]].title,
			]
		_:
			%SelectionHint.text = "%d cards  →  %s" % [count - 1, model.cards[model.selection.back()].title]


# ------------------------------------------------------------------------ player input
func _on_card_clicked(clue_id: String) -> void:
	model.toggle_selected(clue_id)
	_refresh_selection()


func _clear_selection() -> void:
	model.clear_selection()
	_refresh_selection()


func _on_connect_pressed(type: String) -> void:
	if model.connect_selected(type) > 0:
		_refresh_selection()
	elif model.connections.size() >= BoardModel.MAX_CONNECTIONS:
		_show_status("The board is full: %d connections at most." % BoardModel.MAX_CONNECTIONS)


func _on_filter_selected(_index: int, key: String) -> void:
	model.set_filter(key, _chosen_value(_filter_buttons[key]))
	_place_cards()
	_refresh_selection()
	if _group_by != "":
		fit_view()


func _on_clear_filters_pressed() -> void:
	for key: String in _filter_buttons:
		_filter_buttons[key].select(0)
	model.clear_filters()
	_place_cards()


func _on_group_selected(index: int) -> void:
	_group_by = _GROUPINGS[index]
	_place_cards()
	fit_view()


func _on_submit_pressed() -> void:
	deduction_submitted.emit(model.submission(%Conclusion.get_selected_metadata(), _game_revision))


## Drag the background to move the view, turn the wheel to zoom.
func _on_canvas_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button:
		match button.button_index:
			MOUSE_BUTTON_LEFT, MOUSE_BUTTON_MIDDLE:
				_panning = button.pressed
			MOUSE_BUTTON_WHEEL_UP when button.pressed:
				_zoom_at(button.position, ZOOM_STEP)
			MOUSE_BUTTON_WHEEL_DOWN when button.pressed:
				_zoom_at(button.position, 1.0 / ZOOM_STEP)
	var motion := event as InputEventMouseMotion
	if motion and _panning:
		_content.position += motion.relative


func _zoom_at(point: Vector2, factor: float) -> void:
	var zoom: float = clampf(_content.scale.x * factor, MIN_ZOOM, MAX_ZOOM)
	_content.position = point - (point - _content.position) * (zoom / _content.scale.x)
	_set_zoom(zoom)


func _set_zoom(zoom: float) -> void:
	_content.scale = Vector2(zoom, zoom)
	_links.font_size = clampi(roundi(12 / zoom), 14, 28)
	for view: ClueCardView in card_views.values():
		view.set_compact(zoom < COMPACT_ZOOM)
