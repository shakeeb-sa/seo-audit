
"""
SEO Auditor - Excel Dataset Writer.

File: storage/excel_writer.py
Module: F048

Responsibilities:
- Export normalized datasets into organized Excel workbooks.
- Support the six planned SEO audit workbook groups.
- Write multiple datasets as separate worksheets.
- Partition oversized datasets across workbook parts.
- Respect Excel worksheet row and column limits.
- Externalize cell values exceeding Excel's text limit.
- Preserve overflow data in companion JSON artifacts.
- Protect against Excel formula injection.
- Handle invalid Excel XML characters.
- Create workbook guide and data dictionary worksheets.
- Generate an export manifest and diagnostics.
- Use openpyxl write-only mode for lower workbook memory usage.

Architecture:
- This module does not crawl websites.
- This module does not extract page information.
- This module does not calculate SEO findings.
- Advanced report styling belongs to reporting/excel_report.py.
- Shared datasets are supplied by storage/data_manager.py.

Excel limits:
- Maximum worksheet rows: 1,048,576.
- Maximum worksheet columns: 16,384.
- Maximum cell text: 32,767 characters.
- Maximum worksheet name: 31 characters.

Python requirement:
- Python 3.10+
- openpyxl

No separate test suite is created.
"""

from __future__ import annotations

import base64
import json
import logging
import math
import os
import re
import tempfile
import uuid

from collections import Counter
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlsplit

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils import get_column_letter


LOGGER = logging.getLogger(__name__)


# ============================================================
# EXCEL LIMITS
# ============================================================

EXCEL_MAX_ROWS = 1_048_576

EXCEL_MAX_COLUMNS = 16_384

EXCEL_MAX_CELL_LENGTH = 32_767

EXCEL_MAX_SHEET_NAME_LENGTH = 31

# One row is reserved for worksheet headers.
EXCEL_MAX_DATA_ROWS = EXCEL_MAX_ROWS - 1

DEFAULT_MAX_DATA_ROWS_PER_SHEET = EXCEL_MAX_DATA_ROWS

DEFAULT_MAX_SHEETS_PER_WORKBOOK = 200

DEFAULT_MAX_COLUMN_WIDTH = 60

DEFAULT_MIN_COLUMN_WIDTH = 12

DEFAULT_HEADER_COLUMN_WIDTH = 24

DEFAULT_WORKBOOK_GROUPS = {
    "01_Pages": [
        "Pages",
        "Titles",
        "Metadata",
        "Headings",
        "Content",
    ],
    "02_Links": [
        "Internal Links",
        "External Links",
        "Inbound Links",
        "Links",
    ],
    "03_Resources": [
        "Images",
        "CSS",
        "JavaScript",
        "Fonts",
        "Media",
        "Other Resources",
        "Resources",
        "Page Resource Relationships",
        "PageResources",
    ],
    "04_Technical": [
        "Indexability",
        "Canonicals",
        "Robots",
        "Hreflang",
        "Pagination",
        "Redirects",
        "Technical",
    ],
    "05_Advanced": [
        "Structured Data",
        "Forms",
        "Accessibility",
        "Performance",
        "Security",
        "Diagnostics",
        "Findings",
    ],
    "06_Audit_Summary": [
        "Overview",
        "Issues",
        "Recommendations",
        "Crawl Statistics",
        "Summary",
    ],
}

FORMULA_PREFIXES = (
    "=",
    "+",
    "-",
    "@",
    "\t",
    "\r",
)

INVALID_XML_CHARACTERS = re.compile(
    r"[\x00-\x08\x0B\x0C\x0E-\x1F]"
)

URL_COLUMN_HINTS = (
    "url",
    "href",
    "link",
    "uri",
)


# ============================================================
# RESULT MODELS
# ============================================================

@dataclass(slots=True)
class ExportWarning:
    """One workbook export warning."""

    code: str

    message: str

    dataset: str | None = None

    workbook: str | None = None

    sheet: str | None = None

    row_number: int | None = None

    column: str | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DatasetExportStats:
    """Export statistics for one dataset."""

    dataset_name: str

    source_rows: int = 0

    exported_rows: int = 0

    worksheet_count: int = 0

    workbook_parts: int = 0

    externalized_cells: int = 0

    sanitized_cells: int = 0

    formula_protected_cells: int = 0

    exported_columns: int = 0

    externalized_columns: int = 0

    status: str = "pending"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class WorkbookExportStats:
    """Export statistics for one workbook."""

    workbook_name: str

    workbook_path: str

    workbook_part: int

    sheets: list[str] = field(
        default_factory=list
    )

    row_count: int = 0

    file_size_bytes: int = 0

    status: str = "pending"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ExcelExportResult:
    """Complete Excel export result."""

    status: str

    output_directory: str

    workbook_count: int

    dataset_count: int

    total_source_rows: int

    total_exported_rows: int

    total_externalized_cells: int

    total_sanitized_cells: int

    workbooks: list[dict[str, Any]]

    datasets: list[dict[str, Any]]

    warnings: list[dict[str, Any]]

    manifest_path: str | None

    companion_directory: str | None

    generated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return a UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_name(
    value: Any,
) -> str:

    result = str(
        value or ""
    ).strip()

    result = re.sub(
        r"\s+",
        " ",
        result,
    )

    return result


def safe_filename(
    value: str,
) -> str:
    """Create a safe Windows-compatible filename."""

    result = re.sub(
        r'[<>:"/\\|?*\x00-\x1f]',
        "_",
        value,
    )

    result = result.strip(
        " ._"
    )

    return result or "dataset"


def safe_sheet_name(
    value: str,
    used_names: set[str],
) -> str:
    """Return a unique Excel-compatible sheet name."""

    name = re.sub(
        r"[\[\]:*?/\\]",
        "_",
        normalize_name(value),
    )

    name = name.strip(
        "'"
    )

    if not name:
        name = "Dataset"

    name = name[:EXCEL_MAX_SHEET_NAME_LENGTH]

    candidate = name

    counter = 2

    while candidate.casefold() in used_names:

        suffix = f"_{counter}"

        candidate = (
            name[
                :EXCEL_MAX_SHEET_NAME_LENGTH - len(suffix)
            ]
            + suffix
        )

        counter += 1

    used_names.add(
        candidate.casefold()
    )

    return candidate


