# H1 Known Limitations

1. **Database was not available.** The local pool initialization timed out. SQL mappings rely on existing backend queries; live columns, timestamp keys, audit column types, grants, and query execution remain unverified.
2. **No approved clinical rules.** No new clinical threshold or score is computed. Existing severity/acuity category labels are passed through only; unknown labels are `unspecified`.
3. **No patient-level logistics.** Supply-plan and shipment scenario mapping does not establish a safe patient risk association. H1 omits logistics factors.
4. **No complete device status interpretation.** H1 reports active alarms linked to active patient-device assignments. It does not infer a risk from device operational status.
5. **No fresh-data policy.** Source freshness/age thresholds and stale-record handling are not defined. When timestamps exist they are returned; absent/invalid timestamps are marked unavailable.
6. **No clinical validation.** Synthetic tests establish software behavior, not clinical sensitivity, specificity, safety, or regulatory suitability.
7. **Vertex is unverified.** API dispatch, native SDK request construction, schema compatibility, and provider failures are tested with mocks. Reshma's project, region, runtime identity, IAM, quota, organization data approval, and live Vertex inference remain unverified.
8. **Review persistence is event-only.** Review actions append to the existing `audit_log`; there is no dedicated assessment/result table or current-state query API.
9. **Constrained model explanation.** Gemini returns codes, evidence references, cross-domain groupings, missing-context codes, and within-tier ordering. The backend renders fixed reviewed text; free-form model narrative is intentionally not exposed.
10. **Runtime environment is atypical.** The checked-in `.venv` referenced a missing Python 3.12 interpreter; validation ran after installing declared requirements under Python 3.15 and produced a Starlette/httpx deprecation warning.

Resolve each item with the appropriate database owner, clinical governance, privacy/security reviewer, Reshma, or application maintainer before production use.
