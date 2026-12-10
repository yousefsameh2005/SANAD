"""Contracts added to complete unified schema v1.0 (sections 4.7, 5.10, 5.11, 11, 18-20)."""
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

import app.shared.schemas as S
from app.shared.enums.statuses import (
    AuditAction, CaseRole, CaseStatus, DeadlineVerificationStatus, DocumentLifecycleStatus, EntityRole,
    ErrorCode, ExportFormat, FileFormat, FindingSeverity, FindingType, FirmRole, JobType, LegalDocumentType,
    LegalSourceType, MembershipStatus, NameMatchAlgorithm, NotificationType, OrganizationStatus,
    Permission, RetentionAction, ReviewLevel,
)

NOW = datetime.now(timezone.utc)
SHA = "a" * 64
DOC_MD = Path(__file__).resolve().parents[2] / "docs" / "SANAD_UNIFIED_SCHEMA_v1.0.md"


def roundtrip(model):
    again = type(model).model_validate_json(model.model_dump_json())
    assert again == model
    return again


def user(**kw):
    base = dict(full_name="أحمد علي", email="a@b.com", phone="01012345678")
    base.update(kw)
    return S.User(**base)


# ---------------------------------------------------------------- enums / codes
def test_every_enum_and_error_code_of_the_document_exists():
    text = DOC_MD.read_text(encoding="utf-8")
    from app.shared.enums import statuses
    start, end = text.index("## 4) Canonical enums"), text.index("## 5) Shared domain model")
    for line in text[start:end].splitlines():
        m = re.match(r"^\| `([A-Za-z]+)` \| (.+?) \|", line)
        if not m or not hasattr(statuses, m.group(1)) and m.group(1) in ("Enum",):
            continue
        cls = getattr(statuses, m.group(1), None)
        assert cls is not None, f"enum {m.group(1)} missing"
        values = re.findall(r"`([A-Z0-9_]+)(?: = \d+)?`", m.group(2))
        missing = [v for v in values if v not in {e.name for e in cls}]
        assert not missing, f"{m.group(1)} lacks {missing}"
    s11, e11 = text.index("## 11) Errors"), text.index("## 12)")
    codes = set(re.findall(r"`([A-Z][A-Z_]{3,})`", text[s11:e11])) - {"ErrorDetail", "AuditEvent"}
    assert codes <= {e.name for e in ErrorCode}


def test_audit_actions_named_in_the_document_exist():
    for name in ("INVITATION_CREATE", "INVITATION_REVOKE", "DEADLINE_REJECT", "RETENTION_DELETE",
                 "DOCUMENT_ARCHIVE", "PARTY_UPDATE", "ACCESS_DENIED", "ROLE_CHANGE"):
        assert AuditAction[name].value == name


def test_every_contract_named_in_sections_5_to_20_is_importable():
    text = DOC_MD.read_text(encoding="utf-8")
    body = text[text.index("## 5) Shared domain model"):text.index("## 21) SRS coverage")]
    names = set(re.findall(r"`([A-Z][a-z]+(?:[A-Z][a-z0-9]+)+)`", body)) | set(
        re.findall(r"^([A-Z][A-Za-z]+)\(", body, re.M))
    from app.shared.enums import statuses
    prose_only = {"DocumentType"}  # named only in the review log (replaced by LegalDocumentType)
    absent = sorted(n for n in names - prose_only if not (hasattr(S, n) or hasattr(statuses, n)))
    assert absent == [], absent


# ---------------------------------------------------------------- permissions
def test_permission_enum_is_the_closed_set():
    assert len(Permission) == 13 and Permission.EXPORT.value == "EXPORT"
    assert ReviewLevel.LAWYER_VERIFIED.value == "LAWYER_VERIFIED" and len(ReviewLevel) == 2


def _ctx_kwargs(perms):
    return dict(organization_id=uuid4(), user_id=uuid4(), permissions=perms, signature="s",
                expires_at=NOW + timedelta(hours=1))


