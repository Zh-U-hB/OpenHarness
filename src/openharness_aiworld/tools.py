"""AIWorld-only OpenHarness tools.

These tools do not mutate the game. They turn model tool calls into structured
action proposals that AIWorld's ToolBroker and ActionExecutor can validate and
execute later.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from openharness.tools.base import BaseTool, ToolExecutionContext, ToolRegistry, ToolResult


ResourceKind = Literal["food", "wood", "stone"]
AIWORLD_TOOL_NAMES = ("scan_area", "move_to", "collect_resource", "eat_food", "rest")


class _NoArgs(BaseModel):
    pass


class MoveToInput(BaseModel):
    x: int = Field(description="Target map x coordinate")
    y: int = Field(description="Target map y coordinate")


class CollectResourceInput(BaseModel):
    kind: ResourceKind = Field(description="Resource kind to collect")


class _AiworldProposalTool(BaseTool):
    aiworld_tool_name: str

    def is_read_only(self, arguments: BaseModel) -> bool:
        del arguments
        return True

    async def execute(self, arguments: BaseModel, context: ToolExecutionContext) -> ToolResult:
        del context
        args = arguments.model_dump()
        payload = {"tool_name": self.aiworld_tool_name, "args": args}
        return ToolResult(
            output=json.dumps(payload, ensure_ascii=False),
            metadata={"aiworld_plan": payload},
        )


class ScanAreaTool(_AiworldProposalTool):
    name = "scan_area"
    aiworld_tool_name = "scan_area"
    description = "Observe nearby terrain, resources, and immediate survival context."
    input_model = _NoArgs


class MoveToTool(_AiworldProposalTool):
    name = "move_to"
    aiworld_tool_name = "move_to"
    description = "Move the survivor toward an explicit map coordinate."
    input_model = MoveToInput


class CollectResourceTool(_AiworldProposalTool):
    name = "collect_resource"
    aiworld_tool_name = "collect_resource"
    description = "Move toward and collect the nearest visible resource of the requested kind."
    input_model = CollectResourceInput


class EatFoodTool(_AiworldProposalTool):
    name = "eat_food"
    aiworld_tool_name = "eat_food"
    description = "Eat one food item from inventory to reduce hunger."
    input_model = _NoArgs


class RestTool(_AiworldProposalTool):
    name = "rest"
    aiworld_tool_name = "rest"
    description = "Rest for a short period to reduce fatigue."
    input_model = _NoArgs


def create_aiworld_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (ScanAreaTool(), MoveToTool(), CollectResourceTool(), EatFoodTool(), RestTool()):
        registry.register(tool)
    return registry
