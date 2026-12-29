
"""
SEO Auditor - Professional Word Report Generator.

File:
    reporting/docx_report.py

Responsibilities:
- Generate professional Microsoft Word audit reports.
- Create executive summaries.
- Include audit metadata and crawl coverage.
- Report canonical SEO metrics.
- Summarize finding severity and classification.
- Include detailed findings, evidence and recommendations.
- Generate page, link, resource, image and diagnostics appendices.
- Preserve canonical record identities and affected URLs.
- Apply professional Word document styling.
- Add headers, footers and page numbers.
- Safely handle untrusted crawled website content.
- Save DOCX files atomically.

Technology:
    python-docx

Architecture:
    SQLite remains the authoritative structured data store.
    This module only generates report documents.
    It does not crawl websites or perform SEO analysis.

Python:
    3.11+
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import tempfile

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

# ============================================================
# MODULE CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

MODULE_NAME = "reporting.docx_report"

REPORT_VERSION = "1.0.0"

DEFAULT_OUTPUT_DIRECTORY = "output/docx"

DEFAULT_OUTPUT_FILENAME = "seo_audit_report.docx"

MAX_DATASET_RECORDS = 1_000_000

MAX_CELL_TEXT_LENGTH = 30_000

SUPPORTED_DATASETS = (
    "pages",
    "links",
    "resources",
    "page_resources",
    "images",
    "structured_data",
    "findings",
    "issues",
    "diagnostics",
    "custom_extractions",
    "evidence_assets",
    "extraction_fields",
    "extraction_datasets",
    "extractor_runs",
)

APPENDIX_DATASETS = (
    "pages",
    "links",
    "resources",
    "images",
    "structured_data",
    "diagnostics",
)

SEVERITY_ORDER = (
    "critical",
    "high",
    "medium",
    "low",
    "info",
    "informational",
    "unknown",
)

FINDING_CLASSIFICATIONS = (
    "confirmed_issue",
    "opportunity",
    "observation",
    "informational",
    "diagnostic",
    "unverified",
)

SEVERITY_COLORS = {
    "critical": "C62828",
    "high": "D84343",
    "medium": "D68A20",
    "low": "27845B",
    "info": "5275B8",
    "informational": "5275B8",
    "unknown": "707987",
}

NAVY = "172B4D"
BLUE = "3157C8"
LIGHT_BLUE = "EAF0FF"
LIGHT_GREY = "F2F4F7"
MEDIUM_GREY = "667085"
DARK_GREY = "344054"
WHITE = "FFFFFF"
BORDER_GREY = "D9E0EA"

# ============================================================
# EXCEPTIONS
# ============================================================

class DOCXReportError(Exception):
    """Base exception for Word report generation."""

class DOCXDependencyError(DOCXReportError):
    """Raised when python-docx is unavailable."""

class DOCXDataError(DOCXReportError):
    """Raised when report input data is invalid."""

class DOCXExportError(DOCXReportError):
    """Raised when a Word document cannot be generated."""

# ============================================================
# RESULT MODEL
# ============================================================

@dataclass
class DOCXReportResult:
    """Information about a generated Word report."""

    output_path: Path

    generated_at: str

    audit_id: str | None = None

    target: str | None = None

    dataset_counts: dict[str, int] = field(
        default_factory=dict
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    total_records: int = 0

    file_size_bytes: int = 0

    warnings: list[str] = field(
        default_factory=list
    )

    success: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible result."""

        return {
            "success": self.success,
            "output_path": str(self.output_path),
            "generated_at": self.generated_at,
            "audit_id": self.audit_id,
            "target": self.target,
            "dataset_counts": self.dataset_counts,
            "summary": self.summary,
            "total_records": self.total_records,
            "file_size_bytes": self.file_size_bytes,
            "warnings": list(self.warnings),
        }

# ============================================================
# GENERAL HELPERS
# ============================================================

def _utc_now() -> datetime:
    """Return the current UTC datetime."""

    return datetime.now(timezone.utc)

def _timestamp() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return (
        _utc_now()
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )

def _require_docx() -> dict[str, Any]:
    """
    Import python-docx lazily.

    Keeping the import lazy allows syntax checks and
    non-DOCX module inspection without immediately
    requiring the optional package.
    """

    try:
        from docx import Document
        from docx.enum.table import (
            WD_CELL_VERTICAL_ALIGNMENT,
            WD_TABLE_ALIGNMENT,
        )
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Inches, Pt, RGBColor

    except ImportError as exc:

        raise DOCXDependencyError(
            "python-docx is required to generate Word reports. "
            "Install it using: pip install python-docx"
        ) from exc

    return {
        "Document": Document,
        "WD_CELL_VERTICAL_ALIGNMENT": WD_CELL_VERTICAL_ALIGNMENT,
        "WD_TABLE_ALIGNMENT": WD_TABLE_ALIGNMENT,
        "WD_ALIGN_PARAGRAPH": WD_ALIGN_PARAGRAPH,
        "OxmlElement": OxmlElement,
        "qn": qn,
        "Inches": Inches,
        "Pt": Pt,
        "RGBColor": RGBColor,
    }

def _json_safe(value: Any) -> Any:
    """Convert supported Python objects to JSON-compatible values."""

    if value is None:
        return None

    if isinstance(value, (str, int, bool)):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else None

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Path):
        return value.as_posix()

    if hasattr(value, "model_dump"):
        return _json_safe(
            value.model_dump(mode="json")
        )

    if hasattr(value, "to_dict"):
        return _json_safe(
            value.to_dict()
        )

    if hasattr(value, "value"):
        return _json_safe(
            value.value
        )

    if hasattr(value, "__dataclass_fields__"):
        from dataclasses import asdict

        return _json_safe(
            asdict(value)
        )

    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set, frozenset)):
        return [
            _json_safe(item)
            for item in value
        ]

    if hasattr(value, "item"):
        try:
            return _json_safe(value.item())
        except (TypeError, ValueError):
            pass

    return str(value)

