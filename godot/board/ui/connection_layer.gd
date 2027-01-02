class_name ConnectionLayer
extends Control
## Draws the connections as threads over the cards: supports = arrow, contradicts = dashes,
## same source = double line, related to = dots.

const WIDTH: float = 4.0
const SPREAD: float = 26.0  ## Distance between several threads that join the same two cards.
const CLEARANCE: float = 14.0  ## How far a bent thread passes from the card it goes around.
const BEND_POINTS: int = 16

var font_size: int = 14:  ## Larger on a zoomed-out board, so the labels stay readable.
	set(value):
		if font_size != value:
			font_size = value
			queue_redraw()

var _links: Array[Dictionary] = []
var _rects: Dictionary[String, Rect2] = {}
var _highlighted: Array[String] = []


## [param rects] holds the cards on screen; a connection to any other card is not drawn.
## With [param highlighted] cards, the threads of all others are dimmed.
func show_links(links: Array[Dictionary], rects: Dictionary[String, Rect2], highlighted: Array[String]) -> void:
	_links = links
	_rects = rects
	_highlighted = highlighted
	# Godot does not draw a layer that it thinks is off screen, so its size must cover all threads.
	var area := Rect2()
	for rect: Rect2 in rects.values():
		area = area.merge(rect) if area.has_area() else rect
	area = area.grow(BoardModel.CARD_SIZE.x * 2)
	position = area.position
	size = area.size
	queue_redraw()


## The points of a thread between two cards. It is straight, or bent around the cards in between.
static func thread_path(from_rect: Rect2, to_rect: Rect2, shift: Vector2, others: Array[Rect2]) -> PackedVector2Array:
	var from: Vector2 = from_rect.get_center() + shift
	var to: Vector2 = to_rect.get_center() + shift
	if not others.any(func(rect: Rect2) -> bool: return _crosses(rect, from, to)):
		return [_edge(from_rect, from, to), _edge(to_rect, to, from)]
	var side: Vector2 = (to - from).normalized().orthogonal()
	if side.y < 0:
		side = -side  # Like a real thread, it hangs down.
	var half: Vector2 = from_rect.size / 2
	var sag: float = absf(side.x) * half.x + absf(side.y) * half.y + CLEARANCE
	var bend: Vector2 = (from + to) / 2 + side * sag * 2  # The curve passes halfway to this point.
	var start: Vector2 = _edge(from_rect, from, bend)
	var end: Vector2 = _edge(to_rect, to, bend)
	var points := PackedVector2Array()
	for step: int in BEND_POINTS + 1:
		var t: float = float(step) / BEND_POINTS
		points.append(start.lerp(bend, t).lerp(bend.lerp(end, t), t))
	return points


func _draw() -> void:
	draw_set_transform(-position)
	var pairs: Dictionary[String, int] = {}
	for link: Dictionary in _links:
		if not (_rects.has(link["from"]) and _rects.has(link["to"])):
			continue
		var ends: Array[String] = [link["from"], link["to"]]
		ends.sort()
		var pair: String = "|".join(ends)
		var nth: int = pairs.get(pair, 0)
		pairs[pair] = nth + 1
		# 0, 1, -1, 2, ... Measured from the sorted pair, so both directions spread the same way.
		var side: float = ceili(nth / 2.0) * (1 if nth % 2 == 1 else -1) * SPREAD
		var across: Vector2 = (_rects[ends[1]].get_center() - _rects[ends[0]].get_center()).normalized().orthogonal()
		_draw_link(link, across * side)


func _draw_link(link: Dictionary, shift: Vector2) -> void:
	var others: Array[Rect2] = []
	for id: String in _rects:
		if id != link["from"] and id != link["to"]:
			others.append(_rects[id])
	var points := thread_path(_rects[link["from"]], _rects[link["to"]], shift, others)
	var look: Dictionary = BoardStyle.CONNECTIONS[link["type"]]
	var color: Color = look["color"]
	if not _highlighted.is_empty() and link["from"] not in _highlighted and link["to"] not in _highlighted:
		color.a = 0.55
	var shade := Color(0, 0, 0, 0.45 * color.a)
	match link["type"]:
		"supports":
			var end: Vector2 = points[-1]
			var along: Vector2 = points[-2].direction_to(end)
			var wing: Vector2 = along.orthogonal() * 9
			draw_polyline(points, shade, WIDTH + 3, true)
			draw_polyline(points, color, WIDTH, true)
			draw_colored_polygon([end, end - along * 18 + wing, end - along * 18 - wing], color)
		"contradicts":
			for piece: PackedVector2Array in _pieces(points, 28):
				draw_line(piece[0], piece[0].lerp(piece[1], 0.5), shade, WIDTH + 3, true)
				draw_line(piece[0], piece[0].lerp(piece[1], 0.5), color, WIDTH, true)
		"same_source":
			draw_polyline(points, shade, WIDTH + 7, true)
			draw_polyline(_beside(points, 3.5), color, WIDTH - 1, true)
			draw_polyline(_beside(points, -3.5), color, WIDTH - 1, true)
		_:
			for piece: PackedVector2Array in _pieces(points, 12):
				draw_circle(piece[0], WIDTH - 0.5, color, true, -1, true)
	var middle: Vector2 = (points[0] + points[1]) / 2 if points.size() == 2 else points[points.size() / 2]
	_draw_label(look["label"], middle, color)


func _draw_label(text: String, center: Vector2, color: Color) -> void:
	var font: Font = get_theme_default_font()
	var text_size: Vector2 = font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size)
	var box := Rect2(center - text_size / 2 - Vector2(6, 1), text_size + Vector2(12, 2))
	draw_style_box(BoardStyle.box(Color(0.1, 0.08, 0.07, 0.92 * color.a), color, 1), box)
	draw_string(
		font, Vector2(box.position.x + 6, center.y - text_size.y / 2 + font.get_ascent(font_size)), text,
		HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, color
	)


## Cuts a path into pieces of [param length]; each is its start and end point.
static func _pieces(points: PackedVector2Array, length: float) -> Array[PackedVector2Array]:
	var curve := Curve2D.new()
	for point: Vector2 in points:
		curve.add_point(point)
	var total: float = curve.get_baked_length()
	var pieces: Array[PackedVector2Array] = []
	for index: int in ceili(total / length):
		pieces.append([curve.sample_baked(index * length), curve.sample_baked(minf((index + 1) * length, total))])
	return pieces


## The same path, [param distance] to the side.
static func _beside(points: PackedVector2Array, distance: float) -> PackedVector2Array:
	var moved := PackedVector2Array()
	for index: int in points.size():
		var along: Vector2 = points[maxi(index - 1, 0)].direction_to(points[mini(index + 1, points.size() - 1)])
		moved.append(points[index] + along.orthogonal() * distance)
	return moved


static func _crosses(rect: Rect2, from: Vector2, to: Vector2) -> bool:
	return rect.has_point(from) or _edge(rect, from, to) != from


## Where the line from [param inside] to [param outside] leaves the card.
static func _edge(rect: Rect2, inside: Vector2, outside: Vector2) -> Vector2:
	var corners: Array[Vector2] = [
		rect.position, rect.position + Vector2(rect.size.x, 0), rect.end, rect.position + Vector2(0, rect.size.y),
	]
	for index: int in 4:
		var hit: Variant = Geometry2D.segment_intersects_segment(
			inside, outside, corners[index], corners[(index + 1) % 4]
		)
		if hit != null:
			return hit
	return inside