def is_url_value(
    column_name: str,
    value: Any,
) -> bool:
    """Check whether a value can be represented as a URL hyperlink."""

    if not isinstance(value, str):
        return False

    name = column_name.casefold()

    if not any(
        hint in name
        for hint in URL_COLUMN_HINTS
    ):
        return False

    try:

        parsed = urlsplit(
            value.strip()
        )

        if parsed.scheme.casefold() in {
            "http",
            "https",
            "mailto",
        }:

            if parsed.scheme.casefold() == "mailto":
                return True

            return bool(
                parsed.netloc
            )

    except (
        ValueError,
        TypeError,
    ):
        pass

    return False


def is_formula_candidate(
    value: Any,
) -> bool:
    """Detect strings that could be interpreted as formulas."""

    if not isinstance(value, str):
        return False

    stripped = value.lstrip()

    return bool(
        stripped
        and stripped.startswith(
            FORMULA_PREFIXES
        )
    )


def normalize_record(
    record: Any,
) -> dict[str, Any]:
    """
    Convert a record into a dictionary.

    Supported:
    - Dictionaries and mapping objects.
    - Dataclasses.
    - Objects exposing to_dict().
    - Objects exposing model_dump().
    - Named tuples.
    - Ordinary objects with __dict__.
    - Scalar values.
    """

    if isinstance(record, Mapping):

        return {
            str(key): value
            for key, value in record.items()
        }

    if is_dataclass(record) and not isinstance(
        record,
        type,
    ):

        return {
            str(key): value
            for key, value in asdict(record).items()
        }

    for method_name in (
        "to_dict",
        "model_dump",
    ):

        method = getattr(
            record,
            method_name,
            None,
        )

        if callable(method):

            try:

                result = method()

                if isinstance(result, Mapping):

                    return {
                        str(key): value
                        for key, value in result.items()
                    }

            except Exception:

                LOGGER.debug(
                    "Could not use %s for record normalization.",
                    method_name,
                    exc_info=True,
                )

    if hasattr(record, "_asdict"):

        try:

            return dict(
                record._asdict()
            )

        except Exception:
            pass

    if hasattr(record, "__dict__"):

        try:

            return {
                str(key): value
                for key, value in vars(record).items()
                if not key.startswith("_")
            }

        except Exception:
            pass

    return {
        "value": record
    }


def normalize_dataset(
    records: Any,
) -> list[dict[str, Any]]:
    """Normalize a dataset into exportable records."""

    if records is None:
        return []

    # Optional pandas DataFrame support without
    # making pandas a direct requirement of this module.

    if (
        hasattr(records, "to_dict")
        and callable(records.to_dict)
        and hasattr(records, "columns")
    ):

        try:

            return [
                normalize_record(item)
                for item in records.to_dict(
                    orient="records"
                )
            ]

        except Exception:
            pass

    if isinstance(records, Mapping):

        # A single record is treated as one row.

        return [
            normalize_record(records)
        ]

    if isinstance(records, (str, bytes, bytearray)):
        return [
            normalize_record(records)
        ]

    if isinstance(records, Iterable):

        return [
            normalize_record(item)
            for item in records
        ]

    return [
        normalize_record(records)
    ]


def json_default(
    value: Any,
) -> Any:
    """Convert unsupported values for companion JSON artifacts."""

    if isinstance(
        value,
        (datetime, date, time),
    ):

        return value.isoformat()

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, bytes):

        return {
            "__type__": "bytes",
            "encoding": "base64",
            "value": base64.b64encode(
                value
            ).decode("ascii"),
        }

    if isinstance(value, set):

        return list(value)

    if isinstance(value, (list, tuple)):
        return list(value)

    if isinstance(value, Mapping):

        return {
            str(key): item
            for key, item in value.items()
        }

    if hasattr(value, "to_dict"):

        try:
            return value.to_dict()

        except Exception:
            pass

    if is_dataclass(value):

        return asdict(value)

    return str(value)


def json_safe(
    value: Any,
) -> Any:
    """Round-trip a value through JSON-compatible conversion."""

    return json.loads(
        json.dumps(
            value,
            default=json_default,
            ensure_ascii=False,
        )
    )


def column_sort_key(
    value: str,
) -> tuple[int, str]:
    """Put common identifiers and URLs near the left."""

    preferred = {
        "id": 0,
        "page_id": 1,
        "resource_id": 2,
        "link_id": 3,
        "finding_id": 4,
        "url": 5,
        "requested_url": 6,
        "normalized_url": 7,
        "final_url": 8,
    }

    key = value.casefold()

    return (
        preferred.get(key, 100),
        key,
    )


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass(slots=True)
class ExcelWriterConfig:
    """Configuration for Excel dataset export."""

    max_rows_per_sheet: int = (
        DEFAULT_MAX_DATA_ROWS_PER_SHEET
    )

    max_sheets_per_workbook: int = (
        DEFAULT_MAX_SHEETS_PER_WORKBOOK
    )

    max_cell_length: int = (
        EXCEL_MAX_CELL_LENGTH
    )

    max_columns_per_sheet: int = (
        EXCEL_MAX_COLUMNS
    )

    include_guide_sheet: bool = True

    include_data_dictionary: bool = True

    include_manifest: bool = True

    create_companion_directory: bool = True

    enable_hyperlinks: bool = True

    protect_formulas: bool = True

    externalize_long_cells: bool = True

    externalize_overflow_columns: bool = True

    sanitize_invalid_xml: bool = True

    create_empty_dataset_sheets: bool = True

    overwrite_existing: bool = True

    include_export_metadata: bool = True

    default_workbook_groups: bool = True

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, Any] | None,
    ) -> "ExcelWriterConfig":

        if not value:
            return cls()

        from dataclasses import fields

        allowed = {
            item.name
            for item in fields(cls)
        }

        cleaned = {
            key: item
            for key, item in value.items()
            if key in allowed
        }

        return cls(
            **cleaned
        )

    def __post_init__(self) -> None:

        if not 1 <= self.max_rows_per_sheet <= EXCEL_MAX_DATA_ROWS:

            raise ValueError(
                "max_rows_per_sheet must be between 1 and 1,048,575."
            )

        minimum_required_sheets = (
            int(self.include_guide_sheet)
            + int(self.include_data_dictionary)
            + 1
        )

        if self.max_sheets_per_workbook < minimum_required_sheets:

            raise ValueError(
                "max_sheets_per_workbook must allow at least "
                f"{minimum_required_sheets} sheets for the "
                "enabled guide, data dictionary and one dataset."
            )

        if not 1 <= self.max_cell_length <= EXCEL_MAX_CELL_LENGTH:

            raise ValueError(
                "max_cell_length must be between 1 and 32,767."
            )

        if not 1 <= self.max_columns_per_sheet <= EXCEL_MAX_COLUMNS:

            raise ValueError(
                "max_columns_per_sheet must be between 1 and 16,384."
            )

        if (
            not self.create_companion_directory
            and (
                self.externalize_long_cells
                or self.externalize_overflow_columns
            )
        ):

            raise ValueError(
                "Companion directory cannot be disabled while "
                "long-cell or overflow-column externalization is enabled. "
                "Enable create_companion_directory or disable both "
                "externalization options."
            )


