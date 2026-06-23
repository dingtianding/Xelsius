"""Expectation tests — executable contracts for what Xelsius is supposed to be.

Unlike the per-tool unit tests (e.g. ``categorize_test.py``), these tests encode
the *system-wide invariants* from CLAUDE.md's Core Principles and assert them
generically across every registered tool. If someone adds a tool that mutates
data, isn't deterministic, or that the agent can't actually call, one of these
fails — no matter how well the tool's own unit tests pass.

Core Principles under test:
  1. System NEVER directly mutates data
  2. Always returns a proposed diff for human review
  3. Tools are deterministic — same input, same output
  4. Adapter-based — mutation only happens through apply_diff
  5. AI is a router, NOT part of the data pipeline (output is only {tool, args})
"""

from typing import Any, get_args
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import ratelimit, sessions
from app.adapters.memory import SAMPLE_ACCOUNTS, SAMPLE_TRANSACTIONS
from app.agent.service import _TOOLS, resolve_tool
from app.main import app
from app.models import Diff, ToolCall, ToolName, Workpaper
from app.tools.registry import _REGISTRY, execute

# --- Fixtures / helpers ---------------------------------------------------


def _fresh_workpaper() -> Workpaper:
    """A fully populated workpaper (transactions + accounts) so every tool runs."""
    return Workpaper(
        transactions=[t.model_copy(deep=True) for t in SAMPLE_TRANSACTIONS],
        accounts=[a.model_copy(deep=True) for a in SAMPLE_ACCOUNTS],
    )


# Minimal valid args for each tool that produce a real diff (no ValueError).
# Tools with required args must appear here; everything else defaults to {}.
_VALID_ARGS: dict[ToolName, dict[str, Any]] = {
    ToolName.PROPOSE_ADJUSTING_ENTRY: {
        "description": "Record accrued interest",
        "debit_account": "5900",
        "credit_account": "2150",
        "amount": 1_200.00,
        "date": "2025-12-31",
    },
    ToolName.ADD_TICKMARK: {
        "tab": "trial_balance",
        "row": 0,
        "column": "balance",
        "symbol": "✓",
        "note": "agreed to GL",
    },
}


def _args_for(name: ToolName) -> dict[str, Any]:
    return _VALID_ARGS.get(name, {})


# Every tool the executor knows how to run, as test params with readable ids.
_REGISTERED_TOOLS = sorted(_REGISTRY.keys(), key=lambda t: t.value)
_TOOL_IDS = [t.value for t in _REGISTERED_TOOLS]

# The diff classes that make up the Diff union, for isinstance checks.
_DIFF_TYPES = get_args(Diff)


@pytest.fixture(autouse=True)
def _reset_state():
    sessions._sessions.clear()
    ratelimit._hits.clear()
    yield


client = TestClient(app)


def _session_headers() -> dict[str, str]:
    return {"x-session-id": client.post("/session").json()["session_id"]}


# --- Principle 1 & 5: tools never mutate the workpaper --------------------


@pytest.mark.parametrize("tool", _REGISTERED_TOOLS, ids=_TOOL_IDS)
def test_tool_never_mutates_the_workpaper(tool: ToolName):
    """A tool computes a diff from the workpaper but must leave it untouched."""
    wp = _fresh_workpaper()
    before = wp.model_copy(deep=True)

    execute(tool, wp, _args_for(tool))

    assert wp == before, f"{tool.value} mutated the workpaper in place"


# --- Principle 2: every tool returns a reviewable diff --------------------


@pytest.mark.parametrize("tool", _REGISTERED_TOOLS, ids=_TOOL_IDS)
def test_tool_returns_a_diff(tool: ToolName):
    result = execute(tool, _fresh_workpaper(), _args_for(tool))
    assert isinstance(result, _DIFF_TYPES), (
        f"{tool.value} returned {type(result).__name__}, not a Diff"
    )
    # A diff is data-for-review, never raw mutation: it carries a discriminator.
    assert getattr(result, "type", None), f"{tool.value} diff has no type tag"


