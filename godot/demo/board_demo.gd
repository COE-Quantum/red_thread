extends Control
## Opens the board on its own. Without arguments it uses placeholder clues and saves nothing.
## With a running backend and a session ID it uses real data (see godot/README.md):
##   godot --path godot -- --session=<session_id> [--api=http://127.0.0.1:8000/api/v1]
## Add --shot=<file.png> to save a picture of the board and quit.

const PLACEHOLDER_CLUES: int = 20

@onready var _board: DeductionBoard = %DeductionBoard


func _ready() -> void:
	var options: Dictionary[String, String] = {}
	for argument: String in OS.get_cmdline_user_args():
		var parts: PackedStringArray = argument.trim_prefix("--").split("=", true, 1)
		options[parts[0]] = parts[1] if parts.size() > 1 else ""

	_board.closed.connect(get_tree().quit)
	_board.deduction_submitted.connect(func(payload: Dictionary) -> void:
		print("Deduction submitted: ", JSON.stringify(payload)))

	var source: BoardDataSource
	if options.has("session"):
		source = HttpBoardDataSource.new(options.get("api", "http://127.0.0.1:8000/api/v1"), options["session"])
	else:
		var mock := MockBoardDataSource.new()
		for number: int in range(1, PLACEHOLDER_CLUES + 1):
			mock.discover(MockBoardDataSource.placeholder_clue(number))
		source = mock
		_board.set_conclusions([{"conclusion_id": "conclusion_demo", "text": "Placeholder conclusion"}])
	await _board.open(source)

	if options.has("shot"):
		await get_tree().process_frame
		await RenderingServer.frame_post_draw
		get_viewport().get_texture().get_image().save_png(options["shot"])
		get_tree().quit()