def _safe_text(value: Any, *, limit: int = MAX_CELL_TEXT_LENGTH) -> str:
    """
    Convert arbitrary values into safe Word text.

    Word paragraphs do not execute HTML or JavaScript.
    HTML-like content is deliberately treated as plain text.
    """

    if value is None:
        return ""

    if isinstance(value, (Mapping, list, tuple, set)):
        try:
            text = json.dumps(
                _json_safe(value),
                ensure_ascii=False,
                indent=2,
            )
        except (TypeError, ValueError):
            text = str(value)

    elif isinstance(value, (datetime, date)):
        text = value.isoformat()

    else:
        text = str(value)

    text = (
        text
        .replace("\x00", "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )

    if len(text) > limit:
        raise DOCXDataError(
            f"Text field exceeds the configured document limit "
            f"of {limit:,} characters."
        )

    return text

def _get(
    record: Mapping[str, Any],
    *keys: str,
    default: Any = None,
) -> Any:
    """Return the first present, non-null record value."""

    for key in keys:

        value = record.get(key)

        if value is not None:
            return value

    return default

def _as_int(value: Any, default: int = 0) -> int:
    """Convert a value into a safe integer."""

    if isinstance(value, bool):
        return default

    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default

def _as_number(value: Any, default: float = 0.0) -> float:
    """Convert a value into a finite floating-point number."""

    if isinstance(value, bool):
        return default

    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default

    return result if math.isfinite(result) else default

def _safe_filename(value: str) -> str:
    """Convert a filename into a safe plain filename."""

    cleaned = re.sub(
        r'[<>:"/\\|?*\x00-\x1f]',
        "_",
        str(value),
    ).strip(" ._")

    return cleaned or DEFAULT_OUTPUT_FILENAME

def _validate_output_filename(filename: str) -> str:
    """Validate a plain DOCX filename."""

    if not isinstance(filename, str):
        raise DOCXDataError(
            "output_filename must be a string."
        )

    if (
        not filename
        or Path(filename).name != filename
        or filename in {".", ".."}
        or not filename.lower().endswith(".docx")
    ):
        raise DOCXDataError(
            "output_filename must be a plain .docx filename."
        )

    return filename

def _write_atomic(document: Any, output_path: Path) -> None:
    """Save a Word document through an atomic replacement."""

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            prefix=".docx_report_",
            suffix=".tmp.docx",
            dir=output_path.parent,
            delete=False,
        ) as handle:

            temporary_path = Path(handle.name)

        document.save(
            str(temporary_path)
        )

        # Verify the generated DOCX is a readable ZIP container.
        import zipfile

        if not zipfile.is_zipfile(temporary_path):
            raise DOCXExportError(
                "The generated document is not a valid DOCX archive."
            )

        with zipfile.ZipFile(temporary_path) as archive:

            corrupt_member = archive.testzip()

            if corrupt_member is not None:
                raise DOCXExportError(
                    f"The generated DOCX contains a corrupt member: "
                    f"{corrupt_member}"
                )

        os.replace(
            temporary_path,
            output_path,
        )

    except DOCXExportError:
        raise

    except Exception as exc:

        raise DOCXExportError(
            f"Unable to save Word report: {exc}"
        ) from exc

    finally:

        if temporary_path is not None:
            temporary_path.unlink(
                missing_ok=True
            )

# ============================================================
# DATASET NORMALIZATION
# ============================================================

def normalize_datasets(
    datasets: Mapping[str, Any],
    *,
    max_records: int = MAX_DATASET_RECORDS,
) -> dict[str, list[dict[str, Any]]]:
    """
    Normalize canonical datasets.

    Supported input values must be sequences of mappings.
    Missing datasets are represented by empty lists.

    No records are silently discarded.
    """

    if not isinstance(datasets, Mapping):
        raise DOCXDataError(
            "datasets must be a mapping."
        )

    if (
        isinstance(max_records, bool)
        or not isinstance(max_records, int)
        or max_records < 1
    ):
        raise DOCXDataError(
            "max_records must be a positive integer."
        )

    normalized: dict[str, list[dict[str, Any]]] = {}

    for name in SUPPORTED_DATASETS:

        records = datasets.get(
            name,
            [],
        )

        if records is None:
            records = []

        if isinstance(records, Mapping):
            raise DOCXDataError(
                f"Dataset '{name}' must be a sequence of records."
            )

        if isinstance(records, (str, bytes)):
            raise DOCXDataError(
                f"Dataset '{name}' cannot be a string."
            )

        if not isinstance(records, Sequence):

            try:
                records = list(records)
            except TypeError as exc:
                raise DOCXDataError(
                    f"Dataset '{name}' is not iterable."
                ) from exc

        if len(records) > max_records:
            raise DOCXDataError(
                f"Dataset '{name}' contains {len(records):,} records, "
                f"exceeding the configured limit of {max_records:,}. "
                "Records were not silently truncated."
            )

        clean_records = []

        for index, record in enumerate(records):

            if not isinstance(record, Mapping):
                raise DOCXDataError(
                    f"Invalid record at {name}[{index}]. "
                    "Every record must be a mapping."
                )

            clean_records.append(
                _json_safe(dict(record))
            )

        normalized[name] = clean_records

    # Backward-compatible issue/finding naming.
    if not normalized["findings"] and normalized["issues"]:
        normalized["findings"] = list(
            normalized["issues"]
        )

    if not normalized["issues"] and normalized["findings"]:
        normalized["issues"] = list(
            normalized["findings"]
        )

    return normalized

# ============================================================
# DATA SOURCE ADAPTERS
# ============================================================

def _extract_from_data_manager(
    data_manager: Any,
) -> dict[str, Any]:
    """Extract datasets from a compatible DataManager."""

    if data_manager is None:
        raise DOCXDataError(
            "data_manager cannot be None."
        )

    if isinstance(data_manager, Mapping):
        return dict(data_manager)

    export_all = getattr(
        data_manager,
        "export_all",
        None,
    )

    if callable(export_all):

        result = export_all()

        if isinstance(result, Mapping):
            return dict(result)

    get_all = getattr(
        data_manager,
        "get_all_datasets",
        None,
    )

    if callable(get_all):

        result = get_all()

        if isinstance(result, Mapping):
            return dict(result)

    for attribute in ("datasets", "data"):

        result = getattr(
            data_manager,
            attribute,
            None,
        )

        if isinstance(result, Mapping):
            return dict(result)

    get_dataset = getattr(
        data_manager,
        "get_dataset",
        None,
    )

    if callable(get_dataset):

        result = {}

        for name in SUPPORTED_DATASETS:

            try:
                result[name] = get_dataset(name)
            except (KeyError, LookupError):
                result[name] = []

        return result

    raise DOCXDataError(
        "The supplied data manager must expose export_all(), "
        "get_all_datasets(), get_dataset(), datasets or data."
    )

def _load_query_service_data(
    query_service: Any,
    audit_id: str,
) -> dict[str, Any]:
    """
    Retrieve datasets through the canonical query service.

    The service must implement:
        get_export_datasets(audit_id, dataset_names=...)
    """

    method = getattr(
        query_service,
        "get_export_datasets",
        None,
    )

    if not callable(method):
        raise DOCXDataError(
            "query_service must implement "
            "get_export_datasets(audit_id, dataset_names=...)."
        )

    result = method(
        audit_id,
        dataset_names=list(SUPPORTED_DATASETS),
    )

    if not isinstance(result, Mapping):
        raise DOCXDataError(
            "The query service returned an invalid dataset mapping."
        )

    return dict(result)

# ============================================================
# SUMMARY CALCULATION
# ============================================================

def _normalize_severity(value: Any) -> str:
    """Normalize a finding severity label."""

    if value is None or not str(value).strip():
        return "unknown"

    severity = str(value).strip().lower()

    aliases = {
        "urgent": "critical",
        "blocker": "critical",
        "major": "high",
        "moderate": "medium",
        "minor": "low",
        "notice": "info",
    }

    return aliases.get(
        severity,
        severity,
    )

def _normalize_classification(
    finding: Mapping[str, Any],
) -> str:
    """Return the explicit classification or a cautious fallback."""

    value = _get(
        finding,
        "classification",
        "finding_type",
        "issue_type",
        default=None,
    )

    if value is None:
        return "unverified"

    normalized = str(value).strip().lower()

    aliases = {
        "issue": "confirmed_issue",
        "confirmed": "confirmed_issue",
        "confirmed-issue": "confirmed_issue",
        "opportunity": "opportunity",
        "observation": "observation",
        "informational": "informational",
        "information": "informational",
        "diagnostic": "diagnostic",
        "unverified": "unverified",
    }

    return aliases.get(
        normalized,
        "unverified",
    )

def _build_summary(
    datasets: Mapping[str, list[dict[str, Any]]],
    metadata: Mapping[str, Any],
    supplied_summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build summary metrics from canonical records.

    Canonical record counts always take precedence over
    potentially inconsistent supplied count values.
    """

    counts = {
        name: len(records)
        for name, records in datasets.items()
    }

    findings = datasets.get(
        "findings",
        [],
    )

    severity_counts = Counter()
    classification_counts = Counter()
    category_counts = Counter()

    for finding in findings:

        severity_counts[
            _normalize_severity(
                finding.get("severity")
            )
        ] += 1

        classification_counts[
            _normalize_classification(finding)
        ] += 1

        category = _get(
            finding,
            "category",
            "category_id",
            default="Uncategorized",
        )

        category_counts[
            str(category)
        ] += 1

    http_status_counts = Counter()

    for page in datasets.get("pages", []):

        status = _get(
            page,
            "status_code",
            "http_status",
            default=None,
        )

        if status is not None:
            http_status_counts[
                str(status)
            ] += 1

    result = {
        "pages": counts["pages"],
        "links": counts["links"],
        "resources": counts["resources"],
        "images": counts["images"],
        "structured_data": counts["structured_data"],
        "findings": counts["findings"],
        "diagnostics": counts["diagnostics"],
        "total_records": sum(counts.values()),
        "severity_counts": dict(severity_counts),
        "classification_counts": dict(classification_counts),
        "category_counts": dict(category_counts),
        "http_status_counts": dict(http_status_counts),
    }

    if supplied_summary is not None:

        if not isinstance(supplied_summary, Mapping):
            raise DOCXDataError(
                "summary must be a mapping."
            )

        # Retain additional authoritative metrics, but do not
        # permit supplied record totals to override canonical counts.
        for key, value in supplied_summary.items():

            if key not in result:
                result[str(key)] = _json_safe(value)

    return result

def _build_coverage(
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    """Extract crawl coverage without inventing missing values."""

    coverage = metadata.get(
        "coverage",
        {},
    )

    if not isinstance(coverage, Mapping):
        coverage = {}

    result = dict(
        _json_safe(coverage)
    )

    for key in (
        "crawl_status",
        "status",
        "started_at",
        "completed_at",
        "duration_seconds",
        "pages_discovered",
        "pages_crawled",
        "pages_failed",
        "pages_skipped",
        "crawl_limit",
        "robots_compliant",
    ):

        if key in metadata and key not in result:
            result[key] = _json_safe(
                metadata[key]
            )

    return result

# ============================================================
# WORD DOCUMENT STYLE HELPERS
# ============================================================

def _set_cell_shading(
    cell: Any,
    fill: str,
    helpers: Mapping[str, Any],
) -> None:
    """Apply background shading to a Word table cell."""

    OxmlElement = helpers["OxmlElement"]
    qn = helpers["qn"]

    shading = OxmlElement("w:shd")
    shading.set(
        qn("w:fill"),
        fill,
    )

    cell._tc.get_or_add_tcPr().append(
        shading
    )

def _set_cell_margins(
    cell: Any,
    helpers: Mapping[str, Any],
    *,
    top: int = 90,
    start: int = 100,
    bottom: int = 90,
    end: int = 100,
) -> None:
    """Set table cell padding."""

    OxmlElement = helpers["OxmlElement"]
    qn = helpers["qn"]

    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()

    margins = tc_pr.first_child_found_in("w:tcMar")

    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)

    for margin, value in (
        ("top", top),
        ("start", start),
        ("bottom", bottom),
        ("end", end),
    ):

        element = margins.find(
            qn(f"w:{margin}")
        )

        if element is None:
            element = OxmlElement(
                f"w:{margin}"
            )
            margins.append(element)

        element.set(
            qn("w:w"),
            str(value),
        )

        element.set(
            qn("w:type"),
            "dxa",
        )

def _repeat_table_header(
    row: Any,
    helpers: Mapping[str, Any],
) -> None:
    """Repeat the table header on subsequent pages."""

    OxmlElement = helpers["OxmlElement"]
    qn = helpers["qn"]

    header = OxmlElement("w:tblHeader")
    header.set(
        qn("w:val"),
        "true",
    )

    row._tr.get_or_add_trPr().append(
        header
    )

def _set_cell_borders(
    cell: Any,
    helpers: Mapping[str, Any],
    color: str = BORDER_GREY,
) -> None:
    """Apply subtle table cell borders."""

    OxmlElement = helpers["OxmlElement"]
    qn = helpers["qn"]

    tc_pr = cell._tc.get_or_add_tcPr()

    borders = tc_pr.first_child_found_in("w:tcBorders")

    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)

    for edge in ("top", "left", "bottom", "right"):

        element = borders.find(
            qn(f"w:{edge}")
        )

        if element is None:
            element = OxmlElement(
                f"w:{edge}"
            )
            borders.append(element)

        element.set(
            qn("w:val"),
            "single",
        )

        element.set(
            qn("w:sz"),
            "4",
        )

        element.set(
            qn("w:color"),
            color,
        )

def _add_page_number(
    paragraph: Any,
    helpers: Mapping[str, Any],
) -> None:
    """Insert a dynamic Word page-number field."""

    OxmlElement = helpers["OxmlElement"]
    qn = helpers["qn"]

    run = paragraph.add_run(
        "Page "
    )

    run.font.size = helpers["Pt"](9)

    field = OxmlElement("w:fldSimple")
    field.set(
        qn("w:instr"),
        "PAGE",
    )

    paragraph._p.append(field)

def _configure_document(
    document: Any,
    helpers: Mapping[str, Any],
    *,
    report_title: str,
) -> None:
    """Configure page layout, typography, headers and footers."""

    Inches = helpers["Inches"]
    Pt = helpers["Pt"]
    RGBColor = helpers["RGBColor"]
    WD_ALIGN_PARAGRAPH = helpers["WD_ALIGN_PARAGRAPH"]

    for section in document.sections:

        section.top_margin = Inches(0.72)
        section.bottom_margin = Inches(0.72)
        section.left_margin = Inches(0.78)
        section.right_margin = Inches(0.78)

        section.header_distance = Inches(0.35)
        section.footer_distance = Inches(0.35)

        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT

        run = header.add_run(
            "SEO AUDITOR  |  CONFIDENTIAL AUDIT REPORT"
        )

        run.bold = True
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(102, 112, 133)

        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER

        footer_run = footer.add_run(
            f"{report_title}  |  "
        )

        footer_run.font.size = Pt(8)
        footer_run.font.color.rgb = RGBColor(102, 112, 133)

        _add_page_number(
            footer,
            helpers,
        )

    styles = document.styles

    normal = styles["Normal"]
    normal.font.name = "Aptos"
    normal.font.size = Pt(9)
    normal.font.color.rgb = RGBColor(52, 64, 84)
    normal.paragraph_format.space_after = Pt(5)

    for style_name, size, color in (
        ("Title", 30, NAVY),
        ("Heading 1", 19, NAVY),
        ("Heading 2", 13, BLUE),
        ("Heading 3", 10, DARK_GREY),
    ):

        style = styles[style_name]

        style.font.name = "Aptos Display"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(
            color
        )

        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)

    if "Small Text" not in styles:

        small = styles.add_style(
            "Small Text",
            1,
        )

        small.font.name = "Aptos"
        small.font.size = Pt(8)
        small.font.color.rgb = RGBColor(102, 112, 133)

# ============================================================
# WORD CONTENT HELPERS
# ============================================================

def _add_paragraph(
    document: Any,
    text: Any,
    *,
    style: str | None = None,
    bold: bool = False,
    color: str | None = None,
    size: float | None = None,
) -> Any:
    """Add a safely normalized paragraph."""

    helpers = _require_docx()

    paragraph = document.add_paragraph(
        style=style
    )

    run = paragraph.add_run(
        _safe_text(text)
    )

    run.bold = bold

    if color:
        run.font.color.rgb = helpers["RGBColor"].from_string(
            color
        )

    if size:
        run.font.size = helpers["Pt"](size)

    return paragraph

def _add_bullet(
    document: Any,
    text: Any,
) -> None:
    """Add a standard bullet paragraph."""

    _add_paragraph(
        document,
        text,
        style="List Bullet",
    )

def _add_heading(
    document: Any,
    text: str,
    level: int = 1,
) -> None:
    """Add a document heading."""

    document.add_heading(
        _safe_text(text),
        level=level,
    )

def _add_table(
    document: Any,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    helpers: Mapping[str, Any],
    *,
    font_size: float = 8,
    repeat_header: bool = True,
) -> Any:
    """
    Add a styled table with safe text values.

    All supplied records are included.
    """

    WD_TABLE_ALIGNMENT = helpers["WD_TABLE_ALIGNMENT"]
    WD_CELL_VERTICAL_ALIGNMENT = helpers["WD_CELL_VERTICAL_ALIGNMENT"]
    Pt = helpers["Pt"]
    RGBColor = helpers["RGBColor"]

    table = document.add_table(
        rows=1,
        cols=len(headers),
    )

    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    header_row = table.rows[0]

    if repeat_header:
        _repeat_table_header(
            header_row,
            helpers,
        )

    for index, title in enumerate(headers):

        cell = header_row.cells[index]
        cell.text = _safe_text(title)

        _set_cell_shading(
            cell,
            NAVY,
            helpers,
        )

        _set_cell_margins(
            cell,
            helpers,
        )

        _set_cell_borders(
            cell,
            helpers,
        )

        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

        for paragraph in cell.paragraphs:

            for run in paragraph.runs:

                run.bold = True
                run.font.size = Pt(font_size)
                run.font.color.rgb = RGBColor.from_string(
                    WHITE
                )

    for row_index, values in enumerate(rows):

        row = table.add_row()

        for column_index in range(len(headers)):

            value = (
                values[column_index]
                if column_index < len(values)
                else ""
            )

            cell = row.cells[column_index]

            cell.text = _safe_text(value)

            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP

            _set_cell_margins(
                cell,
                helpers,
            )

            _set_cell_borders(
                cell,
                helpers,
            )

            if row_index % 2 == 1:
                _set_cell_shading(
                    cell,
                    LIGHT_GREY,
                    helpers,
                )

            for paragraph in cell.paragraphs:

                paragraph.paragraph_format.space_after = Pt(2)

                for run in paragraph.runs:

                    run.font.size = Pt(font_size)
                    run.font.color.rgb = RGBColor.from_string(
                        DARK_GREY
                    )

    document.add_paragraph().paragraph_format.space_after = Pt(1)

    return table

def _add_key_value_table(
    document: Any,
    values: Mapping[str, Any],
    helpers: Mapping[str, Any],
) -> None:
    """Add a two-column metadata table."""

    rows = [
        (str(key), _safe_text(value))
        for key, value in values.items()
    ]

    _add_table(
        document,
        ("Field", "Value"),
        rows,
        helpers,
        font_size=8,
    )

def _add_severity_table(
    document: Any,
    severity_counts: Mapping[str, Any],
    helpers: Mapping[str, Any],
) -> None:
    """Add a consistent severity summary."""

    rows = []

    for severity in SEVERITY_ORDER:

        count = _as_int(
            severity_counts.get(severity, 0)
        )

        if count:
            rows.append(
                (
                    severity.replace("_", " ").title(),
                    count,
                )
            )

    for severity, count in severity_counts.items():

        if str(severity).lower() not in SEVERITY_ORDER:
            rows.append(
                (
                    str(severity).replace("_", " ").title(),
                    _as_int(count),
                )
            )

    if not rows:
        rows.append(
            ("No findings recorded", 0)
        )

    _add_table(
        document,
        ("Severity", "Finding count"),
        rows,
        helpers,
    )

def _add_hyperlink(
    paragraph: Any,
    text: str,
    url: str,
    helpers: Mapping[str, Any],
) -> None:
    """
    Add a hyperlink only for valid HTTP(S) URLs.

    Invalid or unsupported URLs remain plain text.
    """

    parsed = urlsplit(url)

    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or any(character.isspace() for character in url)
    ):

        paragraph.add_run(
            _safe_text(text)
        )

        return

    OxmlElement = helpers["OxmlElement"]
    qn = helpers["qn"]
    RGBColor = helpers["RGBColor"]
    Pt = helpers["Pt"]

    relationship_id = paragraph.part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(
        qn("r:id"),
        relationship_id,
    )

    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")

    color = OxmlElement("w:color")
    color.set(
        qn("w:val"),
        BLUE,
    )

    underline = OxmlElement("w:u")
    underline.set(
        qn("w:val"),
        "single",
    )

    properties.append(color)
    properties.append(underline)
    run.append(properties)

    text_element = OxmlElement("w:t")
    text_element.text = _safe_text(text)

    run.append(text_element)
    hyperlink.append(run)

    paragraph._p.append(hyperlink)

# ============================================================
# REPORT SECTIONS
# ============================================================

def _add_cover_page(
    document: Any,
    metadata: Mapping[str, Any],
    summary: Mapping[str, Any],
    generated_at: str,
    helpers: Mapping[str, Any],
) -> None:
    """Create the professional report cover."""

    WD_ALIGN_PARAGRAPH = helpers["WD_ALIGN_PARAGRAPH"]
    Pt = helpers["Pt"]
    RGBColor = helpers["RGBColor"]

    document.add_paragraph()
    document.add_paragraph()
    document.add_paragraph()

    eyebrow = document.add_paragraph()
    eyebrow.alignment = WD_ALIGN_PARAGRAPH.CENTER

    run = eyebrow.add_run(
        "SEO AUDITOR"
    )

    run.bold = True
    run.font.size = Pt(13)
    run.font.color.rgb = RGBColor.from_string(
        BLUE
    )

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    title_run = title.add_run(
        "SEO AUDIT\nREPORT"
    )

    title_run.bold = True
    title_run.font.size = Pt(34)
    title_run.font.color.rgb = RGBColor.from_string(
        NAVY
    )

    title_run.font.name = "Aptos Display"

    document.add_paragraph()

    target = _get(
        metadata,
        "target",
        "target_site",
        "site_url",
        default="Website not supplied",
    )

    target_paragraph = document.add_paragraph()
    target_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    target_run = target_paragraph.add_run(
        _safe_text(target)
    )

    target_run.bold = True
    target_run.font.size = Pt(15)
    target_run.font.color.rgb = RGBColor.from_string(
        DARK_GREY
    )

    document.add_paragraph()

    details = [
        ("Audit ID", metadata.get("audit_id", "Not supplied")),
        ("Generated", generated_at),
        ("Crawl status", metadata.get("crawl_status", metadata.get("status", "Not supplied"))),
        ("Pages", summary.get("pages", 0)),
        ("Findings", summary.get("findings", 0)),
    ]

    for label, value in details:

        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

        run = paragraph.add_run(
            f"{label}: "
        )

        run.bold = True
        run.font.color.rgb = RGBColor.from_string(
            MEDIUM_GREY
        )

        paragraph.add_run(
            _safe_text(value)
        )

    document.add_page_break()

def _add_executive_summary(
    document: Any,
    summary: Mapping[str, Any],
    metadata: Mapping[str, Any],
    helpers: Mapping[str, Any],
) -> None:
    """Add executive summary and top-level metrics."""

    _add_heading(
        document,
        "1. Executive Summary",
    )

    target = _get(
        metadata,
        "target",
        "target_site",
        "site_url",
        default="the audited website",
    )

    _add_paragraph(
        document,
        f"This report presents the SEO audit results for "
        f"{_safe_text(target)}. It summarizes the records "
        "collected, the findings classified by the audit "
        "pipeline, and the supporting evidence available "
        "at the time of report generation.",
    )

    _add_heading(
        document,
        "Audit metrics",
        2,
    )

    metrics = [
        ("Pages", summary.get("pages", 0)),
        ("Links", summary.get("links", 0)),
        ("Resources", summary.get("resources", 0)),
        ("Images", summary.get("images", 0)),
        ("Structured data records", summary.get("structured_data", 0)),
        ("Findings", summary.get("findings", 0)),
        ("Diagnostics", summary.get("diagnostics", 0)),
        ("Total records", summary.get("total_records", 0)),
    ]

    _add_table(
        document,
        ("Metric", "Count"),
        metrics,
        helpers,
    )

    _add_heading(
        document,
        "Finding severity",
        2,
    )

    _add_severity_table(
        document,
        summary.get("severity_counts", {}),
        helpers,
    )

    _add_heading(
        document,
        "Finding classification",
        2,
    )

    classification_counts = summary.get(
        "classification_counts",
        {},
    )

    classification_rows = [
        (
            str(name).replace("_", " ").title(),
            _as_int(count),
        )
        for name, count in classification_counts.items()
    ]

    if not classification_rows:
        classification_rows = [
            ("No classified findings", 0)
        ]

    _add_table(
        document,
        ("Classification", "Record count"),
        classification_rows,
        helpers,
    )

    _add_paragraph(
        document,
        "Interpretation note: Finding counts represent the records "
        "stored by the audit pipeline. Confirmed issues, opportunities, "
        "observations, informational records, diagnostics and "
        "unverified records are distinct classifications. A diagnostic "
        "or observation is not automatically a confirmed SEO defect.",
        color=MEDIUM_GREY,
        size=8,
    )

def _add_audit_information(
    document: Any,
    metadata: Mapping[str, Any],
    helpers: Mapping[str, Any],
) -> None:
    """Add audit identity and configuration information."""

    _add_heading(
        document,
        "2. Audit Information",
    )

    fields = (
        ("Audit ID", "audit_id"),
        ("Target", "target"),
        ("Normalized site", "normalized_site"),
        ("Created at", "created_at"),
        ("Started at", "started_at"),
        ("Completed at", "completed_at"),
        ("Crawl status", "crawl_status"),
        ("Status", "status"),
        ("Application version", "app_version"),
        ("Schema version", "schema_version"),
    )

    values = {}

    for label, key in fields:

        value = metadata.get(key)

        if value is not None:
            values[label] = _safe_text(value)

    if not values:
        values["Information"] = "No additional audit metadata supplied."

    _add_key_value_table(
        document,
        values,
        helpers,
    )

    configuration = metadata.get(
        "configuration",
        {},
    )

    if isinstance(configuration, Mapping) and configuration:

        _add_heading(
            document,
            "Audit configuration",
            2,
        )

        _add_key_value_table(
            document,
            configuration,
            helpers,
        )

def _add_coverage(
    document: Any,
    coverage: Mapping[str, Any],
    helpers: Mapping[str, Any],
) -> None:
    """Add crawl coverage information."""

    _add_heading(
        document,
        "3. Crawl Coverage",
    )

    if not coverage:

        _add_paragraph(
            document,
            "No separate crawl coverage metadata was supplied. "
            "The dataset counts in this report describe the "
            "available persisted records only.",
        )

        return

    rows = [
        (
            str(key).replace("_", " ").title(),
            _safe_text(value),
        )
        for key, value in coverage.items()
    ]

    _add_table(
        document,
        ("Coverage field", "Value"),
        rows,
        helpers,
    )

def _add_finding_details(
    document: Any,
    findings: Sequence[Mapping[str, Any]],
    helpers: Mapping[str, Any],
) -> None:
    """Add detailed finding records and recommendations."""

    _add_heading(
        document,
        "4. Detailed Findings",
    )

    if not findings:

        _add_paragraph(
            document,
            "No finding records were supplied for this audit.",
        )

        return

    for index, finding in enumerate(findings, start=1):

        title = _get(
            finding,
            "title",
            "name",
            "rule_name",
            "message",
            "rule_id",
            default=f"Finding {index}",
        )

        severity = _normalize_severity(
            finding.get("severity")
        )

        classification = _normalize_classification(
            finding
        )

        _add_heading(
            document,
            f"4.{index} {_safe_text(title)}",
            2,
        )

        fields = [
            ("Finding ID", _get(finding, "finding_id", "id")),
            ("Rule ID", finding.get("rule_id")),
            ("Category", _get(finding, "category", "category_id")),
            ("Classification", classification),
            ("Severity", severity),
            ("Priority", finding.get("priority")),
            ("Status", finding.get("status")),
            ("Confidence", finding.get("confidence")),
            ("Affected URL", _get(finding, "url", "affected_url", "entity_url")),
            ("Entity type", finding.get("entity_type")),
            ("Entity ID", finding.get("entity_id")),
        ]

        rows = [
            (label, _safe_text(value))
            for label, value in fields
            if value is not None
        ]

        if rows:

            _add_table(
                document,
                ("Attribute", "Value"),
                rows,
                helpers,
                font_size=8,
            )

        description = _get(
            finding,
            "description",
            "message",
            "explanation",
            "details",
            default=None,
        )

        if description:

            _add_heading(
                document,
                "Description",
                3,
            )

            _add_paragraph(
                document,
                description,
            )

        observed = _get(
            finding,
            "observed_value",
            "observed",
            default=None,
        )

        if observed is not None:

            _add_heading(
                document,
                "Observed value",
                3,
            )

            _add_paragraph(
                document,
                observed,
            )

        why = _get(
            finding,
            "why_it_matters",
            "impact",
            "business_impact",
            default=None,
        )

        if why:

            _add_heading(
                document,
                "Why it matters",
                3,
            )

            _add_paragraph(
                document,
                why,
            )

        evidence = finding.get(
            "evidence"
        )

        if evidence is None:
            evidence = finding.get(
                "evidence_json"
            )

        if evidence:

            _add_heading(
                document,
                "Evidence",
                3,
            )

            _add_paragraph(
                document,
                evidence,
                size=8,
            )

        recommendation = _get(
            finding,
            "recommended_action",
            "recommendation",
            "suggestion",
            default=None,
        )

        if recommendation:

            _add_heading(
                document,
                "Recommended action",
                3,
            )

            _add_paragraph(
                document,
                recommendation,
            )

        timestamps = []

        for key in ("created_at", "updated_at", "detected_at"):

            if finding.get(key) is not None:
                timestamps.append(
                    f"{key.replace('_', ' ').title()}: "
                    f"{_safe_text(finding[key])}"
                )

        if timestamps:

            _add_paragraph(
                document,
                " | ".join(timestamps),
                color=MEDIUM_GREY,
                size=8,
            )

# ============================================================
# APPENDICES
# ============================================================

APPENDIX_FIELDS = {
    "pages": (
        ("Page ID", ("page_id", "id")),
        ("URL", ("requested_url", "url", "normalized_url", "final_url")),
        ("Status", ("status_code", "http_status")),
        ("Title", ("title", "meta_title")),
        ("Canonical", ("canonical_url", "canonical")),
        ("Indexability", ("indexability", "indexable")),
    ),
    "links": (
        ("Link ID", ("link_id", "id")),
        ("Source URL", ("source_url",)),
        ("Destination URL", ("destination_url", "target_url", "href")),
        ("Anchor", ("anchor_text", "text")),
        ("Type", ("link_type", "type")),
        ("Rel", ("rel",)),
    ),
    "resources": (
        ("Resource ID", ("resource_id", "id")),
        ("URL", ("url", "resource_url")),
        ("Type", ("resource_type", "type")),
        ("Status", ("status_code", "http_status")),
        ("Content type", ("content_type", "mime_type")),
        ("Size", ("size_bytes", "content_length")),
    ),
    "images": (
        ("Image ID", ("image_id", "id")),
        ("URL", ("url", "image_url", "src")),
        ("Alt text", ("alt", "alt_text")),
        ("Width", ("width",)),
        ("Height", ("height",)),
        ("Status", ("status_code", "status")),
    ),
    "structured_data": (
        ("Record ID", ("structured_data_id", "id")),
        ("Page URL", ("page_url", "url")),
        ("Format", ("format", "syntax")),
        ("Type", ("schema_type", "type")),
        ("Parse status", ("parse_status", "status")),
    ),
    "diagnostics": (
        ("Diagnostic ID", ("diagnostic_id", "id")),
        ("Stage", ("stage",)),
        ("Category", ("category",)),
        ("Severity", ("severity",)),
        ("Message", ("message", "description", "details")),
        ("URL", ("url",)),
        ("Retryable", ("retryable",)),
    ),
}

def _add_dataset_appendix(
    document: Any,
    name: str,
    records: Sequence[Mapping[str, Any]],
    helpers: Mapping[str, Any],
) -> None:
    """Add all records from a supported dataset appendix."""

    if not records:
        return

    title = name.replace(
        "_",
        " ",
    ).title()

    _add_heading(
        document,
        title,
        2,
    )

    _add_paragraph(
        document,
        f"Total records included: {len(records):,}.",
        color=MEDIUM_GREY,
        size=8,
    )

    columns = APPENDIX_FIELDS.get(
        name,
        (),
    )

    if not columns:

        columns = (
            ("Record", ("id", "record_id")),
            ("Details", ("message", "description", "name", "type")),
            ("URL", ("url", "page_url", "source_url")),
        )

    headers = [
        column[0]
        for column in columns
    ]

    rows = []

    for record in records:

        row = []

        for _, candidate_keys in columns:

            value = _get(
                record,
                *candidate_keys,
                default="",
            )

            row.append(
                _safe_text(value)
            )

        rows.append(row)

    _add_table(
        document,
        headers,
        rows,
        helpers,
        font_size=7,
    )

def _add_appendices(
    document: Any,
    datasets: Mapping[str, list[dict[str, Any]]],
    helpers: Mapping[str, Any],
    *,
    include_appendices: bool,
) -> None:
    """Add supporting canonical record appendices."""

    if not include_appendices:
        return

    _add_heading(
        document,
        "5. Data Appendices",
    )

    _add_paragraph(
        document,
        "The following appendices contain supporting records "
        "available in the canonical audit datasets. Record "
        "identifiers and affected URLs are retained where present.",
    )

    appendix_number = 1

    for name in APPENDIX_DATASETS:

        records = datasets.get(
            name,
            [],
        )

        if not records:
            continue

        _add_heading(
            document,
            f"5.{appendix_number} {name.replace('_', ' ').title()}",
            2,
        )

        _add_dataset_appendix(
            document,
            name,
            records,
            helpers,
        )

        appendix_number += 1

def _add_limitations(
    document: Any,
    limitations: Sequence[str] | None,
    warnings: Sequence[str],
) -> None:
    """Add limitations and export warnings."""

    if not limitations and not warnings:
        return

    _add_heading(
        document,
        "6. Limitations and Report Notes",
    )

    for item in limitations or ():
        _add_bullet(
            document,
            item,
        )

    for item in warnings:
        _add_bullet(
            document,
            item,
        )

# ============================================================
# MAIN DOCUMENT BUILDER
# ============================================================

def build_docx_document(
    datasets: Mapping[str, list[dict[str, Any]]],
    *,
    metadata: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    limitations: Sequence[str] | None = None,
    warnings: Sequence[str] | None = None,
    include_appendices: bool = True,
    report_title: str = "SEO Audit Report",
) -> Any:
    """
    Build a professional Word document in memory.

    This function does not save the document.
    """

    helpers = _require_docx()

    Document = helpers["Document"]

    if not isinstance(datasets, Mapping):
        raise DOCXDataError(
            "datasets must be a mapping."
        )

    if metadata is not None and not isinstance(metadata, Mapping):
        raise DOCXDataError(
            "metadata must be a mapping."
        )

    normalized_metadata = _json_safe(
        dict(metadata or {})
    )

    normalized = normalize_datasets(
        datasets
    )

    calculated_summary = _build_summary(
        normalized,
        normalized_metadata,
        summary,
    )

    coverage = _build_coverage(
        normalized_metadata
    )

    generated_at = _timestamp()

    document = Document()

    _configure_document(
        document,
        helpers,
        report_title=report_title,
    )

    _add_cover_page(
        document,
        normalized_metadata,
        calculated_summary,
        generated_at,
        helpers,
    )

    _add_executive_summary(
        document,
        calculated_summary,
        normalized_metadata,
        helpers,
    )

    _add_audit_information(
        document,
        normalized_metadata,
        helpers,
    )

    _add_coverage(
        document,
        coverage,
        helpers,
    )

    _add_finding_details(
        document,
        normalized["findings"],
        helpers,
    )

    _add_appendices(
        document,
        normalized,
        helpers,
        include_appendices=include_appendices,
    )

    _add_limitations(
        document,
        limitations,
        warnings or (),
    )

    document.core_properties.title = _safe_text(
        report_title
    )

    document.core_properties.subject = (
        "SEO audit report"
    )

    document.core_properties.author = (
        "SEO Auditor"
    )

    document.core_properties.keywords = (
        "SEO, audit, technical SEO, findings"
    )

    document.core_properties.comments = (
        f"Generated by {MODULE_NAME} version {REPORT_VERSION}"
    )

    return document

# ============================================================
# MAIN REPORT GENERATOR
# ============================================================

def generate_docx_report(
    datasets: Mapping[str, Any] | None = None,
    output_dir: str | Path = DEFAULT_OUTPUT_DIRECTORY,
    *,
    data_manager: Any = None,
    query_service: Any = None,
    audit_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    output_filename: str = DEFAULT_OUTPUT_FILENAME,
    include_appendices: bool = True,
    limitations: Sequence[str] | None = None,
    max_records: int = MAX_DATASET_RECORDS,
) -> DOCXReportResult:
    """
    Generate and save a professional Word report.

    Data sources, in order of precedence:
    1. Explicit datasets mapping.
    2. Canonical query service with audit_id.
    3. Compatible data manager.

    Parameters
    ----------
    datasets:
        Mapping of canonical dataset names to record sequences.

    output_dir:
        Directory where the Word report will be saved.

    data_manager:
        Compatible in-memory DataManager.

    query_service:
        Canonical query service implementing
        get_export_datasets(audit_id, dataset_names=...).

    audit_id:
        Required when query_service is supplied.

    metadata:
        Audit metadata, configuration and crawl coverage.

    summary:
        Optional supplementary summary values.
        Canonical dataset counts always take precedence.

    output_filename:
        Plain .docx filename.

    include_appendices:
        Whether to include detailed canonical data appendices.

    limitations:
        Optional audit/report limitations.

    max_records:
        Maximum accepted records per dataset.

    Returns
    -------
    DOCXReportResult
        Information about the generated document.
    """

    LOGGER.info(
        "Starting Word report generation."
    )

    filename = _validate_output_filename(
        output_filename
    )

    # --------------------------------------------------------
    # 1. Retrieve datasets
    # --------------------------------------------------------

    if datasets is not None:

        if not isinstance(datasets, Mapping):
            raise DOCXDataError(
                "datasets must be a mapping."
            )

        source_datasets = dict(datasets)

    elif query_service is not None:

        if not isinstance(audit_id, str) or not audit_id.strip():
            raise DOCXDataError(
                "audit_id is required when using query_service."
            )

        source_datasets = _load_query_service_data(
            query_service,
            audit_id.strip(),
        )

    elif data_manager is not None:

        source_datasets = _extract_from_data_manager(
            data_manager
        )

    else:

        raise DOCXDataError(
            "Supply datasets, a compatible data_manager, "
            "or query_service with audit_id."
        )

    # --------------------------------------------------------
    # 2. Normalize datasets
    # --------------------------------------------------------

    normalized = normalize_datasets(
        source_datasets,
        max_records=max_records,
    )

    dataset_counts = {
        name: len(records)
        for name, records in normalized.items()
    }

    total_records = sum(
        dataset_counts.values()
    )

    # --------------------------------------------------------
    # 3. Normalize metadata
    # --------------------------------------------------------

    if metadata is not None and not isinstance(metadata, Mapping):
        raise DOCXDataError(
            "metadata must be a mapping."
        )

    normalized_metadata = _json_safe(
        dict(metadata or {})
    )

    if audit_id and not normalized_metadata.get("audit_id"):
        normalized_metadata["audit_id"] = audit_id

    normalized_metadata.setdefault(
        "generated_at",
        _timestamp(),
    )

    if "target" not in normalized_metadata:

        normalized_metadata["target"] = (
            normalized_metadata.get("target_site")
            or normalized_metadata.get("site_url")
            or "Not supplied"
        )

    # --------------------------------------------------------
    # 4. Build canonical summary
    # --------------------------------------------------------

    calculated_summary = _build_summary(
        normalized,
        normalized_metadata,
        summary,
    )

    # --------------------------------------------------------
    # 5. Build DOCX
    # --------------------------------------------------------

    document = build_docx_document(
        normalized,
        metadata=normalized_metadata,
        summary=calculated_summary,
        limitations=limitations,
        warnings=[],
        include_appendices=include_appendices,
        report_title="SEO Audit Report",
    )

    # --------------------------------------------------------
    # 6. Resolve output destination
    # --------------------------------------------------------

    try:

        destination = Path(
            output_dir
        ).expanduser().resolve()

        destination.mkdir(
            parents=True,
            exist_ok=True,
        )

    except OSError as exc:

        raise DOCXExportError(
            f"Unable to create report output directory: {exc}"
        ) from exc

    output_path = destination / filename

    # --------------------------------------------------------
    # 7. Save document atomically
    # --------------------------------------------------------

    _write_atomic(
        document,
        output_path,
    )

    file_size = output_path.stat().st_size

    if file_size <= 0:
        raise DOCXExportError(
            "Generated Word report is empty."
        )

    LOGGER.info(
        "Word report generated successfully: %s",
        output_path,
    )

    return DOCXReportResult(
        output_path=output_path,
        generated_at=_timestamp(),
        audit_id=normalized_metadata.get("audit_id"),
        target=normalized_metadata.get("target"),
        dataset_counts=dataset_counts,
        summary=calculated_summary,
        total_records=total_records,
        file_size_bytes=file_size,
        warnings=[],
        success=True,
    )

# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def generate_docx_report_from_manager(
    data_manager: Any,
    output_dir: str | Path = DEFAULT_OUTPUT_DIRECTORY,
    **kwargs: Any,
) -> DOCXReportResult:
    """Generate a Word report from a compatible data manager."""

    return generate_docx_report(
        datasets=None,
        output_dir=output_dir,
        data_manager=data_manager,
        **kwargs,
    )

def generate_docx_report_from_query_service(
    query_service: Any,
    audit_id: str,
    output_dir: str | Path = DEFAULT_OUTPUT_DIRECTORY,
    **kwargs: Any,
) -> DOCXReportResult:
    """Generate a Word report using the canonical query service."""

    return generate_docx_report(
        datasets=None,
        output_dir=output_dir,
        query_service=query_service,
        audit_id=audit_id,
        **kwargs,
    )

# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "DOCXReportError",
    "DOCXDependencyError",
    "DOCXDataError",
    "DOCXExportError",
    "DOCXReportResult",
    "SUPPORTED_DATASETS",
    "normalize_datasets",
    "build_docx_document",
    "generate_docx_report",
    "generate_docx_report_from_manager",
    "generate_docx_report_from_query_service",
]