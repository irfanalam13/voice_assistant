
import pytest

from app.response_router import build_tool_response, route_request


@pytest.fixture(autouse=True)
def avoid_database_access(monkeypatch):
    monkeypatch.setattr(
        "app.response_router.search_conversation_pairs",
        lambda *args, **kwargs: [],
    )


def test_found_uses_memory_not_llm(monkeypatch):
    def fake_retrieve(question):
        return {
            "status": "FOUND",
            "fact": {
                "fact_key": "current_project",
                "fact_value": "personal AI assistant",
            },
        }

    def fail_if_called(*args, **kwargs):
        pytest.fail("LLM must not be called for FOUND")

    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        fail_if_called,
    )

    result = route_request("What project am I currently building?")

    assert result["status"] == "FOUND"
    assert result["response"] == (
        "You told me you're currently building personal AI assistant."
    )


def test_unknown_does_not_call_llm(monkeypatch):
    def fake_retrieve(question):
        return {
            "status": "UNKNOWN",
            "fact": None,
        }

    def fail_if_called(*args, **kwargs):
        pytest.fail("LLM must not be called for UNKNOWN")

    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        fail_if_called,
    )

    result = route_request("What is my favorite programming language?")

    assert result["status"] == "UNKNOWN"
    assert "don't want to guess" in result["response"]


def test_general_question_calls_llm_once(monkeypatch):
    calls = []

    def fake_retrieve(question):
        return {
            "status": "NOT_PERSONAL",
            "fact": None,
        }

    def fake_generate_response(
        question,
        history=None,
        facts=None,
        conversation_memories=None,
    ):
        calls.append({
            "question": question,
            "history": history,
            "facts": facts,
        })
        return "FastAPI is a Python web framework."

    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        fake_generate_response,
    )

    history = [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi!"},
    ]

    result = route_request(
        "Explain how FastAPI works.",
        history=history,
    )

    assert result["status"] == "NOT_PERSONAL"
    assert result["response"] == (
        "FastAPI is a Python web framework."
    )

    assert len(calls) == 1
    assert calls[0]["question"] == "Explain how FastAPI works."
    assert calls[0]["history"] == history
    assert calls[0]["facts"] == []


def test_unexpected_status_does_not_call_llm(monkeypatch):
    def fake_retrieve(question):
        return {
            "status": "INVALID_STATUS",
            "fact": None,
        }

    def fail_if_called(*args, **kwargs):
        pytest.fail("LLM must not be called for unexpected status")

    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        fail_if_called,
    )

    result = route_request("Some question")

    assert result["status"] == "INVALID_STATUS"
    assert result["response"] == (
        "I'm sorry, I couldn't process your request."
    )


def test_calculator_request_uses_tool_not_llm(monkeypatch):
    def fake_retrieve(question):
        return {"status": "NOT_PERSONAL", "fact": None}

    def fake_tool_request(question):
        return {
            "status": "SUCCESS",
            "tool_name": "calculator",
            "result": 100,
        }

    def fail_if_called(*args, **kwargs):
        pytest.fail("LLM must not be called when a tool handles the request")

    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "app.response_router.handle_tool_request",
        fake_tool_request,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        fail_if_called,
    )

    result = route_request("Calculate 25 * 4")

    assert result["status"] == "TOOL_EXECUTED"
    assert result["tool_name"] == "calculator"
    assert result["tool_result"] == 100
    assert result["response"] == "The result is 100."


def test_datetime_request_uses_tool_not_llm(monkeypatch):
    def fake_retrieve(question):
        return {"status": "NOT_PERSONAL", "fact": None}

    def fake_tool_request(question):
        return {
            "status": "SUCCESS",
            "tool_name": "current_datetime",
            "result": {
                "date": "2026-12-24",
                "time": "21:00:00",
                "day": "Thursday",
                "timezone": "UTC+05:45",
                "iso": "2026-12-24T21:00:00+05:45",
            },
        }

    def fail_if_called(*args, **kwargs):
        pytest.fail("LLM must not be called when a tool handles the request")

    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "app.response_router.handle_tool_request",
        fake_tool_request,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        fail_if_called,
    )

    result = route_request("What time is it?")

    assert result["status"] == "TOOL_EXECUTED"
    assert result["tool_name"] == "current_datetime"
    assert "21:00:00" in result["response"]
    assert "2026-12-24" in result["response"]


def test_general_question_falls_back_to_llm(monkeypatch):
    def fake_retrieve(question):
        return {"status": "NOT_PERSONAL", "fact": None}

    def fake_tool_request(question):
        return None

    def fake_generate_response(
        question,
        history=None,
        facts=None,
        conversation_memories=None,
    ):
        return "FastAPI is a Python web framework."
    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        fake_retrieve,
    )
    monkeypatch.setattr(
        "app.response_router.handle_tool_request",
        fake_tool_request,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        fake_generate_response,
    )

    result = route_request("Explain how FastAPI works.")

    assert result["status"] == "NOT_PERSONAL"
    assert result["response"] == "FastAPI is a Python web framework."


