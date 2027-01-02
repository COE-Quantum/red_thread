class_name BoardStyle
extends RefCounted
## Colours and names shared by the cards, the lines and the panels. Placeholder look until Team E's art.

const PAPER := Color("ece1cb")
const SELECTED := Color("ffc94d")
const TARGET := Color("ff7a4d")

## Every type also has its own line pattern and label, so colour is never the only difference.
const CONNECTIONS: Dictionary = {
	"supports": {"label": "Supports", "verb": "supports", "color": Color("6fce86")},
	"contradicts": {"label": "Contradicts", "verb": "contradicts", "color": Color("ff5a4f")},
	"same_source": {"label": "Same source", "verb": "has the same source as", "color": Color("71b7ff")},
	"related_to": {"label": "Related to", "verb": "is related to", "color": Color("e3cfa4")},
}

const _TYPE_COLORS: Dictionary[String, Color] = {
	"physical_evidence": Color("9c4a3c"), "document": Color("6d5a8c"), "witness_statement": Color("3d7a6a"),
	"digital_evidence": Color("3f6b90"), "forensic_evidence": Color("5b7a35"),
	"financial_record": Color("9a6b2c"), "circumstantial_evidence": Color("8a4a70"),
}


## The colour of a clue type; grey for a type that is not listed here.
static func type_color(clue_type: String) -> Color:
	return _TYPE_COLORS.get(clue_type, Color("5a6470"))


static func box(fill: Color, border: Color = Color.TRANSPARENT, border_width: int = 0) -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = fill
	style.border_color = border
	style.set_border_width_all(border_width)
	style.set_corner_radius_all(4)
	return style
