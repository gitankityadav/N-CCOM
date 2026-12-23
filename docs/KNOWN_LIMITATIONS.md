# Known limitations

## Not proven

- **Gemini and Vertex AI were never called.** I had no credentials. The path was tested against a local stand-in.
- **Windows was not tested.** The commands were tested on Linux.
- **Live weather and map images** were blocked in my test network.

## Not implemented

- The 25th planned agent, Clinical Documentation.
- Connections to an EHR, device telemetry, indoor location, email, SMS, ERP or suppliers. Purchase orders are records with a simulated number.
- Real-time updates. Screens refresh every few seconds.
- Languages other than English.

## Simplified on purpose

- Limits, weights, demand rates and weather rules are demonstration values.
- Failure risk and forecasts are rules, not trained models.
- Distances are straight lines times 1.25, and travel times are estimates.
- Shipment positions are estimated from times. Patient home zones are invented from the patient id, because the data has no addresses.
- The floor plan and 3D building are schematic. The data records a unit, not a room.
- Supplier prices are invented.
- AR bedside shows the record over the camera picture. It does not track objects in space. Code reading needs a browser with the `BarcodeDetector` feature; otherwise type the code.
- Highest autonomy is “one tap”. The simulation also showed higher levels. I left them out, because an agent must not change patient care without a person.

## Differences from the simulation

- I opened the simulation’s main screens, but not Patients, Workforce, Analytics, Handover, Audit trail, Ask, Field nurse phone, the AR result and the “Detailed view” variants. Those were built from the handover data and your prompt, so their layout can differ.
- The simulation has 24 distinct agents plus one future agent. Your prompt says 25.
- Its animations were replaced by recorded activity.

## Behaviour to know

- The four original scenarios (and SCN5) already contain finished records, so “Run on the records” usually answers “already completed”. Use “Start live workflow” to see the process.
- Device readings end on 10–11 November 2026.
- Nurse loads include patients at other sites, as in the data.
- Doctor, Technician, Auditor and Dispatcher roles have no demonstration account.
- Run one API process.
