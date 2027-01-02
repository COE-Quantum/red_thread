extends Node
## Runs every suite and exits with 1 if anything failed:
##   godot --headless --path godot res://tests/run_tests.tscn
## Give suite names after "--" to run only those, e.g. "-- test_board_model".

const SUITES: Array[String] = ["test_board_model", "test_board_data_source", "test_deduction_board"]


## Collects script errors: GDScript abandons a function on an error, which would look like a pass.
class ErrorCatcher:
	extends Logger

	var errors: Array[String] = []

	func _log_error(
		function: String, file: String, line: int, code: String, rationale: String,
		_editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]
	) -> void:
		if error_type != ERROR_TYPE_WARNING:
			errors.append("%s (%s:%d %s)" % [rationale if rationale else code, file, line, function])


func _ready() -> void:
	var catcher := ErrorCatcher.new()
	OS.add_logger(catcher)
	var wanted: PackedStringArray = OS.get_cmdline_user_args()
	var passed: int = 0
	var failed: int = 0
	for suite_name: String in SUITES:
		if not wanted.is_empty() and suite_name not in wanted:
			continue
		var script: GDScript = load("res://tests/%s.gd" % suite_name)
		if script == null or not script.can_instantiate():
			failed += 1
			print("FAIL %s could not be loaded" % suite_name)
			continue
		for method: Dictionary in script.get_script_method_list():
			var test_name: String = method["name"]
			if not test_name.begins_with("test_"):
				continue
			# A fresh suite per test, so tests cannot affect each other.
			var suite: BoardTestSuite = script.new()
			add_child(suite)
			catcher.errors.clear()
			await suite.call(test_name)
			var problems: Array[String] = suite.failures + catcher.errors
			if suite.checks == 0 and problems.is_empty():
				problems.append("nothing was checked")
			if problems.is_empty():
				passed += 1
			else:
				failed += 1
				for problem: String in problems:
					print("FAIL %s.%s: %s" % [suite_name, test_name, problem])
			suite.queue_free()
			await get_tree().process_frame
	OS.remove_logger(catcher)
	print("%d passed, %d failed" % [passed, failed])
	get_tree().quit(1 if failed > 0 or passed == 0 else 0)
