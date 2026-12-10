"""Upload policy (unified schema 5.2 / 18.4, FR-DOC-01..03)."""

from __future__ import annotations

from typing import Collection, Dict, List, Optional

from pydantic import Field

from app.shared.enums.statuses import ErrorCode, FileFormat
from app.shared.schemas.common import BaseSchema

MAX_UPLOAD_BYTES = 52_428_800  # 50 MB

_EXTENSIONS: Dict[str, FileFormat] = {
    ".pdf": FileFormat.PDF,
    ".png": FileFormat.PNG,
    ".jpg": FileFormat.JPG,
    ".jpeg": FileFormat.JPEG,
}

# HTTP status for each rejection (section 18.4).
UPLOAD_ERROR_HTTP: Dict[ErrorCode, int] = {
    ErrorCode.FILE_TOO_LARGE: 413,
    ErrorCode.FILE_TYPE_NOT_ALLOWED: 415,
    ErrorCode.UNSUPPORTED_FORMAT: 415,
    ErrorCode.EMPTY_UPLOAD: 400,
    ErrorCode.DUPLICATE_DOCUMENT: 409,
}


class UploadPolicy(BaseSchema):
    max_file_size_bytes: int = Field(default=MAX_UPLOAD_BYTES, gt=0)
    allowed_extensions: List[str] = Field(default_factory=lambda: list(_EXTENSIONS))
    allowed_formats: List[FileFormat] = Field(default_factory=lambda: list(FileFormat))
    allow_duplicate: bool = False


def detect_format(file_name: str) -> Optional[FileFormat]:
    name = file_name.strip().lower()
    for ext, fmt in _EXTENSIONS.items():
        if name.endswith(ext):
            return fmt
    return None


def check_upload(
    file_name: str,
    size_bytes: int,
    checksum_sha256: str,
    existing_checksums_in_case: Collection[str] = (),
    *,
    allow_duplicate: bool = False,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> Optional[ErrorCode]:
    """First rejection that applies, or ``None`` when the upload may be stored.

    Order: empty, type, size, duplicate. These happen before storage.
    """
    if size_bytes <= 0:
        return ErrorCode.EMPTY_UPLOAD
    if detect_format(file_name) is None:
        return ErrorCode.FILE_TYPE_NOT_ALLOWED
    if size_bytes > max_bytes:
        return ErrorCode.FILE_TOO_LARGE
    if not allow_duplicate and checksum_sha256.lower() in {c.lower() for c in existing_checksums_in_case}:
        return ErrorCode.DUPLICATE_DOCUMENT
    return None