def test_strict_auth_context_rejects_unknown_permission_and_wire_format_is_unchanged():
    ok = S.StrictAuthContext(**_ctx_kwargs(["CASE_VIEW", "EXPORT"]))
    plain = S.AuthContext(**_ctx_kwargs(["CASE_VIEW", "EXPORT"]))
    assert ok.model_dump(mode="json")["permissions"] == plain.model_dump(mode="json")["permissions"]
    with pytest.raises(ValidationError):
        S.StrictAuthContext(**_ctx_kwargs(["CASE_VIEW", "ROOT"]))
    S.AuthContext(**_ctx_kwargs(["ROOT"]))  # the original contract is deliberately untouched


def test_assistant_ceiling_matches_the_matrix():
    ceiling = S.permissions_ceiling(FirmRole.ASSISTANT)
    assert Permission.ENTITY_REVIEW_FINAL not in ceiling and Permission.EXPORT not in ceiling
    assert Permission.ANALYSIS_RUN not in ceiling and Permission.CASE_EDIT not in ceiling
    assert Permission.CHAT_QUERY in ceiling and Permission.ENTITY_REVIEW_PRELIMINARY in ceiling
    assert S.exceeds_ceiling(FirmRole.ASSISTANT, [Permission.EXPORT, Permission.CASE_VIEW]) == [Permission.EXPORT]
    assert S.permissions_ceiling(FirmRole.FIRM_ADMIN) == S.ALL_PERMISSIONS


# ---------------------------------------------------------------- legal corpus
def legal_source(**kw):
    base = dict(legal_source_id="civil_code_131_1948", law_name="القانون المدني", law_number="131",
                law_year=1948, source_type=LegalSourceType.CIVIL_CODE, corpus_version="1.0.0",
                approval_status="PENDING_REVIEW", checksum_sha256=SHA)
    base.update(kw)
    return S.LegalSource(**base)


def test_legal_source_and_article():
    assert roundtrip(legal_source()).jurisdiction == "EG"
    for bad in ({"checksum_sha256": "xyz"}, {"approval_status": "DRAFT"}, {"law_year": 1500}):
        with pytest.raises(ValidationError):
            legal_source(**bad)
    art = S.LegalArticle(legal_source_id="x", corpus_version="1", article_number=1, article_text="نص", page_number=1)
    roundtrip(art)
    assert S.find_duplicate_articles([art, art.model_copy()]) == [("x", "1", 1)]
    with pytest.raises(ValidationError):
        S.LegalArticle(legal_source_id="x", corpus_version="1", article_number=0, article_text="t", page_number=1)


# ---------------------------------------------------------------- parties / rules
VALID_NID = "29001010101015"


def party(**kw):
    base = dict(organization_id=uuid4(), case_id=uuid4(), canonical_name="أحمد  إبراهيم", normalized_name="احمد ابراهيم",
                role=EntityRole.SELLER, source_entity_ids=[uuid4()], source_document_ids=[uuid4()], match_confidence=0.9)
    base.update(kw)
    return S.Party(**base)


def test_party_rules():
    assert roundtrip(party(national_id=VALID_NID)).national_id == VALID_NID
    for bad in ({"national_id": "123"}, {"national_id": "19001010101015"}, {"national_id": "29013010101015"},
                {"source_entity_ids": []}, {"source_document_ids": []}, {"normalized_name": "أحمد إبراهيم"},
                {"match_confidence": 1.5}):
        with pytest.raises(ValidationError):
            party(**bad)


def test_arabic_name_normalization_pipeline():
    n = S.normalize_arabic_name
    assert n("  أَحْمَد   إبراهيم ") == "احمد ابراهيم"
    assert n("مـــحمد") == "محمد"
    assert n("فاطمة") == "فاطمه" and n("موسى") == "موسي" and n("آمنة") == "امنه"
    assert n(n("أَحْمَد")) == n("أَحْمَد")


