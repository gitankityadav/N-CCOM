# Intellectual property and asset review

An engineering review, not legal advice. It does not guarantee that the application is free of third-party rights. **Items marked “Decide” need a person.**

| Asset | Source | Finding |
|---|---|---|
| Original code and dataset | Your handover | Kept. The handover has no licence file. **Decide:** confirm who owns it and add one |
| New code, `src/command`, `backend/app/command` | Written for this project | No code was copied from the simulation |
| Simulation design | care-compass-md.vercel.app | Layout ideas and features were followed; assets and source were not copied. **Decide:** confirm that you own the design |
| TCS logo (`public/brand/tcs-logo.jpg`) | Supplied by the project owner for the TCS-branded interface; the black-and-white rendition from Wikimedia Commons, file "TCS Logo (cropped).jpg", marked public domain there | A trademark. Shown unaltered in both interfaces through `src/components/BrandLogo.jsx`. The older colour files `public/tcs-logo.*` are no longer referenced. **Decide:** confirm TCS brand approval before any external use |
| `hospital-operations-background.png`, `patient-anatomy-model.png` | Handover | Embedded metadata says they were made with ChatGPT image tools. **Decide:** check the account’s terms and your policy on generated images |
| `sarah_robot.png`, `copilot-nurse.svg` | Handover | No source information. **Decide:** confirm origin and rights |
| Reference documents in `docs/reference` | Handover | Kept unchanged. **Decide:** remove before sharing outside if internal |
| Icons | Lucide | ISC licence |
| Fonts | Inter, Space Grotesk | SIL Open Font License 1.1, bundled |
| Hospital, patient and supplier names | Synthetic dataset | Marked synthetic. Device records name real manufacturers, such as Philips, Baxter and Medtronic, in **invented** failures and recalls. **Decide:** replace those names before any public demonstration |

## Code libraries

See THIRD_PARTY_LICENSES.md. `react-leaflet` uses the **Hippocratic License 2.1**, which many legal teams review. It came with the original application.

## Online services

| Service | Terms to check |
|---|---|
| OpenStreetMap map images | Attribution is shown. The public tile server is for light use; use a paid or own tile server in production |
| CARTO map images, Classic view | Commercial use can need a licence |
| Open-Meteo | The free service is for non-commercial use. Commercial use needs a subscription |
| OSRM demonstration router, Classic view | Not for production |
| Gemini and Vertex AI | Your Google Cloud agreement |
