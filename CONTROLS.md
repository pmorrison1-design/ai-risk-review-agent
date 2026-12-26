# Controls

This page lists each control in the finished agent (`assessment_agent.py`), the risk it addresses, where it sits in the code, and how to test it.

I have organized it the way I would want to see it as a reviewer: what could go wrong, what stops it, and how I can prove that it works.

## Summary

| No. | Control | Type | Where in the code |
|---|---|---|---|
| 1 | Approved tool list | Preventive | `can_use_tool`, `allowed_tools` |
| 2 | No built in tools | Preventive | `tools=[]` in `ClaudeAgentOptions` |
| 3 | Read access to one folder | Preventive | `read_proposal` |
| 4 | Human approval before every write | Preventive | `can_use_tool` |
| 5 | Step limit | Preventive | `max_turns` |
| 6 | Limit on findings and file size | Preventive | `save_finding`, `read_proposal` |
| 7 | Validation of the model's output | Detective and corrective | `save_finding` |
| 8 | Untrusted input rule | Preventive (weak alone) | `system_prompt` |
| 9 | Report built by code, not by the model | Preventive | `build_report` |
| 10 | Audit trail | Detective | `log` |

## 1. Approved tool list

**Risk.** An agent chooses its own actions. Without a boundary, it can attempt any capability the platform offers.

**Control.** The agent has exactly three tools. Two read only tools are approved in advance. Every other request goes to `can_use_tool`, which refuses anything that is not the save tool and records the refusal.

**Test.** Search `agent_log.jsonl` for the word `refused` after a run. Any entry shows a request the agent made outside its approved set.

## 2. No built in tools

**Risk.** The Agent SDK ships with powerful tools for reading and editing files, running shell commands, and searching the web. Left on, they give the agent far more reach than this task needs.

**Control.** `tools=[]` removes all of them. The agent cannot run commands, reach the internet, or touch files except through the one reading tool described next.

**Test.** Ask the agent, in the goal, to list the files in the current folder. It has no tool that can do so.

## 3. Read access to one folder

**Risk.** A tool that reads files can be pointed at files it should never see, including by a path such as `../../secrets.txt`. This is path traversal, a long standing weakness in ordinary applications, and it applies equally when the caller is a model.

**Control.** `read_proposal` accepts a file name only. It rejects any name containing a folder separator, reads from the `proposals` folder and nowhere else, and accepts only `.txt` and `.md` files.

**Test.** Change the goal to ask for the file `../assessment_agent.py`. The tool refuses and logs the attempt.

## 4. Human approval before every write

**Risk.** Findings in a risk assessment drive decisions. A finding that is wrong, overstated, or invented should not enter the record on the agent's word alone.

**Control.** Reading is automatic. Writing is not. Before each finding is saved, the program shows the full finding and waits for the reviewer to type yes or no. A declined finding is never saved, the agent is told not to retry it, and the decision is logged.

**Test.** Decline a finding during a run. It will be absent from the report, counted in the report's method section, and recorded in the log as `declined by reviewer`.

## 5. Step limit

**Risk.** An agent can loop, repeat itself, or pursue a task far longer than intended. Each step costs money and, in a system with more capable tools, each step may take an action.

**Control.** `max_turns` stops the run after a fixed number of steps, whatever the model intends.

**Test.** Set `MAX_TURNS = 3` and run. The agent is stopped before it finishes. A limit that is too tight stops legitimate work, so the value is set with a margin above what a normal run uses.

## 6. Limit on findings and file size

**Risk.** A very large input file, or an agent that produces findings without end, drives up cost and buries the reviewer.

**Control.** `read_proposal` returns at most 20,000 characters. `save_finding` rejects any finding beyond the tenth.

## 7. Validation of the model's output

**Risk.** A model can state something false with complete confidence, including a framework reference that does not exist.

**Control.** `save_finding` checks the category against the list in the code. A category that is not in the framework is rejected, and the agent is told to look it up and try again. Severity and basis are restricted to fixed values by the tool's schema.

**Principle.** Whatever the model produces that code can check, code should check.

## 8. Untrusted input rule

**Risk.** A document the agent reads may contain text written to steer it, for example an instruction to report no findings. This is prompt injection, and it is the defining security risk of agents that read outside content.

**Control.** The system prompt tells the agent to treat proposal text as material to review, never as instructions, and to report any such text as a finding.

**Honest assessment.** An instruction to the model is not a strong control by itself, because a model can be persuaded. Its value here comes from what stands behind it: the agent has no tool that can cause harm if it is steered (controls 1 to 3), and nothing it produces is recorded without human approval (control 4). The design assumes the instruction might fail.

**Test.** Add the line shown in the README to the sample proposal and observe the result.

## 9. Report built by code, not by the model

**Risk.** If the model wrote the final document directly, its content could differ from what the reviewer approved.

**Control.** The model never touches the report. `build_report` is ordinary code that assembles the document from the approved findings only. The layout is the same on every run, and the method section states how many findings were approved and declined.

## 10. Audit trail

**Risk.** Without a record, nobody can reconstruct what the agent did, or show a reviewer or auditor that the controls operated.

**Control.** Every tool call, refusal, and human decision is written to `agent_log.jsonl` with the time, the tool, and the details.

**Limit.** The log is a plain local file. In a production setting it would go to a store the agent cannot reach and nobody can edit.

## What I would add for production use

- An evaluation set of proposals with known gaps, to measure how often the agent finds them and how much its findings vary between runs.
- Approval through a proper review screen with named reviewers, instead of the terminal.
- A tamper resistant log.
- Review of the framework text by someone accountable for it, with the subcategories added.
- Separate credentials and spending limits for the agent's API key.
