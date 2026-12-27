
"""
SEO Auditor - Formatted Excel Report Generator.

File: reporting/excel_report.py
Module: F050

Responsibilities:
- Format Excel workbooks created by F048.
- Apply professional, consistent workbook styling.
- Configure filters and frozen panes.
- Set practical column widths and text wrapping.
- Apply hyperlinks to valid URL fields.
- Apply severity and status conditional formatting.
- Create a dedicated audit summary workbook.
- Integrate chart-ready data from F049.
- Add overview, issues, recommendations and crawl statistics.
- Add data dictionaries and workbook guidance.
- Preserve export warnings and data limitations.
- Refresh export manifest file sizes after formatting.

Architecture:
- F048 owns raw dataset writing and Excel-limit handling.
- F049 prepares summary and chart data.
- F050 owns workbook presentation and formatting.
- F052 owns the HTML dashboard.
- This module does not crawl or analyze websites.

Python requirement:
- Python 3.10+
- openpyxl

No separate test suite is created.
"""

from __future__ import annotations

import json
import logging
import math
import re
import tempfile
import uuid

from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.worksheet.table import (
    Table,
    TableStyleInfo,
)
from openpyxl.utils import get_column_letter


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

MODULE_ID = "F050"

MODULE_NAME = "reporting.excel_report"

SCHEMA_VERSION = "1.0"

EXCEL_MAX_ROWS = 1_048_576

EXCEL_MAX_COLUMNS = 16_384

EXCEL_MAX_CELL_LENGTH = 32_767

DEFAULT_MAX_COLUMN_WIDTH = 65

DEFAULT_MIN_COLUMN_WIDTH = 12

DEFAULT_SAMPLE_ROWS_FOR_WIDTH = 500

DEFAULT_TABLE_STYLE = "TableStyleMedium2"

DEFAULT_HEADER_HEIGHT = 32

DEFAULT_BODY_ROW_HEIGHT = 20


# ============================================================
# PRESENTATION THEME
# ============================================================

COLORS = {
    "navy": "17365D",
    "blue": "1F4E78",
    "light_blue": "D9EAF7",
    "pale_blue": "EAF2F8",
    "white": "FFFFFF",
    "black": "202124",
    "grey": "666666",
    "light_grey": "F2F4F7",
    "border": "D9E1F2",
    "green": "E2F0D9",
    "green_text": "38761D",
    "red": "FCE4D6",
    "red_text": "990000",
    "orange": "FCE4D6",
    "orange_text": "C65911",
    "yellow": "FFF2CC",
    "yellow_text": "7F6000",
    "purple": "E4DFEC",
    "purple_text": "7030A0",
}

SEVERITY_STYLES = {
    "critical": (
        "F4CCCC",
        "990000",
    ),
    "high": (
        "FCE4D6",
        "C65911",
    ),
    "medium": (
        "FFF2CC",
        "7F6000",
    ),
    "low": (
        "D9EAD3",
        "38761D",
    ),
    "info": (
        "D9EAF7",
        "1F4E78",
    ),
    "informational": (
        "D9EAF7",
        "1F4E78",
    ),
}

STATUS_STYLES = {
    "success": (
        "E2F0D9",
        "38761D",
    ),
    "completed": (
        "E2F0D9",
        "38761D",
    ),
    "ok": (
        "E2F0D9",
        "38761D",
    ),
    "failed": (
        "F4CCCC",
        "990000",
    ),
    "error": (
        "F4CCCC",
        "990000",
    ),
    "blocked": (
        "FCE4D6",
        "C65911",
    ),
    "skipped": (
        "FFF2CC",
        "7F6000",
    ),
    "redirected": (
        "D9EAF7",
        "1F4E78",
    ),
    "partial": (
        "E4DFEC",
        "7030A0",
    ),
    "pending": (
        "FFF2CC",
        "7F6000",
    ),
}

IDENTIFIER_HEADERS = {
    "id",
    "page_id",
    "resource_id",
    "link_id",
    "finding_id",
    "url",
    "requested_url",
    "normalized_url",
    "final_url",
}

URL_HEADERS = {
    "url",
    "requested_url",
    "normalized_url",
    "final_url",
    "source_url",
    "destination_url",
    "target_url",
    "canonical_url",
    "href",
    "image_url",
    "resource_url",
    "sitemap_url",
}

DATE_HEADERS = {
    "timestamp",
    "created_at",
    "updated_at",
    "crawl_timestamp",
    "crawl_timestamp_utc",
    "fetched_at",
    "started_at",
    "completed_at",
}

NUMBER_HEADERS = {
    "status",
    "status_code",
    "http_status",
    "response_bytes",
    "content_length",
    "word_count",
    "depth",
    "crawl_depth",
    "inbound_count",
    "outbound_count",
    "response_time_ms",
    "ttfb_ms",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_text(
    value: Any,
) -> str:

    if value is None:
        return ""

    return " ".join(
        str(value).strip().split()
    )


def normalize_key(
    value: Any,
) -> str:

    return normalize_text(
        value
    ).casefold().replace(
        "-",
        "_",
    ).replace(
        " ",
        "_",
    )


def safe_filename(
    value: str,
) -> str:

    result = re.sub(
        r'[<>:"/\\|?*\x00-\x1f]',
        "_",
        str(value),
    )

    result = result.strip(
        " ._"
    )

    return result or "report"


def safe_sheet_name(
    value: str,
    used_names: set[str],
) -> str:

    name = re.sub(
        r"[\[\]:*?/\\]",
        "_",
        normalize_text(value),
    )

    name = name.strip(
        "'"
    ) or "Sheet"

    name = name[
        :31
    ]

    candidate = name

    counter = 2

    while candidate.casefold() in used_names:

        suffix = f"_{counter}"

        candidate = (
            name[:31 - len(suffix)]
            + suffix
        )

        counter += 1

    used_names.add(
        candidate.casefold()
    )

    return candidate


def is_url(
    value: Any,
) -> bool:

    if not isinstance(value, str):
        return False

    value = value.strip()

    return (
        value.startswith("https://")
        or value.startswith("http://")
        or value.startswith("mailto:")
    )


def json_default(
    value: Any,
) -> Any:

    if isinstance(
        value,
        (datetime, date, time),
    ):

        return value.isoformat()

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, set):
        return list(value)

    return str(value)


def normalize_records(
    records: Any,
) -> list[dict[str, Any]]:
    """Convert input records into dictionaries."""

    if records is None:
        return []

    if isinstance(records, Mapping):

        return [
            dict(records)
        ]

    if isinstance(records, (str, bytes, bytearray)):

        return [
            {"value": str(records)}
        ]

    if (
        hasattr(records, "columns")
        and callable(
            getattr(records, "to_dict", None)
        )
    ):

        try:

            return [
                dict(item)
                for item in records.to_dict(
                    orient="records"
                )
            ]

        except Exception:
            LOGGER.debug(
                "DataFrame conversion failed.",
                exc_info=True,
            )

    result = []

    for record in records:

        if isinstance(record, Mapping):

            result.append(
                dict(record)
            )

        elif hasattr(record, "to_dict"):

            result.append(
                dict(record.to_dict())
            )

        elif hasattr(record, "__dict__"):

            result.append({
                key: value
                for key, value in vars(record).items()
                if not key.startswith("_")
            })

        else:

            result.append({
                "value": record
            })

    return result


