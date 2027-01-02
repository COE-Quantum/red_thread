class_name ClueCardView
extends Panel
## One clue card. It draws a [BoardCard] and reports clicks and drags; the board decides what they mean.

signal clicked(clue_id: String)
signal drag_started(clue_id: String)
signal dragged(clue_id: String)  ## [member position] has already changed.
signal dropped(clue_id: String)

const DRAG_THRESHOLD: float = 6.0  ## Smaller movements are still a click.

var clue_id: String
var can_drag: bool = true

var _pressed: bool = false
var _dragging: bool = false
var _grab_point: Vector2  ## Where on the card the mouse holds it.
var _marked: int = 0  ## 0 = not selected.
var _is_target: bool = false

@onready var _badge: Label = %Badge


## [param art] is the picture for the clue type; without one a coloured block with initials is shown.
func show_card(card: BoardCard, art: Texture2D = null) -> void:
	clue_id = card.clue_id
	size = BoardModel.CARD_SIZE
	%Title.text = card.title
	%Type.text = card.clue_type.capitalize()
	%Source.text = card.source
	%Art.texture = art
	%ArtPlaceholder.color = BoardStyle.type_color(card.clue_type)
	%Initials.text = "" if art else _initials(card.clue_type)
	tooltip_text = "%s\n%s" % [card.title, card.source]
	_update_look()


## For a zoomed-out board: only a large title, because the small texts could not be read anyway.
func set_compact(compact: bool) -> void:
	%Type.visible = not compact
	%Source.visible = not compact
	%Title.add_theme_font_size_override("font_size", 27 if compact else 17)
	%Title.position = Vector2(10, 56) if compact else Vector2(62, 6)
	%Title.size = Vector2(202, 72) if compact else Vector2(150, 52)


## [param order] is 1 for the first selected card, 0 for a card that is not selected.
func mark_selected(order: int, is_target: bool) -> void:
	_marked = order
	_is_target = is_target
	_update_look()


func _notification(what: int) -> void:
	if what == NOTIFICATION_FOCUS_ENTER or what == NOTIFICATION_FOCUS_EXIT:
		_update_look()


func _gui_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button and button.button_index == MOUSE_BUTTON_LEFT:
		accept_event()
		if button.pressed:
			_pressed = true
			_grab_point = button.position
		elif _pressed:
			_pressed = false
			if _dragging:
				_dragging = false
				dropped.emit(clue_id)
			else:
				clicked.emit(clue_id)
		return
	var motion := event as InputEventMouseMotion
	if motion and _pressed:
		accept_event()
		if not _dragging and can_drag and motion.position.distance_to(_grab_point) >= DRAG_THRESHOLD:
			_dragging = true
			drag_started.emit(clue_id)
		if _dragging:
			position += motion.position - _grab_point
			dragged.emit(clue_id)
		return
	if event.is_action_pressed(&"ui_accept"):
		accept_event()
		clicked.emit(clue_id)


func _update_look() -> void:
	if not is_node_ready():
		return
	var border := Color("b9a98c")
	if _marked > 0:
		border = BoardStyle.TARGET if _is_target else BoardStyle.SELECTED
	elif has_focus():
		border = Color.WHITE
	var style := BoardStyle.box(BoardStyle.PAPER, border, 4 if _marked > 0 or has_focus() else 1)
	style.shadow_color = Color(0, 0, 0, 0.45)
	style.shadow_size = 5
	style.shadow_offset = Vector2(2, 4)
	add_theme_stylebox_override("panel", style)
	_badge.visible = _marked > 0
	_badge.text = str(_marked)
	_badge.add_theme_stylebox_override("normal", BoardStyle.box(border))


static func _initials(clue_type: String) -> String:
	var letters: String = ""
	for word: String in clue_type.split("_", false):
		letters += word[0].to_upper()
	return letters
