
"""
SEO Auditor - Professional PDF Report Generator.

File:
    reporting/pdf_report.py

Responsibilities:
- Generate printable PDF audit reports using ReportLab Platypus.
- Create a professional cover page and executive summary.
- Include audit metadata and crawl coverage.
- Report canonical SEO metrics.
- Separate findings from diagnostics.
- Preserve finding classifications and severity.
- Include detailed findings, evidence and recommendations.
- Generate supporting audit-data appendices.
- Add repeating page headers, footers and page numbers.
- Handle long tables across multiple pages.
- Safely render untrusted website content as text.
- Save PDF files atomically.

Architecture:
    SQLite remains the authoritative structured data store.
    This module generates PDF documents from canonical records.
    It does not crawl websites or perform SEO analysis.

Python:
    3.11+

Dependency:
    reportlab
"""

from __future__ import annotations

import html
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
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

MODULE_NAME = "reporting.pdf_report"

REPORT_VERSION = "1.0.0"

DEFAULT_OUTPUT_DIRECTORY = "output/pdf"

DEFAULT_OUTPUT_FILENAME = "seo_audit_report.pdf"

MAX_DATASET_RECORDS = 1_000_000

MAX_TEXT_LENGTH = 100_000

MAX_TABLE_CELL_LENGTH = 15_000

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

SEVERITY_COLORS = {
    "critical": "#B42318",
    "high": "#D92D20",
    "medium": "#DC6803",
    "low": "#16865C",
    "info": "#175CD3",
    "informational": "#175CD3",
    "unknown": "#667085",
}

CLASSIFICATION_LABELS = {
    "confirmed_issue": "Confirmed issue",
    "opportunity": "Opportunity",
    "observation": "Observation",
    "informational": "Informational",
    "diagnostic": "Diagnostic",
    "unverified": "Unverified",
}

NAVY = "#172B4D"
BLUE = "#3157C8"
LIGHT_BLUE = "#EAF0FF"
LIGHT_GREY = "#F2F4F7"
MEDIUM_GREY = "#667085"
DARK_GREY = "#344054"
BORDER_GREY = "#D9E0EA"
WHITE = "#FFFFFF"


# ============================================================
# EXCEPTIONS
# ============================================================

class PDFReportError(Exception):
    """Base exception for PDF report generation."""


class PDFDependencyError(PDFReportError):
    """Raised when ReportLab is unavailable."""


class PDFDataError(PDFReportError):
    """Raised when report input data is invalid."""


class PDFExportError(PDFReportError):
    """Raised when a PDF document cannot be generated."""


# ============================================================
# RESULT MODEL
# ============================================================

@dataclass
class PDFReportResult:
    """Information about a generated PDF report."""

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

    page_count: int = 0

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
            "page_count": self.page_count,
            "warnings": list(self.warnings),
        }


# ============================================================
# REPORTLAB DEPENDENCIES
# ============================================================

