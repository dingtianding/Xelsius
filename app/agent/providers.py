"""LLM provider abstraction — swap between Gemini (free), Groq (free), and Claude."""

from __future__ import annotations

import logging
import os
from typing import Any

from app.models import ToolCall, ToolName

log = logging.getLogger(__name__)

# Provider health state — populated at startup by ping_all_providers()
_provider_health: dict[str, bool] = {}


def get_provider() -> str:
    return os.environ.get("XELSIUS_LLM_PROVIDER", "gemini")


def get_health() -> dict[str, bool]:
    """Return a copy of the current provider health state."""
    return dict(_provider_health)


def _ping_anthropic() -> bool:
    import anthropic

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return False
    try:
        client = anthropic.Anthropic(api_key=key)
        client.messages.create(
            model=os.environ.get("XELSIUS_MODEL", "claude-haiku-4-5"),
            max_tokens=1,
            messages=[{"role": "user", "content": "ping"}],
        )
        return True
    except Exception as exc:
        log.warning("anthropic ping failed: %s", exc)
        return False


def _ping_gemini() -> bool:
    from google import genai

    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return False
    try:
        client = genai.Client(api_key=key)
        model = os.environ.get("XELSIUS_GEMINI_MODEL", "gemini-2.0-flash")
        client.models.generate_content(model=model, contents="ping")
        return True
    except Exception as exc:
        log.warning("gemini ping failed: %s", exc)
        return False


def _ping_groq() -> bool:
    from groq import Groq

    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return False
    try:
        client = Groq(api_key=key)
        model = os.environ.get("XELSIUS_GROQ_MODEL", "llama-3.3-70b-versatile")
        client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=1,
        )
        return True
    except Exception as exc:
        log.warning("groq ping failed: %s", exc)
        return False


def ping_all_providers() -> dict[str, bool]:
    """Ping every provider that has an API key configured. Updates global health state."""
    global _provider_health

    pingers = {
        "gemini": _ping_gemini,
        "groq": _ping_groq,
        "anthropic": _ping_anthropic,
    }

    results: dict[str, bool] = {}
    for name, ping_fn in pingers.items():
        results[name] = ping_fn()
        status = "ok" if results[name] else "unavailable"
        log.info("provider %s: %s", name, status)

    _provider_health = results
    return results


def resolve_via_anthropic(
    prompt: str,
    system: str,
    tools: list[dict[str, Any]],
    api_key: str | None = None,
) -> ToolCall:
    import anthropic

    if api_key:
        client = anthropic.Anthropic(api_key=api_key)
    else:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY not set")
        client = anthropic.Anthropic(api_key=key)

    response = client.messages.create(
        model=os.environ.get("XELSIUS_MODEL", "claude-haiku-4-5"),
        max_tokens=256,
        system=system,
        tools=tools,
        tool_choice={"type": "any"},
        messages=[{"role": "user", "content": prompt}],
    )

    for block in response.content:
        if block.type == "tool_use":
            return ToolCall(tool=ToolName(block.name), args=block.input)

    raise ValueError(f"Claude did not return a tool call for prompt: {prompt!r}")


def resolve_via_gemini(
    prompt: str,
    system: str,
    tools: list[dict[str, Any]],
    api_key: str | None = None,
) -> ToolCall:
    from google import genai
    from google.genai import types

    key = api_key or os.environ.get("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")

    client = genai.Client(api_key=key)

    # Convert Anthropic tool format → Gemini FunctionDeclaration
    function_declarations = []
    for tool in tools:
        schema = tool.get("input_schema", {})
        function_declarations.append(
            types.FunctionDeclaration(
                name=tool["name"],
                description=tool.get("description", ""),
                parameters_json_schema=schema,
            )
        )

    gemini_tool = types.Tool(function_declarations=function_declarations)

    model = os.environ.get("XELSIUS_GEMINI_MODEL", "gemini-2.0-flash")

    response = client.models.generate_content(
        model=model,
        contents=f"{system}\n\nUser request: {prompt}",
        config=types.GenerateContentConfig(
            tools=[gemini_tool],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        ),
    )

    if response.function_calls:
        fc = response.function_calls[0]
        return ToolCall(tool=ToolName(fc.name), args=dict(fc.args) if fc.args else {})

    raise ValueError(f"Gemini did not return a tool call for prompt: {prompt!r}")


def resolve_via_groq(
    prompt: str,
    system: str,
    tools: list[dict[str, Any]],
    api_key: str | None = None,
) -> ToolCall:
    from groq import Groq

    key = api_key or os.environ.get("GROQ_API_KEY", "")
    if not key:
        raise RuntimeError("GROQ_API_KEY not set")

    client = Groq(api_key=key)

    # Convert Anthropic tool format → OpenAI-compatible format
    groq_tools = []
    for tool in tools:
        schema = tool.get("input_schema", {})
        # Groq/Llama rejects empty properties — omit parameters entirely if none
        fn_def: dict[str, Any] = {
            "name": tool["name"],
            "description": tool.get("description", ""),
        }
        if schema.get("properties"):
            fn_def["parameters"] = schema
        groq_tools.append({"type": "function", "function": fn_def})

    model = os.environ.get("XELSIUS_GROQ_MODEL", "llama-3.3-70b-versatile")

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        tools=groq_tools,
        tool_choice="required",
    )

    message = response.choices[0].message
    if message.tool_calls:
        tc = message.tool_calls[0]
        import json
        raw = tc.function.arguments
        if raw and isinstance(raw, str):
            args = json.loads(raw)
        elif raw and isinstance(raw, dict):
            args = raw
        else:
            args = {}
        if args is None:
            args = {}
        return ToolCall(tool=ToolName(tc.function.name), args=args)

    raise ValueError(f"Groq did not return a tool call for prompt: {prompt!r}")


# --- Text-only completions (ask / plan modes) ---


def _ask_anthropic(prompt: str, system: str, api_key: str | None = None) -> str:
    import anthropic

    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY not set")
    client = anthropic.Anthropic(api_key=key)
    response = client.messages.create(
        model=os.environ.get("XELSIUS_MODEL", "claude-haiku-4-5"),
        max_tokens=1024,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text


def _ask_gemini(prompt: str, system: str, api_key: str | None = None) -> str:
    from google import genai

    key = api_key or os.environ.get("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    client = genai.Client(api_key=key)
    model = os.environ.get("XELSIUS_GEMINI_MODEL", "gemini-2.0-flash")
    response = client.models.generate_content(model=model, contents=f"{system}\n\nUser: {prompt}")
    return response.text or ""


def _ask_groq(prompt: str, system: str, api_key: str | None = None) -> str:
    from groq import Groq

    key = api_key or os.environ.get("GROQ_API_KEY", "")
    if not key:
        raise RuntimeError("GROQ_API_KEY not set")
    client = Groq(api_key=key)
    model = os.environ.get("XELSIUS_GROQ_MODEL", "llama-3.3-70b-versatile")
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        max_tokens=1024,
    )
    return response.choices[0].message.content or ""


ASK_PROVIDER_FNS = {
    "gemini": _ask_gemini,
    "groq": _ask_groq,
    "anthropic": _ask_anthropic,
}
