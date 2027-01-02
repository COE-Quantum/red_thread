extends BoardTestSuite
## Reading the backend's answers, and the mock that stands in for it.


static func body(value: Variant) -> PackedByteArray:
	return JSON.stringify(value).to_utf8_buffer()


func test_a_good_answer_gives_the_data() -> void:
	var answer := HttpBoardDataSource.parse_response(
		HTTPRequest.RESULT_SUCCESS, 200, body({"success": true, "data": {"revision": 3}, "error": null})
	)
	check_equal(answer, {"ok": true, "data": {"revision": 3}}, "answer")


func test_a_backend_error_keeps_its_code() -> void:
	var answer := HttpBoardDataSource.parse_response(HTTPRequest.RESULT_SUCCESS, 409, body({
		"success": false, "data": null, "error": {"code": "BOARD_REVISION_CONFLICT", "message": "Reload", "details": []},
	}))
	check_equal(answer, {"ok": false, "code": "BOARD_REVISION_CONFLICT", "message": "Reload"}, "answer")


func test_no_connection_and_nonsense_are_errors() -> void:
	var refused := HttpBoardDataSource.parse_response(HTTPRequest.RESULT_CANT_CONNECT, 0, PackedByteArray())
	check_equal(refused["code"], "NETWORK_ERROR", "refused")
	for text: String in ["<html>", "[]", "{}", '{"success": true, "data": null}']:
		var answer := HttpBoardDataSource.parse_response(HTTPRequest.RESULT_SUCCESS, 200, text.to_utf8_buffer())
		check_equal(answer.get("code"), "BAD_RESPONSE", text)


func test_the_mock_behaves_like_the_backend() -> void:
	var mock := MockBoardDataSource.new()
	add_child(mock)
	mock.discover(MockBoardDataSource.placeholder_clue(1))
	var document: Dictionary = {"cards": [{"clue_id": "clue_001", "x": 1, "y": 2}], "connections": []}
	var saved: Dictionary = await mock.save_board(document, 0)
	check_equal(saved["board"]["board_revision"], 1, "revision after a save")
	check_equal((await mock.save_board(document, 0))["code"], "BOARD_REVISION_CONFLICT", "stale save")
	document["cards"][0]["clue_id"] = "clue_999"
	check_equal((await mock.save_board(document, 1))["code"], "CLUE_NOT_DISCOVERED", "undiscovered clue")
	var loaded: Dictionary = await mock.load_board()
	check_equal(loaded["board"]["cards"], [{"clue_id": "clue_001", "x": 1, "y": 2}], "the first save is kept")
	check_equal(loaded["revision"], 1, "one clue was discovered")