def _require_reportlab() -> dict[str, Any]:
    """
    Import ReportLab lazily.

    This keeps ordinary module imports and syntax checks
    possible when ReportLab has not yet been installed.
    """

    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import (
            TA_CENTER,
            TA_LEFT,
            TA_RIGHT,
        )
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import (
            ParagraphStyle,
            getSampleStyleSheet,
        )
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import (
            BaseDocTemplate,
            Frame,
            KeepTogether,
            LongTable,
            PageBreak,
            PageTemplate,
            Paragraph,
            Spacer,
            Table,
            TableStyle,
        )

    except ImportError as exc:

        raise PDFDependencyError(
            "ReportLab is required to generate PDF reports. "
            "Install it using: python -m pip install reportlab"
        ) from exc

    return {
        "colors": colors,
        "TA_CENTER": TA_CENTER,
        "TA_LEFT": TA_LEFT,
        "TA_RIGHT": TA_RIGHT,
        "A4": A4,
        "landscape": landscape,
        "ParagraphStyle": ParagraphStyle,
        "getSampleStyleSheet": getSampleStyleSheet,
        "mm": mm,
        "pdfmetrics": pdfmetrics,
        "TTFont": TTFont,
        "BaseDocTemplate": BaseDocTemplate,
        "Frame": Frame,
        "KeepTogether": KeepTogether,
        "LongTable": LongTable,
        "PageBreak": PageBreak,
        "PageTemplate": PageTemplate,
        "Paragraph": Paragraph,
        "Spacer": Spacer,
        "Table": Table,
        "TableStyle": TableStyle,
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


def _safe_text(
    value: Any,
    *,
    limit: int = MAX_TEXT_LENGTH,
) -> str:
    """Convert arbitrary values into bounded plain text."""

    if value is None:
        return ""

    if isinstance(value, (Mapping, list, tuple, set)):

        text = json.dumps(
            _json_safe(value),
            ensure_ascii=False,
            indent=2,
        )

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
        raise PDFDataError(
            f"Text field exceeds the configured limit "
            f"of {limit:,} characters."
        )

    return text


def _paragraph_text(value: Any) -> str:
    """
    Escape untrusted content for ReportLab Paragraph.

    Newlines are converted to explicit line breaks.
    Website-provided HTML is never executed as markup.
    """

    text = _safe_text(
        value,
        limit=MAX_TABLE_CELL_LENGTH,
    )

    escaped = html.escape(
        text,
        quote=True,
    )

    return escaped.replace(
        "\n",
        "<br/>",
    )


def _get(
    record: Mapping[str, Any],
    *keys: str,
    default: Any = None,
) -> Any:
    """Return the first present non-null record value."""

    for key in keys:

        value = record.get(key)

        if value is not None:
            return value

    return default


def _as_int(
    value: Any,
    default: int = 0,
) -> int:
    """Convert a value into a safe integer."""

    if isinstance(value, bool):
        return default

    try:
        return int(value)

    except (TypeError, ValueError, OverflowError):
        return default


def _as_number(
    value: Any,
    default: float = 0.0,
) -> float:
    """Convert a value into a finite float."""

    if isinstance(value, bool):
        return default

    try:
        result = float(value)

    except (TypeError, ValueError, OverflowError):
        return default

    return result if math.isfinite(result) else default


def _safe_filename(filename: str) -> str:
    """Validate a plain PDF filename."""

    if not isinstance(filename, str):
        raise PDFDataError(
            "output_filename must be a string."
        )

    if (
        not filename
        or Path(filename).name != filename
        or filename in {".", ".."}
        or not filename.lower().endswith(".pdf")
    ):
        raise PDFDataError(
            "output_filename must be a plain .pdf filename."
        )

    return filename


def _validate_output_directory(
    output_directory: str | Path,
) -> Path:
    """Resolve and create the output directory."""

    try:

        path = Path(
            output_directory
        ).expanduser().resolve()

        path.mkdir(
            parents=True,
            exist_ok=True,
        )

        return path

    except (OSError, TypeError, ValueError) as exc:

        raise PDFExportError(
            f"Unable to create PDF output directory: {exc}"
        ) from exc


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

    Missing datasets become empty lists.

    All supplied records are preserved.
    No records are silently truncated.
    """

    if not isinstance(datasets, Mapping):
        raise PDFDataError(
            "datasets must be a mapping."
        )

    if (
        isinstance(max_records, bool)
        or not isinstance(max_records, int)
        or max_records < 1
    ):
        raise PDFDataError(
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
            raise PDFDataError(
                f"Dataset '{name}' must contain a sequence of records."
            )

        if isinstance(records, (str, bytes)):
            raise PDFDataError(
                f"Dataset '{name}' cannot be a string."
            )

        if not isinstance(records, Sequence):

            try:
                records = list(records)

            except TypeError as exc:

                raise PDFDataError(
                    f"Dataset '{name}' is not iterable."
                ) from exc

        if len(records) > max_records:
            raise PDFDataError(
                f"Dataset '{name}' contains {len(records):,} records, "
                f"exceeding the configured limit of {max_records:,}. "
                "Records were not silently truncated."
            )

        clean_records = []

        for index, record in enumerate(records):

            if not isinstance(record, Mapping):
                raise PDFDataError(
                    f"Invalid record at {name}[{index}]. "
                    "Every record must be a mapping."
                )

            clean_records.append(
                _json_safe(dict(record))
            )

        normalized[name] = clean_records

    # Support both legacy and canonical issue naming.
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
# DATA MANAGER ADAPTER
# ============================================================

def _extract_datasets_from_manager(
    manager: Any,
) -> dict[str, Any]:
    """
    Retrieve datasets from the existing DataManager.

    Supported interfaces:
    - DataManager.export_all()
    - get_all_datasets()
    - datasets attribute
    - data attribute
    - get_dataset(name)

    Explicit datasets supplied by the caller take precedence.
    """

    if manager is None:
        raise PDFDataError(
            "data_manager cannot be None."
        )

    if isinstance(manager, Mapping):
        return dict(manager)

    for method_name in (
        "export_all",
        "get_all_datasets",
    ):

        method = getattr(
            manager,
            method_name,
            None,
        )

        if callable(method):

            result = method()

            if isinstance(result, Mapping):
                return dict(result)

    for attribute in (
        "datasets",
        "data",
    ):

        result = getattr(
            manager,
            attribute,
            None,
        )

        if isinstance(result, Mapping):
            return dict(result)

    method = getattr(
        manager,
        "get_dataset",
        None,
    )

    if callable(method):

        result = {}

        for name in SUPPORTED_DATASETS:

            try:
                result[name] = method(name)

            except (KeyError, LookupError):
                result[name] = []

        return result

    raise PDFDataError(
        "Unable to retrieve datasets from the supplied data manager. "
        "Supply a datasets mapping or a compatible DataManager."
    )


# ============================================================
# SUMMARY CALCULATION
# ============================================================

def _normalize_severity(value: Any) -> str:
    """Normalize a finding severity."""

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
    """Read an explicit finding classification."""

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
        "information": "informational",
    }

    normalized = aliases.get(
        normalized,
        normalized,
    )

    if normalized not in CLASSIFICATION_LABELS:
        return "unverified"

    return normalized


def _build_summary(
    datasets: Mapping[str, list[dict[str, Any]]],
    metadata: Mapping[str, Any],
    supplied_summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build summary metrics from canonical records.

    Canonical record counts take precedence over supplementary
    summary values.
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
            raise PDFDataError(
                "summary must be a mapping."
            )

        for key, value in supplied_summary.items():

            if key not in result:
                result[str(key)] = _json_safe(value)

    return result


def _build_coverage(
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    """Extract crawl coverage metadata."""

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
# REPORT STYLES
# ============================================================

def _build_styles(helpers: Mapping[str, Any]) -> dict[str, Any]:
    """Create consistent professional PDF styles."""

    ParagraphStyle = helpers["ParagraphStyle"]
    getSampleStyleSheet = helpers["getSampleStyleSheet"]

    TA_CENTER = helpers["TA_CENTER"]
    TA_LEFT = helpers["TA_LEFT"]

    base = getSampleStyleSheet()

    styles = {}

    styles["normal"] = ParagraphStyle(
        "SEOBody",
        parent=base["BodyText"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=NAVY,
        spaceAfter=5,
        alignment=TA_LEFT,
        wordWrap="LTR",
    )

    styles["small"] = ParagraphStyle(
        "SEOSmall",
        parent=styles["normal"],
        fontSize=7,
        leading=9,
        textColor=MEDIUM_GREY,
        spaceAfter=3,
    )

    styles["tiny"] = ParagraphStyle(
        "SEOTiny",
        parent=styles["small"],
        fontSize=6.5,
        leading=8,
    )

    styles["title"] = ParagraphStyle(
        "SEOTitle",
        parent=base["Title"],
        fontName="Helvetica-Bold",
        fontSize=31,
        leading=37,
        textColor=NAVY,
        alignment=TA_CENTER,
        spaceAfter=14,
    )

    styles["subtitle"] = ParagraphStyle(
        "SEOSubtitle",
        parent=styles["normal"],
        fontSize=14,
        leading=19,
        alignment=TA_CENTER,
        textColor=MEDIUM_GREY,
        spaceAfter=10,
    )

    styles["eyebrow"] = ParagraphStyle(
        "SEOEyebrow",
        parent=styles["normal"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=13,
        alignment=TA_CENTER,
        textColor=BLUE,
        spaceAfter=12,
    )

    styles["h1"] = ParagraphStyle(
        "SEOHeading1",
        parent=base["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=21,
        textColor=NAVY,
        spaceBefore=12,
        spaceAfter=8,
        keepWithNext=True,
    )

    styles["h2"] = ParagraphStyle(
        "SEOHeading2",
        parent=base["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=BLUE,
        spaceBefore=9,
        spaceAfter=5,
        keepWithNext=True,
    )

    styles["h3"] = ParagraphStyle(
        "SEOHeading3",
        parent=base["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=DARK_GREY,
        spaceBefore=6,
        spaceAfter=3,
        keepWithNext=True,
    )

    styles["table_header"] = ParagraphStyle(
        "SEOTableHeader",
        parent=styles["small"],
        fontName="Helvetica-Bold",
        fontSize=7,
        leading=9,
        textColor=WHITE,
    )

    styles["table_cell"] = ParagraphStyle(
        "SEOTableCell",
        parent=styles["small"],
        fontSize=7,
        leading=9,
        textColor=DARK_GREY,
        wordWrap="CJK",
    )

    styles["table_cell_small"] = ParagraphStyle(
        "SEOTableCellSmall",
        parent=styles["table_cell"],
        fontSize=6,
        leading=7.5,
    )

    styles["cover_detail"] = ParagraphStyle(
        "SEOCoverDetail",
        parent=styles["normal"],
        fontSize=9,
        leading=14,
        alignment=TA_CENTER,
        textColor=DARK_GREY,
    )

    styles["center"] = ParagraphStyle(
        "SEOCenter",
        parent=styles["normal"],
        alignment=TA_CENTER,
    )

    return styles


# ============================================================
# PDF HEADER AND FOOTER
# ============================================================

def _draw_page_chrome(
    canvas: Any,
    document: Any,
    *,
    target: str,
) -> None:
    """Draw repeating PDF header, footer and page numbers."""

    page_width, page_height = document.pagesize

    canvas.saveState()

    if document.page > 1:

        canvas.setStrokeColorRGB(
            0.85,
            0.88,
            0.92,
        )

        canvas.setLineWidth(0.5)

        canvas.line(
            document.leftMargin,
            page_height - 14 * helpers_mm(document),
            page_width - document.rightMargin,
            page_height - 14 * helpers_mm(document),
        )

        canvas.setFont(
            "Helvetica-Bold",
            7,
        )

        canvas.setFillColorRGB(
            0.09,
            0.17,
            0.30,
        )

        canvas.drawString(
            document.leftMargin,
            page_height - 10 * helpers_mm(document),
            "SEO AUDITOR",
        )

        canvas.setFont(
            "Helvetica",
            6.5,
        )

        canvas.setFillColorRGB(
            0.40,
            0.44,
            0.50,
        )

        canvas.drawRightString(
            page_width - document.rightMargin,
            page_height - 10 * helpers_mm(document),
            target[:110],
        )

    canvas.setStrokeColorRGB(
        0.85,
        0.88,
        0.92,
    )

    canvas.setLineWidth(0.5)

    canvas.line(
        document.leftMargin,
        12 * helpers_mm(document),
        page_width - document.rightMargin,
        12 * helpers_mm(document),
    )

    canvas.setFont(
        "Helvetica",
        7,
    )

    canvas.setFillColorRGB(
        0.40,
        0.44,
        0.50,
    )

    canvas.drawString(
        document.leftMargin,
        7.5 * helpers_mm(document),
        "SEO Audit Report | Generated by SEO Auditor",
    )

    canvas.drawRightString(
        page_width - document.rightMargin,
        7.5 * helpers_mm(document),
        f"Page {document.page}",
    )

    canvas.restoreState()


def helpers_mm(document: Any) -> float:
    """Return ReportLab millimetre conversion for page drawing."""

    return document._seo_mm


# ============================================================
# TABLE HELPERS
# ============================================================

def _make_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
    *,
    widths: Sequence[float] | None = None,
    repeat_rows: int = 1,
    small: bool = False,
) -> Any:
    """
    Create a professional table that can span multiple pages.

    LongTable repeats the header row on subsequent pages.
    """

    Paragraph = helpers["Paragraph"]
    LongTable = helpers["LongTable"]
    TableStyle = helpers["TableStyle"]

    header_cells = [
        Paragraph(
            _paragraph_text(header),
            styles["table_header"],
        )
        for header in headers
    ]

    cell_style = (
        styles["table_cell_small"]
        if small
        else styles["table_cell"]
    )

    data = [
        header_cells
    ]

    for row in rows:

        cells = []

        for index in range(len(headers)):

            value = (
                row[index]
                if index < len(row)
                else ""
            )

            cells.append(
                Paragraph(
                    _paragraph_text(value),
                    cell_style,
                )
            )

        data.append(cells)

    table = LongTable(
        data,
        colWidths=widths,
        repeatRows=repeat_rows,
        hAlign="LEFT",
        splitByRow=1,
        spaceBefore=3,
        spaceAfter=8,
    )

    table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), WHITE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("GRID", (0, 0), (-1, -1), 0.35, BORDER_GREY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                WHITE,
                LIGHT_GREY,
            ]),
        ])
    )

    return table


def _add_key_value_table(
    story: list[Any],
    values: Mapping[str, Any],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
) -> None:
    """Add a two-column metadata table."""

    rows = [
        (
            str(key).replace("_", " ").title(),
            _safe_text(value),
        )
        for key, value in values.items()
    ]

    if not rows:
        return

    story.append(
        _make_table(
            ("Field", "Value"),
            rows,
            helpers,
            styles,
            widths=(48 * helpers["mm"], 122 * helpers["mm"]),
        )
    )


def _add_section_heading(
    story: list[Any],
    title: str,
    styles: Mapping[str, Any],
    level: int = 1,
) -> None:
    """Append a section heading."""

    style = (
        styles["h1"]
        if level == 1
        else styles["h2"]
        if level == 2
        else styles["h3"]
    )

    Paragraph = _require_reportlab()["Paragraph"]

    story.append(
        Paragraph(
            _paragraph_text(title),
            style,
        )
    )


def _add_body(
    story: list[Any],
    text: Any,
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
    *,
    small: bool = False,
) -> None:
    """Append safely escaped body text."""

    if text is None or text == "":
        return

    Paragraph = helpers["Paragraph"]

    story.append(
        Paragraph(
            _paragraph_text(text),
            styles["small"] if small else styles["normal"],
        )
    )


# ============================================================
# COVER PAGE
# ============================================================

def _build_cover(
    story: list[Any],
    metadata: Mapping[str, Any],
    summary: Mapping[str, Any],
    generated_at: str,
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
) -> None:
    """Create the professional cover page."""

    Paragraph = helpers["Paragraph"]
    Spacer = helpers["Spacer"]
    PageBreak = helpers["PageBreak"]
    mm = helpers["mm"]

    target = _get(
        metadata,
        "target",
        "target_site",
        "site_url",
        default="Website not supplied",
    )

    story.append(
        Spacer(
            1,
            38 * mm,
        )
    )

    story.append(
        Paragraph(
            "SEO AUDITOR",
            styles["eyebrow"],
        )
    )

    story.append(
        Paragraph(
            "SEO AUDIT<br/>REPORT",
            styles["title"],
        )
    )

    story.append(
        Paragraph(
            _paragraph_text(target),
            styles["subtitle"],
        )
    )

    story.append(
        Spacer(
            1,
            16 * mm,
        )
    )

    details = [
        ("Audit ID", metadata.get("audit_id", "Not supplied")),
        ("Generated", generated_at),
        (
            "Crawl status",
            metadata.get(
                "crawl_status",
                metadata.get("status", "Not supplied"),
            ),
        ),
        ("Pages", summary.get("pages", 0)),
        ("Findings", summary.get("findings", 0)),
    ]

    rows = [
        (
            label,
            _safe_text(value),
        )
        for label, value in details
    ]

    story.append(
        _make_table(
            ("Report detail", "Value"),
            rows,
            helpers,
            styles,
            widths=(55 * mm, 105 * mm),
        )
    )

    story.append(
        Spacer(
            1,
            16 * mm,
        )
    )

    story.append(
        Paragraph(
            "Prepared by SEO Auditor",
            styles["cover_detail"],
        )
    )

    story.append(
        Paragraph(
            "Technical audit findings, supporting evidence "
            "and recommended actions.",
            styles["cover_detail"],
        )
    )

    story.append(
        PageBreak()
    )


# ============================================================
# EXECUTIVE SUMMARY
# ============================================================

def _build_executive_summary(
    story: list[Any],
    summary: Mapping[str, Any],
    metadata: Mapping[str, Any],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
) -> None:
    """Add executive summary and audit metrics."""

    Paragraph = helpers["Paragraph"]
    Spacer = helpers["Spacer"]
    mm = helpers["mm"]

    _add_section_heading(
        story,
        "1. Executive Summary",
        styles,
    )

    target = _get(
        metadata,
        "target",
        "target_site",
        "site_url",
        default="the audited website",
    )

    _add_body(
        story,
        f"This report presents the SEO audit results for "
        f"{_safe_text(target)}. It summarizes the records "
        "collected, finding classifications, severity and "
        "supporting evidence available at report generation.",
        helpers,
        styles,
    )

    _add_section_heading(
        story,
        "Audit metrics",
        styles,
        2,
    )

    metric_rows = [
        ("Pages", summary.get("pages", 0)),
        ("Links", summary.get("links", 0)),
        ("Resources", summary.get("resources", 0)),
        ("Images", summary.get("images", 0)),
        ("Structured data records", summary.get("structured_data", 0)),
        ("Findings", summary.get("findings", 0)),
        ("Diagnostics", summary.get("diagnostics", 0)),
        ("Total records", summary.get("total_records", 0)),
    ]

    story.append(
        _make_table(
            ("Metric", "Record count"),
            metric_rows,
            helpers,
            styles,
            widths=(100 * mm, 60 * mm),
        )
    )

    story.append(
        Spacer(
            1,
            3 * mm,
        )
    )

    _add_section_heading(
        story,
        "Finding severity",
        styles,
        2,
    )

    severity_counts = summary.get(
        "severity_counts",
        {},
    )

    severity_rows = []

    for severity in SEVERITY_ORDER:

        count = _as_int(
            severity_counts.get(severity, 0)
        )

        if count:
            severity_rows.append(
                (
                    severity.replace("_", " ").title(),
                    count,
                )
            )

    for severity, count in severity_counts.items():

        if str(severity).lower() not in SEVERITY_ORDER:
            severity_rows.append(
                (
                    str(severity).title(),
                    _as_int(count),
                )
            )

    if not severity_rows:
        severity_rows.append(
            ("No findings recorded", 0)
        )

    story.append(
        _make_table(
            ("Severity", "Finding count"),
            severity_rows,
            helpers,
            styles,
            widths=(100 * mm, 60 * mm),
        )
    )

    _add_section_heading(
        story,
        "Finding classification",
        styles,
        2,
    )

    classification_counts = summary.get(
        "classification_counts",
        {},
    )

    classification_rows = [
        (
            CLASSIFICATION_LABELS.get(
                str(name),
                str(name).replace("_", " ").title(),
            ),
            _as_int(count),
        )
        for name, count in classification_counts.items()
    ]

    if not classification_rows:
        classification_rows = [
            ("No classified findings", 0)
        ]

    story.append(
        _make_table(
            ("Classification", "Record count"),
            classification_rows,
            helpers,
            styles,
            widths=(100 * mm, 60 * mm),
        )
    )

    story.append(
        Spacer(
            1,
            3 * mm,
        )
    )

    _add_body(
        story,
        "Interpretation: Confirmed issues, opportunities, observations, "
        "informational records, diagnostics and unverified records are "
        "distinct classifications. A diagnostic or observation is not "
        "automatically a confirmed SEO defect.",
        helpers,
        styles,
        small=True,
    )


# ============================================================
# AUDIT INFORMATION
# ============================================================

def _build_audit_information(
    story: list[Any],
    metadata: Mapping[str, Any],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
) -> None:
    """Add audit identity and configuration."""

    _add_section_heading(
        story,
        "2. Audit Information",
        styles,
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
        story,
        values,
        helpers,
        styles,
    )

    configuration = metadata.get(
        "configuration",
        {},
    )

    if isinstance(configuration, Mapping) and configuration:

        _add_section_heading(
            story,
            "Audit configuration",
            styles,
            2,
        )

        _add_key_value_table(
            story,
            configuration,
            helpers,
            styles,
        )


# ============================================================
# CRAWL COVERAGE
# ============================================================

def _build_coverage(
    story: list[Any],
    coverage: Mapping[str, Any],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
) -> None:
    """Add crawl coverage details."""

    _add_section_heading(
        story,
        "3. Crawl Coverage",
        styles,
    )

    if not coverage:

        _add_body(
            story,
            "No separate crawl coverage metadata was supplied. "
            "Dataset counts describe the persisted records available "
            "to this report.",
            helpers,
            styles,
        )

        return

    rows = [
        (
            str(key).replace("_", " ").title(),
            _safe_text(value),
        )
        for key, value in coverage.items()
    ]

    story.append(
        _make_table(
            ("Coverage field", "Value"),
            rows,
            helpers,
            styles,
            widths=(65 * helpers["mm"], 105 * helpers["mm"]),
        )
    )


# ============================================================
# DETAILED FINDINGS
# ============================================================

def _build_findings(
    story: list[Any],
    findings: Sequence[Mapping[str, Any]],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
) -> None:
    """Add detailed findings and recommendations."""

    _add_section_heading(
        story,
        "4. Detailed Findings",
        styles,
    )

    if not findings:

        _add_body(
            story,
            "No finding records were supplied for this audit.",
            helpers,
            styles,
        )

        return

    Paragraph = helpers["Paragraph"]
    Spacer = helpers["Spacer"]
    KeepTogether = helpers["KeepTogether"]
    mm = helpers["mm"]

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

        section_items = []

        section_items.append(
            Paragraph(
                _paragraph_text(
                    f"4.{index} {_safe_text(title)}"
                ),
                styles["h2"],
            )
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
            (
                "Affected URL",
                _get(
                    finding,
                    "url",
                    "affected_url",
                    "entity_url",
                ),
            ),
            ("Entity type", finding.get("entity_type")),
            ("Entity ID", finding.get("entity_id")),
        ]

        rows = [
            (
                label,
                _safe_text(value),
            )
            for label, value in fields
            if value is not None
        ]

        if rows:

            section_items.append(
                _make_table(
                    ("Attribute", "Value"),
                    rows,
                    helpers,
                    styles,
                    widths=(42 * mm, 128 * mm),
                    small=True,
                )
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

            section_items.append(
                Paragraph(
                    "Description",
                    styles["h3"],
                )
            )

            section_items.append(
                Paragraph(
                    _paragraph_text(description),
                    styles["normal"],
                )
            )

        observed = _get(
            finding,
            "observed_value",
            "observed",
            default=None,
        )

        if observed is not None:

            section_items.append(
                Paragraph(
                    "Observed value",
                    styles["h3"],
                )
            )

            section_items.append(
                Paragraph(
                    _paragraph_text(observed),
                    styles["normal"],
                )
            )

        impact = _get(
            finding,
            "why_it_matters",
            "impact",
            "business_impact",
            default=None,
        )

        if impact:

            section_items.append(
                Paragraph(
                    "Why it matters",
                    styles["h3"],
                )
            )

            section_items.append(
                Paragraph(
                    _paragraph_text(impact),
                    styles["normal"],
                )
            )

        evidence = _get(
            finding,
            "evidence",
            "evidence_json",
            default=None,
        )

        if evidence is not None:

            section_items.append(
                Paragraph(
                    "Evidence",
                    styles["h3"],
                )
            )

            section_items.append(
                Paragraph(
                    _paragraph_text(evidence),
                    styles["small"],
                )
            )

        recommendation = _get(
            finding,
            "recommended_action",
            "recommendation",
            "suggestion",
            default=None,
        )

        if recommendation:

            section_items.append(
                Paragraph(
                    "Recommended action",
                    styles["h3"],
                )
            )

            section_items.append(
                Paragraph(
                    _paragraph_text(recommendation),
                    styles["normal"],
                )
            )

        timestamps = []

        for key in (
            "created_at",
            "updated_at",
            "detected_at",
        ):

            if finding.get(key) is not None:

                timestamps.append(
                    f"{key.replace('_', ' ').title()}: "
                    f"{_safe_text(finding[key])}"
                )

        if timestamps:

            section_items.append(
                Paragraph(
                    _paragraph_text(" | ".join(timestamps)),
                    styles["small"],
                )
            )

        section_items.append(
            Spacer(
                1,
                4 * mm,
            )
        )

        # Keep the heading and initial finding details together.
        # Long content can still flow across pages.
        story.append(
            KeepTogether(
                section_items[:2]
            )
        )

        for item in section_items[2:]:
            story.append(item)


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


def _build_dataset_appendix(
    story: list[Any],
    name: str,
    records: Sequence[Mapping[str, Any]],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
    *,
    appendix_number: int,
) -> None:
    """Add every record from a supported canonical dataset."""

    if not records:
        return

    _add_section_heading(
        story,
        f"5.{appendix_number} {name.replace('_', ' ').title()}",
        styles,
        2,
    )

    _add_body(
        story,
        f"Total records included: {len(records):,}.",
        helpers,
        styles,
        small=True,
    )

    columns = APPENDIX_FIELDS.get(
        name,
        (),
    )

    if not columns:

        columns = (
            ("Record ID", ("id", "record_id")),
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

    available_width = 170 * helpers["mm"]

    column_count = len(headers)

    widths = [
        available_width / column_count
        for _ in headers
    ]

    story.append(
        _make_table(
            headers,
            rows,
            helpers,
            styles,
            widths=widths,
            small=True,
        )
    )


def _build_appendices(
    story: list[Any],
    datasets: Mapping[str, list[dict[str, Any]]],
    helpers: Mapping[str, Any],
    styles: Mapping[str, Any],
    *,
    include_appendices: bool,
) -> None:
    """Add supporting canonical record appendices."""

    if not include_appendices:
        return

    _add_section_heading(
        story,
        "5. Data Appendices",
        styles,
    )

    _add_body(
        story,
        "The following appendices contain supporting records "
        "available in the canonical audit datasets. Record "
        "identifiers and affected URLs are retained where present.",
        helpers,
        styles,
    )

    appendix_number = 1

    for name in APPENDIX_DATASETS:

        records = datasets.get(
            name,
            [],
        )

        if not records:
            continue

        _build_dataset_appendix(
            story,
            name,
            records,
            helpers,
            styles,
            appendix_number=appendix_number,
        )

        appendix_number += 1


# ============================================================
# LIMITATIONS AND WARNINGS
# ============================================================

def _build_limitations(
    story: list[Any],
    limitations: Sequence[str] | None,
    warnings: Sequence[str],
    styles: Mapping[str, Any],
    helpers: Mapping[str, Any],
) -> None:
    """Add report limitations and generation warnings."""

    if not limitations and not warnings:
        return

    _add_section_heading(
        story,
        "6. Limitations and Report Notes",
        styles,
    )

    for item in limitations or ():

        _add_body(
            story,
            f"• {_safe_text(item)}",
            helpers,
            styles,
        )

    for item in warnings:

        _add_body(
            story,
            f"• {_safe_text(item)}",
            helpers,
            styles,
        )


# ============================================================
# PDF DOCUMENT BUILDER
# ============================================================

def build_pdf_document(
    datasets: Mapping[str, list[dict[str, Any]]],
    *,
    output_path: str | Path,
    metadata: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    limitations: Sequence[str] | None = None,
    warnings: Sequence[str] | None = None,
    include_appendices: bool = True,
    report_title: str = "SEO Audit Report",
) -> int:
    """
    Build and save a PDF document.

    Parameters:
        datasets:
            Canonical audit dataset mapping.

        output_path:
            Destination PDF path.

        metadata:
            Audit identity, configuration and coverage.

        summary:
            Optional supplementary summary metrics.

        limitations:
            Optional report limitations.

        warnings:
            Optional report generation warnings.

        include_appendices:
            Whether to include canonical record appendices.

        report_title:
            PDF document title.

    Returns:
        Number of pages in the generated PDF.
    """

    helpers = _require_reportlab()

    BaseDocTemplate = helpers["BaseDocTemplate"]
    Frame = helpers["Frame"]
    PageTemplate = helpers["PageTemplate"]
    PageBreak = helpers["PageBreak"]
    mm = helpers["mm"]

    if not isinstance(datasets, Mapping):
        raise PDFDataError(
            "datasets must be a mapping."
        )

    if metadata is not None and not isinstance(metadata, Mapping):
        raise PDFDataError(
            "metadata must be a mapping."
        )

    if summary is not None and not isinstance(summary, Mapping):
        raise PDFDataError(
            "summary must be a mapping."
        )

    normalized = normalize_datasets(
        datasets
    )

    normalized_metadata = _json_safe(
        dict(metadata or {})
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

    target = _safe_text(
        _get(
            normalized_metadata,
            "target",
            "target_site",
            "site_url",
            default="Website not supplied",
        )
    )

    destination = Path(
        output_path
    ).expanduser().resolve()

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    styles = _build_styles(
        helpers
    )

    page_size = helpers["A4"]

    page_width, page_height = page_size

    document = BaseDocTemplate(
        str(destination),
        pagesize=page_size,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=23 * mm,
        bottomMargin=20 * mm,
        title=_safe_text(report_title),
        author="SEO Auditor",
        subject="SEO audit report",
        keywords="SEO, audit, technical SEO, findings",
    )

    # Used by the page callback for consistent unit conversion.
    document._seo_mm = mm

    frame = Frame(
        document.leftMargin,
        document.bottomMargin,
        page_width - document.leftMargin - document.rightMargin,
        page_height - document.topMargin - document.bottomMargin,
        id="normal",
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )

    document.addPageTemplates([
        PageTemplate(
            id="SEOReport",
            frames=[frame],
            onPage=lambda canvas, doc: _draw_page_chrome(
                canvas,
                doc,
                target=target,
            ),
        )
    ])

    story: list[Any] = []

    _build_cover(
        story,
        normalized_metadata,
        calculated_summary,
        generated_at,
        helpers,
        styles,
    )

    _build_executive_summary(
        story,
        calculated_summary,
        normalized_metadata,
        helpers,
        styles,
    )

    _build_audit_information(
        story,
        normalized_metadata,
        helpers,
        styles,
    )

    _build_coverage(
        story,
        coverage,
        helpers,
        styles,
    )

    _build_findings(
        story,
        normalized["findings"],
        helpers,
        styles,
    )

    _build_appendices(
        story,
        normalized,
        helpers,
        styles,
        include_appendices=include_appendices,
    )

    _build_limitations(
        story,
        limitations,
        warnings or (),
        styles,
        helpers,
    )

    try:

        document.build(
            story
        )

    except Exception as exc:

        raise PDFExportError(
            f"Unable to build PDF document: {exc}"
        ) from exc

    if (
        not destination.exists()
        or destination.stat().st_size <= 0
    ):
        raise PDFExportError(
            "PDF generation completed without producing a valid file."
        )

    # ReportLab writes the document successfully. The caller is
    # responsible for atomic replacement when required.
    return document.page


# ============================================================
# ATOMIC PDF GENERATION
# ============================================================

def _generate_pdf_atomically(
    datasets: Mapping[str, list[dict[str, Any]]],
    output_path: Path,
    **kwargs: Any,
) -> int:
    """Generate a PDF in a temporary file and replace atomically."""

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            prefix=".seo_pdf_",
            suffix=".tmp.pdf",
            dir=output_path.parent,
            delete=False,
        ) as handle:

            temporary_path = Path(
                handle.name
            )

        page_count = build_pdf_document(
            datasets,
            output_path=temporary_path,
            **kwargs,
        )

        # Check the PDF signature before replacing the destination.
        with temporary_path.open("rb") as handle:
            signature = handle.read(5)

        if signature != b"%PDF-":
            raise PDFExportError(
                "Generated document does not have a valid PDF signature."
            )

        if temporary_path.stat().st_size <= 0:
            raise PDFExportError(
                "Generated PDF is empty."
            )

        os.replace(
            temporary_path,
            output_path,
        )

        return page_count

    except PDFReportError:
        raise

    except Exception as exc:

        raise PDFExportError(
            f"Unable to save PDF report atomically: {exc}"
        ) from exc

    finally:

        if temporary_path is not None:
            temporary_path.unlink(
                missing_ok=True
            )


# ============================================================
# MAIN PDF REPORT GENERATOR
# ============================================================

def generate_pdf_report(
    datasets: Mapping[str, Any] | None = None,
    output_dir: str | Path = DEFAULT_OUTPUT_DIRECTORY,
    *,
    data_manager: Any = None,
    metadata: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    output_filename: str = DEFAULT_OUTPUT_FILENAME,
    include_appendices: bool = True,
    limitations: Sequence[str] | None = None,
    max_records: int = MAX_DATASET_RECORDS,
) -> PDFReportResult:
    """
    Generate a professional PDF report.

    Data source precedence:
        1. Explicit datasets mapping.
        2. Compatible DataManager.

    Parameters:
        datasets:
            Mapping of canonical dataset names to records.

        output_dir:
            Directory where the PDF report will be saved.

        data_manager:
            Existing compatible DataManager.

        metadata:
            Audit identity, configuration and crawl coverage.

        summary:
            Optional supplementary summary information.
            Canonical dataset counts take precedence.

        output_filename:
            Plain .pdf filename.

        include_appendices:
            Whether to include canonical data appendices.

        limitations:
            Optional report limitations.

        max_records:
            Maximum accepted records per dataset.

    Returns:
        PDFReportResult
    """

    LOGGER.info(
        "Starting PDF report generation."
    )

    filename = _safe_filename(
        output_filename
    )

    # --------------------------------------------------------
    # 1. Retrieve canonical datasets
    # --------------------------------------------------------

    if datasets is not None:

        if not isinstance(datasets, Mapping):
            raise PDFDataError(
                "datasets must be a mapping."
            )

        source_datasets = dict(
            datasets
        )

    elif data_manager is not None:

        source_datasets = _extract_datasets_from_manager(
            data_manager
        )

    else:

        raise PDFDataError(
            "Supply datasets or a compatible data_manager."
        )

    # --------------------------------------------------------
    # 2. Normalize records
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
    # 3. Normalize audit metadata
    # --------------------------------------------------------

    if metadata is not None and not isinstance(metadata, Mapping):
        raise PDFDataError(
            "metadata must be a mapping."
        )

    normalized_metadata = _json_safe(
        dict(metadata or {})
    )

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
    # 4. Calculate canonical summary
    # --------------------------------------------------------

    calculated_summary = _build_summary(
        normalized,
        normalized_metadata,
        summary,
    )

    # --------------------------------------------------------
    # 5. Prepare destination
    # --------------------------------------------------------

    destination = _validate_output_directory(
        output_dir
    )

    output_path = destination / filename

    # --------------------------------------------------------
    # 6. Generate PDF atomically
    # --------------------------------------------------------

    page_count = _generate_pdf_atomically(
        normalized,
        output_path,
        metadata=normalized_metadata,
        summary=calculated_summary,
        limitations=limitations,
        warnings=[],
        include_appendices=include_appendices,
        report_title="SEO Audit Report",
    )

    file_size = output_path.stat().st_size

    if file_size <= 0:
        raise PDFExportError(
            "Generated PDF report is empty."
        )

    LOGGER.info(
        "PDF report generated successfully: %s",
        output_path,
    )

    return PDFReportResult(
        output_path=output_path,
        generated_at=_timestamp(),
        audit_id=normalized_metadata.get("audit_id"),
        target=normalized_metadata.get("target"),
        dataset_counts=dataset_counts,
        summary=calculated_summary,
        total_records=total_records,
        file_size_bytes=file_size,
        page_count=page_count,
        warnings=[],
        success=True,
    )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def generate_pdf_report_from_manager(
    data_manager: Any,
    output_dir: str | Path = DEFAULT_OUTPUT_DIRECTORY,
    **kwargs: Any,
) -> PDFReportResult:
    """Generate a PDF report from a compatible DataManager."""

    return generate_pdf_report(
        datasets=None,
        output_dir=output_dir,
        data_manager=data_manager,
        **kwargs,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "MODULE_NAME",
    "REPORT_VERSION",
    "SUPPORTED_DATASETS",
    "PDFReportError",
    "PDFDependencyError",
    "PDFDataError",
    "PDFExportError",
    "PDFReportResult",
    "normalize_datasets",
    "build_pdf_document",
    "generate_pdf_report",
    "generate_pdf_report_from_manager",
]
