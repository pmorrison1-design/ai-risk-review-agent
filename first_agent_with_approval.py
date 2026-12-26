"""
first_agent_with_approval.py
The first agent, with a human approval step added before any finding is saved.

WHAT IT DOES
You give it a goal in plain English. The model decides which tool to use,
this program runs the tool, the model reads the result, and the cycle
repeats until the model says it is finished. That cycle is the whole idea
behind every AI agent.

HOW TO RUN IT
1. Install the library:        pip install anthropic
2. Set your API key (from https://console.anthropic.com):
      Mac or Linux:            export ANTHROPIC_API_KEY="your key here"
      Windows PowerShell:      $env:ANTHROPIC_API_KEY="your key here"
3. Run it:                     python first_agent_with_approval.py

Each run costs a few cents of API usage.
"""

import json
from datetime import datetime

import anthropic

MODEL = "claude-sonnet-5-6"   # Change this if you want a different model.
MAX_STEPS = 8                 # Safety limit: the agent stops after this many turns.
LOG_FILE = "agent_log.jsonl"  # Every tool call is recorded here.
FINDINGS_FILE = "findings.txt"


# ---------------------------------------------------------------------------
# PART 1: THE TOOLS
# A tool is an ordinary Python function. The model never runs it directly.
# The model only ASKS for it, and this program decides whether to run it.
# ---------------------------------------------------------------------------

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


def lookup_nist_ai_rmf(function_name: str) -> str:
    """Return a short description of one NIST AI RMF function."""
    key = function_name.strip().lower()
    if key not in NIST_AI_RMF:
        return f"Unknown function '{function_name}'. Choose from: {', '.join(NIST_AI_RMF)}."
    return NIST_AI_RMF[key]


def save_finding(title: str, detail: str) -> str:
    """Append one risk finding to a text file."""
    with open(FINDINGS_FILE, "a", encoding="utf-8") as f:
        f.write(f"{title}\n{detail}\n\n")
    return f"Saved finding: {title}"


# This dictionary connects each tool name to its Python function.
TOOL_FUNCTIONS = {
    "lookup_nist_ai_rmf": lookup_nist_ai_rmf,
    "save_finding": save_finding,
}

# This list is what the model sees. The description matters a great deal:
# it is how the model decides when to use each tool.
TOOL_DEFINITIONS = [
    {
        "name": "lookup_nist_ai_rmf",
        "description": "Look up what one of the four NIST AI Risk Management "
                       "Framework functions requires. Use this before judging "
                       "a use case against that function.",
        "input_schema": {
            "type": "object",
            "properties": {
                "function_name": {
                    "type": "string",
                    "enum": ["govern", "map", "measure", "manage"],
                }
            },
            "required": ["function_name"],
        },
    },
    {
        "name": "save_finding",
        "description": "Record one risk finding or gap in the findings file. "
                       "Use this once for each gap you identify.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short name of the gap."},
                "detail": {"type": "string", "description": "What is missing and why it matters."},
            },
            "required": ["title", "detail"],
        },
    },
]


# ---------------------------------------------------------------------------
# PART 2: THE CONTROLS
# Two simple controls that every real agent should have:
#   1. A log of every tool call (an audit trail).
#   2. A list of allowed tools. Anything else is refused.
# ---------------------------------------------------------------------------

def log_tool_call(name: str, tool_input: dict, result: str) -> None:
    record = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "tool": name,
        "input": tool_input,
        "result": result,
    }
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


NEEDS_APPROVAL = {"save_finding"}   # Tools that a person must approve first.


def approved(name: str, tool_input: dict) -> bool:
    """Show the person what the agent wants to do and ask for a yes."""
    print(f"\n   APPROVAL NEEDED for {name}:")
    for key, value in tool_input.items():
        print(f"      {key}: {value}")
    return input("   Approve? Type yes or no: ").strip().lower() == "yes"


def run_tool(name: str, tool_input: dict) -> str:
    if name not in TOOL_FUNCTIONS:
        result = f"Refused: '{name}' is not an approved tool."
    elif name in NEEDS_APPROVAL and not approved(name, tool_input):
        result = "Declined by the human reviewer. Do not try to save this finding again."
    else:
        try:
            result = TOOL_FUNCTIONS[name](**tool_input)
        except Exception as error:  # Report the error to the model instead of crashing.
            result = f"Tool error: {error}"
    log_tool_call(name, tool_input, result)
    print(f"   [tool] {name}({tool_input}) -> {result}")
    return result


# ---------------------------------------------------------------------------
# PART 3: THE LOOP
# This is the agent. Read this part closely; everything else supports it.
# ---------------------------------------------------------------------------

def run_agent(goal: str, client=None) -> str:
    client = client or anthropic.Anthropic()   # Reads ANTHROPIC_API_KEY for you.
    messages = [{"role": "user", "content": goal}]

    for step in range(1, MAX_STEPS + 1):
        print(f"\nStep {step}: asking the model what to do next")

        response = client.messages.create(
            model=MODEL,
            max_tokens=1500,
            system="You are a careful AI risk reviewer. Use the tools provided. "
                   "When you have finished, give a short summary.",
            tools=TOOL_DEFINITIONS,
            messages=messages,
        )

        # Keep the model's reply in the conversation so it remembers its own work.
        messages.append({"role": "assistant", "content": response.content})

        # If the model did not ask for a tool, it has finished.
        if response.stop_reason != "tool_use":
            return "".join(block.text for block in response.content if block.type == "text")

        # Otherwise, run every tool it asked for and send the results back.
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                result = run_tool(block.name, block.input)
                tool_results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": result}
                )
        messages.append({"role": "user", "content": tool_results})

    return "Stopped: the agent reached the step limit before finishing."


if __name__ == "__main__":
    goal = (
        "Review this proposed AI use case against all four NIST AI RMF functions. "
        "Use case: a bank wants a chatbot that answers customer questions about "
        "their account balances, built on a vendor's large language model. No owner "
        "has been named for it and no testing plan exists yet. "
        "Look up each function, save a finding for each gap, then summarize."
    )
    print("GOAL:", goal)
    answer = run_agent(goal)
    print("\nFINAL ANSWER:\n" + answer)
    print(f"\nFindings were saved to {FINDINGS_FILE}. The audit trail is in {LOG_FILE}.")
