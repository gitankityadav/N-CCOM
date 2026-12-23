# Architecture

```mermaid
flowchart LR
  B[Browser<br/>React app] -->|HTTPS or loopback HTTP, bearer token| A[FastAPI<br/>127.0.0.1:8000]
  P[Bedside device page<br/>signed device token] --> A
  A --> D[(PostgreSQL<br/>127.0.0.1:55432)]
  A -->|optional| G[Gemini or Vertex AI]
  A -->|optional| W[Open-Meteo]
  B -->|map images| O[OpenStreetMap]
  X[Express gateway<br/>optional] --> A
```

There is one backend and one database. The command platform was added inside the existing FastAPI service and uses the existing tables, accounts, audit log and H6 approval logic.

## Parts

| Part | Role |
|---|---|
| `src/main.jsx` | Signs the user in and opens the workspace for the role. Loads the original app only for its own roles, device pages and Classic view |
| `src/command/` | Shell, menu, 40 screens. Each screen group loads on demand |
| `app/command/api.py` | Routes for the workspace. Every request uses one database transaction |
| `app/command/agents.py` | 24 agents. Plain functions that read records and return evidence |
| `app/command/workflows.py` | Five workflows, the engine and the record changes |
| `app/command/ai.py` | The only place in the platform that calls Gemini |
| `app/command/gaps.py` | Rules behind the two gap radars |
| `app/command/core.py` | Scope, distance, readiness, replacement and technician rules |
| `app/command/weather.py` | Live forecast and labelled demonstration presets |
| `app/security.py`, `app/auth.py` | First gate, headers, size limit, throttling, sessions |
| `app/routes/` | Original routes, kept: data, scenarios SCN1–SCN5, H1, H6, Sarah workspaces and Copilot, device messages |

## Decisions

- **Rules decide, Gemini explains.** Eligibility, ranking, risk and blocking rules are ordinary code. Gemini receives their result and evidence. It cannot change them, and its answer is refused if it cites unknown evidence or claims that an action was done.
- **Polling, not push.** The workspace asks the server every 1.5 to 15 seconds while the tab is visible. This needs no extra infrastructure. Server-sent events would suit many users better.
- **In-process workers.** Workflow steps run in a small thread pool in the API process, and state is in PostgreSQL. Run one API process until a shared queue and shared throttling are added.
- **One policy file.** The API and the menu read the same `shared/access-policy.json`.

## Data flow of one decision

1. A person starts a workflow. The engine records the run and its first step.
2. Agents read records. Each step is saved with its evidence and time.
3. The run stops at a decision and notifies the role that owns it.
4. That person approves with choices, or rejects with a reason.
5. The engine locks the records, checks them again, changes them in one transaction and writes the audit log.