def test_name_match_thresholds_and_constraints():
    assert S.name_match_decision(0.95) == (True, False)
    assert S.name_match_decision(0.92) == (True, False)
    assert S.name_match_decision(0.85) == (False, True)
    assert S.name_match_decision(0.80) == (False, True)
    assert S.name_match_decision(0.79) == (False, False)
    with pytest.raises(ValueError):
        S.name_match_decision(1.2)
    base = dict(left_entity_id=uuid4(), right_entity_id=uuid4(), algorithm=NameMatchAlgorithm.JARO_WINKLER,
                normalized_left="احمد", normalized_right="احمد", threshold=0.92)
    roundtrip(S.NameMatch(similarity_score=0.95, is_match=True, **base))
    roundtrip(S.NameMatch(similarity_score=0.85, is_match=False, **base))
    for score, flag in ((0.85, True), (0.95, False)):
        with pytest.raises(ValidationError):
            S.NameMatch(similarity_score=score, is_match=flag, **base)
    with pytest.raises(ValidationError):  # not normalized
        S.NameMatch(similarity_score=0.95, is_match=True, **{**base, "normalized_left": "أحمد"})


def test_default_severity_table_is_complete_and_matches_the_document():
    assert set(S.DEFAULT_SEVERITY) == set(FindingType)
    assert S.DEFAULT_SEVERITY[FindingType.DATE_CONFLICT] == FindingSeverity.HIGH
    assert S.DEFAULT_SEVERITY[FindingType.NAME_MISMATCH] == FindingSeverity.MEDIUM
    assert S.DEFAULT_SEVERITY[FindingType.MISSING_INFORMATION] == FindingSeverity.LOW
    assert S.DEFAULT_SEVERITY[FindingType.OTHER] == FindingSeverity.LOW


def test_rule_identity():
    S.validate_rule_identity("SANAD-CONS-DATE-001", "1.0.0")
    for rid, ver in (("RULE-1", "1.0.0"), ("SANAD-CONS-DATE-1", "1.0.0"), ("SANAD-CONS-DATE-001", "v1")):
        with pytest.raises(ValueError):
            S.validate_rule_identity(rid, ver)


# ---------------------------------------------------------------- upload policy
def test_upload_policy_checks_in_order():
    sha = "b" * 64
    c = S.check_upload
    assert c("a.pdf", 0, sha) == ErrorCode.EMPTY_UPLOAD
    assert c("a.exe", 10, sha) == ErrorCode.FILE_TYPE_NOT_ALLOWED
    assert c("a.pdf", S.MAX_UPLOAD_BYTES + 1, sha) == ErrorCode.FILE_TOO_LARGE
    assert c("a.pdf", S.MAX_UPLOAD_BYTES, sha) is None
    assert c("A.JPEG", 5, sha) is None and S.detect_format("x.PNG") == FileFormat.PNG
    assert c("a.pdf", 5, sha, [sha.upper()]) == ErrorCode.DUPLICATE_DOCUMENT
    assert c("a.pdf", 5, sha, [sha], allow_duplicate=True) is None
    assert S.UPLOAD_ERROR_HTTP[ErrorCode.FILE_TOO_LARGE] == 413 and S.UPLOAD_ERROR_HTTP[ErrorCode.EMPTY_UPLOAD] == 400
    assert S.UPLOAD_ERROR_HTTP[ErrorCode.DUPLICATE_DOCUMENT] == 409
    assert S.UPLOAD_ERROR_HTTP[ErrorCode.FILE_TYPE_NOT_ALLOWED] == 415
    assert S.MAX_UPLOAD_BYTES == 52_428_800


def test_document_upload_response():
    r = S.DocumentUploadResponse(document_id=uuid4(), version_id=uuid4(), job_id=uuid4(),
                                 detected_format=FileFormat.PDF, checksum_sha256=SHA)
    assert roundtrip(r).lifecycle_status == DocumentLifecycleStatus.RECEIVED
    with pytest.raises(ValidationError):
        S.DocumentUploadResponse(document_id=uuid4(), version_id=uuid4(), job_id=uuid4(),
                                 lifecycle_status=DocumentLifecycleStatus.COMPLETED,
                                 detected_format=FileFormat.PDF, checksum_sha256=SHA)


# ---------------------------------------------------------------- auth REST
GOOD_PW = "Abcdef1!"


def register(**kw):
    base = dict(full_name="أحمد علي", email="A@B.com", phone="01012345678", password=GOOD_PW)
    base.update(kw)
    return S.RegisterRequest(**base)


