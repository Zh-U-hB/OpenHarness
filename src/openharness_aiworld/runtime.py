"""A restricted OpenHarness runtime for AIWorld.

This builder intentionally avoids OpenHarness's default CLI runtime because the
default runtime registers file, shell, MCP, skill, and coding-assistant tools.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Mapping

from openharness.api.client import SupportsStreamingMessages
from openharness.api.openai_client import OpenAICompatibleClient
from openharness.config.settings import PermissionSettings
from openharness.engine.query_engine import QueryEngine
from openharness.engine.stream_events import (
    AssistantTextDelta,
    AssistantTurnComplete,
    ErrorEvent,
    StatusEvent,
    StreamEvent,
    ToolExecutionCompleted,
    ToolExecutionStarted,
)
from openharness.permissions.checker import PermissionChecker
from openharness.permissions.modes import PermissionMode
from openharness.tools.base import ToolRegistry

from .prompt import build_aiworld_system_prompt
from .tools import AIWORLD_TOOL_NAMES, create_aiworld_tool_registry


@dataclass
class AiworldBrainResult:
    tool_name: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    assistant_text: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


class AiworldBrainRuntime:
    source = "openharness_aiworld"

    def __init__(
        self,
        *,
        api_client: SupportsStreamingMessages,
        model: str,
        cwd: str | Path,
        tool_registry: ToolRegistry | None = None,
        max_turns: int = 3,
        max_tokens: int = 900,
        session_id: str = "aiworld-session",
    ) -> None:
        self.tool_registry = tool_registry or create_aiworld_tool_registry()
        self.engine = QueryEngine(
            api_client=api_client,
            tool_registry=self.tool_registry,
            permission_checker=PermissionChecker(
                PermissionSettings(
                    mode=PermissionMode.FULL_AUTO,
                    allowed_tools=list(AIWORLD_TOOL_NAMES),
                    denied_tools=[
                        "bash",
                        "read_file",
                        "write_file",
                        "edit_file",
                        "glob",
                        "grep",
                        "notebook_edit",
                        "mcp",
                        "list_mcp_resources",
                        "read_mcp_resource",
                    ],
                )
            ),
            cwd=Path(cwd).resolve(),
            model=model,
            system_prompt=build_aiworld_system_prompt(),
            max_tokens=max_tokens,
            max_turns=max_turns,
            tool_metadata={"session_id": session_id, "aiworld_only_tools": list(AIWORLD_TOOL_NAMES)},
            settings=None,
        )

    @classmethod
    def from_openai_compatible(
        cls,
        *,
        api_key: str,
        base_url: str,
        model: str,
        cwd: str | Path,
        session_id: str,
        timeout: float = 18.0,
    ) -> "AiworldBrainRuntime":
        return cls(
            api_client=OpenAICompatibleClient(api_key=api_key, base_url=base_url, timeout=timeout),
            model=model,
            cwd=cwd,
            session_id=session_id,
        )

    async def close(self) -> None:
        close = getattr(self.engine.api_client, "close", None)
        if close is not None:
            await close()

    async def submit_state(self, context: Mapping[str, Any]) -> AiworldBrainResult:
        result = AiworldBrainResult()
        prompt = _format_aiworld_context(context)
        async for event in self.engine.submit_message(prompt):
            _record_event(result, event)
        return result


def _format_aiworld_context(context: Mapping[str, Any]) -> str:
    return (
        "Plan the survivor's next game action from this authoritative AIWorld state. "
        "Use exactly one AIWorld game tool when action is needed.\n\n"
        f"{dict(context)}"
    )


def _record_event(result: AiworldBrainResult, event: StreamEvent) -> None:
    if isinstance(event, AssistantTextDelta):
        result.assistant_text += event.text
        return
    if isinstance(event, ToolExecutionStarted):
        result.events.append({"kind": "tool_started", "tool_name": event.tool_name, "input": event.tool_input})
        return
    if isinstance(event, ToolExecutionCompleted):
        result.events.append(
            {
                "kind": "tool_completed",
                "tool_name": event.tool_name,
                "is_error": event.is_error,
                "metadata": event.metadata,
            }
        )
        plan = event.metadata.get("aiworld_plan") if isinstance(event.metadata, dict) else None
        if isinstance(plan, dict):
            result.tool_name = str(plan.get("tool_name") or event.tool_name)
            raw_args = plan.get("args", {})
            result.args = dict(raw_args) if isinstance(raw_args, dict) else {}
        return
    if isinstance(event, AssistantTurnComplete):
        text = event.message.text
        if text:
            result.assistant_text += text
        return
    if isinstance(event, ErrorEvent):
        result.error = event.message
        result.events.append({"kind": "error", "message": event.message})
        return
    if isinstance(event, StatusEvent):
        result.events.append({"kind": "status", "message": event.message})