def protect_formula(
    value: Any,
) -> Any:
    """Protect untrusted text before writing it into Excel."""

    if not isinstance(value, str):
        return value

    if value.lstrip().startswith(
        ("=", "+", "-", "@", "\t", "\r")
    ):

        return "'" + value

    return value


def clean_excel_text(
    value: Any,
) -> Any:
    """
    Remove invalid XML control characters and safely enforce
    Excel's 32,767-character cell limit.

    Oversized values are truncated only in the summary workbook.
    The original input dataset is not modified.
    """

    if not isinstance(value, str):
        return value

    value = re.sub(
        r"[\x00-\x08\x0B\x0C\x0E-\x1F]",
        "",
        value,
    )

    if len(value) > EXCEL_MAX_CELL_LENGTH:

        marker = " ... [TRUNCATED: EXCEL CELL LIMIT]"

        available_length = (
            EXCEL_MAX_CELL_LENGTH - len(marker)
        )

        original_length = len(value)

        value = (
            value[:available_length]
            + marker
        )

        LOGGER.warning(
            "Excel summary cell value truncated: "
            "original_length=%s, maximum_length=%s.",
            original_length,
            EXCEL_MAX_CELL_LENGTH,
        )

    return protect_formula(
        value
    )


def atomic_save_workbook(
    workbook: Workbook,
    output_path: Path,
) -> None:
    """Save a workbook using a temporary file in the same directory."""

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            prefix=f".{output_path.stem}_",
            suffix=".xlsx",
            dir=output_path.parent,
            delete=False,
        ) as handle:

            temporary_path = Path(
                handle.name
            )

        workbook.save(
            temporary_path
        )

        temporary_path.replace(
            output_path
        )

    finally:

        if (
            temporary_path is not None
            and temporary_path.exists()
        ):

            temporary_path.unlink(
                missing_ok=True
            )


# ============================================================
# CONFIGURATION
# ============================================================

class ExcelReportConfig:
    """Configuration for Excel presentation."""

    def __init__(
        self,
        *,
        max_column_width: int = DEFAULT_MAX_COLUMN_WIDTH,
        min_column_width: int = DEFAULT_MIN_COLUMN_WIDTH,
        sample_rows_for_width: int = DEFAULT_SAMPLE_ROWS_FOR_WIDTH,
        table_style: str = DEFAULT_TABLE_STYLE,
        enable_tables: bool = True,
        enable_hyperlinks: bool = True,
        enable_conditional_formatting: bool = True,
        enable_auto_filters: bool = True,
        freeze_headers: bool = True,
        wrap_text: bool = True,
        create_summary_workbook: bool = True,
        create_charts: bool = True,
        include_data_dictionary: bool = True,
        include_guide_sheet: bool = True,
        overwrite_existing: bool = True,
    ) -> None:

        self.max_column_width = max_column_width

        self.min_column_width = min_column_width

        self.sample_rows_for_width = sample_rows_for_width

        self.table_style = table_style

        self.enable_tables = enable_tables

        self.enable_hyperlinks = enable_hyperlinks

        self.enable_conditional_formatting = (
            enable_conditional_formatting
        )

        self.enable_auto_filters = enable_auto_filters

        self.freeze_headers = freeze_headers

        self.wrap_text = wrap_text

        self.create_summary_workbook = (
            create_summary_workbook
        )

        self.create_charts = create_charts

        self.include_data_dictionary = (
            include_data_dictionary
        )

        self.include_guide_sheet = (
            include_guide_sheet
        )

        self.overwrite_existing = overwrite_existing

        if self.max_column_width < 10:
            raise ValueError(
                "max_column_width must be at least 10."
            )

        if self.min_column_width < 5:
            raise ValueError(
                "min_column_width must be at least 5."
            )

        if self.sample_rows_for_width < 1:
            raise ValueError(
                "sample_rows_for_width must be positive."
            )

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, Any] | None,
    ) -> "ExcelReportConfig":

        if not value:
            return cls()

        allowed = {
            "max_column_width",
            "min_column_width",
            "sample_rows_for_width",
            "table_style",
            "enable_tables",
            "enable_hyperlinks",
            "enable_conditional_formatting",
            "enable_auto_filters",
            "freeze_headers",
            "wrap_text",
            "create_summary_workbook",
            "create_charts",
            "include_data_dictionary",
            "include_guide_sheet",
            "overwrite_existing",
        }

        return cls(
            **{
                key: item
                for key, item in value.items()
                if key in allowed
            }
        )


# ============================================================
# EXCEL REPORT GENERATOR
# ============================================================

