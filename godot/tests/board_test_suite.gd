class_name BoardTestSuite
extends Node
## Base of every test suite. Methods whose names start with "test_" are run by run_tests.gd.

var failures: Array[String] = []
var checks: int = 0


func check(condition: bool, message: String) -> void:
	checks += 1
	if not condition:
		failures.append(message)


func check_equal(actual: Variant, expected: Variant, message: String) -> void:
	# Compared as text too, so 1 and 1.0 (which JSON does not tell apart) count as equal.
	var same: bool = typeof(actual) == typeof(expected) and actual == expected
	check(same or _text(actual) == _text(expected), "%s: expected %s, got %s" % [
		message, _text(expected), _text(actual),
	])


func _text(value: Variant) -> String:
	return JSON.stringify(JSON.parse_string(JSON.stringify(value)))
