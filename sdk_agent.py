"""
sdk_agent.py
The same risk review agent, rebuilt with the Claude Agent SDK.

WHAT CHANGED FROM first_agent.py
In first_agent.py you wrote the loop yourself. Here the SDK runs the loop,
and you supply only three things: the tools, the controls, and the goal.

HOW TO RUN IT (Windows PowerShell)
1. Make a clean folder for it and move this file there:
      mkdir $HOME\agent-lab
      cd $HOME\agent-lab
2. Install the SDK (needs Python 3.10 or later):
      pip install claude-agent-sdk
3. Set your API key in this window:
      $env:ANTHROPIC_API_KEY="your key here"
4. Run it:
      python sdk_agent.py
"""

import asyncio
import json
import warnings
from datetime import datetime
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    query,
    tool,
)
from claude_agent_sdk.types import (
    HookMatcher,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

# The SDK prints a notice that lookups skip the approval step. That is the
# design here (lookups only read), so the notice is switched off.
warnings.filterwarnings("ignore", message="can_use_tool will not be invoked")

MAX_TURNS = 12                # The step limit. The SDK enforces it for you.
LOG_FILE = "agent_log.jsonl"
FINDINGS_FILE = "findings.txt"

# The SDK names each tool mcp__<server name>__<tool name>.
LOOKUP_TOOL = "mcp__risk__lookup_nist_ai_rmf"
SAVE_TOOL = "mcp__risk__save_finding"

NIST_AI_RMF = {
    "govern": "Policies, roles, and accountability for AI risk are in place "
              "and understood across the organization.",
    "map": "The context, purpose, and likely impacts of the AI system are "
           "identified, including who could be affected.",
    "measure": "AI risks are analyzed, tested, and tracked with suitable "
               "methods and metrics.",
    "manage": "Risks are prioritized and acted on, with plans to respond, "
              "recover, and communicate.",
}


def log(event: str, tool_name: str, detail: Any) -> None:
    """Write one line to the audit trail."""
    record = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "tool": tool_name,
        "detail": detail,
    }
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def text_result(text: str) -> dict[str, Any]:
    """The SDK expects every tool to return its answer in this shape."""
    return {"content": [{"type": "text", "text": text}]}


# ---------------------------------------------------------------------------
# PART 1: THE TOOLS
# The same two tools as before. The @tool line replaces the long
# TOOL_DEFINITIONS list you had in first_agent.py.
# ---------------------------------------------------------------------------

@tool(
    "lookup_nist_ai_rmf",
    "Look up what one of the four NIST AI Risk Management Framework functions "
    "requires. Use this before judging a use case against that function.",
    {
        "type": "object",
        "properties": {
            "function_name": {
                "type": "string",
                "enum": ["govern", "map", "measure", "manage"],
            }
        },
        "required": ["function_name"],
    },
)
async def lookup_nist_ai_rmf(args: dict[str, Any]) -> dict[str, Any]:
    result = NIST_AI_RMF[args["function_name"].strip().lower()]
    log("ran", LOOKUP_TOOL, args)
    return text_result(result)


@tool(
    "save_finding",
    "Record one risk finding or gap in the findings file. Use this once for "
    "each gap you identify.",
    {"title": str, "detail": str},
)
async def save_finding(args: dict[str, Any]) -> dict[str, Any]:
    with open(FINDINGS_FILE, "a", encoding="utf-8") as f:
        f.write(f"{args['title']}\n{args['detail']}\n\n")
    log("ran", SAVE_TOOL, args)
    return text_result(f"Saved finding: {args['title']}")


risk_server = create_sdk_mcp_server(
    name="risk",
    version="1.0.0",
    tools=[lookup_nist_ai_rmf, save_finding],
)


# ---------------------------------------------------------------------------
# PART 2: THE CONTROLS
# The SDK calls this function whenever the agent wants to use a tool that
# has not been approved in advance. Lookups are approved in advance below,
# so only save_finding (and anything unexpected) arrives here.
# ---------------------------------------------------------------------------

async def can_use_tool(
    tool_name: str, input_data: dict, context: ToolPermissionContext
) -> PermissionResultAllow | PermissionResultDeny:
    # Control 1: anything that is not one of our tools is refused outright.
    if tool_name != SAVE_TOOL:
        log("refused", tool_name, input_data)
        return PermissionResultDeny(message=f"{tool_name} is not an approved tool.")

    # Control 2: a person approves every finding before it is saved.
    print("\n   APPROVAL NEEDED to save this finding:")
    for key, value in input_data.items():
        print(f"      {key}: {value}")
    answer = input("   Approve? Type yes or no: ").strip().lower()

    if answer == "yes":
        return PermissionResultAllow(updated_input=input_data)
    log("declined by reviewer", tool_name, input_data)
    return PermissionResultDeny(
        message="Declined by the human reviewer. Do not try to save this finding again."
    )


# The SDK documentation asks for these two small pieces whenever you use
# can_use_tool in Python. They keep the connection open while you answer.
async def keep_stream_open(input_data, tool_use_id, context):
    return {"continue_": True}


async def prompt_stream(goal: str):
    yield {"type": "user", "message": {"role": "user", "content": goal}}


# ---------------------------------------------------------------------------
# PART 3: RUN IT
# There is no loop to write. query() runs it and hands you each message.
# ---------------------------------------------------------------------------

async def main() -> None:
    goal = (
        "Review this proposed AI use case against all four NIST AI RMF functions. "
        "Use case: a bank wants a chatbot that answers customer questions about "
        "their account balances, built on a vendor's large language model. No owner "
        "has been named for it and no testing plan exists yet. "
        "Look up each function, save a finding for each gap, then summarize."
    )

    options = ClaudeAgentOptions(
        system_prompt="You are a careful AI risk reviewer. Use the tools provided. "
                      "When you have finished, give a short summary.",
        mcp_servers={"risk": risk_server},
        tools=[],                       # Remove the built-in tools (files, shell, web).
        allowed_tools=[LOOKUP_TOOL],    # Lookups run without asking.
        can_use_tool=can_use_tool,      # Everything else comes to you first.
        hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[keep_stream_open])]},
        max_turns=MAX_TURNS,
    )

    print("GOAL:", goal, "\n")
    try:
        async for message in query(prompt=prompt_stream(goal), options=options):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, ToolUseBlock):
                        print(f"   [tool] {block.name}({block.input})")
                    elif isinstance(block, TextBlock) and block.text.strip():
                        print(block.text)
            elif isinstance(message, ResultMessage):
                print(f"\nFINISHED: {message.subtype}, {message.num_turns} turns")
                if message.total_cost_usd is not None:
                    print(f"Cost of this run: ${message.total_cost_usd:.4f}")
    except Exception as error:
        # A run that ends early, for example at the step limit, lands here.
        print(f"\nStopped early: {error}")

    print(f"Findings are in {FINDINGS_FILE}. The audit trail is in {LOG_FILE}.")


if __name__ == "__main__":
    asyncio.run(main())
