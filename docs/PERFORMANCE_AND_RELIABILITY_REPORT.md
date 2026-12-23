# Performance and reliability report

Measured on a two-core Linux container with everything on one machine and the full dataset. Your figures will differ. Repeat them with `python tests/performance/measure.py`.

## Response times, 25 requests each

| Request | Median | 95th percentile |
|---|---|---|
| Persona dashboards | 8–11 ms | 9–13 ms |
| Devices | 5 ms | 7 ms |
| Device gap radar, 10 rules | 6 ms | 7 ms |
| Care gap radar, 9 rules | 7 ms | 8 ms |
| Patients | 18 ms | 19 ms |
| Analytics | 18 ms | 23 ms |
| Region map | 9 ms | 10 ms |
| One agent, rules only | 5–6 ms | 6–7 ms |

## Light load, 420 mixed requests

| At the same time | Requests per second | Median | 95th percentile | Failed |
|---|---|---|---|---|
| 1 | 107 | 9 ms | 20 ms | 0 |
| 10 | 165 | 59 ms | 97 ms | 0 |
| 25 | 182 | 135 ms | 182 ms | 0 |

One API process reaches its limit near 180 requests per second here. This is not a stress or endurance test. Gemini time is not included, because it was not available.

## Website size

| Load | Before | Now |
|---|---|---|
| Script needed to sign in and open a dashboard | about 1,200 KB | about 225 KB, about 75 KB compressed |
| Maps | included | 154 KB, only on the map screen |
| Original interface | included | 913 KB, only when opened |

The first start from an empty folder took 21 seconds in the test, with fast package downloads. Expect several minutes on a normal connection.

## Reliability

| Situation | Behaviour | Checked by |
|---|---|---|
| Gemini fails or is slow | Rules result with a clear label | Stand-in server test |
| Weather is unreachable | Message, demonstration presets, one-minute pause between tries | Test run without network |
| Map images blocked | Positions still shown, with a message | Test run without network |
| Service stops during a step | Run marked as stopped, can be started again | Automated test |
| A change fails half-way | Nothing from the step is saved | Automated test |
| Two people decide at once | One succeeds, the others get 409 | Automated test, six at once |
| Same workflow started twice | Refused | Automated test |
| Temporary server problem in the browser | Last data stays visible, with “Try again” | Code review |