def test_register_validation():
    r = register(syndicate_id="123456")
    assert r.email == "a@b.com" and roundtrip(r) == r
    for bad in ({"password": "abcdefg1!"}, {"password": "ABCDEFGH1"}, {"password": "Abcdefgh!"},
                {"password": "Ab1!"}, {"phone": "0201234567"}, {"phone": "01312345678"},
                {"email": "nope"}, {"syndicate_id": "12"}, {"syndicate_id": "123456789"}):
        with pytest.raises(ValidationError):
            register(**bad)
    assert register(password=" Abcdef1! ").password == " Abcdef1! "  # never trimmed


def test_passwords_do_not_leak_in_errors():
    with pytest.raises(ValidationError) as e:
        register(password="weak-password-123")
    assert "weak-password-123" not in str(e.value)


def test_password_reset_confirm_and_login_failure():
    S.PasswordResetConfirm(token="t", new_password=GOOD_PW)
    with pytest.raises(ValidationError):
        S.PasswordResetConfirm(token="t", new_password="weak")
    S.LoginRequest(email="a@b.com", password="anything")
    S.LoginFailure(attempts_remaining=3)
    S.LoginFailure(attempts_remaining=0, locked_until=NOW + timedelta(minutes=15))
    with pytest.raises(ValidationError):
        S.LoginFailure(attempts_remaining=0)
    with pytest.raises(ValidationError):
        S.LoginFailure(attempts_remaining=6)


def test_token_response_defaults_and_no_password_hash():
    t = S.TokenResponse(access_token="jwt", user=user())
    assert t.token_type == "Bearer" and t.expires_in == 86400
    assert "password" not in t.model_dump_json().lower()
    with pytest.raises(ValidationError):
        S.TokenResponse(access_token="jwt", token_type="Basic", user=user())


# ---------------------------------------------------------------- org / case REST
def test_org_and_member_contracts():
    assert S.InviteMemberRequest(email="X@Y.com", firm_role=FirmRole.LAWYER).expires_in_hours == 72
    with pytest.raises(ValidationError):
        S.InviteMemberRequest(email="x@y.com", firm_role=FirmRole.LAWYER, expires_in_hours=0)
    with pytest.raises(ValidationError):
        S.InviteMemberRequest(email="x@y.com", firm_role="OWNER")
    S.AcceptInvitationRequest(token="t"); S.UpdateMemberRoleRequest(firm_role=FirmRole.ASSISTANT)
    S.OrganizationCreateRequest(name="مكتب"); S.OrganizationSettings(name="م", status=OrganizationStatus.ACTIVE)
    roundtrip(S.MemberSummary(member_id=uuid4(), user=user(), firm_role=FirmRole.LAWYER,
                              status=MembershipStatus.ACTIVE, joined_at=NOW))


def test_case_contracts():
    S.CaseCreateRequest(title="قضية", court_ref_number="123/2025")
    with pytest.raises(ValidationError):
        S.CaseUpdateRequest()
    assert S.CaseUpdateRequest(title="x").court_ref_number is None
    S.CaseArchiveRequest(); S.CaseAssignmentRequest(member_id=uuid4(), case_role=CaseRole.VIEWER)
    with pytest.raises(ValidationError):
        S.CaseAssignmentRequest(member_id=uuid4(), case_role="BOSS")
    summary = S.CaseSummary(case_id=uuid4(), title="t", court_ref_number="1", status=CaseStatus.ACTIVE,
                            document_count=2, open_finding_count=1,
                            next_deadline=S.DeadlineSummary(
                                case_id=uuid4(), deadline_date=date(2026, 1, 1),
                                verification_status=DeadlineVerificationStatus.PROPOSED,
                                days_remaining=-3, rule_id="r", rule_version="1.0.0"))
    roundtrip(summary)
    roundtrip(S.CaseMemberSummary(member_id=uuid4(), user=user(), case_role=CaseRole.OWNER,
                                  status=MembershipStatus.ACTIVE))
    with pytest.raises(ValidationError):
        S.CaseSummary(case_id=uuid4(), title="t", court_ref_number="1", status=CaseStatus.ACTIVE,
                      document_count=-1, open_finding_count=0)


