from __future__ import annotations

from typing import AsyncIterator

from openharness.api.client import ApiMessageCompleteEvent, ApiMessageRequest
from openharness.api.usage import UsageSnapshot
from openharness.engine.messages import ConversationMessage, TextBlock, ToolUseBlock
from openharness_aiworld.prompt import build_aiworld_system_prompt
from openharness_aiworld.runtime import AiworldBrainRuntime
from openharness_aiworld.tools import AIWORLD_TOOL_NAMES, create_aiworld_tool_registry


FORBIDDEN_TOOLS = {
    "bash",
    "read_file",
    "write_file",
    "edit_file",
    "glob",
    "grep",
    "mcp",
    "list_mcp_resources",
    "read_mcp_resource",
}


class FakeGameClient:
    def __init__(self) -> None:
        self.requests: list[ApiMessageRequest] = []

    async def stream_message(self, request: ApiMessageRequest) -> AsyncIterator[ApiMessageCompleteEvent]:
        self.requests.append(request)
        if len(self.requests) > 1:
            yield ApiMessageCompleteEvent(
                message=ConversationMessage(
                    role="assistant",
                    content=[TextBlock(text="I proposed collecting wood.")],
                ),
                usage=UsageSnapshot(),
            )
            return
        yield ApiMessageCompleteEvent(
            message=ConversationMessage(
                role="assistant",
                content=[ToolUseBlock(name="collect_resource", input={"kind": "wood"})],
            ),
            usage=UsageSnapshot(),
        )


def test_aiworld_tool_registry_only_exposes_game_tools() -> None:
    registry = create_aiworld_tool_registry()
    names = {tool.name for tool in registry.list_tools()}
    assert names == set(AIWORLD_TOOL_NAMES)
    assert names.isdisjoint(FORBIDDEN_TOOLS)


def test_aiworld_prompt_removes_coding_assistant_identity() -> None:
    prompt = build_aiworld_system_prompt()
    assert "survivor brain" in prompt
    assert "not a coding assistant" in prompt
    assert "run shell commands" in prompt


async def test_aiworld_runtime_passes_only_game_tools_to_model(tmp_path) -> None:
    client = FakeGameClient()
    runtime = AiworldBrainRuntime(api_client=client, model="test-model", cwd=tmp_path)

    result = await runtime.submit_state({"goal_text": "collect wood"})

    assert result.tool_name == "collect_resource"
    assert result.args == {"kind": "wood"}
    assert len(client.requests) == 2
    tools = {tool["name"] for tool in client.requests[0].tools}
    assert tools == set(AIWORLD_TOOL_NAMES)
    assert tools.isdisjoint(FORBIDDEN_TOOLS)
