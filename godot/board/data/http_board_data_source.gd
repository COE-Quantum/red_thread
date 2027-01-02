class_name HttpBoardDataSource
extends BoardDataSource
## Minimal adapter for the board's own three requests. Not a general API client: that is RT-026-02.

const TIMEOUT_SECONDS: float = 10.0

var base_url: String  ## Including the version, e.g. "http://127.0.0.1:8000/api/v1".
var session_id: String


func _init(api_base_url: String = "http://127.0.0.1:8000/api/v1", game_session_id: String = "") -> void:
	base_url = api_base_url.trim_suffix("/")
	session_id = game_session_id


func load_board() -> Dictionary:
	var clues: Dictionary = await _request("/clues", HTTPClient.METHOD_GET)
	if not clues["ok"]:
		return clues
	var board: Dictionary = await _request("/board", HTTPClient.METHOD_GET)
	if not board["ok"]:
		return board
	return {
		"ok": true, "clues": clues["data"]["clues"], "revision": int(clues["data"]["revision"]),
		"board": board["data"],
	}


func save_board(document: Dictionary, expected_board_revision: int) -> Dictionary:
	var request_body: Dictionary = document.merged({"expected_board_revision": expected_board_revision})
	var answer: Dictionary = await _request("/board", HTTPClient.METHOD_PUT, JSON.stringify(request_body))
	return {"ok": true, "board": answer["data"]} if answer["ok"] else answer


func _request(path: String, method: HTTPClient.Method, request_body: String = "") -> Dictionary:
	var http := HTTPRequest.new()
	http.timeout = TIMEOUT_SECONDS
	add_child(http)
	var url: String = "%s/sessions/%s%s" % [base_url, session_id.uri_encode(), path]
	var error: Error = http.request(url, ["Content-Type: application/json"], method, request_body)
	if error != OK:
		http.queue_free()
		return _failure("NETWORK_ERROR", "The request could not be sent (%s)." % error_string(error))
	var response: Array = await http.request_completed
	http.queue_free()
	return parse_response(response[0], response[1], response[3])


## Unwraps the backend's envelope: [code]{"ok": true, "data"}[/code] or a failure.
static func parse_response(result: int, _status: int, body: PackedByteArray) -> Dictionary:
	if result != HTTPRequest.RESULT_SUCCESS:
		return _failure("NETWORK_ERROR", "The game server cannot be reached.")
	var json := JSON.new()  # Unlike JSON.parse_string, this does not log an error for bad text.
	var parsed: Error = json.parse(body.get_string_from_utf8())
	if parsed == OK and json.data is Dictionary:
		var envelope: Dictionary = json.data
		if envelope.get("success") == true and envelope.get("data") is Dictionary:
			return {"ok": true, "data": envelope["data"]}
		if envelope.get("error") is Dictionary:
			var error: Dictionary = envelope["error"]
			return _failure(error.get("code", "UNKNOWN"), error.get("message", "The request failed."))
	return _failure("BAD_RESPONSE", "The game server sent an unexpected answer.")


static func _failure(code: String, message: String) -> Dictionary:
	return {"ok": false, "code": code, "message": message}