def test_general_question_scopes_semantic_retrieval_to_conversation(
    monkeypatch,
):
    calls = []
    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        lambda question: {"status": "NOT_PERSONAL", "fact": None},
    )
    monkeypatch.setattr(
        "app.response_router.handle_tool_request",
        lambda question: None,
    )

    def fake_search(*args, **kwargs):
        calls.append(kwargs)
        return []

    monkeypatch.setattr(
        "app.response_router.search_conversation_pairs",
        fake_search,
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        lambda *args, **kwargs: "Answer",
    )

    result = route_request(
        "Explain SQLite",
        conversation_id=42,
    )

    assert result["response"] == "Answer"
    assert calls[0]["conversation_id"] == 42



@pytest.mark.parametrize(
    "question, expected_response",
    [
        (
            "Calculate 125 multiplied by",
            "Your calculation is incomplete. What number should I multiply 125 by?",
        ),
        (
            "Calculate 125 plus",
            "Your calculation is incomplete. What number should I add to 125?",
        ),
        (
            "Calculate 125 divided by",
            "Your calculation is incomplete. What number should I divide 125 by?",
        ),
        (
            "Compute 100 minus",
            "Your calculation is incomplete. What number should I subtract from 100?",
        ),
    ],
)
def test_incomplete_calculation_never_reaches_tool_or_llm(
    monkeypatch,
    question,
    expected_response,
):
    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        lambda question: {
            "status": "NOT_PERSONAL",
            "fact": None,
        },
    )

    def fail_if_called(*args, **kwargs):
        pytest.fail("Incomplete calculation must not reach tools or LLM")

    monkeypatch.setattr(
        "app.response_router.handle_tool_request",
        fail_if_called,
    )

    monkeypatch.setattr(
        "app.response_router.generate_response",
        fail_if_called,
    )

    result = route_request(question)

    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["response"] == expected_response

def test_open_application_request_uses_tool_not_llm(monkeypatch):
    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        lambda question: {"status": "NOT_PERSONAL", "fact": None},
    )

    monkeypatch.setattr(
        "app.response_router.handle_tool_request",
        lambda question: {
            "status": "SUCCESS",
            "tool_name": "open_application",
            "result": {
                "application": "Google Chrome",
                "desktop_id": "google-chrome",
                "status": "launched",
            },
        },
    )

    def fail_if_called(*args, **kwargs):
        pytest.fail("LLM must not be called when the launcher handles the request")

    monkeypatch.setattr(
        "app.response_router.generate_response",
        fail_if_called,
    )

    result = route_request("Open Chrome")

    assert result["status"] == "TOOL_EXECUTED"
    assert result["tool_name"] == "open_application"
    assert result["response"] == "Opened Google Chrome."


def test_capability_response_formats_actual_values():
    response = build_tool_response({
        "status": "SUCCESS",
        "tool_name": "get_desktop_capabilities",
        "result": {
            "platform": "linux",
            "session_type": "wayland",
            "backend": "ydotool-uinput",
            "ydotool_installed": True,
            "daemon_reachable": True,
            "daemon_socket": "/tmp/test-socket",
            "daemon_socket_exists": True,
            "uinput_exists": True,
            "input_backend_ready": True,
            "input_injection_verified": False,
            "input_verification_status": "not_verified",
            "screenshot_portal_available": True,
            "screenshot_permission_status": "unknown",
            "tesseract_installed": True,
        },
    })
    assert "Platform: linux" in response
    assert "Daemon socket: /tmp/test-socket" in response
    assert "Actual input injection: Not yet verified" in response
    assert "Screenshot portal: Available, permission unknown/not tested" in response
    assert "OCR: Tesseract installed" in response
    assert "Verified" not in response.replace("Actual input injection: Not yet verified", "")


def test_capability_response_missing_fields_safe():
    response = build_tool_response({
        "status": "SUCCESS",
        "tool_name": "get_desktop_capabilities",
        "result": {},
    })
    assert "Desktop capability report:" in response
    assert "Unknown" in response


def test_capability_error_surfaced():
    response = build_tool_response({
        "status": "ERROR",
        "tool_name": "get_desktop_capabilities",
        "error": "Capability probe failed",
    })
    assert response == "Desktop capability check failed: Capability probe failed"


def test_capability_request_does_not_fall_through_to_llm(monkeypatch):
    monkeypatch.setattr(
        "app.response_router.retrieve_fact",
        lambda question: {"status": "NOT_PERSONAL", "fact": None},
    )
    monkeypatch.setattr(
        "app.response_router.handle_tool_request",
        lambda question: {
            "status": "SUCCESS",
            "tool_name": "get_desktop_capabilities",
            "result": {
                "platform": "linux",
                "input_verification_status": "not_verified",
                "screenshot_permission_status": "unknown",
            },
        },
    )
    monkeypatch.setattr(
        "app.response_router.generate_response",
        lambda *args, **kwargs: pytest.fail("LLM must not handle capability request"),
    )
    result = route_request("Check desktop control availability.")
    assert result["status"] == "TOOL_EXECUTED"
    assert "Desktop capability report:" in result["response"]