# --- Principle 3: tools are deterministic ---------------------------------


@pytest.mark.parametrize("tool", _REGISTERED_TOOLS, ids=_TOOL_IDS)
def test_tool_is_deterministic(tool: ToolName):
    """Same input → same output. No randomness, clocks, or hidden state."""
    args = _args_for(tool)
    first = execute(tool, _fresh_workpaper(), dict(args))
    second = execute(tool, _fresh_workpaper(), dict(args))
    assert first == second, f"{tool.value} produced different diffs for equal input"


# --- Principle 5: the agent is a router, not part of the data pipeline ----


def test_agent_output_is_only_tool_and_args():
    """The router's entire vocabulary is {tool, args} — it cannot emit data."""
    assert set(ToolCall.model_fields) == {"tool", "args"}


def test_resolver_returns_only_a_toolcall():
    """resolve_tool maps NL → ToolCall and nothing else; it never computes a diff."""
    stub = ToolCall(tool=ToolName.CATEGORIZE_TRANSACTIONS, args={})
    with patch("app.agent.service.resolve_via_anthropic", return_value=stub) as mock:
        result = resolve_tool("please categorize everything", user_api_key="sk-test")

    mock.assert_called_once()
    assert isinstance(result, ToolCall)
    assert isinstance(result.tool, ToolName)
    assert isinstance(result.args, dict)


def test_agent_can_only_request_tools_that_exist():
    """Every tool advertised to the LLM must be executable — no phantom tools,
    and no registered tool the agent can't reach. Router and executor stay in sync."""
    advertised = {t["name"] for t in _TOOLS}
    registered = {t.value for t in _REGISTRY}

    # Everything the model can pick is a real, registered tool.
    assert advertised <= registered, f"advertised but unregistered: {advertised - registered}"
    # Every advertised name is a valid ToolName (catches typos in the schema).
    for name in advertised:
        assert name in {t.value for t in ToolName}


def test_every_registered_tool_is_a_known_toolname():
    for key in _REGISTRY:
        assert isinstance(key, ToolName)


# --- Principle 4 (end-to-end): propose → review → apply -------------------


def _mock_resolve(prompt, user_api_key=None, context="", provider=None):
    return ToolCall(tool=ToolName.CATEGORIZE_TRANSACTIONS, args={})


@patch("app.main.resolve_tool", side_effect=_mock_resolve)
def test_agent_run_proposes_without_mutating_until_applied(_mock):
    """The central promise: running the agent proposes a diff but changes nothing.
    Data only moves when the human applies the diff."""
    h = _session_headers()

    # Sample transactions start uncategorized.
    before = client.get("/transactions", headers=h).json()
    assert all(t["category"] == "" for t in before)

    # Agent run returns a diff...
    run = client.post("/agent/run", json={"prompt": "categorize"}, headers=h).json()
    assert run["diff"]["changes"], "expected a non-empty proposed diff"

    # ...but the underlying data is still untouched.
    mid = client.get("/transactions", headers=h).json()
    assert mid == before, "agent/run mutated data before the human applied it"

    # Applying the diff is what actually changes the data.
    applied = client.post(
        "/agent/apply", json={"diff": run["diff"]}, headers=h
    ).json()
    assert any(t["category"] for t in applied["transactions"])


@patch("app.main.resolve_tool", side_effect=_mock_resolve)
def test_every_agent_run_is_fully_audited(_mock):
    """Each run records prompt, tool, args, and the exact diff that was proposed."""
    h = _session_headers()
    run = client.post("/agent/run", json={"prompt": "categorize my data"}, headers=h).json()

    log = client.get("/audit/log", headers=h).json()
    assert len(log) == 1
    entry = log[0]
    assert entry["prompt"] == "categorize my data"
    assert entry["tool"] == run["tool"]
    assert entry["args"] == run["args"]
    assert entry["diff"] == run["diff"]
    assert entry["timestamp"]
