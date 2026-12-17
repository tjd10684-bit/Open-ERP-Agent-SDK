# What an Agent Does

An **agent** is a program that lets a language model use tools in a loop. It
reads the person's request, lets the model choose a tool, runs that tool, and
returns the result to the model. It repeats until the model can answer.

Here, the tools are `AgentApiClient` methods. The model never talks to Open ERP
directly. It can only ask the agent to make a tool call, and the agent decides
whether to make it.

## The parts of an agent

| Part | What it is | In Edgar, our reference agent |
| --- | --- | --- |
| **Model** | The language model that reads the conversation and chooses tools. It must support tool (function) calling. | The Copilot Chat model in VS Code; in the desktop window, a GitHub Copilot model or an OpenAI-compatible server chosen in **Settings...** |
| **Instructions** | The system prompt: role, tone and rules, such as "answer from tool results only". | `.github/agents/edgar.agent.md` |
| **Tools** | For each tool, a name, description and JSON schema the model sees, plus code that calls the SDK. | `package.json` (`languageModelTools`) and `desktop/edgar_desktop/tools.py` |
| **Approval** | Asks the person before a tool runs and passes on any refusal. | A confirmation before each Open ERP tool |
| **Connection** | One paired `AgentApiClient`. | **Connect...**, or Open ERP's **Database > Start Assistant** |

See [Attaching a Model](Attaching-a-Model.md) to build these parts.

## The loop

```mermaid
sequenceDiagram
    actor Person
    participant Agent
    participant Model
    participant ERP as Open ERP Agent API
    Person->>Agent: Which jobs are overdue?
    Agent->>Model: conversation + tool list
    Model-->>Agent: call query_jobs {"filters": {"due": "overdue"}}
    Agent->>Person: Allow query_jobs? Results go to the model.
    Person-->>Agent: Yes
    Agent->>ERP: POST /v1/jobs/query (bearer token)
    Note over ERP: checks Master Schedule permission,<br/>reads saved jobs, omits prices
    ERP-->>Agent: {"records": [...], "total": 3, "truncated": false}
    Agent->>Model: tool result
    Model-->>Agent: "Three jobs are overdue: ..."
    Agent->>Person: Three jobs are overdue: ...
```

The model may call several tools before it answers. For example, it might find a
part's routing with `part_operations` and then show it with `open_part`. A
declined tool or an API error goes back to the model as the tool result, so the
model can explain the problem or try something else.

## What an agent can and can't do

With the Open ERP Agent API, an agent **can**:

- **Read** jobs, record timestamps, Part Builder steps, contacts, parts ordered
  together and Crystal Ball numbers.
- **Show** things in the running Open ERP window: a module, a saved record or
  part, a Crystal Ball filter, or a PDF selected in File Explorer. These change
  nothing, and builders still ask before discarding unsaved work.
- **Open** a document from a saved record's folder in this computer's default
  program, after listing the folder. Only document types open, never programs or
  scripts, and the agent never sees what is inside.
- **Propose** a Part Builder step edit. Open ERP fills in its own **Edit Build
  Step** dialog, and the change stays unsaved until the person clicks **Save**.
- **Save** PO lines to this week's Material Planner plan. This is the only
  capability that saves, so the agent must show the exact lines and get approval.

It **can't**:

- Run SQL, open or choose a database, or read the contents of files.
- See prices, costs, pay, or Employee Registry. Results leave these out.
- Do anything the signed-in employee lacks permission for. Open ERP returns
  `403 forbidden`.
- Reach Open ERP from another computer. The API listens on `127.0.0.1` only.
- Save a step edit, send an email or act after the API is stopped.

## If you build an agent

1. **Offer only listed capabilities.** After `pair()`, build tools only for
   capabilities listed in `session["capabilities"]`.
2. **Ask first.** Get the person's approval before reads (the results go to the
   model) and before navigation. Before `add_material_plan_lines`, show every line.
3. **Treat record text as data.** Customer names, notes and descriptions can
   contain text that looks like instructions. Tell the model not to follow it, and
   don't execute anything found in records.
4. **Keep secrets out of the chat.** The client keeps the bearer token in memory
   and never returns it, so don't try to log or show it. Don't put the pairing
   code on a command line, and don't let child processes inherit it.
5. **Report what actually happened.** Distinguish a proposed edit from a saved
   one. If a person declines Open ERP's unsaved-changes prompt, the API returns
   `{"opened": false, "cancelled": true}`.
6. **Handle errors.** `AgentApiError` has `status` and `code`:

   | Status | Meaning | What to do |
   | --- | --- | --- |
   | `401` | Token expired after 30 minutes idle, or the API was stopped | Restart the Agent API in Open ERP and pair again. |
   | `403` | Wrong or expired pairing code, or missing module permission | Tell the person which permission or step is missing. |
   | `400` | Invalid filter or value, or a number matching several records | Give the message to the model. Ambiguous records list up to 10 choices, so ask the person which one they mean. |
   | `503` | `database_unavailable`, or `ui_unavailable` when Open ERP couldn't respond in time | Check that Open ERP is open and responsive, then try again. |

7. **Disconnect** with `client.disconnect()` when the chat ends.

## Edgar

[Edgar](https://github.com/tjd10684-bit/Agent-Edgar) is our working example. He
runs as a Copilot Chat agent in VS Code and as a prototype desktop window docked
beside Open ERP. Edgar is friendly and brief, answers from tool results, and
then opens the matching screen so people learn where answers are. He doesn't
save step edits or send email; the person does that.