def test_profile_and_saved_items():
    S.ProfileUpdateRequest(full_name="س", phone="01212345678", law_firm_name="ف", syndicate_id="1234567")
    for bad in ({"phone": "123"}, {"syndicate_id": "1"}):
        with pytest.raises(ValidationError):
            S.ProfileUpdateRequest(**bad)
    item = S.SavedItem(item_type="CASE", ref_id=str(uuid4()), label="ق", saved_at=NOW, access_status="ACCESS_REVOKED")
    with pytest.raises(ValidationError):
        S.SavedItem(item_type="FILE", ref_id="1", label="x", saved_at=NOW)
    roundtrip(S.SavedItemsResponse(active_cases=[item], recent_searches=[
        S.SavedSearch(query="q", mode="LEGAL", created_at=NOW)]))


def test_dashboard_counts_are_consistent():
    d = S.DashboardSummary(active_cases=1, archived_cases=0, documents_by_type={LegalDocumentType.SALE_CONTRACT: 2},
                           total_findings=5, open_findings=3, inconsistency_rate=0.4)
    assert roundtrip(d).documents_by_type[LegalDocumentType.SALE_CONTRACT] == 2
    for bad in ({"open_findings": 9}, {"inconsistency_rate": 1.2},
                {"documents_by_type": {LegalDocumentType.SALE_CONTRACT: -1}}):
        with pytest.raises(ValidationError):
            S.DashboardSummary(**{**d.model_dump(), **bad})


# ---------------------------------------------------------------- export / retention
def test_export_scope_rules():
    S.ExportRequest(format=ExportFormat.PDF, scope="CASE", case_id=uuid4())
    S.ExportRequest(format=ExportFormat.JSON, scope="DOCUMENT", document_ids=[uuid4()])
    for bad in (dict(scope="CASE"), dict(scope="FINDINGS"), dict(scope="DOCUMENT"),
                dict(scope="DOCUMENT", document_ids=[]), dict(scope="ALL", case_id=uuid4())):
        with pytest.raises(ValidationError):
            S.ExportRequest(format=ExportFormat.PDF, **bad)
    roundtrip(S.ExportResponse(export_id=uuid4(), status="QUEUED"))


def policy(**kw):
    base = dict(organization_id=uuid4(), approved_by=uuid4(), approved_at=NOW)
    base.update(kw)
    return S.RetentionPolicy(**base)


def test_hard_delete_is_blocked_without_an_approved_policy_or_with_a_legal_hold():
    chk = S.check_deletion_allowed
    assert chk(RetentionAction.HARD_DELETE, None) == ErrorCode.RETENTION_POLICY_REQUIRED
    assert chk(RetentionAction.HARD_DELETE, policy(legal_hold=True)) == ErrorCode.LEGAL_HOLD_ACTIVE
    assert chk(RetentionAction.HARD_DELETE, policy()) is None
    assert chk(RetentionAction.ARCHIVE, None) is None and chk(RetentionAction.SOFT_DELETE, None) is None
    with pytest.raises(ValidationError):
        policy(retention_days=0)
    with pytest.raises(ValidationError):
        S.RetentionPolicy(organization_id=uuid4())  # approval is mandatory
    assert policy().retention_days is None  # no invented default


def test_deletion_contracts():
    S.DeletionRequest(action=RetentionAction.HARD_DELETE, target_type="CASE", target_id=uuid4(), reason="r")
    with pytest.raises(ValidationError):
        S.DeletionRequest(action=RetentionAction.HARD_DELETE, target_type="CASE", target_id=uuid4(), reason="")
    zero = dict(action=RetentionAction.HARD_DELETE, affected_documents=0, affected_chunks=0,
                affected_embeddings=0, affected_exports=0)
    S.DeletionResponse(blocked_reason=ErrorCode.LEGAL_HOLD_ACTIVE, **zero)
    with pytest.raises(ValidationError):
        S.DeletionResponse(blocked_reason=ErrorCode.LEGAL_HOLD_ACTIVE, **{**zero, "affected_chunks": 3})
    with pytest.raises(ValidationError):
        S.DeletionResponse(blocked_reason=ErrorCode.VALIDATION_ERROR, **zero)
    S.DeletionResponse(**{**zero, "affected_documents": 2, "affected_chunks": 10})