class ExcelReportGenerator:
    """
    Generate and format SEO audit Excel reports.

    The normal workflow:

        generator = ExcelReportGenerator(
            output_directory="output/excel"
        )

        result = generator.generate(
            datasets={
                "Pages": pages,
                "Internal Links": internal_links,
                "External Links": external_links,
                "Resources": resources,
                "Findings": findings,
                "Diagnostics": diagnostics,
            },
            metadata={
                "target_site": "https://example.com",
                "crawl_timestamp_utc": "2026-01-01T10:00:00Z",
            },
        )

    F048 creates the raw workbooks.
    F050 formats them and generates the summary workbook.
    """

    def __init__(
        self,
        output_directory: str | Path,
        *,
        config: ExcelReportConfig | Mapping[str, Any] | None = None,
        writer_config: Mapping[str, Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
        field_descriptions: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:

        self.output_directory = Path(
            output_directory
        ).expanduser()

        if isinstance(
            config,
            ExcelReportConfig,
        ):

            self.config = config

        else:

            self.config = ExcelReportConfig.from_mapping(
                config
            )

        self.writer_config = dict(
            writer_config or {}
        )

        self.metadata = dict(
            metadata or {}
        )

        self.field_descriptions = dict(
            field_descriptions or {}
        )

        self.warnings: list[
            dict[str, Any]
        ] = []

        self.formatted_workbooks: list[
            dict[str, Any]
        ] = []

    # --------------------------------------------------------
    # WARNINGS
    # --------------------------------------------------------

    def _warn(
        self,
        code: str,
        message: str,
        **details: Any,
    ) -> None:

        warning = {
            "code": code,
            "message": message,
            "details": details,
            "timestamp": utc_now(),
        }

        self.warnings.append(
            warning
        )

        LOGGER.warning(
            "[Excel report] %s: %s",
            code,
            message,
        )

    # --------------------------------------------------------
    # COLUMN HEADERS
    # --------------------------------------------------------

    def _normalize_headers(
        self,
        worksheet,
    ) -> list[str]:
        """Ensure table headers are non-empty and unique."""

        if worksheet.max_row < 1:
            return []

        used = set()

        headers = []

        for index in range(
            1,
            worksheet.max_column + 1,
        ):

            cell = worksheet.cell(
                row=1,
                column=index,
            )

            original = normalize_text(
                cell.value
            )

            if not original:

                original = (
                    f"Column_{index}"
                )

            candidate = original

            counter = 2

            while candidate.casefold() in used:

                candidate = (
                    f"{original}_{counter}"
                )

                counter += 1

            used.add(
                candidate.casefold()
            )

            if cell.value != candidate:

                cell.value = candidate

            headers.append(
                candidate
            )

        return headers

    # --------------------------------------------------------
    # HEADER STYLING
    # --------------------------------------------------------

    def _style_header(
        self,
        worksheet,
    ) -> None:

        fill = PatternFill(
            fill_type="solid",
            fgColor=COLORS["navy"],
        )

        font = Font(
            name="Aptos",
            size=10,
            bold=True,
            color=COLORS["white"],
        )

        alignment = Alignment(
            horizontal="left",
            vertical="center",
            wrap_text=True,
        )

        bottom = Side(
            style="medium",
            color=COLORS["blue"],
        )

        for cell in worksheet[1]:

            cell.fill = fill

            cell.font = font

            cell.alignment = alignment

            cell.border = Border(
                bottom=bottom
            )

        worksheet.row_dimensions[
            1
        ].height = DEFAULT_HEADER_HEIGHT

    # --------------------------------------------------------
    # COLUMN WIDTHS
    # --------------------------------------------------------

    def _calculate_width(
        self,
        worksheet,
        column_index: int,
    ) -> float:

        letter = get_column_letter(
            column_index
        )

        header = normalize_text(
            worksheet.cell(
                row=1,
                column=column_index,
            ).value
        )

        longest = len(
            header
        )

        last_row = min(
            worksheet.max_row,
            self.config.sample_rows_for_width + 1,
        )

        for row_number in range(
            2,
            last_row + 1,
        ):

            value = worksheet.cell(
                row=row_number,
                column=column_index,
            ).value

            if value is None:
                continue

            text = str(
                value
            )

            if "\n" in text:

                text_length = max(
                    len(part)
                    for part in text.splitlines()
                )

            else:

                text_length = len(
                    text
                )

            longest = max(
                longest,
                min(text_length, 120),
            )

        header_key = normalize_key(
            header
        )

        if header_key in URL_HEADERS or "url" in header_key:

            width = max(
                35,
                min(
                    self.config.max_column_width,
                    longest + 2,
                ),
            )

        elif any(
            word in header_key
            for word in (
                "description",
                "content",
                "message",
                "error",
                "html",
                "text",
                "response",
                "recommendation",
                "evidence",
            )
        ):

            width = min(
                self.config.max_column_width,
                max(
                    28,
                    longest + 2,
                ),
            )

        else:

            width = min(
                self.config.max_column_width,
                max(
                    self.config.min_column_width,
                    longest + 3,
                ),
            )

        worksheet.column_dimensions[
            letter
        ].width = width

        return width

    def _set_column_widths(
        self,
        worksheet,
    ) -> None:

        for index in range(
            1,
            worksheet.max_column + 1,
        ):

            self._calculate_width(
                worksheet,
                index,
            )

    # --------------------------------------------------------
    # BODY STYLING
    # --------------------------------------------------------

    def _style_body(
        self,
        worksheet,
        headers: Sequence[str],
    ) -> None:

        for row_number in range(
            2,
            worksheet.max_row + 1,
        ):

            worksheet.row_dimensions[
                row_number
            ].height = DEFAULT_BODY_ROW_HEIGHT

            for column_index, header in enumerate(
                headers,
                start=1,
            ):

                cell = worksheet.cell(
                    row=row_number,
                    column=column_index,
                )

                cell.font = Font(
                    name="Aptos",
                    size=10,
                    color=COLORS["black"],
                )

                cell.alignment = Alignment(
                    vertical="top",
                    wrap_text=self.config.wrap_text,
                )

                header_key = normalize_key(
                    header
                )

                if header_key in DATE_HEADERS:

                    cell.number_format = (
                        "yyyy-mm-dd hh:mm:ss"
                    )

                elif header_key in NUMBER_HEADERS:

                    cell.number_format = (
                        "#,##0.00"
                    )

                if (
                    self.config.enable_hyperlinks
                    and (
                        header_key in URL_HEADERS
                        or "url" in header_key
                    )
                ):

                    if (
                        isinstance(cell.value, str)
                        and is_url(cell.value)
                    ):

                        cell.hyperlink = cell.value

                        cell.style = "Hyperlink"

    # --------------------------------------------------------
    # TABLE CREATION
    # --------------------------------------------------------

    def _create_table(
        self,
        worksheet,
        headers: Sequence[str],
        table_index: int,
    ) -> None:

        if not self.config.enable_tables:
            return

        if worksheet.max_row < 2:
            return

        if worksheet.max_column < 1:
            return

        if (
            worksheet.max_row > EXCEL_MAX_ROWS
            or worksheet.max_column > EXCEL_MAX_COLUMNS
        ):

            self._warn(
                "table_limits_exceeded",
                "Worksheet exceeded supported table dimensions; table styling was skipped.",
                worksheet=worksheet.title,
            )

            return

        last_column = get_column_letter(
            worksheet.max_column
        )

        reference = (
            f"A1:{last_column}{worksheet.max_row}"
        )

        safe_name = re.sub(
            r"[^A-Za-z0-9_]",
            "_",
            worksheet.title,
        )

        table_name = (
            f"SEO_{safe_name}_{table_index}"
        )[:250]

        table = Table(
            displayName=table_name,
            ref=reference,
        )

        table.tableStyleInfo = TableStyleInfo(
            name=self.config.table_style,
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )

        try:

            worksheet.add_table(
                table
            )

        except Exception as exc:

            self._warn(
                "table_creation_failed",
                "Excel table could not be created; worksheet auto-filter remains available.",
                worksheet=worksheet.title,
                error=str(exc),
            )

    # --------------------------------------------------------
    # CONDITIONAL FORMATTING
    # --------------------------------------------------------

    def _apply_text_conditional_formatting(
        self,
        worksheet,
        column_index: int,
        styles: Mapping[str, tuple[str, str]],
    ) -> None:

        letter = get_column_letter(
            column_index
        )

        for value, (
            background,
            foreground,
        ) in styles.items():

            formula = (
                f'LOWER(${letter}2)="{value}"'
            )

            rule = FormulaRule(
                formula=[
                    formula
                ],
                fill=PatternFill(
                    fill_type="solid",
                    fgColor=background,
                ),
                font=Font(
                    color=foreground,
                    bold=True,
                ),
            )

            worksheet.conditional_formatting.add(
                f"{letter}2:{letter}{worksheet.max_row}",
                rule,
            )

    def _apply_conditional_formatting(
        self,
        worksheet,
        headers: Sequence[str],
    ) -> None:

        if not self.config.enable_conditional_formatting:
            return

        if worksheet.max_row < 2:
            return

        for index, header in enumerate(
            headers,
            start=1,
        ):

            key = normalize_key(
                header
            )

            if key in {
                "severity",
                "priority",
                "issue_severity",
            }:

                self._apply_text_conditional_formatting(
                    worksheet,
                    index,
                    SEVERITY_STYLES,
                )

            elif key in {
                "status",
                "crawl_status",
                "extraction_status",
                "export_status",
                "result",
            }:

                self._apply_text_conditional_formatting(
                    worksheet,
                    index,
                    STATUS_STYLES,
                )

    # --------------------------------------------------------
    # FREEZE PANES AND FILTERS
    # --------------------------------------------------------

    def _configure_navigation(
        self,
        worksheet,
        headers: Sequence[str],
    ) -> None:

        if worksheet.max_row < 1:
            return

        if self.config.freeze_headers:

            first_header = (
                normalize_key(headers[0])
                if headers
                else ""
            )

            if first_header in IDENTIFIER_HEADERS:

                worksheet.freeze_panes = "B2"

            else:

                worksheet.freeze_panes = "A2"

        if self.config.enable_auto_filters:

            if (
                worksheet.max_row >= 1
                and worksheet.max_column >= 1
            ):

                last_column = get_column_letter(
                    worksheet.max_column
                )

                worksheet.auto_filter.ref = (
                    f"A1:{last_column}{worksheet.max_row}"
                )

        worksheet.sheet_view.showGridLines = False

        worksheet.sheet_properties.pageSetUpPr.fitToPage = True

        worksheet.page_setup.fitToWidth = 1

        worksheet.page_setup.fitToHeight = 0

        worksheet.page_setup.orientation = "landscape"

        worksheet.sheet_properties.outlinePr.summaryBelow = True

    # --------------------------------------------------------
    # WORKSHEET FORMATTING
    # --------------------------------------------------------

    def _format_worksheet(
        self,
        worksheet,
        *,
        table_index: int,
    ) -> None:

        if worksheet.max_row < 1:
            return

        headers = self._normalize_headers(
            worksheet
        )

        self._style_header(
            worksheet
        )

        self._style_body(
            worksheet,
            headers,
        )

        self._set_column_widths(
            worksheet
        )

        self._configure_navigation(
            worksheet,
            headers,
        )

        self._apply_conditional_formatting(
            worksheet,
            headers,
        )

        self._create_table(
            worksheet,
            headers,
            table_index,
        )

    # --------------------------------------------------------
    # WORKBOOK FORMATTING
    # --------------------------------------------------------

    def format_workbook(
        self,
        workbook_path: str | Path,
    ) -> dict[str, Any]:
        """Format an existing workbook without changing its datasets."""

        path = Path(
            workbook_path
        ).expanduser()

        if not path.exists():

            raise FileNotFoundError(
                f"Workbook not found: {path}"
            )

        if path.suffix.casefold() != ".xlsx":

            raise ValueError(
                "Only .xlsx workbooks are supported."
            )

        if (
            path.name.startswith("~$")
            or path.name.startswith(".")
        ):

            raise ValueError(
                "Temporary or hidden workbook files cannot be formatted."
            )

        if not self.config.overwrite_existing:

            raise FileExistsError(
                f"Overwriting is disabled: {path}"
            )

        workbook = load_workbook(
            path,
            read_only=False,
            data_only=False,
            keep_links=True,
        )

        try:

            table_index = 1

            for worksheet in workbook.worksheets:

                if worksheet.sheet_state == "hidden":
                    continue

                self._format_worksheet(
                    worksheet,
                    table_index=table_index,
                )

                table_index += 1

            workbook.properties.creator = (
                "SEO Auditor"
            )

            workbook.properties.lastModifiedBy = (
                "SEO Auditor"
            )

            workbook.properties.modified = (
                datetime.now(timezone.utc)
            )

            atomic_save_workbook(
                workbook,
                path,
            )

        finally:

            workbook.close()

        result = {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "status": "formatted",
            "formatted_at": utc_now(),
        }

        self.formatted_workbooks.append(
            result
        )

        return result

    # --------------------------------------------------------
    # SUMMARY WORKBOOK: OVERVIEW
    # --------------------------------------------------------

    def _write_overview_sheet(
        self,
        workbook,
        chart_data: Mapping[str, Any],
    ) -> None:

        worksheet = workbook.active

        worksheet.title = "Overview"

        worksheet.sheet_view.showGridLines = False

        worksheet["A1"] = "SEO AUDIT SUMMARY"

        worksheet["A1"].font = Font(
            name="Aptos Display",
            size=20,
            bold=True,
            color=COLORS["white"],
        )

        worksheet["A1"].fill = PatternFill(
            fill_type="solid",
            fgColor=COLORS["navy"],
        )

        worksheet["A1"].alignment = Alignment(
            vertical="center",
        )

        worksheet.merge_cells(
            "A1:F1"
        )

        worksheet.row_dimensions[
            1
        ].height = 40

        worksheet.append([
            "Target Website",
            clean_excel_text(
                str(
                    self.metadata.get(
                        "target_site",
                        self.metadata.get(
                            "seed_url",
                            "Not supplied",
                        ),
                    )
                )
            ),
        ])

        worksheet.append([
            "Crawl Timestamp (UTC)",
            clean_excel_text(
                str(
                    self.metadata.get(
                        "crawl_timestamp_utc",
                        "Not supplied",
                    )
                )
            ),
        ])

        worksheet.append([
            "Report Generated (UTC)",
            utc_now(),
        ])

        worksheet.append([])

        worksheet.append([
            "METRIC",
            "VALUE",
            "UNIT",
            "AVAILABILITY",
            "DESCRIPTION",
            "SOURCE / LIMITATION",
        ])

        summary = chart_data.get(
            "summary",
            {},
        )

        for key, item in summary.items():

            if not isinstance(item, Mapping):

                item = {
                    "value": item,
                }

            value = item.get(
                "value"
            )

            available = item.get(
                "available",
                value is not None,
            )

            limitation = item.get(
                "limitation"
            )

            source = item.get(
                "source_dataset"
            )

            description = item.get(
                "description",
                "",
            )

            source_description = source or ""

            if limitation:

                source_description = (
                    f"{source_description} | {limitation}"
                    if source_description
                    else limitation
                )

            label = item.get(
                "label",
                key.replace(
                    "_",
                    " ",
                ).title(),
            )

            availability_label = (
                "Available"
                if available
                else "Not available"
            )

            worksheet.append([
                clean_excel_text(
                    str(label)
                ),

                clean_excel_text(
                    value
                ),

                clean_excel_text(
                    str(
                        item.get(
                            "unit",
                            "count",
                        )
                    )
                ),

                availability_label,

                clean_excel_text(
                    str(description)
                ),

                clean_excel_text(
                    str(source_description)
                ),
            ])

        header_row = 6

        for cell in worksheet[header_row]:

            cell.fill = PatternFill(
                fill_type="solid",
                fgColor=COLORS["blue"],
            )

            cell.font = Font(
                bold=True,
                color=COLORS["white"],
            )

            cell.alignment = Alignment(
                vertical="center",
                wrap_text=True,
            )

        worksheet.freeze_panes = "A7"

        worksheet.auto_filter.ref = (
            f"A{header_row}:F{worksheet.max_row}"
        )

        widths = {
            "A": 34,
            "B": 18,
            "C": 15,
            "D": 18,
            "E": 55,
            "F": 65,
        }

        for column, width in widths.items():

            worksheet.column_dimensions[
                column
            ].width = width

        for row in worksheet.iter_rows(
            min_row=header_row + 1,
        ):

            for cell in row:

                cell.alignment = Alignment(
                    vertical="top",
                    wrap_text=True,
                )

    # --------------------------------------------------------
    # SUMMARY WORKBOOK: CHART DATA
    # --------------------------------------------------------

    def _write_chart_data_sheet(
        self,
        workbook,
        chart_data: Mapping[str, Any],
    ) -> Any:

        worksheet = workbook.create_sheet(
            "Chart Data"
        )

        worksheet.sheet_view.showGridLines = False

        worksheet.append([
            "Chart ID",
            "Chart Title",
            "Chart Type",
            "Label",
            "Value",
            "Source Dataset",
            "Metric Type",
            "Limitations",
        ])

        charts = chart_data.get(
            "charts",
            [],
        )

        for chart in charts:

            if not isinstance(chart, Mapping):
                continue

            labels = chart.get(
                "labels",
                [],
            )

            values = chart.get(
                "values",
                [],
            )

            if len(labels) != len(values):

                self._warn(
                    "chart_data_mismatch",
                    "Chart labels and values have different lengths.",
                    chart_id=chart.get("chart_id"),
                )

                continue

            for label, value in zip(
                labels,
                values,
            ):

                worksheet.append([
                    clean_excel_text(
                        str(
                            chart.get(
                                "chart_id",
                                "",
                            )
                        )
                    ),
                    clean_excel_text(
                        str(
                            chart.get(
                                "title",
                                "",
                            )
                        )
                    ),
                    clean_excel_text(
                        str(
                            chart.get(
                                "chart_type",
                                "bar",
                            )
                        )
                    ),
                    clean_excel_text(
                        str(label)
                    ),

                    clean_excel_text(
                        value
                    ),

                    clean_excel_text(
                        str(
                            chart.get(
                                "source_dataset",
                                "",
                            ) or ""
                        )
                    ),
                    clean_excel_text(
                        str(
                            chart.get(
                                "metric_type",
                                "observed",
                            )
                        )
                    ),
                    clean_excel_text(
                        "; ".join(
                            str(item)
                            for item in chart.get(
                                "limitations",
                                [],
                            )
                        )
                    ),
                ])

        worksheet.freeze_panes = "A2"

        self._format_worksheet(
            worksheet,
            table_index=900,
        )

        return worksheet

    # --------------------------------------------------------
    # SUMMARY WORKBOOK: CHARTS
    # --------------------------------------------------------

    def _write_charts_sheet(
        self,
        workbook,
        chart_data: Mapping[str, Any],
        chart_data_sheet,
    ) -> None:

        worksheet = workbook.create_sheet(
            "Charts"
        )

        worksheet.sheet_view.showGridLines = False

        worksheet["A1"] = "SEO AUDIT CHARTS"

        worksheet["A1"].font = Font(
            size=18,
            bold=True,
            color=COLORS["white"],
        )

        worksheet["A1"].fill = PatternFill(
            fill_type="solid",
            fgColor=COLORS["navy"],
        )

        worksheet.merge_cells(
            "A1:L1"
        )

        worksheet.row_dimensions[
            1
        ].height = 34

        charts = chart_data.get(
            "charts",
            [],
        )

        # Add a readable chart register before the visual charts.
        worksheet.append([
            "CHART ID",
            "CHART TITLE",
            "CHART TYPE",
            "SOURCE DATASET",
            "CATEGORY COUNT",
            "DESCRIPTION",
            "LIMITATIONS",
        ])

        for chart_item in charts:

            if not isinstance(chart_item, Mapping):
                continue

            labels = chart_item.get(
                "labels",
                [],
            )

            limitations = chart_item.get(
                "limitations",
                [],
            )

            worksheet.append([
                clean_excel_text(
                    str(
                        chart_item.get(
                            "chart_id",
                            "",
                        )
                    )
                ),

                clean_excel_text(
                    str(
                        chart_item.get(
                            "title",
                            "",
                        )
                    )
                ),

                clean_excel_text(
                    str(
                        chart_item.get(
                            "chart_type",
                            "",
                        )
                    )
                ),

                clean_excel_text(
                    str(
                        chart_item.get(
                            "source_dataset",
                            "",
                        ) or ""
                    )
                ),

                len(labels),

                clean_excel_text(
                    str(
                        chart_item.get(
                            "description",
                            "",
                        )
                    )
                ),

                clean_excel_text(
                    "; ".join(
                        str(item)
                        for item in limitations
                    )
                ),
            ])

        # Style the chart register header.
        for cell in worksheet[2]:

            cell.fill = PatternFill(
                fill_type="solid",
                fgColor=COLORS["blue"],
            )

            cell.font = Font(
                bold=True,
                color=COLORS["white"],
            )

            cell.alignment = Alignment(
                vertical="center",
                wrap_text=True,
            )

        if len(charts) > 0:

            worksheet.auto_filter.ref = (
                f"A2:G{worksheet.max_row}"
            )

        worksheet.freeze_panes = "A3"

        chart_start_row = worksheet.max_row + 3

        chart_index = 0

        for chart_data_item in charts:

            if not isinstance(chart_data_item, Mapping):
                continue

            labels = chart_data_item.get(
                "labels",
                [],
            )

            values = chart_data_item.get(
                "values",
                [],
            )

            if (
                not labels
                or len(labels) != len(values)
            ):
                continue

            if len(labels) > 100:

                self._warn(
                    "chart_labels_limited",
                    "Chart has more than 100 categories; only the first 100 are shown.",
                    chart_id=chart_data_item.get(
                        "chart_id"
                    ),
                )

                labels = labels[:100]

                values = values[:100]

            numeric_values = []

            for value in values:

                try:

                    numeric = float(
                        value
                    )

                    if not math.isfinite(numeric):

                        numeric_values.append(
                            0
                        )

                    else:

                        numeric_values.append(
                            numeric
                        )

                except (
                    TypeError,
                    ValueError,
                    OverflowError,
                ):

                    numeric_values.append(
                        0
                    )

            chart_type = normalize_text(
                chart_data_item.get(
                    "chart_type",
                    "bar",
                )
            ).casefold()

            title = normalize_text(
                chart_data_item.get(
                    "title",
                    "SEO Audit Chart",
                )
            )

            # Locate the corresponding source rows in Chart Data.

            chart_id = normalize_text(
                chart_data_item.get(
                    "chart_id",
                    "",
                )
            )

            matching_rows = []

            for row_number in range(
                2,
                chart_data_sheet.max_row + 1,
            ):

                if (
                    chart_data_sheet.cell(
                        row=row_number,
                        column=1,
                    ).value == chart_id
                ):

                    matching_rows.append(
                        row_number
                    )

            if not matching_rows:
                continue

            start_row = matching_rows[0]

            end_row = matching_rows[
                min(
                    len(labels),
                    len(matching_rows),
                ) - 1
            ]

            if chart_type == "pie":

                chart = PieChart()

                chart.height = 8

                chart.width = 15

                chart.varyColors = True

                chart.dataLabels = DataLabelList()

                chart.dataLabels.showPercent = True

                chart.dataLabels.showLeaderLines = True

                chart.title = title

                data = Reference(
                    chart_data_sheet,
                    min_col=5,
                    min_row=start_row,
                    max_row=end_row,
                )

                categories = Reference(
                    chart_data_sheet,
                    min_col=4,
                    min_row=start_row,
                    max_row=end_row,
                )

                chart.add_data(
                    data,
                    titles_from_data=False,
                )

                chart.set_categories(
                    categories
                )

            else:

                chart = BarChart()

                chart.type = "bar"

                chart.style = 10

                chart.height = 8

                chart.width = 18

                chart.title = title

                chart.y_axis.title = "Value"

                chart.x_axis.title = "Category"

                chart.legend = None

                data = Reference(
                    chart_data_sheet,
                    min_col=5,
                    min_row=start_row,
                    max_row=end_row,
                )

                categories = Reference(
                    chart_data_sheet,
                    min_col=4,
                    min_row=start_row,
                    max_row=end_row,
                )

                chart.add_data(
                    data,
                    titles_from_data=False,
                )

                chart.set_categories(
                    categories
                )

                chart.height = 8

                chart.width = 18

            # Place charts in a genuine two-column layout.

            column = (
                1
                if chart_index % 2 == 0
                else 10
            )

            chart_row = (
                chart_start_row
                + (chart_index // 2) * 20
            )

            worksheet.add_chart(
                chart,
                f"{get_column_letter(column)}{chart_row}",
            )

            chart_index += 1

        if not charts:

            worksheet["A4"] = (
                "No validated chart data was available for this audit."
            )

            worksheet["A4"].font = Font(
                italic=True,
                color=COLORS["grey"],
            )

        elif chart_index == 0:

            worksheet["A4"] = (
                "Chart data was supplied, but no visual charts "
                "could be generated. Review the Chart Data sheet."
            )

            worksheet["A4"].font = Font(
                italic=True,
                color=COLORS["orange_text"],
            )

        chart_register_widths = {
            "A": 28,
            "B": 38,
            "C": 16,
            "D": 22,
            "E": 18,
            "F": 55,
            "G": 55,
        }

        for column, width in chart_register_widths.items():

            worksheet.column_dimensions[
                column
            ].width = width

        worksheet.column_dimensions[
            "J"
        ].width = 24

    # --------------------------------------------------------
    # SUMMARY WORKBOOK: GENERIC DATA SHEETS
    # --------------------------------------------------------

    def _write_records_sheet(
        self,
        workbook,
        *,
        sheet_name: str,
        records: Any,
    ) -> None:

        rows = normalize_records(
            records
        )

        if not rows:
            return

        columns = []

        seen = set()

        for record in rows:

            for key in record:

                name = str(key)

                if name not in seen:

                    columns.append(
                        name
                    )

                    seen.add(
                        name
                    )

        if not columns:
            return

        used = {
            sheet.title.casefold()
            for sheet in workbook.worksheets
        }

        title = safe_sheet_name(
            sheet_name,
            used,
        )

        worksheet = workbook.create_sheet(
            title
        )

        worksheet.append(
            columns
        )

        for record in rows:

            values = []

            for column in columns:

                value = record.get(
                    column
                )

                if isinstance(value, (dict, list, tuple, set)):

                    value = json.dumps(
                        value,
                        ensure_ascii=False,
                        default=json_default,
                    )

                values.append(
                    clean_excel_text(value)
                )

            worksheet.append(
                values
            )

        self._format_worksheet(
            worksheet,
            table_index=1000 + len(
                workbook.worksheets
            ),
        )

    # --------------------------------------------------------
    # SUMMARY WORKBOOK: DATA DICTIONARY
    # --------------------------------------------------------

    def _write_summary_dictionary(
        self,
        workbook,
        datasets: Mapping[str, Any],
    ) -> None:

        if not self.config.include_data_dictionary:
            return

        used = {
            sheet.title.casefold()
            for sheet in workbook.worksheets
        }

        title = safe_sheet_name(
            "Data Dictionary",
            used,
        )

        worksheet = workbook.create_sheet(
            title
        )

        worksheet.append([
            "Dataset",
            "Field",
            "Description",
            "Example Value",
        ])

        for dataset_name, records in datasets.items():

            normalized = normalize_records(
                records
            )

            if not normalized:
                continue

            descriptions = self._field_descriptions.get(
                str(dataset_name),
                {},
            )

            columns = []

            seen = set()

            for record in normalized:

                for key in record:

                    if key not in seen:

                        columns.append(
                            key
                        )

                        seen.add(
                            key
                        )

            for column in columns:

                example = None

                for record in normalized:

                    if record.get(column) is not None:

                        example = record.get(
                            column
                        )

                        break

                if isinstance(
                    example,
                    (dict, list, tuple),
                ):

                    example = json.dumps(
                        example,
                        ensure_ascii=False,
                        default=json_default,
                    )

                worksheet.append([
                    clean_excel_text(
                        str(dataset_name)
                    ),
                    clean_excel_text(
                        str(column)
                    ),
                    clean_excel_text(
                        str(
                            descriptions.get(
                                column,
                                "",
                            )
                        )
                    ),
                    clean_excel_text(
                        str(example)
                        if example is not None
                        else ""
                    ),
                ])

        self._format_worksheet(
            worksheet,
            table_index=1500,
        )

    # --------------------------------------------------------
    # SUMMARY WORKBOOK: GUIDE
    # --------------------------------------------------------

    def _write_guide_sheet(
        self,
        workbook,
    ) -> None:

        if not self.config.include_guide_sheet:
            return

        used = {
            sheet.title.casefold()
            for sheet in workbook.worksheets
        }

        title = safe_sheet_name(
            "Guide",
            used,
        )

        worksheet = workbook.create_sheet(
            title
        )

        rows = [
            (
                "SEO AUDITOR - REPORT GUIDE",
                "Description",
            ),
            (
                "Overview",
                "Audit KPIs, crawl details and important summary metrics.",
            ),
            (
                "Charts",
                "Visual representation of available chart data.",
            ),
            (
                "Chart Data",
                "Underlying values used to generate charts.",
            ),
            (
                "Confirmed Issues",
                "Evidence-backed, actionable SEO issues requiring attention.",
            ),
            (
                "Analysis Records",
                "Informational observations, unverified results and analysis outputs that are not confirmed issues.",
            ),
            (
                "Recommendations",
                "Recommendations supplied by the analysis/reporting pipeline.",
            ),
            (
                "Diagnostics",
                "Crawl failures, blocked operations, extraction warnings and data-quality events.",
            ),
            (
                "Data Dictionary",
                "Available dataset fields and example values.",
            ),
            (
                "Observed Data",
                "Directly collected values from HTTP, HTML or browser observations.",
            ),
            (
                "Normalized Data",
                "Values standardized for comparison and reporting.",
            ),
            (
                "Derived Data",
                "Values calculated from supplied observations.",
            ),
            (
                "Unavailable",
                "A value was not supplied or could not be established.",
            ),
            (
                "Blocked",
                "The relevant operation could not proceed due to access or policy restrictions.",
            ),
            (
                "Partial",
                "Only part of the relevant extraction or operation succeeded.",
            ),
            (
                "Companion Artifacts",
                "Long values may be stored outside Excel by F048.",
            ),
        ]

        for row in rows:
            worksheet.append([
                clean_excel_text(row[0]),
                clean_excel_text(row[1]),
            ])

        worksheet.column_dimensions[
            "A"
        ].width = 28

        worksheet.column_dimensions[
            "B"
        ].width = 100

        self._format_worksheet(
            worksheet,
            table_index=1600,
        )

    # --------------------------------------------------------
    # SUMMARY WORKBOOK
    # --------------------------------------------------------

    def create_summary_workbook(
        self,
        *,
        datasets: Mapping[str, Any],
        chart_data: Mapping[str, Any],
        recommendations: Any = None,
    ) -> str:
        """Create the dedicated 06_Audit_Summary.xlsx workbook."""

        output_path = (
            self.output_directory
            / "06_Audit_Summary.xlsx"
        )

        if (
            output_path.exists()
            and not self.config.overwrite_existing
        ):

            raise FileExistsError(
                f"Summary workbook already exists: {output_path}"
            )

        workbook = Workbook()

        self._field_descriptions = (
            self.field_descriptions
        )

        self._write_overview_sheet(
            workbook,
            chart_data,
        )

        chart_data_sheet = self._write_chart_data_sheet(
            workbook,
            chart_data,
        )

        if self.config.create_charts:

            self._write_charts_sheet(
                workbook,
                chart_data,
                chart_data_sheet,
            )

        # Separate confirmed SEO issues from other analysis records.

        issue_records = None

        recommendation_records = recommendations

        diagnostics_records = None

        for name, records in datasets.items():

            key = normalize_key(
                name
            )

            if key in {
                "findings",
                "issues",
                "seo_findings",
                "audit_findings",
            }:

                issue_records = records

            elif key in {
                "recommendations",
                "actions",
                "suggestions",
            } and recommendation_records is None:

                recommendation_records = records

            elif key in {
                "diagnostics",
                "errors",
                "crawl_diagnostics",
            }:

                diagnostics_records = records

        if issue_records is not None:

            from reporting.charts import (
                is_actionable_finding,
            )

            normalized_issue_records = normalize_records(
                issue_records
            )

            confirmed_issue_records = []

            analysis_records = []

            for record in normalized_issue_records:

                if is_actionable_finding(record):

                    confirmed_issue_records.append(
                        record
                    )

                else:

                    analysis_records.append(
                        record
                    )

            if confirmed_issue_records:

                self._write_records_sheet(
                    workbook,
                    sheet_name="Confirmed Issues",
                    records=confirmed_issue_records,
                )

            if analysis_records:

                self._write_records_sheet(
                    workbook,
                    sheet_name="Analysis Records",
                    records=analysis_records,
                )

        if recommendation_records is not None:

            self._write_records_sheet(
                workbook,
                sheet_name="Recommendations",
                records=recommendation_records,
            )

        if diagnostics_records is not None:

            self._write_records_sheet(
                workbook,
                sheet_name="Diagnostics",
                records=diagnostics_records,
            )

        self._write_summary_dictionary(
            workbook,
            datasets,
        )

        self._write_guide_sheet(
            workbook
        )

        workbook.properties.creator = (
            "SEO Auditor"
        )

        workbook.properties.title = (
            "SEO Audit Summary"
        )

        workbook.properties.subject = (
            "SEO crawl, analysis and reporting summary"
        )

        workbook.properties.description = (
            "Generated by SEO Auditor F050."
        )

        workbook.properties.created = (
            datetime.now(timezone.utc)
        )

        try:

            atomic_save_workbook(
                workbook,
                output_path,
            )

        finally:

            workbook.close()

        result = {
            "path": str(output_path),
            "size_bytes": output_path.stat().st_size,
            "status": "created",
            "generated_at": utc_now(),
        }

        self.formatted_workbooks.append(
            result
        )

        return str(
            output_path
        )

    # --------------------------------------------------------
    # CHART DATA GENERATION
    # --------------------------------------------------------

    def _prepare_chart_data(
        self,
        datasets: Mapping[str, Any],
        supplied_chart_data: Mapping[str, Any] | None,
    ) -> dict[str, Any]:

        if supplied_chart_data is not None:

            return dict(
                supplied_chart_data
            )

        try:

            from reporting.charts import (
                prepare_chart_data,
            )

            return prepare_chart_data(
                datasets,
                metadata=self.metadata,
            )

        except Exception as exc:

            self._warn(
                "chart_preparation_failed",
                "F049 chart data could not be prepared. The summary workbook will still be generated.",
                error=str(exc),
            )

            return {
                "summary": {},
                "charts": [],
                "limitations": [
                    "Chart data could not be prepared."
                ],
            }

    # --------------------------------------------------------
    # F048 WRITER INTEGRATION
    # --------------------------------------------------------

    def _write_raw_workbooks(
        self,
        datasets: Mapping[str, Any],
    ) -> list[Path]:
        """Invoke F048 and return the resulting workbook paths."""

        try:

            from storage.excel_writer import (
                ExcelDatasetWriter,
            )

        except ImportError as exc:

            raise ImportError(
                "F048 could not be imported. "
                "Ensure storage/excel_writer.py exists "
                "and exposes ExcelDatasetWriter."
            ) from exc

        writer = ExcelDatasetWriter(
            self.output_directory,
            config=self.writer_config,
            metadata=self.metadata,
            field_descriptions=self.field_descriptions,
        )

        result = writer.write_workbooks(
            datasets=datasets
        )

        if hasattr(result, "to_dict"):

            result_data = result.to_dict()

        elif isinstance(result, Mapping):

            result_data = dict(result)

        else:

            raise TypeError(
                "F048 returned an unsupported export result."
            )

        self._writer_result = result_data

        paths = []

        for workbook_info in result_data.get(
            "workbooks",
            [],
        ):

            if not isinstance(workbook_info, Mapping):
                continue

            raw_path = workbook_info.get(
                "workbook_path"
            )

            if not raw_path:
                continue

            path = Path(
                raw_path
            ).expanduser()

            if path.exists():

                paths.append(
                    path
                )

            else:

                self._warn(
                    "writer_output_missing",
                    "F048 reported a workbook that does not exist.",
                    workbook_path=str(path),
                )

        return paths

    # --------------------------------------------------------
    # MANIFEST UPDATE
    # --------------------------------------------------------

    def _update_manifest(
        self,
    ) -> None:

        manifest_path = (
            self.output_directory
            / "excel_export_manifest.json"
        )

        if not manifest_path.exists():
            return

        try:

            with manifest_path.open(
                "r",
                encoding="utf-8",
            ) as handle:

                manifest = json.load(
                    handle
                )

            for item in manifest.get(
                "workbooks",
                [],
            ):

                if not isinstance(item, dict):
                    continue

                path = item.get(
                    "workbook_path"
                )

                if path and Path(path).exists():

                    item["file_size_bytes"] = Path(
                        path
                    ).stat().st_size

                    item["formatted"] = True

                    item["formatted_at"] = utc_now()

            manifest["report_formatting"] = {
                "module": MODULE_NAME,
                "module_id": MODULE_ID,
                "status": "completed",
                "formatted_at": utc_now(),
                "formatted_workbooks": [
                    item
                    for item in self.formatted_workbooks
                ],
                "warnings": list(
                    self.warnings
                ),
            }

            temporary = manifest_path.with_suffix(
                ".tmp"
            )

            with temporary.open(
                "w",
                encoding="utf-8",
            ) as handle:

                json.dump(
                    manifest,
                    handle,
                    ensure_ascii=False,
                    indent=2,
                    default=json_default,
                )

            temporary.replace(
                manifest_path
            )

        except Exception as exc:

            self._warn(
                "manifest_update_failed",
                "The export manifest could not be updated after formatting.",
                error=str(exc),
            )

    # --------------------------------------------------------
    # MAIN GENERATION API
    # --------------------------------------------------------

    def generate(
        self,
        *,
        datasets: Mapping[str, Any],
        chart_data: Mapping[str, Any] | None = None,
        recommendations: Any = None,
    ) -> dict[str, Any]:
        """
        Generate, format and summarize all Excel reports.

        Parameters:
            datasets:
                Mapping of dataset names to records.

            chart_data:
                Optional prepared F049 chart data.

            recommendations:
                Optional recommendation records.

        Returns:
            A JSON-compatible report generation result.

        F048 writes the raw workbooks.
        F050 formats those workbooks.
        F050 creates the dedicated audit summary.
        """

        if not isinstance(datasets, Mapping):

            raise TypeError(
                "datasets must be a mapping."
            )

        self.warnings.clear()

        self.formatted_workbooks.clear()

        self._writer_result = {}

        self.output_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        LOGGER.info(
            "Starting formatted Excel report generation."
        )

        raw_paths = self._write_raw_workbooks(
            datasets
        )

        formatted_paths = []

        for path in raw_paths:

            try:

                result = self.format_workbook(
                    path
                )

                formatted_paths.append(
                    result
                )

            except Exception as exc:

                self._warn(
                    "workbook_formatting_failed",
                    "A workbook was generated but could not be formatted.",
                    workbook_path=str(path),
                    error=str(exc),
                )

        prepared_chart_data = self._prepare_chart_data(
            datasets,
            chart_data,
        )

        summary_path = None

        if self.config.create_summary_workbook:

            try:

                summary_path = self.create_summary_workbook(
                    datasets=datasets,
                    chart_data=prepared_chart_data,
                    recommendations=recommendations,
                )

            except Exception as exc:

                self._warn(
                    "summary_workbook_failed",
                    "The dedicated audit summary workbook could not be created.",
                    error=str(exc),
                )

                raise

        self._update_manifest()

        all_paths = [
            item["path"]
            for item in self.formatted_workbooks
        ]

        return {
            "schema_version": SCHEMA_VERSION,
            "module": MODULE_NAME,
            "module_id": MODULE_ID,
            "status": (
                "completed_with_warnings"
                if self.warnings
                else "completed"
            ),
            "generated_at": utc_now(),
            "target_site": self.metadata.get(
                "target_site"
            ),
            "output_directory": str(
                self.output_directory
            ),
            "raw_workbook_count": len(
                raw_paths
            ),
            "formatted_workbook_count": len(
                formatted_paths
            ),
            "total_workbook_count": len(
                all_paths
            ),
            "summary_workbook": summary_path,
            "workbooks": list(
                self.formatted_workbooks
            ),
            "writer_result": self._writer_result,
            "chart_count": len(
                prepared_chart_data.get(
                    "charts",
                    [],
                )
            ),
            "metric_count": len(
                prepared_chart_data.get(
                    "metrics",
                    [],
                )
            ),
            "warnings": list(
                self.warnings
            ),
        }


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def generate_excel_report(
    datasets: Mapping[str, Any],
    output_directory: str | Path,
    *,
    chart_data: Mapping[str, Any] | None = None,
    recommendations: Any = None,
    metadata: Mapping[str, Any] | None = None,
    config: ExcelReportConfig | Mapping[str, Any] | None = None,
    writer_config: Mapping[str, Any] | None = None,
    field_descriptions: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Generate formatted Excel reports from normalized datasets."""

    generator = ExcelReportGenerator(
        output_directory,
        config=config,
        writer_config=writer_config,
        metadata=metadata,
        field_descriptions=field_descriptions,
    )

    return generator.generate(
        datasets=datasets,
        chart_data=chart_data,
        recommendations=recommendations,
    )


def format_existing_workbook(
    workbook_path: str | Path,
    *,
    config: ExcelReportConfig | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Format an existing .xlsx workbook without generating new datasets."""

    generator = ExcelReportGenerator(
        Path(workbook_path).parent,
        config=config,
    )

    return generator.format_workbook(
        workbook_path
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "MODULE_ID",
    "MODULE_NAME",
    "SCHEMA_VERSION",
    "COLORS",
    "SEVERITY_STYLES",
    "STATUS_STYLES",
    "ExcelReportConfig",
    "ExcelReportGenerator",
    "generate_excel_report",
    "format_existing_workbook",
]