# ============================================================
# EXCEL WRITER
# ============================================================

class ExcelDatasetWriter:
    """
    Export structured SEO datasets to Excel.

    Example:

        writer = ExcelDatasetWriter(
            output_directory="output/excel"
        )

        result = writer.write_workbooks(
            datasets={
                "Pages": pages,
                "Metadata": metadata,
                "Internal Links": links,
                "Security": security_findings,
            }
        )

        print(result.to_dict())

    The writer does not crawl or analyze websites.
    """

    def __init__(
        self,
        output_directory: str | Path,
        *,
        config: ExcelWriterConfig | Mapping[str, Any] | None = None,
        workbook_groups: Mapping[str, Sequence[str]] | None = None,
        metadata: Mapping[str, Any] | None = None,
        field_descriptions: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:

        if isinstance(
            config,
            ExcelWriterConfig,
        ):

            self.config = config

        else:

            self.config = ExcelWriterConfig.from_mapping(
                config
            )

        self.output_directory = Path(
            output_directory
        ).expanduser()

        self.metadata = dict(
            metadata or {}
        )

        self.field_descriptions = dict(
            field_descriptions or {}
        )

        if workbook_groups is not None:

            self.workbook_groups = {
                str(name): list(datasets)
                for name, datasets in workbook_groups.items()
            }

        elif self.config.default_workbook_groups:

            self.workbook_groups = {
                name: list(datasets)
                for name, datasets in DEFAULT_WORKBOOK_GROUPS.items()
            }

        else:

            self.workbook_groups = {}

        self.warnings: list[
            ExportWarning
        ] = []

        self.workbook_stats: list[
            WorkbookExportStats
        ] = []

        self.dataset_stats: list[
            DatasetExportStats
        ] = []

        self._companion_directory: Path | None = None

        self._externalized_counter = 0

        self._companion_artifacts: list[
            dict[str, Any]
        ] = []

        self._warning_counts = Counter()

    # --------------------------------------------------------
    # WARNING MANAGEMENT
    # --------------------------------------------------------

    def _warn(
        self,
        code: str,
        message: str,
        *,
        dataset: str | None = None,
        workbook: str | None = None,
        sheet: str | None = None,
        row_number: int | None = None,
        column: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:

        self._warning_counts[code] += 1

        warning = ExportWarning(
            code=code,
            message=message,
            dataset=dataset,
            workbook=workbook,
            sheet=sheet,
            row_number=row_number,
            column=column,
            details=dict(
                details or {}
            ),
        )

        self.warnings.append(
            warning
        )

        LOGGER.warning(
            "[Excel export] %s: %s",
            code,
            message,
        )

    # --------------------------------------------------------
    # DIRECTORY PREPARATION
    # --------------------------------------------------------

    def _prepare_directories(self) -> None:

        self.output_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        if self.config.create_companion_directory:

            self._companion_directory = (
                self.output_directory / "excel_companions"
            )

            self._companion_directory.mkdir(
                parents=True,
                exist_ok=True,
            )

    # --------------------------------------------------------
    # DATASET GROUPING
    # --------------------------------------------------------

    def _group_datasets(
        self,
        datasets: Mapping[str, Any],
    ) -> dict[str, dict[str, Any]]:
        """Assign supplied datasets to workbook groups."""

        grouped: dict[
            str,
            dict[str, Any]
        ] = {}

        assigned = set()

        lookup = {
            normalize_name(name).casefold(): name
            for name in datasets
        }

        for workbook_name, expected_names in self.workbook_groups.items():

            matched = {}

            for expected in expected_names:

                actual = lookup.get(
                    normalize_name(expected).casefold()
                )

                if actual is not None:

                    matched[actual] = datasets[actual]

                    assigned.add(actual)

            if matched:

                grouped[workbook_name] = matched

        remaining = {
            name: records
            for name, records in datasets.items()
            if name not in assigned
        }

        if remaining:

            grouped["07_Additional"] = remaining

        if not grouped and datasets:

            grouped["01_Audit_Data"] = dict(
                datasets
            )

        return grouped

    # --------------------------------------------------------
    # WORKBOOK SHEET-LIMIT PARTITIONING
    # --------------------------------------------------------

    def _split_workbook_groups(
        self,
        grouped: Mapping[str, Mapping[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        """
        Split workbook groups so that guide, dictionary and
        dataset worksheets never exceed the configured limit.
        """

        reserved_sheets = (
            int(self.config.include_guide_sheet)
            + int(self.config.include_data_dictionary)
        )

        dataset_capacity = (
            self.config.max_sheets_per_workbook
            - reserved_sheets
        )

        if dataset_capacity < 1:

            raise ValueError(
                "max_sheets_per_workbook must allow at least "
                "one dataset sheet in addition to enabled "
                "guide and data dictionary sheets."
            )

        split_groups = {}

        for workbook_name, datasets in grouped.items():

            items = list(
                datasets.items()
            )

            for offset in range(
                0,
                len(items),
                dataset_capacity,
            ):

                chunk_number = (
                    offset // dataset_capacity
                ) + 1

                if chunk_number == 1:

                    selected_name = workbook_name

                else:

                    selected_name = (
                        f"{workbook_name}_group_{chunk_number:03d}"
                    )

                while selected_name.casefold() in {
                    name.casefold()
                    for name in split_groups
                }:

                    selected_name += "_extra"

                split_groups[selected_name] = dict(
                    items[
                        offset:offset + dataset_capacity
                    ]
                )

        return split_groups

    # --------------------------------------------------------
    # COLUMN DISCOVERY
    # --------------------------------------------------------

    def _discover_columns(
        self,
        records: Sequence[Mapping[str, Any]],
    ) -> list[str]:

        columns = set()

        for record in records:

            columns.update(
                str(key)
                for key in record.keys()
            )

        return sorted(
            columns,
            key=column_sort_key,
        )

    # --------------------------------------------------------
    # COMPANION ARTIFACTS
    # --------------------------------------------------------

    def _externalize_value(
        self,
        value: Any,
        *,
        dataset: str,
        column: str,
        row_number: int,
    ) -> str:
        """Store a full value outside Excel and return its reference."""

        if self._companion_directory is None:

            raise RuntimeError(
                "Companion directory is required for externalized values."
            )

        self._externalized_counter += 1

        identifier = (
            f"{self._externalized_counter:09d}_"
            f"{uuid.uuid4().hex[:8]}"
        )

        artifact_name = (
            f"{safe_filename(dataset)}_"
            f"{identifier}.json"
        )

        artifact_path = (
            self._companion_directory
            / artifact_name
        )

        payload = {
            "dataset": dataset,
            "column": column,
            "source_row_number": row_number,
            "value": value,
            "created_at": utc_now(),
        }

        with artifact_path.open(
            "w",
            encoding="utf-8",
        ) as handle:

            json.dump(
                payload,
                handle,
                ensure_ascii=False,
                indent=2,
                default=json_default,
            )

        relative_path = str(
            Path("excel_companions")
            / artifact_name
        )

        self._companion_artifacts.append({
            "filename": artifact_name,
            "path": relative_path,
            "dataset": dataset,
            "column": column,
            "source_row_number": row_number,
            "size_bytes": artifact_path.stat().st_size,
        })

        return relative_path

    def _externalize_row_overflow(
        self,
        overflow: Mapping[str, Any],
        *,
        dataset: str,
        row_number: int,
    ) -> str:

        return self._externalize_value(
            dict(overflow),
            dataset=dataset,
            column="__overflow_columns__",
            row_number=row_number,
        )

    # --------------------------------------------------------
    # CELL CONVERSION
    # --------------------------------------------------------

    def _sanitize_string(
        self,
        value: str,
        *,
        dataset: str,
        workbook: str,
        sheet: str,
        row_number: int,
        column: str,
    ) -> str:

        if not self.config.sanitize_invalid_xml:
            return value

        cleaned = INVALID_XML_CHARACTERS.sub(
            "",
            value,
        )

        if cleaned != value:

            self._warn(
                "invalid_xml_characters_removed",
                "Unsupported XML control characters were removed from an Excel cell.",
                dataset=dataset,
                workbook=workbook,
                sheet=sheet,
                row_number=row_number,
                column=column,
            )

        return cleaned

    def _convert_cell(
        self,
        value: Any,
        *,
        dataset: str,
        workbook: str,
        sheet: str,
        row_number: int,
        column: str,
    ) -> tuple[Any, bool, bool, bool]:
        """
        Convert a value into an Excel-compatible value.

        Returns:
            converted value,
            was externalized,
            was sanitized,
            was formula protected.
        """

        externalized = False

        sanitized = False

        formula_protected = False

        if value is None:
            return None, False, False, False

        if isinstance(value, bool):
            return value, False, False, False

        if isinstance(value, int):
            return value, False, False, False

        if isinstance(value, float):

            if not math.isfinite(value):

                return str(value), False, False, False

            return value, False, False, False

        if isinstance(value, Decimal):

            return str(value), False, False, False

        if isinstance(
            value,
            (datetime, date, time),
        ):

            return value, False, False, False

        if isinstance(value, Path):

            value = str(value)

        if isinstance(value, bytes):

            if len(value) > self.config.max_cell_length:

                if not self.config.externalize_long_cells:

                    self._warn(
                        "binary_value_not_exported",
                        "Binary value exceeds the configured cell length. "
                        "Export was stopped to prevent silent data loss.",
                        dataset=dataset,
                        workbook=workbook,
                        sheet=sheet,
                        row_number=row_number,
                        column=column,
                    )

                    raise ValueError(
                        f"Binary value cannot be safely exported: "
                        f"{dataset}.{column}, row {row_number}. "
                        "Enable companion externalization to preserve it."
                    )

                value = {
                    "__type__": "bytes",
                    "encoding": "base64",
                    "value": base64.b64encode(
                        value
                    ).decode("ascii"),
                }

                externalized = True

            else:

                value = base64.b64encode(
                    value
                ).decode("ascii")

        if isinstance(
            value,
            (Mapping, list, tuple, set),
        ):

            value = json.dumps(
                value,
                ensure_ascii=False,
                default=json_default,
            )

        if not isinstance(value, str):

            value = str(value)

        original_value = value

        if len(value) > self.config.max_cell_length:

            if self.config.externalize_long_cells:

                reference = self._externalize_value(
                    original_value,
                    dataset=dataset,
                    column=column,
                    row_number=row_number,
                )

                value = (
                    "[FULL VALUE STORED EXTERNALLY] "
                    + reference
                )

                externalized = True

                self._warn(
                    "cell_value_externalized",
                    "A cell value exceeded the Excel text limit and was saved as a companion artifact.",
                    dataset=dataset,
                    workbook=workbook,
                    sheet=sheet,
                    row_number=row_number,
                    column=column,
                    details={
                        "original_length": len(original_value),
                        "maximum_length": self.config.max_cell_length,
                        "artifact": reference,
                    },
                )

            else:

                raise ValueError(
                    f"Cell value exceeds Excel text limit: "
                    f"{dataset}.{column}, row {row_number}"
                )

        before_sanitize = value

        value = self._sanitize_string(
            value,
            dataset=dataset,
            workbook=workbook,
            sheet=sheet,
            row_number=row_number,
            column=column,
        )

        sanitized = (
            value != before_sanitize
        )

        if is_formula_candidate(value):

            if self.config.protect_formulas:

                value = "'" + value

                formula_protected = True

                self._warn(
                    "formula_injection_protected",
                    "A formula-like text value was stored as literal text.",
                    dataset=dataset,
                    workbook=workbook,
                    sheet=sheet,
                    row_number=row_number,
                    column=column,
                )

        return (
            value,
            externalized,
            sanitized,
            formula_protected,
        )

    # --------------------------------------------------------
    # WORKSHEET CELLS
    # --------------------------------------------------------


    def _make_cell(
        self,
        worksheet,
        value: Any,
        *,
        dataset: str,
        workbook: str,
        sheet: str,
        row_number: int,
        column: str,
        dataset_stats: DatasetExportStats,
    ):
        """
        Create an Excel cell and correctly record conversion
        statistics for externalized, sanitized and protected values.
        """

        (
            converted,
            externalized,
            sanitized,
            formula_protected,
        ) = self._convert_cell(
            value,
            dataset=dataset,
            workbook=workbook,
            sheet=sheet,
            row_number=row_number,
            column=column,
        )

        if externalized:
            dataset_stats.externalized_cells += 1

        if sanitized:
            dataset_stats.sanitized_cells += 1

        if formula_protected:
            dataset_stats.formula_protected_cells += 1

        cell = WriteOnlyCell(
            worksheet,
            value=converted,
        )

        if (
            self.config.enable_hyperlinks
            and is_url_value(
                column,
                value,
            )
        ):

            if isinstance(converted, str):

                if not converted.startswith("'"):

                    cell.hyperlink = converted

        return cell


    # --------------------------------------------------------
    # SHEET WIDTHS
    # --------------------------------------------------------

    def _set_column_widths(
        self,
        worksheet,
        columns: Sequence[str],
    ) -> None:

        for index, name in enumerate(columns, start=1):

            letter = get_column_letter(
                index
            )

            width = min(
                max(
                    len(str(name)) + 3,
                    DEFAULT_MIN_COLUMN_WIDTH,
                ),
                DEFAULT_MAX_COLUMN_WIDTH,
            )

            worksheet.column_dimensions[
                letter
            ].width = width

    # --------------------------------------------------------
    # GUIDE SHEET
    # --------------------------------------------------------

    def _write_guide(
        self,
        workbook,
        *,
        workbook_name: str,
        datasets: Mapping[str, Sequence[Mapping[str, Any]]],
        part_number: int,
    ) -> str:

        used_names = set()

        sheet_name = safe_sheet_name(
            "Guide",
            used_names,
        )

        worksheet = workbook.create_sheet(
            title=sheet_name
        )

        worksheet.append([
            "SEO AUDITOR - EXCEL EXPORT GUIDE",
        ])

        worksheet.append([
            "Workbook",
            workbook_name,
        ])

        worksheet.append([
            "Workbook Part",
            part_number,
        ])

        worksheet.append([
            "Generated At (UTC)",
            utc_now(),
        ])

        worksheet.append([
            "Target Site",
            self.metadata.get(
                "target_site",
                "",
            ),
        ])

        worksheet.append([
            "Crawl Timestamp",
            self.metadata.get(
                "crawl_timestamp_utc",
                "",
            ),
        ])

        worksheet.append([
            "Export Format",
            "XLSX",
        ])

        worksheet.append([
            "Excel Worksheet Row Limit",
            EXCEL_MAX_ROWS,
        ])

        worksheet.append([
            "Excel Cell Text Limit",
            EXCEL_MAX_CELL_LENGTH,
        ])

        worksheet.append([
            "Companion Artifact Directory",
            (
                "excel_companions"
                if self._companion_directory
                else "Not enabled"
            ),
        ])

        worksheet.append([])

        worksheet.append([
            "Dataset",
            "Source Rows",
            "Export Rows in This Part",
        ])

        for name, records in datasets.items():

            start = (
                (part_number - 1)
                * self.config.max_rows_per_sheet
            )

            count = max(
                0,
                min(
                    len(records) - start,
                    self.config.max_rows_per_sheet,
                ),
            )

            worksheet.append([
                name,
                len(records),
                count,
            ])

        worksheet.append([])

        worksheet.append([
            "Data Quality and Export Notes",
        ])

        notes = [
            "Observed, normalized and derived values should remain distinguishable.",
            "Empty cells do not necessarily mean that an extraction was attempted.",
            "Unavailable, blocked and failed observations must be interpreted using their status fields.",
            "Long values may be stored in companion JSON files.",
            "Companion artifact references are relative to the export directory.",
            "Formula-like untrusted text is protected and stored as literal text.",
            "Oversized datasets are divided into workbook parts.",
            "This workbook is an export, not a replacement for the crawl's internal dataset manager.",
        ]

        for note in notes:
            worksheet.append([
                note,
            ])

        self._set_column_widths(
            worksheet,
            [
                "Dataset / Field",
                "Value",
                "Details",
            ],
        )

        return sheet_name

    # --------------------------------------------------------
    # DATA DICTIONARY
    # --------------------------------------------------------

    def _write_data_dictionary(
        self,
        workbook,
        datasets: Mapping[str, Sequence[Mapping[str, Any]]],
        *,
        workbook_name: str,
    ) -> str:

        used_names = {
            "guide"
        }

        sheet_name = safe_sheet_name(
            "Data Dictionary",
            used_names,
        )

        worksheet = workbook.create_sheet(
            title=sheet_name
        )

        headers = [
            "Dataset",
            "Dataset Name",
            "Field",
            "Description",
            "Data Type",
        ]

        worksheet.append(
            headers
        )

        for dataset_name, records in datasets.items():

            columns = self._discover_columns(
                records
            )

            descriptions = self.field_descriptions.get(
                dataset_name,
                {},
            )

            for column in columns:

                value_type = "Unknown"

                for record in records:

                    value = record.get(
                        column
                    )

                    if value is not None:

                        value_type = type(
                            value
                        ).__name__

                        break

                description = descriptions.get(
                    column
                )

                if not description:

                    description = (
                        f"No field description supplied for "
                        f"'{column}'. Refer to the dataset schema."
                    )

                worksheet.append([
                    dataset_name,
                    column,
                    description,
                    value_type,
                ])

        self._set_column_widths(
            worksheet,
            headers,
        )

        return sheet_name

    # --------------------------------------------------------
    # DATASET SHEET
    # --------------------------------------------------------

    def _write_dataset_sheet(
        self,
        workbook,
        *,
        dataset_name: str,
        records: Sequence[Mapping[str, Any]],
        workbook_name: str,
        part_number: int,
        used_names: set[str],
        dataset_stats: DatasetExportStats,
    ) -> str:
        """Write one partition of a dataset."""

        start = (
            (part_number - 1)
            * self.config.max_rows_per_sheet
        )

        end = min(
            start + self.config.max_rows_per_sheet,
            len(records),
        )

        chunk = records[
            start:end
        ]

        if not chunk and not self.config.create_empty_dataset_sheets:
            return ""

        if part_number == 1:

            base_name = dataset_name

        else:

            base_name = (
                f"{dataset_name}_{part_number:03d}"
            )

        sheet_name = safe_sheet_name(
            base_name,
            used_names,
        )

        worksheet = workbook.create_sheet(
            title=sheet_name
        )

        all_columns = self._discover_columns(
            records
        )

        max_columns = self.config.max_columns_per_sheet

        columns = all_columns[
            :max_columns
        ]

        overflow_columns = all_columns[
            max_columns:
        ]

        dataset_stats.exported_columns = max(
            dataset_stats.exported_columns,
            len(columns),
        )

        dataset_stats.externalized_columns = max(
            dataset_stats.externalized_columns,
            len(overflow_columns),
        )

        if overflow_columns:

            if not self.config.externalize_overflow_columns:

                raise ValueError(
                    f"Dataset {dataset_name!r} exceeds Excel's column limit."
                )

            self._warn(
                "dataset_columns_externalized",
                "Dataset columns beyond the Excel column limit are preserved in companion artifacts.",
                dataset=dataset_name,
                workbook=workbook_name,
                sheet=sheet_name,
                details={
                    "total_columns": len(all_columns),
                    "exported_columns": len(columns),
                    "externalized_columns": len(overflow_columns),
                },
            )

            columns = columns[:-1] + [
                "__additional_columns_artifact__"
            ]

        worksheet.append(
            columns
        )

        self._set_column_widths(
            worksheet,
            columns,
        )

        worksheet.freeze_panes = "A2"

        for local_index, record in enumerate(
            chunk,
            start=1,
        ):

            source_row_number = (
                start + local_index
            )

            row = []

            overflow = {
                column: record.get(column)
                for column in overflow_columns
            }

            for column in columns:

                if column == "__additional_columns_artifact__":

                    if overflow:

                        reference = self._externalize_row_overflow(
                            overflow,
                            dataset=dataset_name,
                            row_number=source_row_number,
                        )

                        row.append(
                            f"[ADDITIONAL COLUMNS STORED EXTERNALLY] {reference}"
                        )

                    else:

                        row.append(None)

                    continue

                value = record.get(
                    column
                )

                row.append(
                    self._make_cell(
                        worksheet,
                        value,
                        dataset=dataset_name,
                        workbook=workbook_name,
                        sheet=sheet_name,
                        row_number=source_row_number,
                        column=column,
                        dataset_stats=dataset_stats,
                    )
                )

            worksheet.append(
                row
            )

            dataset_stats.exported_rows += 1

        if columns:

            last_column = get_column_letter(
                len(columns)
            )

            worksheet.auto_filter.ref = (
                f"A1:{last_column}{len(chunk) + 1}"
            )

        dataset_stats.worksheet_count += 1

        return sheet_name

    # --------------------------------------------------------
    # WORKBOOK WRITING
    # --------------------------------------------------------

    def _build_workbook(
        self,
        *,
        workbook_name: str,
        datasets: Mapping[str, Sequence[Mapping[str, Any]]],
        part_number: int,
    ) -> WorkbookExportStats:

        filename = safe_filename(
            workbook_name
        )

        if part_number > 1:

            filename += (
                f"_part_{part_number:03d}"
            )

        filename += ".xlsx"

        output_path = (
            self.output_directory
            / filename
        )

        if (
            output_path.exists()
            and not self.config.overwrite_existing
        ):

            raise FileExistsError(
                f"Workbook already exists: {output_path}"
            )

        workbook = Workbook(
            write_only=True
        )

        workbook.properties.creator = (
            "SEO Auditor"
        )

        workbook.properties.title = (
            f"{workbook_name} - SEO Audit Export"
        )

        workbook.properties.subject = (
            "SEO audit structured dataset export"
        )

        workbook.properties.description = (
            "Generated by SEO Auditor F048."
        )

        stats = WorkbookExportStats(
            workbook_name=workbook_name,
            workbook_path=str(output_path),
            workbook_part=part_number,
        )

        try:

            used_names = set()

            if self.config.include_guide_sheet:

                guide = self._write_guide(
                    workbook,
                    workbook_name=workbook_name,
                    datasets=datasets,
                    part_number=part_number,
                )

                stats.sheets.append(
                    guide
                )

                used_names.add(
                    guide.casefold()
                )

            if self.config.include_data_dictionary:

                dictionary = self._write_data_dictionary(
                    workbook,
                    datasets,
                    workbook_name=workbook_name,
                )

                stats.sheets.append(
                    dictionary
                )

                used_names.add(
                    dictionary.casefold()
                )

            for dataset_name, records in datasets.items():

                dataset_stat = next(
                    (
                        item
                        for item in self.dataset_stats
                        if item.dataset_name == dataset_name
                    ),
                    None,
                )

                if dataset_stat is None:

                    dataset_stat = DatasetExportStats(
                        dataset_name=dataset_name,
                        source_rows=len(records),
                    )

                    self.dataset_stats.append(
                        dataset_stat
                    )

                sheet_name = self._write_dataset_sheet(
                    workbook,
                    dataset_name=dataset_name,
                    records=records,
                    workbook_name=workbook_name,
                    part_number=part_number,
                    used_names=used_names,
                    dataset_stats=dataset_stat,
                )

                if sheet_name:

                    stats.sheets.append(
                        sheet_name
                    )

                    start = (
                        (part_number - 1)
                        * self.config.max_rows_per_sheet
                    )

                    stats.row_count += max(
                        0,
                        min(
                            len(records) - start,
                            self.config.max_rows_per_sheet,
                        ),
                    )

            workbook.save(
                output_path
            )

            stats.file_size_bytes = (
                output_path.stat().st_size
            )

            stats.status = "completed"

            LOGGER.info(
                "Excel workbook created: %s",
                output_path,
            )

        except Exception:

            stats.status = "failed"

            try:

                if output_path.exists():
                    output_path.unlink()

            except OSError:
                LOGGER.exception(
                    "Could not remove incomplete workbook: %s",
                    output_path,
                )

            raise

        finally:

            workbook.close()

        return stats

    # --------------------------------------------------------
    # MANIFEST
    # --------------------------------------------------------

    def _write_manifest(
        self,
        *,
        status: str,
        total_rows: int,
        exported_rows: int,
    ) -> str | None:

        if not self.config.include_manifest:
            return None

        manifest_path = (
            self.output_directory
            / "excel_export_manifest.json"
        )

        manifest = {
            "schema_version": "1.0",
            "application": "SEO Auditor",
            "module": "storage.excel_writer",
            "file_id": "F048",
            "status": status,
            "generated_at": utc_now(),
            "output_directory": str(
                self.output_directory
            ),
            "metadata": self.metadata,
            "excel_limits": {
                "max_rows": EXCEL_MAX_ROWS,
                "max_columns": EXCEL_MAX_COLUMNS,
                "max_cell_text_length": EXCEL_MAX_CELL_LENGTH,
                "max_sheet_name_length": EXCEL_MAX_SHEET_NAME_LENGTH,
            },
            "summary": {
                "workbook_count": len(
                    self.workbook_stats
                ),
                "dataset_count": len(
                    self.dataset_stats
                ),
                "total_source_rows": total_rows,
                "total_exported_rows": exported_rows,
                "externalized_cells": sum(
                    item.externalized_cells
                    for item in self.dataset_stats
                ),
                "sanitized_cells": sum(
                    item.sanitized_cells
                    for item in self.dataset_stats
                ),
                "warning_count": len(
                    self.warnings
                ),
                "warning_counts_by_code": dict(
                    self._warning_counts
                ),
            },
            "workbooks": [
                item.to_dict()
                for item in self.workbook_stats
            ],
            "datasets": [
                item.to_dict()
                for item in self.dataset_stats
            ],
            "warnings": [
                item.to_dict()
                for item in self.warnings
            ],
            "companion_directory": (
                str(
                    self._companion_directory
                )
                if self._companion_directory
                else None
            ),

            "companion_artifacts": list(
                self._companion_artifacts
            ),
        }

        with manifest_path.open(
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

        return str(
            manifest_path
        )

    # --------------------------------------------------------
    # MAIN EXPORT API
    # --------------------------------------------------------

    def write_workbooks(
        self,
        *,
        datasets: Mapping[str, Any],
    ) -> ExcelExportResult:
        """
        Write all supplied datasets to Excel workbooks.

        Parameters:
            datasets:
                Mapping of dataset names to iterable records.

        Returns:
            ExcelExportResult

        Large datasets are divided into workbook parts.
        """

        self.warnings.clear()

        self.workbook_stats.clear()

        self.dataset_stats.clear()

        self._warning_counts.clear()

        self._externalized_counter = 0

        self._companion_artifacts.clear()

        if not isinstance(datasets, Mapping):

            raise TypeError(
                "datasets must be a mapping of names to records."
            )

        self._prepare_directories()

        normalized = {
            normalize_name(name): normalize_dataset(records)
            for name, records in datasets.items()
            if normalize_name(name)
        }

        if not normalized:

            self._warn(
                "no_datasets_supplied",
                "No datasets were supplied for Excel export.",
            )

            return ExcelExportResult(
                status="empty",
                output_directory=str(
                    self.output_directory
                ),
                workbook_count=0,
                dataset_count=0,
                total_source_rows=0,
                total_exported_rows=0,
                total_externalized_cells=0,
                total_sanitized_cells=0,
                workbooks=[],
                datasets=[],
                warnings=[
                    item.to_dict()
                    for item in self.warnings
                ],
                manifest_path=None,
                companion_directory=None,
                generated_at=utc_now(),
            )

        grouped = self._split_workbook_groups(
            self._group_datasets(
                normalized
            )
        )

        total_source_rows = sum(
            len(records)
            for records in normalized.values()
        )

        try:

            for workbook_name, workbook_datasets in grouped.items():

                max_parts = max(
                    1,
                    *[
                        math.ceil(
                            len(records)
                            / self.config.max_rows_per_sheet
                        )
                        for records in workbook_datasets.values()
                    ],
                )

                for part_number in range(
                    1,
                    max_parts + 1,
                ):

                    # One dataset partition per sheet in each
                    # workbook part. Additional datasets remain
                    # together where practical.

                    current_datasets = {}

                    for name, records in workbook_datasets.items():

                        start = (
                            (part_number - 1)
                            * self.config.max_rows_per_sheet
                        )

                        end = min(
                            start + self.config.max_rows_per_sheet,
                            len(records),
                        )

                        if (
                            start < len(records)
                            or (
                                not records
                                and part_number == 1
                            )
                        ):

                            current_datasets[name] = records

                    if not current_datasets:
                        continue

                    stats = self._build_workbook(
                        workbook_name=workbook_name,
                        datasets=current_datasets,
                        part_number=part_number,
                    )

                    self.workbook_stats.append(
                        stats
                    )

            for stat in self.dataset_stats:

                stat.workbook_parts = max(
                    1,
                    math.ceil(
                        stat.source_rows
                        / self.config.max_rows_per_sheet
                    ),
                )

                stat.status = "completed"

            total_exported_rows = sum(
                item.exported_rows
                for item in self.dataset_stats
            )

            export_status = (
                "completed_with_warnings"
                if self.warnings
                else "completed"
            )

            manifest_path = self._write_manifest(
                status=export_status,
                total_rows=total_source_rows,
                exported_rows=total_exported_rows,
            )

            return ExcelExportResult(
                status=export_status,
                output_directory=str(
                    self.output_directory
                ),
                workbook_count=len(
                    self.workbook_stats
                ),
                dataset_count=len(
                    self.dataset_stats
                ),
                total_source_rows=total_source_rows,
                total_exported_rows=total_exported_rows,
                total_externalized_cells=sum(
                    item.externalized_cells
                    for item in self.dataset_stats
                ),
                total_sanitized_cells=sum(
                    item.sanitized_cells
                    for item in self.dataset_stats
                ),
                workbooks=[
                    item.to_dict()
                    for item in self.workbook_stats
                ],
                datasets=[
                    item.to_dict()
                    for item in self.dataset_stats
                ],
                warnings=[
                    item.to_dict()
                    for item in self.warnings
                ],
                manifest_path=manifest_path,
                companion_directory=(
                    str(
                        self._companion_directory
                    )
                    if self._companion_directory
                    else None
                ),
                generated_at=utc_now(),
            )

        except Exception:

            LOGGER.exception(
                "Excel export failed."
            )

            try:

                self._write_manifest(
                    status="failed",
                    total_rows=total_source_rows,
                    exported_rows=sum(
                        item.exported_rows
                        for item in self.dataset_stats
                    ),
                )

            except Exception:

                LOGGER.exception(
                    "Could not write failure manifest."
                )

            raise

    # --------------------------------------------------------
    # SINGLE DATASET API
    # --------------------------------------------------------

    def write_dataset(
        self,
        dataset_name: str,
        records: Any,
        *,
        workbook_name: str | None = None,
    ) -> ExcelExportResult:
        """Write one dataset to the requested workbook."""

        name = normalize_name(
            dataset_name
        )

        if not name:

            raise ValueError(
                "dataset_name cannot be empty."
            )

        selected_workbook = (
            normalize_name(workbook_name)
            if workbook_name
            else safe_filename(name)
        )

        if not selected_workbook:

            raise ValueError(
                "workbook_name cannot be empty."
            )

        original_groups = self.workbook_groups

        try:

            self.workbook_groups = {
                selected_workbook: [
                    name
                ]
            }

            return self.write_workbooks(
                datasets={
                    name: records
                },
            )

        finally:

            self.workbook_groups = original_groups

    # --------------------------------------------------------
    # CONVENIENCE
    # --------------------------------------------------------

    def get_warnings(self) -> list[dict[str, Any]]:
        """Return all export warnings."""

        return [
            item.to_dict()
            for item in self.warnings
        ]

    def get_statistics(self) -> dict[str, Any]:
        """Return current export statistics."""

        return {
            "workbooks": [
                item.to_dict()
                for item in self.workbook_stats
            ],
            "datasets": [
                item.to_dict()
                for item in self.dataset_stats
            ],
            "warning_count": len(
                self.warnings
            ),
            "warning_counts": dict(
                self._warning_counts
            ),
        }


# ============================================================
# PUBLIC CONVENIENCE FUNCTIONS
# ============================================================

def write_excel_workbooks(
    datasets: Mapping[str, Any],
    output_directory: str | Path,
    *,
    config: ExcelWriterConfig | Mapping[str, Any] | None = None,
    workbook_groups: Mapping[str, Sequence[str]] | None = None,
    metadata: Mapping[str, Any] | None = None,
    field_descriptions: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """
    Convenience function for exporting multiple datasets.

    Example:

        result = write_excel_workbooks(
            datasets={
                "Pages": pages,
                "Metadata": metadata_rows,
                "Internal Links": internal_links,
                "Security": security_findings,
            },
            output_directory="output/excel",
        )
    """

    writer = ExcelDatasetWriter(
        output_directory,
        config=config,
        workbook_groups=workbook_groups,
        metadata=metadata,
        field_descriptions=field_descriptions,
    )

    return writer.write_workbooks(
        datasets=datasets
    ).to_dict()


def write_excel_dataset(
    dataset_name: str,
    records: Any,
    output_directory: str | Path,
    *,
    config: ExcelWriterConfig | Mapping[str, Any] | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Convenience function for exporting one dataset."""

    writer = ExcelDatasetWriter(
        output_directory,
        config=config,
        metadata=metadata,
        workbook_groups={},
    )

    return writer.write_workbooks(
        datasets={
            dataset_name: records
        }
    ).to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "EXCEL_MAX_ROWS",
    "EXCEL_MAX_COLUMNS",
    "EXCEL_MAX_CELL_LENGTH",
    "EXCEL_MAX_DATA_ROWS",
    "DEFAULT_WORKBOOK_GROUPS",
    "ExportWarning",
    "DatasetExportStats",
    "WorkbookExportStats",
    "ExcelExportResult",
    "ExcelWriterConfig",
    "ExcelDatasetWriter",
    "normalize_record",
    "normalize_dataset",
    "safe_filename",
    "safe_sheet_name",
    "write_excel_workbooks",
    "write_excel_dataset",
]
