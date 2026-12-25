# Testing and validation

## Run the tests

| Command | What it covers | Needs |
|---|---|---|
| `npm test` | Frontend rules and gateway | `npm run local` once (installs the packages) |
| `npm run test:backend` | API, agents, workflows, permissions, database | PostgreSQL. Uses `care_compass_test`, recreated each time |
| `python tests/e2e/run_e2e.py` | Every persona, screen and workflow in a browser | A running application, `pip install playwright`, `playwright install chromium` |
| `python tests/security/probe.py` | Security checks from outside | A running application |
| `python tests/performance/measure.py` | Response times | A running application |
| `npm --prefix server run validate:scenarios` | Original scenarios SCN1–SCN5 | A running database |

Run the browser tests on a demonstration database, because they change records. Add `reset` to test the password reset too; after that the documented vendor password no longer works on that copy.

## Results on 23 December 2026

Tested on Linux with Node 22.24, Python 3.13 and PostgreSQL 16, from a freshly extracted copy, as a normal user, in a folder with spaces in its name.

| Suite | Passed | Failed | Original handover |
|---|---|---|---|
| Backend | 201, plus 22 subtests | 0 | 122 passed, 2 failed |
| Frontend | 31 | 0 | 25 passed |
| Gateway | 9 | 0 | 9 passed |
| Browser, with the `reset` option | 35 | 0 | None existed |
| Security probe | 22 | 0 | None existed |
| Scenario checks | 11, with 2 data-label warnings | 0 | 11, same warnings |

### Failures found and fixed on the way

- A device’s use state overwrote its US state, which silently blocked loans from other hospitals.
- A nurse briefly got “not found” on a workflow she had just started.
- A new security gate blocked the patient device page.
- Weather checks waited four seconds on every request when the service was unreachable.
- A checklist was only checked in the browser. The server now refuses approval without it.

### Two original tests were changed

- The role-menu test now skips personas that use the new interface.
- One source search was adjusted because the `App` function gained parameters.

## Gemini

I had no Google credentials. I ran Google’s SDK (`google-genai` 2.34.0) in the running API against `tests/ai/stub_gemini.py`, a local server that answers in Gemini’s format.

| Case | Result |
|---|---|
| Valid answer | Explanation shown, 321 input and 45 output tokens recorded |
| Invalid JSON, unknown evidence, claim of a completed action | Refused, `invalid_response`, rules result kept |
| Quota (429), denied (403), no answer in 10 s | `rate_limited`, `authentication_failed`, `timeout`; rules result kept |
| Three failures | Calls paused |
| Ask with agent tools | Tool call, tool result and final answer completed |
| Workflow recommendation (H5) | Explanation attached |

**Not proven:** Google sign-in, Vertex AI access, the real model’s quality and whether it always keeps to the schema.

## Not tested

- Windows and macOS. The start script was written for Windows, but I had only Linux.
- Live weather and map images, because my test network blocked both. The “unavailable” messages were tested instead.
- The camera in AR bedside on a real phone.
- Other browsers than Chrome, and screen readers.
- Long running or heavy load.
