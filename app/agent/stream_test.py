"""Tests for the streaming agent pipeline."""

from unittest.mock import MagicMock, patch

from app.agent.stream import run_agent_streaming
from app.models import (
    AuditEntry,
    ToolCall,
    ToolName,
    UpdateCellsDiff,
    CreateSheetDiff,
    Workpaper,
    Transaction,
)


def _workpaper() -> Workpaper:
    return Workpaper(
        transactions=[
            Transaction(date="2026-01-01", description="Test", amount=100, category="")
        ]
    )


def _mock_tool_call(tool: str = "categorize_transactions", args: dict | None = None) -> ToolCall:
    return ToolCall(tool=ToolName(tool), args=args or {})


def _mock_update_diff() -> UpdateCellsDiff:
    return UpdateCellsDiff(
        type="update_cells",
        changes=[{"row": 0, "column": "category", "before": "", "after": "Office"}],
    )


def _mock_sheet_diff() -> CreateSheetDiff:
    return CreateSheetDiff(
        type="create_sheet",
        name="Summary",
        data=[{"group": "Office", "total": 100}],
    )


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="mock context")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_emits_all_step_types(mock_prov, mock_ctx, mock_exec, mock_resolve):
    """Verify all 7 step event types are emitted in order."""
    mock_resolve.return_value = _mock_tool_call()
    mock_exec.return_value = _mock_update_diff()

    steps: list[tuple[str, dict]] = []

    def on_step(event_type: str, data: dict):
        steps.append((event_type, data))

    run_agent_streaming(
        prompt="categorize",
        workpaper=_workpaper(),
        audit_log=[],
        on_step=on_step,
    )

    event_types = [s[0] for s in steps]
    assert event_types == [
        "thinking",
        "context_built",
        "calling_llm",
        "tool_selected",
        "executing_tool",
        "diff_computed",
        "done",
    ]


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="mock context")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_thinking_step_has_message(mock_prov, mock_ctx, mock_exec, mock_resolve):
    mock_resolve.return_value = _mock_tool_call()
    mock_exec.return_value = _mock_update_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming("test", _workpaper(), [], lambda t, d: steps.append((t, d)))

    thinking = next(s for s in steps if s[0] == "thinking")
    assert "message" in thinking[1]


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="mock context with many words")
@patch("app.agent.stream.get_provider", return_value="anthropic")
def test_streaming_context_built_has_token_estimate(mock_prov, mock_ctx, mock_exec, mock_resolve):
    mock_resolve.return_value = _mock_tool_call()
    mock_exec.return_value = _mock_update_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming("test", _workpaper(), [], lambda t, d: steps.append((t, d)))

    ctx_step = next(s for s in steps if s[0] == "context_built")
    assert ctx_step[1]["token_estimate"] > 0


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="ctx")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_calling_llm_includes_provider(mock_prov, mock_ctx, mock_exec, mock_resolve):
    mock_resolve.return_value = _mock_tool_call()
    mock_exec.return_value = _mock_update_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming("test", _workpaper(), [], lambda t, d: steps.append((t, d)))

    llm_step = next(s for s in steps if s[0] == "calling_llm")
    assert llm_step[1]["provider"] == "groq"
    assert "groq" in llm_step[1]["message"]


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="ctx")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_tool_selected_includes_tool_and_args(mock_prov, mock_ctx, mock_exec, mock_resolve):
    mock_resolve.return_value = _mock_tool_call("highlight_anomalies", {"threshold": 500})
    mock_exec.return_value = _mock_update_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming("test", _workpaper(), [], lambda t, d: steps.append((t, d)))

    sel_step = next(s for s in steps if s[0] == "tool_selected")
    assert sel_step[1]["tool"] == "highlight_anomalies"
    assert sel_step[1]["args"] == {"threshold": 500}


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="ctx")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_diff_computed_update_cells(mock_prov, mock_ctx, mock_exec, mock_resolve):
    mock_resolve.return_value = _mock_tool_call()
    mock_exec.return_value = _mock_update_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming("test", _workpaper(), [], lambda t, d: steps.append((t, d)))

    diff_step = next(s for s in steps if s[0] == "diff_computed")
    assert diff_step[1]["diff_type"] == "update_cells"
    assert "1 cell" in diff_step[1]["summary"]


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="ctx")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_diff_computed_create_sheet(mock_prov, mock_ctx, mock_exec, mock_resolve):
    mock_resolve.return_value = _mock_tool_call("create_summary_sheet")
    mock_exec.return_value = _mock_sheet_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming("test", _workpaper(), [], lambda t, d: steps.append((t, d)))

    diff_step = next(s for s in steps if s[0] == "diff_computed")
    assert diff_step[1]["diff_type"] == "create_sheet"
    assert "Summary" in diff_step[1]["summary"]


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="ctx")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_returns_tool_call_and_diff(mock_prov, mock_ctx, mock_exec, mock_resolve):
    tc = _mock_tool_call()
    diff = _mock_update_diff()
    mock_resolve.return_value = tc
    mock_exec.return_value = diff

    result_tc, result_diff = run_agent_streaming(
        "test", _workpaper(), [], lambda t, d: None
    )

    assert result_tc.tool == ToolName.CATEGORIZE_TRANSACTIONS
    assert result_diff.type == "update_cells"


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="ctx")
@patch("app.agent.stream.get_provider", return_value="groq")
def test_streaming_done_step_matches_tool(mock_prov, mock_ctx, mock_exec, mock_resolve):
    mock_resolve.return_value = _mock_tool_call("highlight_anomalies", {"threshold": 1000})
    mock_exec.return_value = _mock_update_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming("test", _workpaper(), [], lambda t, d: steps.append((t, d)))

    done_step = next(s for s in steps if s[0] == "done")
    assert done_step[1]["tool"] == "highlight_anomalies"
    assert done_step[1]["args"] == {"threshold": 1000}


@patch("app.agent.stream.resolve_tool")
@patch("app.agent.stream.execute")
@patch("app.agent.stream.build_context", return_value="ctx")
@patch("app.agent.stream.get_provider", return_value="anthropic")
def test_streaming_with_byok_uses_anthropic(mock_prov, mock_ctx, mock_exec, mock_resolve):
    """When user provides API key, provider should be anthropic."""
    mock_resolve.return_value = _mock_tool_call()
    mock_exec.return_value = _mock_update_diff()
    steps: list[tuple[str, dict]] = []
    run_agent_streaming(
        "test", _workpaper(), [], lambda t, d: steps.append((t, d)),
        user_api_key="sk-test-key",
    )

    llm_step = next(s for s in steps if s[0] == "calling_llm")
    assert llm_step[1]["provider"] == "anthropic"