# ---------------------------------------------------------------- notifications
def test_notification_payload_is_ids_and_dates_only():
    ok = S.Notification(notification_id=uuid4(), type=NotificationType.DEADLINE_DUE, created_at=NOW,
                        payload={"deadline_id": str(uuid4()), "due": "2026-03-01", "days": 3})
    roundtrip(ok)
    for bad in ({"text": "نص من المستند"}, {"name": "Ahmed Ali"}, {"nested": {"a": 1}}, {"ids": [1]}):
        with pytest.raises(ValidationError):
            S.Notification(notification_id=uuid4(), type=NotificationType.JOB_FAILED, created_at=NOW, payload=bad)
    S.NotificationPreference(type=NotificationType.JOB_FAILED, channel="EMAIL", enabled=False)


def test_deadline_notifications_need_a_lawyer_verified_deadline():
    f = S.notification_type_for_deadline
    assert f(DeadlineVerificationStatus.LAWYER_VERIFIED) == NotificationType.DEADLINE_DUE
    for status in (DeadlineVerificationStatus.PROPOSED, DeadlineVerificationStatus.NEEDS_REVIEW,
                   DeadlineVerificationStatus.REJECTED):
        assert f(status) == NotificationType.REVIEW_REQUIRED


# ---------------------------------------------------------------- envelope / jobs
def test_page_meta_and_envelope():
    m = S.PageMeta.of(2, 20, 41)
    assert (m.page, m.total_pages) == (2, 3) and S.PageMeta.of(1, 10, 0).total_pages == 0
    page = S.Paginated[S.OrganizationSettings](items=[S.OrganizationSettings(name="م", status="ACTIVE")], meta=m)
    assert roundtrip(page).meta.total_items == 41
    for bad in (dict(page=0), dict(page_size=0), dict(page_size=101), dict(total_items=-1)):
        with pytest.raises(ValidationError):
            S.PageMeta(**{**m.model_dump(), **bad})
    assert S.ApiError is S.ErrorDetail


def test_every_job_type_has_a_payload_and_result_model():
    assert set(S.JOB_MODELS) == set(JobType)


def test_typed_job_create_validates_payload_against_job_type():
    ok = dict(job_type=JobType.REINDEX, organization_id=uuid4(),
              payload={"document_ids": [str(uuid4())], "reason": "model changed"})
    assert S.TypedJobCreate(**ok).job_type == JobType.REINDEX
    wire = S.TypedJobCreate(**ok).model_dump(mode="json")
    S.JobCreate.model_validate(wire)  # same wire format as the original contract
    for payload in ({}, {"reason": "x"}, {"document_ids": [str(uuid4())]}, {"foo": 1}):
        with pytest.raises(ValidationError):
            S.TypedJobCreate(job_type=JobType.REINDEX, organization_id=uuid4(), payload=payload)
    with pytest.raises(ValidationError):
        S.TypedJobCreate(job_type=JobType.DOCUMENT_PROCESSING, organization_id=uuid4(), payload={"reindex": 1})
    S.JobCreate(job_type=JobType.REINDEX, organization_id=uuid4(), payload={})  # original stays permissive
    dp = S.DocumentProcessingPayload(document_id=uuid4(), version_id=uuid4(), file_reference="s3://x", processing_run_id=uuid4())
    assert S.TypedJobCreate(job_type=JobType.DOCUMENT_PROCESSING, organization_id=uuid4(),
                            payload=dp.model_dump(mode="json")).payload["file_reference"] == "s3://x"
    assert S.DeadlineExtractionInput is S.DeadlineExtractionRequest
    assert S.ReindexResult(indexed=1, skipped=0, failed=0)


def test_exported_json_schemas_are_up_to_date():
    import subprocess, sys
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, str(root / "tools" / "export_json_schema.py"), "--check"],
                          capture_output=True, text=True, env={**__import__("os").environ, "PYTHONPATH": str(root)})
    assert done.returncode == 0, done.stdout + done.stderr
