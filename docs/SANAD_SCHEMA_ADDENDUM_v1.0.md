# SANAD Unified Schema v1.0: implementation addendum

`SANAD_UNIFIED_SCHEMA_v1.0.md` is **unchanged**. Its sections 18-21 and several
items of sections 4.7, 5.10, 5.11, 10 and 11 existed only as text. This addendum
adds them as code in `rag_service/app/shared/` and records every place where the
existing code differs from the document, **without changing any of those places**.

Nothing that existed was edited or removed. The only edited existing files are
`statuses.py` (enum members and classes appended, 89 lines added, none removed)
and `schemas/__init__.py` (imports and `__all__` appended).

## 1. What was added

| Where | What |
|---|---|
| `enums/statuses.py` | `ReviewLevel`, `Permission`, `FileFormat`, `NameMatchAlgorithm`, `RetentionAction`, `NotificationType`, `ExportFormat`; 16 `ErrorCode` members from section 11; 6 `AuditAction` members (`DOCUMENT_ARCHIVE`, `DEADLINE_REJECT`, `INVITATION_CREATE`, `INVITATION_REVOKE`, `RETENTION_DELETE`, `PARTY_UPDATE`) |
| `schemas/legal_corpus.py` | `LegalSource`, `LegalArticle` (section 5.11) |
| `schemas/parties.py` | `Party`, Egyptian national-id check (5.10) |
| `schemas/rules.py` | `NameMatch`, `normalize_arabic_name`, `name_match_decision`, `DEFAULT_SEVERITY`, thresholds 0.92 / 0.80, `validate_rule_identity` (section 20) |
| `schemas/permissions.py` | `StrictAuthContext`, role ceilings from the 5.1 matrix |
| `schemas/upload.py` | `UploadPolicy`, `check_upload`, HTTP status per rejection (5.2, 18.4) |
| `schemas/rest_api.py` | Every section 18 contract: `PageMeta`, `Paginated`, `ApiError`, auth, organization, case, profile, dashboard, export, retention, deletion, notification payloads, plus `check_deletion_allowed` and `notification_type_for_deadline` |
| `schemas/job_payloads.py` | `DocumentProcessingPayload`, `ReindexRequest/Result`, `JOB_MODELS` (payload and result per `JobType`), `TypedJobCreate` (section 19) |
| `contracts/json_schema/` | 142 JSON Schemas, `_bundle.json` (Ajv, type generators), `_enums.json` |
| `tools/export_json_schema.py` | regenerates them; `--check` fails when stale |
| `tests/test_contract_addendum.py` | 31 tests, including one that reads the document and fails if any enum value, error code or named contract is missing |

## 2. Where existing code differs from the document (left as is, on purpose)

Each has an additive replacement; switching is the team's decision.

| Document says | Existing code | Use instead |
|---|---|---|
| `AuthContext.permissions` is a closed `List[Permission]` (F-02) | `List[str]`: any string accepted | `StrictAuthContext` (same JSON for valid values) |
| `JobCreate.payload` is typed per `job_type` (F-09) | `Dict[str, Any]` | `TypedJobCreate` (same JSON, payload validated) |
| `Document.file_format` is a `FileFormat` | free `str` | `check_upload` / `detect_format` at upload |
| `CaseStatus` is `ACTIVE`/`ARCHIVED` only (F-13) | also has `CLOSED` | do not emit `CLOSED` |
| `ReviewSnapshot.required_review_level` uses `ReviewLevel` (F-01) | `ReviewStatus` with a runtime check allowing only the two levels | equivalent in behavior; `ReviewLevel` exists for new code |
| Deadline job models are `DeadlineExtractionInput/Output` | named `...Request/Response` | aliases `DeadlineExtractionInput/Output` are the same classes |

## 3. Interpretations the document leaves open (confirm with the team)

These are not stated in the document; each is the smallest reading that makes the
contract usable.

1. `ReindexResult(indexed, skipped, failed)` is three **counts**, not id lists.
2. `SavedItem` carries `access_status` (`AVAILABLE` / `ACCESS_REVOKED`) so the
   "returned as ACCESS_REVOKED" rule of 18.5 has a field.
3. `NotificationPreference.channel` is a free string: no channel list is defined.
4. `Notification.payload` accepts only ids, ISO dates and numbers (the "IDs and
   dates only" rule), so it rejects any free text.
5. `Party.normalized_name` must equal `normalize_arabic_name(canonical_name)`.
6. National id: 14 digits, century digit 2 or 3, valid month and day.
7. `FIRM_ROLE_CEILING` is an upper bound only. "If assigned" and "as delegated"
   stay a backend decision; platform admins get nothing.
8. `PageMeta.page_size` is limited to 1..100, matching `Page`.
9. The signed form of `AuthContext` is still open decision #7 (see
   `rag_service/docs/auth_signature.md`, a proposal).

## 4. How the Backend (Node) uses it

```js
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import bundle from "./contracts/json_schema/_bundle.json" with { type: "json" };

const ajv = new Ajv2020({ strict: false, allErrors: true });
addFormats(ajv);
ajv.addSchema(bundle, "sanad");
const validateRegister = ajv.getSchema("sanad#/$defs/RegisterRequest");
if (!validateRegister(body)) { /* 422 VALIDATION_ERROR with validateRegister.errors */ }
```

Checked: all 194 definitions compile in Ajv 2020, and real payloads of 8 new
contracts validate while 3 invalid ones are rejected.

**JSON Schema cannot express every rule.** These are enforced only by the Python
models, so the backend must re-implement or call them: the password policy,
`NameMatch.is_match` vs `threshold`, `Party.normalized_name`, `ExportRequest`
scope vs `case_id`/`document_ids`, `DashboardSummary.open_findings <= total_findings`,
`DeletionResponse` blocked means nothing deleted, `Notification.payload` contents,
`LoginFailure` lock, `TypedJobCreate` payload per job type.

## 5. For the Frontend

```bash
npx json-schema-to-typescript rag_service/contracts/json_schema/_bundle.json > src/types/sanad-contracts.ts
```

Checked: generates an interface for every contract (about 100 KB).

## 6. Not done

- Prisma mapping and migrations for `Party`, `LegalSource`, `LegalArticle`
  (backend work, section 24).
- Section 17 open decisions are still open; this addendum follows the proposals.
- The archive copy `archive/ai_service` was not updated; this repository is the
  newer one.
