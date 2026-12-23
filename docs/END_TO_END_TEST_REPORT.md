# End-to-end test report

Chrome, 23 December 2026, on a new installation. The script is `tests/e2e/run_e2e.py`. Every step below was done through the screens, and results were checked in the API.

| Test | People involved | Result |
|---|---|---|
| Sign-in page, wrong password, no CARE/DEVICE switch | – | Passed |
| Patient device page with its own token | Patient | Passed |
| **Device failure**, from report to repaired and verified | Nurse, Biomedical, Vendor | Passed |
| **Device recall**; old device ends in quarantine | Vendor, Biomedical, Nurse | Passed |
| **Weather disruption**; 4 shipments rerouted, 10 visits decided, 6 left for a person | Logistics, Coordinator | Passed |
| **Missed therapy**, with a change of nurse | Coordinator, Head Nurse | Passed |
| **Equipment request** | Nurse, Head Nurse | Passed |
| Rejection needs a reason and changes nothing | Head Nurse, Biomedical | Passed |
| Procurement, from stock check to receipt | Logistics | Passed |
| Gap radar one-tap start and stop | Biomedical | Passed |
| Visits, nurse match, care plan, handover | Coordinator, Nurse, Head Nurse | Passed |
| Move a device and book maintenance | Biomedical | Passed |
| Keep and move a visit, change a shipment, decline a requisition, complete a case | Coordinator, Logistics | Passed |
| Reset a password; the old one stops working (`reset` option) | Administrator | Passed |
| Ask, run an agent, swarm, AR scan | Biomedical, Nurse | Passed |
| Scenarios, what-if, risk, audit export | Command Lead | Passed |
| Gemini status, disable and enable an account, demo refresh | Administrator | Passed |
| Classic view, return, sign out | Head Nurse | Passed |
| No console error or failed request during all of the above | All | Passed |

## Screens

All 123 role and screen combinations were opened at 1440×900 and again at 390×844. Each was checked for a title, console errors, failed requests, error messages, sideways scrolling and broken values. All passed. I also looked at a sample of about 25 screenshots.

This shows that screens load with real data. It does not mean every button on every screen was pressed. For example, the camera button and the map zoom were not pressed.
