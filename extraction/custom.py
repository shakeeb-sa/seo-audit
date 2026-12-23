
"""
SEO Auditor - Configurable Custom Extraction.

File: extraction/custom.py
Module: F037

Responsibilities:
- CSS selector extraction.
- XPath extraction.
- Regular expression extraction.
- HTML attribute extraction.
- Text and HTML extraction.
- Multiple matching elements.
- XPath namespace support.
- Regex capture groups.
- Configurable extraction rules.
- Rule validation and diagnostics.
- Source and rendered HTML support.
- Stable extraction record IDs.
- Per-field extraction status and errors.
- Preserve duplicate occurrences.
- Report missing elements and invalid rules.

Security:
- Never execute JavaScript.
- Never execute user-provided Python.
- Never submit forms or trigger page actions.
- Treat crawled HTML as untrusted input.
- Regex rules are configuration, not executable code.

Dependencies:
- beautifulsoup4
- lxml
- Python standard library
"""

from __future__ import annotations

import hashlib
import json
import logging
import re

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping, Sequence

from bs4 import BeautifulSoup, Tag


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

SUPPORTED_METHODS = {
    "css",
    "xpath",
    "regex",
}

SUPPORTED_EXTRACTION_TYPES = {
    "text",
    "html",
    "outer_html",
    "attribute",
}

SUPPORTED_REGEX_SOURCES = {
    "html",
    "text",
}

SUPPORTED_REGEX_FLAGS = {
    "IGNORECASE": re.IGNORECASE,
    "MULTILINE": re.MULTILINE,
    "DOTALL": re.DOTALL,
    "ASCII": re.ASCII,
    "VERBOSE": re.VERBOSE,
    "UNICODE": re.UNICODE,
}

DEFAULT_REGEX_INPUT_LIMIT = 5_000_000

MAX_RULES = 10000

MAX_DIAGNOSTICS = 200000

MAX_RULE_NAME_LENGTH = 500

MAX_ATTRIBUTE_LENGTH = 1000000

MAX_SERIALIZED_VALUE_LENGTH = 5000000


# ============================================================
# ENUMERATIONS
# ============================================================

class ExtractionMethod(str, Enum):
    CSS = "css"
    XPATH = "xpath"
    REGEX = "regex"


class ExtractionStatus(str, Enum):
    SUCCESS = "success"
    NO_MATCH = "no_match"
    EMPTY = "empty"
    PARTIAL = "partial"
    ERROR = "error"
    SKIPPED = "skipped"


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_text(
    value: Any,
) -> str:
    """Normalize whitespace without removing meaningful content."""

    if value is None:
        return ""

    return " ".join(
        str(value).replace(
            "\u00a0",
            " ",
        ).split()
    )


def sha256_text(
    value: str,
) -> str:

    return hashlib.sha256(
        value.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


def stable_id(
    prefix: str,
    *parts: Any,
) -> str:
    """Generate deterministic identifiers."""

    raw = "|".join(
        str(part)
        for part in parts
    )

    return (
        f"{prefix}_"
        + sha256_text(raw)[:24]
    )


def extract_html(
    value: Any,
) -> str | None:
    """Accept strings, bytes and common response objects."""

    if value is None:
        return None

    if isinstance(value, str):
        return value

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    if isinstance(value, Mapping):

        for key in (
            "html",
            "rendered_html",
            "body",
            "content",
            "text",
        ):

            candidate = value.get(key)

            if isinstance(candidate, str):
                return candidate

            if isinstance(candidate, bytes):

                return candidate.decode(
                    "utf-8",
                    errors="replace",
                )

    for name in (
        "rendered_html",
        "html",
        "body",
        "content",
        "text",
    ):

        try:

            candidate = getattr(
                value,
                name,
            )

        except (
            AttributeError,
            TypeError,
        ):

            continue

        if isinstance(candidate, str):
            return candidate

        if isinstance(candidate, bytes):

            return candidate.decode(
                "utf-8",
                errors="replace",
            )

    return None


def safe_dom_path(
    element: Tag,
) -> str:
    """Generate a readable DOM path."""

    parts = []

    current: Any = element

    while isinstance(current, Tag):

        name = current.name or "unknown"

        element_id = current.get(
            "id"
        )

        if element_id:

            parts.append(
                f"{name}#{element_id}"
            )

            break

        parent = current.parent

        if isinstance(parent, Tag):

            siblings = [
                child
                for child in parent.find_all(
                    name,
                    recursive=False,
                )
                if isinstance(child, Tag)
            ]

            if len(siblings) > 1:

                try:

                    position = (
                        siblings.index(current)
                        + 1
                    )

                except ValueError:

                    position = 1

                name += (
                    f":nth-of-type({position})"
                )

        parts.append(name)

        current = parent

    return " > ".join(
        reversed(parts)
    )


def json_safe(
    value: Any,
) -> Any:
    """Convert extraction values into JSON-compatible values."""

    if value is None:
        return None

    if isinstance(value, (
        str,
        int,
        float,
        bool,
    )):
        return value

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    if isinstance(value, Mapping):

        return {
            str(key): json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):

        return [
            json_safe(item)
            for item in value
        ]

    return str(value)


def serialize_value(
    value: Any,
) -> str | None:
    """Produce a readable representation of an extracted value."""

    if value is None:
        return None

    if isinstance(value, str):
        return value

    try:

        return json.dumps(
            json_safe(value),
            ensure_ascii=False,
            default=str,
        )

    except (
        TypeError,
        ValueError,
    ):

        return str(value)


# ============================================================
# EXTRACTION RULE
# ============================================================

@dataclass(slots=True)
class CustomExtractionRule:
    """
    One configurable extraction rule.

    method:
        css, xpath or regex

    selector:
        CSS selector, XPath expression or regex pattern.

    extraction_type:
        text, html, outer_html or attribute.

    attribute:
        Attribute name when extraction_type is attribute.

    regex_source:
        html or text. Used by regex extraction.

    regex_group:
        Capture group number or name.

    regex_flags:
        List of supported regular expression flags.

    multiple:
        Extract all matching occurrences when True.

    required:
        Report a diagnostic if no value is found.

    enabled:
        Allows a rule to be temporarily disabled.
    """

    rule_id: str

    field_name: str

    method: str

    selector: str

    extraction_type: str = "text"

    attribute: str | None = None

    regex_source: str = "text"

    regex_group: int | str | None = None

    regex_flags: list[str] = field(
        default_factory=list
    )

    namespaces: dict[str, str] = field(
        default_factory=dict
    )

    multiple: bool = True

    required: bool = False

    enabled: bool = True

    description: str | None = None

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
    ) -> "CustomExtractionRule":
        """Create a rule from a dictionary."""

        if not isinstance(data, Mapping):

            raise TypeError(
                "Rule must be a mapping."
            )

        return cls(
            rule_id=str(
                data.get("rule_id", "")
            ),
            field_name=str(
                data.get("field_name", "")
            ),
            method=str(
                data.get("method", "")
            ),
            selector=str(
                data.get("selector", "")
            ),
            extraction_type=str(
                data.get(
                    "extraction_type",
                    "text",
                )
            ),
            attribute=data.get(
                "attribute"
            ),
            regex_source=str(
                data.get(
                    "regex_source",
                    "text",
                )
            ),
            regex_group=data.get(
                "regex_group"
            ),
            regex_flags=list(
                data.get(
                    "regex_flags",
                    [],
                ) or []
            ),
            namespaces=dict(
                data.get(
                    "namespaces",
                    {},
                ) or {}
            ),
            multiple=bool(
                data.get(
                    "multiple",
                    True,
                )
            ),
            required=bool(
                data.get(
                    "required",
                    False,
                )
            ),
            enabled=bool(
                data.get(
                    "enabled",
                    True,
                )
            ),
            description=data.get(
                "description"
            ),
            metadata=dict(
                data.get(
                    "metadata",
                    {},
                ) or {}
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# DATA RECORDS
# ============================================================

@dataclass(slots=True)
class CustomExtractionRecord:
    """One extracted custom field occurrence."""

    record_id: str

    rule_id: str

    field_name: str

    page_id: str | None

    page_url: str

    occurrence_index: int

    value: Any

    value_text: str | None

    method: str

    selector: str

    extraction_type: str

    attribute: str | None

    source: str

    status: str

    matched_total: int

    dom_path: str | None

    error: str | None

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CustomExtractionDiagnostic:
    """One custom extraction warning or error."""

    diagnostic_id: str

    page_id: str | None

    page_url: str

    rule_id: str | None

    field_name: str | None

    category: str

    severity: str

    message: str

    method: str | None

    selector: str | None

    source: str

    extraction_timestamp: str

    details: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CustomExtractionResult:
    """Complete custom extraction result for one page."""

    page_id: str | None

    page_url: str

    extracted_at: str

    source: str

    records: list[CustomExtractionRecord] = field(
        default_factory=list
    )

    diagnostics: list[CustomExtractionDiagnostic] = field(
        default_factory=list
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# DIAGNOSTICS
# ============================================================

def create_diagnostic(
    *,
    page_id: str | None,
    page_url: str,
    source: str,
    category: str,
    severity: str,
    message: str,
    index: int,
    rule: CustomExtractionRule | None = None,
    details: dict[str, Any] | None = None,
) -> CustomExtractionDiagnostic:

    rule_id = (
        rule.rule_id
        if rule
        else None
    )

    field_name = (
        rule.field_name
        if rule
        else None
    )

    method = (
        rule.method
        if rule
        else None
    )

    selector = (
        rule.selector
        if rule
        else None
    )

    return CustomExtractionDiagnostic(
        diagnostic_id=stable_id(
            "custom_diagnostic",
            page_url,
            source,
            category,
            rule_id,
            index,
            message,
        ),
        page_id=page_id,
        page_url=page_url,
        rule_id=rule_id,
        field_name=field_name,
        category=category,
        severity=severity,
        message=message,
        method=method,
        selector=selector,
        source=source,
        extraction_timestamp=utc_now(),
        details=details or {},
    )


# ============================================================
# RULE VALIDATION
# ============================================================

def validate_rule(
    rule: CustomExtractionRule,
) -> list[str]:
    """Validate a custom extraction rule before execution."""

    errors = []

    if not rule.rule_id.strip():

        errors.append(
            "rule_id is required."
        )

    if not rule.field_name.strip():

        errors.append(
            "field_name is required."
        )

    if not rule.method.strip():

        errors.append(
            "method is required."
        )

    if not rule.selector.strip():

        errors.append(
            "selector or pattern is required."
        )

    if rule.method not in SUPPORTED_METHODS:

        errors.append(
            f"Unsupported method: {rule.method}"
        )

    if (
        rule.extraction_type
        not in SUPPORTED_EXTRACTION_TYPES
    ):

        errors.append(
            "Unsupported extraction_type: "
            + rule.extraction_type
        )

    if (
        rule.extraction_type == "attribute"
        and not rule.attribute
    ):

        errors.append(
            "attribute is required for attribute extraction."
        )

    if (
        rule.method == "regex"
        and rule.regex_source
        not in SUPPORTED_REGEX_SOURCES
    ):

        errors.append(
            "regex_source must be html or text."
        )

    if (
        rule.method == "regex"
        and rule.extraction_type != "text"
    ):

        errors.append(
            "Regex extraction uses extraction_type='text'. "
            "Select the desired source using regex_source."
        )

    if (
        rule.method != "xpath"
        and rule.namespaces
    ):

        errors.append(
            "XPath namespaces can only be used with XPath rules."
        )

    if (
        rule.method != "regex"
        and rule.regex_flags
    ):

        errors.append(
            "Regex flags can only be used with regex rules."
        )

    if (
        rule.method != "regex"
        and rule.regex_group is not None
    ):

        errors.append(
            "regex_group can only be used with regex rules."
        )

    if (
        rule.method == "regex"
        and rule.regex_group is not None
        and (
            not isinstance(
                rule.regex_group,
                (int, str),
            )
            or isinstance(
                rule.regex_group,
                bool,
            )
        )
    ):

        errors.append(
            "regex_group must be an integer, string or None."
        )

    if (
        rule.method == "regex"
        and len(rule.selector) > 10000
    ):

        errors.append(
            "Regex pattern exceeds the maximum length of 10000 characters."
        )

    if len(rule.field_name) > MAX_RULE_NAME_LENGTH:

        errors.append(
            "field_name is too long."
        )

    if len(rule.rule_id) > MAX_RULE_NAME_LENGTH:

        errors.append(
            "rule_id is too long."
        )

    for flag in rule.regex_flags:

        if flag not in SUPPORTED_REGEX_FLAGS:

            errors.append(
                f"Unsupported regex flag: {flag}"
            )

    for prefix, uri in rule.namespaces.items():

        if not isinstance(prefix, str) or not prefix:

            errors.append(
                "XPath namespace prefixes must be non-empty strings."
            )

        if not isinstance(uri, str) or not uri:

            errors.append(
                "XPath namespace URIs must be non-empty strings."
            )

    return errors


def compile_regex(
    rule: CustomExtractionRule,
) -> re.Pattern[str]:
    """Compile a regex using explicitly supported flags."""

    flags = 0

    for name in rule.regex_flags:

        flags |= SUPPORTED_REGEX_FLAGS[
            name
        ]

    return re.compile(
        rule.selector,
        flags,
    )


# ============================================================
# CSS EXTRACTION
# ============================================================

def select_css(
    soup: BeautifulSoup,
    selector: str,
) -> list[Tag]:
    """
    Execute a CSS selector.

    BeautifulSoup delegates CSS selection to SoupSieve.
    """

    results = soup.select(
        selector
    )

    return [
        item
        for item in results
        if isinstance(item, Tag)
    ]


# ============================================================
# XPATH EXTRACTION
# ============================================================

def select_xpath(
    html: str,
    expression: str,
    namespaces: Mapping[str, str] | None = None,
) -> list[Any]:
    """
    Execute an XPath expression using lxml.

    XPath is evaluated independently of CSS selectors.

    Supports:
    - Element nodes.
    - Attribute nodes.
    - Text nodes.
    - String results.
    - Numeric results.
    - Boolean results.
    - Namespaces.
    """

    try:

        from lxml import etree, html as lxml_html

    except ImportError as exc:

        raise RuntimeError(
            "XPath extraction requires lxml. "
            "Install it using: pip install lxml"
        ) from exc

    try:

        document = lxml_html.fromstring(
            html
        )

        return document.xpath(
            expression,
            namespaces=dict(
                namespaces or {}
            ),
        )

    except (
        etree.XPathError,
        etree.ParserError,
        ValueError,
        TypeError,
    ) as exc:

        raise ValueError(
            f"XPath execution failed: {exc}"
        ) from exc


# ============================================================
# HTML ELEMENT VALUE EXTRACTION
# ============================================================

def extract_element_value(
    element: Any,
    *,
    extraction_type: str,
    attribute: str | None,
) -> tuple[Any, str | None]:
    """
    Extract a value from a selected element.

    Returns:
        (value, DOM path)
    """

    if isinstance(element, Tag):

        dom_path = safe_dom_path(
            element
        )

        if extraction_type == "text":

            value = element.get_text(
                separator=" ",
                strip=True,
            )

            return (
                normalize_text(value),
                dom_path,
            )

        if extraction_type == "html":

            return (
                element.decode_contents(),
                dom_path,
            )

        if extraction_type == "outer_html":

            return (
                str(element),
                dom_path,
            )

        if extraction_type == "attribute":

            value = element.get(
                attribute
            )

            if isinstance(value, list):

                value = " ".join(
                    str(item)
                    for item in value
                )

            elif value is not None:

                value = str(value)

            return (
                value,
                dom_path,
            )

    # XPath can return scalar values or attributes.
    if isinstance(element, bytes):

        return (
            element.decode(
                "utf-8",
                errors="replace",
            ),
            None,
        )

    if isinstance(
        element,
        (str, int, float, bool),
    ):

        return (
            element,
            None,
        )

    # lxml elements.
    if hasattr(element, "tag"):

        try:

            from lxml import etree

            if extraction_type == "text":

                value = " ".join(
                    element.itertext()
                )

                return (
                    normalize_text(value),
                    None,
                )

            if extraction_type == "html":

                return (
                    "".join(
                        etree.tostring(
                            child,
                            encoding="unicode",
                            method="html",
                        )
                        for child in element
                    ),
                    None,
                )

            if extraction_type == "outer_html":

                return (
                    etree.tostring(
                        element,
                        encoding="unicode",
                        method="html",
                    ),
                    None,
                )

            if extraction_type == "attribute":

                value = element.get(
                    attribute
                )

                return (
                    value,
                    None,
                )

        except (
            TypeError,
            ValueError,
            AttributeError,
        ) as exc:

            raise ValueError(
                f"Could not extract XPath element value: {exc}"
            ) from exc

    return (
        json_safe(element),
        None,
    )


# ============================================================
# REGEX EXTRACTION
# ============================================================

def extract_regex_matches(
    rule: CustomExtractionRule,
    *,
    html: str,
    text: str,
    max_regex_input_chars: int | None,
) -> tuple[
    list[Any],
    bool,
    int,
]:
    """
    Extract regex matches.

    Returns:
        matches, input_was_truncated, input_length

    Regex capture groups:
        None -> full match
        0    -> full match
        1    -> first capture group
        "id" -> named capture group

    Standard-library regex execution has no built-in timeout.
    Therefore regex rules must be trusted configuration.
    """

    source_text = (
        html
        if rule.regex_source == "html"
        else text
    )

    original_length = len(
        source_text
    )

    truncated = False

    if (
        max_regex_input_chars is not None
        and max_regex_input_chars >= 0
        and len(source_text) > max_regex_input_chars
    ):

        source_text = source_text[
            :max_regex_input_chars
        ]

        truncated = True

    pattern = compile_regex(
        rule
    )

    matches = []

    for match in pattern.finditer(
        source_text
    ):

        if rule.regex_group is None:

            value = match.group(0)

        else:

            try:

                value = match.group(
                    rule.regex_group
                )

            except (
                IndexError,
                KeyError,
            ) as exc:

                raise ValueError(
                    "Requested regex capture group does not exist: "
                    + str(rule.regex_group)
                ) from exc

        if value is not None:

            matches.append(value)

        else:

            matches.append("")

        if not rule.multiple:
            break

    return (
        matches,
        truncated,
        original_length,
    )


# ============================================================
# RESULT RECORD CREATION
# ============================================================

def make_record(
    *,
    rule: CustomExtractionRule,
    page_id: str | None,
    page_url: str,
    source: str,
    occurrence_index: int,
    value: Any,
    status: ExtractionStatus,
    matched_total: int,
    dom_path: str | None = None,
    error: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> CustomExtractionRecord:

    value_text = serialize_value(
        value
    )

    record_id = stable_id(
        "custom_extraction",
        page_url,
        source,
        rule.rule_id,
        occurrence_index,
        value_text,
    )

    return CustomExtractionRecord(
        record_id=record_id,
        rule_id=rule.rule_id,
        field_name=rule.field_name,
        page_id=page_id,
        page_url=page_url,
        occurrence_index=occurrence_index,
        value=json_safe(value),
        value_text=value_text,
        method=rule.method,
        selector=rule.selector,
        extraction_type=rule.extraction_type,
        attribute=rule.attribute,
        source=source,
        status=status.value,
        matched_total=matched_total,
        dom_path=dom_path,
        error=error,
        extraction_timestamp=utc_now(),
        metadata=metadata or {},
    )


# ============================================================
# SUMMARY
# ============================================================

def build_summary(
    records: Sequence[CustomExtractionRecord],
    diagnostics: Sequence[CustomExtractionDiagnostic],
    rule_count: int,
) -> dict[str, Any]:

    from collections import Counter

    status_counts = Counter(
        record.status
        for record in records
    )

    method_counts = Counter(
        record.method
        for record in records
    )

    field_counts = Counter(
        record.field_name
        for record in records
    )

    diagnostic_counts = Counter(
        diagnostic.category
        for diagnostic in diagnostics
    )

    return {
        "configured_rule_count": rule_count,
        "record_count": len(records),
        "diagnostic_count": len(diagnostics),
        "successful_count": status_counts["success"],
        "no_match_count": status_counts["no_match"],
        "empty_count": status_counts["empty"],
        "partial_count": status_counts["partial"],
        "error_count": status_counts["error"],
        "skipped_count": status_counts["skipped"],
        "records_by_method": dict(
            method_counts
        ),
        "records_by_field": dict(
            field_counts
        ),
        "diagnostics_by_category": dict(
            diagnostic_counts
        ),
    }


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class CustomExtractor:
    """
    Configurable page-level extraction engine.

    Supports CSS, XPath and regex rules.

    Each rule is processed independently. A failure in one
    rule does not stop the remaining rules.

    No browser interaction or JavaScript execution occurs.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
        max_regex_input_chars: int | None = DEFAULT_REGEX_INPUT_LIMIT,
        max_rules: int = MAX_RULES,
        max_diagnostics: int = MAX_DIAGNOSTICS,
    ) -> None:

        if not isinstance(parser, str) or not parser.strip():

            raise ValueError(
                "parser must be a non-empty string."
            )

        if (
            max_regex_input_chars is not None
            and max_regex_input_chars < 0
        ):

            raise ValueError(
                "max_regex_input_chars cannot be negative."
            )

        if max_rules < 1:

            raise ValueError(
                "max_rules must be at least 1."
            )

        if max_diagnostics < 1:

            raise ValueError(
                "max_diagnostics must be at least 1."
            )

        self.parser = parser.strip()

        self.max_regex_input_chars = (
            max_regex_input_chars
        )

        self.max_rules = max_rules

        self.max_diagnostics = max_diagnostics

    # --------------------------------------------------------
    # RULE NORMALIZATION
    # --------------------------------------------------------

    def normalize_rules(
        self,
        rules: Sequence[
            CustomExtractionRule | Mapping[str, Any]
        ],
    ) -> tuple[
        list[CustomExtractionRule],
        list[str],
    ]:

        if isinstance(
            rules,
            (str, bytes, Mapping),
        ):

            raise TypeError(
                "rules must be a sequence of rule objects or dictionaries."
            )

        normalized = []

        errors = []

        for index, item in enumerate(
            rules,
            start=1,
        ):

            if index > self.max_rules:

                errors.append(
                    f"Rule limit reached at {self.max_rules}. "
                    "Remaining rules were not processed."
                )

                break

            try:

                if isinstance(
                    item,
                    CustomExtractionRule,
                ):

                    rule = item

                elif isinstance(
                    item,
                    Mapping,
                ):

                    rule = CustomExtractionRule.from_dict(
                        item
                    )

                else:

                    raise TypeError(
                        "Rule must be CustomExtractionRule or a dictionary."
                    )

                normalized.append(
                    rule
                )

            except (
                TypeError,
                ValueError,
                KeyError,
            ) as exc:

                errors.append(
                    f"Rule {index}: {exc}"
                )

        return (
            normalized,
            errors,
        )

    # --------------------------------------------------------
    # SELECTOR EXECUTION
    # --------------------------------------------------------

    def execute_selector(
        self,
        rule: CustomExtractionRule,
        *,
        soup: BeautifulSoup,
        html: str,
        text: str,
    ) -> tuple[
        list[tuple[Any, str | None]],
        dict[str, Any],
    ]:

        metadata = {}

        if rule.method == "css":

            elements = select_css(
                soup,
                rule.selector,
            )

            metadata["selector_engine"] = (
                "BeautifulSoup/SoupSieve"
            )

            values = []

            for element in elements:

                values.append(
                    extract_element_value(
                        element,
                        extraction_type=rule.extraction_type,
                        attribute=rule.attribute,
                    )
                )

            return (
                values,
                metadata,
            )

        if rule.method == "xpath":

            elements = select_xpath(
                html,
                rule.selector,
                namespaces=rule.namespaces,
            )

            metadata["selector_engine"] = "lxml"

            values = []

            for element in elements:

                values.append(
                    extract_element_value(
                        element,
                        extraction_type=rule.extraction_type,
                        attribute=rule.attribute,
                    )
                )

            return (
                values,
                metadata,
            )

        if rule.method == "regex":

            (
                matches,
                truncated,
                original_length,
            ) = extract_regex_matches(
                rule,
                html=html,
                text=text,
                max_regex_input_chars=self.max_regex_input_chars,
            )

            metadata.update({
                "regex_source": rule.regex_source,
                "regex_group": rule.regex_group,
                "regex_input_original_length": original_length,
                "regex_input_truncated": truncated,
                "regex_input_limit": self.max_regex_input_chars,
            })

            return (
                [
                    (match, None)
                    for match in matches
                ],
                metadata,
            )

        raise ValueError(
            f"Unsupported extraction method: {rule.method}"
        )

    # --------------------------------------------------------
    # PROCESS ONE RULE
    # --------------------------------------------------------

    def process_rule(
        self,
        rule: CustomExtractionRule,
        *,
        soup: BeautifulSoup,
        html: str,
        text: str,
        page_id: str | None,
        page_url: str,
        source: str,
        rule_index: int,
    ) -> tuple[
        list[CustomExtractionRecord],
        list[CustomExtractionDiagnostic],
    ]:

        records = []

        diagnostics = []

        validation_errors = validate_rule(
            rule
        )

        if validation_errors:

            message = "; ".join(
                validation_errors
            )

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="invalid_rule",
                    severity="error",
                    message=message,
                    index=rule_index,
                    rule=rule,
                    details={
                        "validation_errors": validation_errors,
                    },
                )
            )

            records.append(
                make_record(
                    rule=rule,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    occurrence_index=0,
                    value=None,
                    status=ExtractionStatus.ERROR,
                    matched_total=0,
                    error=message,
                )
            )

            return (
                records,
                diagnostics,
            )

        if not rule.enabled:

            records.append(
                make_record(
                    rule=rule,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    occurrence_index=0,
                    value=None,
                    status=ExtractionStatus.SKIPPED,
                    matched_total=0,
                    metadata={
                        "reason": "Rule is disabled.",
                    },
                )
            )

            return (
                records,
                diagnostics,
            )

        try:

            (
                extracted,
                metadata,
            ) = self.execute_selector(
                rule,
                soup=soup,
                html=html,
                text=text,
            )

        except Exception as exc:

            LOGGER.debug(
                "Custom extraction rule %s failed.",
                rule.rule_id,
                exc_info=True,
            )

            message = (
                f"{type(exc).__name__}: {exc}"
            )

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="rule_execution_error",
                    severity="error",
                    message=message,
                    index=rule_index,
                    rule=rule,
                )
            )

            records.append(
                make_record(
                    rule=rule,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    occurrence_index=0,
                    value=None,
                    status=ExtractionStatus.ERROR,
                    matched_total=0,
                    error=message,
                )
            )

            return (
                records,
                diagnostics,
            )

        matched_total = len(
            extracted
        )

        # ----------------------------------------------------
        # Regex input truncation
        # ----------------------------------------------------

        regex_truncated = bool(
            metadata.get(
                "regex_input_truncated",
                False,
            )
        )

        if regex_truncated:

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="regex_input_truncated",
                    severity="warning",
                    message=(
                        "Regex extraction input exceeded its configured "
                        "character limit. Results cover only the processed "
                        "portion of the input."
                    ),
                    index=rule_index,
                    rule=rule,
                    details={
                        "original_length": metadata.get(
                            "regex_input_original_length"
                        ),
                        "configured_limit": self.max_regex_input_chars,
                    },
                )
            )

        # ----------------------------------------------------
        # No matches
        # ----------------------------------------------------

        if not extracted:

            status = (
                ExtractionStatus.NO_MATCH
            )

            records.append(
                make_record(
                    rule=rule,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    occurrence_index=0,
                    value=None,
                    status=status,
                    matched_total=0,
                    metadata=metadata,
                )
            )

            if rule.required:

                diagnostics.append(
                    create_diagnostic(
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        category="required_field_missing",
                        severity="warning",
                        message=(
                            "Required custom extraction rule produced no matches."
                        ),
                        index=rule_index,
                        rule=rule,
                    )
                )

            return (
                records,
                diagnostics,
            )

        # ----------------------------------------------------
        # Multiple versus first match
        # ----------------------------------------------------

        selected = (
            extracted
            if rule.multiple
            else extracted[:1]
        )

        if not rule.multiple and matched_total > 1:

            metadata["additional_matches_not_exported"] = (
                matched_total - 1
            )

        for occurrence_index, (
            value,
            dom_path,
        ) in enumerate(
            selected,
            start=1,
        ):

            if value is None:

                status = (
                    ExtractionStatus.EMPTY
                )

            elif isinstance(value, str) and not value.strip():

                status = (
                    ExtractionStatus.EMPTY
                )

            else:

                status = (
                    ExtractionStatus.SUCCESS
                )

            if regex_truncated:

                status = (
                    ExtractionStatus.PARTIAL
                )

            records.append(
                make_record(
                    rule=rule,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    occurrence_index=occurrence_index,
                    value=value,
                    status=status,
                    matched_total=matched_total,
                    dom_path=dom_path,
                    metadata={
                        **metadata,
                        "multiple": rule.multiple,
                        "additional_matches_not_exported": (
                            matched_total - 1
                            if not rule.multiple
                            else 0
                        ),
                    },
                )
            )

        if (
            rule.required
            and all(
                record.status == ExtractionStatus.EMPTY.value
                for record in records
            )
        ):

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="required_field_empty",
                    severity="warning",
                    message=(
                        "Required custom extraction rule matched elements "
                        "but returned empty values."
                    ),
                    index=rule_index,
                    rule=rule,
                )
            )

        return (
            records,
            diagnostics,
        )

    # --------------------------------------------------------
    # MAIN EXTRACTION
    # --------------------------------------------------------

    def extract(
        self,
        *,
        page_url: str,
        rules: Sequence[
            CustomExtractionRule | Mapping[str, Any]
        ],
        html: str | bytes | None = None,
        response: Any = None,
        page_id: str | None = None,
        source: str = "source",
    ) -> CustomExtractionResult:
        """
        Execute custom extraction rules against one page.

        Parameters
        ----------
        page_url:
            Original page URL.

        rules:
            Sequence of CustomExtractionRule objects or dictionaries.

        html:
            Source or rendered HTML.

        response:
            Optional HTTP/browser response object.

        page_id:
            Optional stable page identifier.

        source:
            "source" or "rendered".

        Returns
        -------
        CustomExtractionResult
        """

        if (
            not isinstance(page_url, str)
            or not page_url.strip()
        ):

            raise ValueError(
                "page_url must be a non-empty string."
            )

        page_url = page_url.strip()

        source = source.strip().lower()

        if source not in {
            "source",
            "rendered",
        }:

            raise ValueError(
                "source must be 'source' or 'rendered'."
            )

        normalized_rules, rule_errors = (
            self.normalize_rules(
                rules
            )
        )

        diagnostics = []

        records = []

        for index, message in enumerate(
            rule_errors,
            start=1,
        ):

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="invalid_rule_definition",
                    severity="error",
                    message=message,
                    index=index,
                )
            )

        if html is None and response is not None:

            html = extract_html(
                response
            )

        html_value = extract_html(
            html
        )

        if html_value is None:

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="html_unavailable",
                    severity="warning",
                    message=(
                        "HTML was unavailable for custom extraction."
                    ),
                    index=1,
                )
            )

            summary = build_summary(
                records,
                diagnostics,
                len(normalized_rules),
            )

            return CustomExtractionResult(
                page_id=page_id,
                page_url=page_url,
                extracted_at=utc_now(),
                source=source,
                records=records,
                diagnostics=diagnostics,
                summary=summary,
                extraction_status="partial",
            )

        # Parse once for all CSS rules.
        try:

            soup = BeautifulSoup(
                html_value,
                self.parser,
            )

        except Exception as exc:

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="html_parse_error",
                    severity="error",
                    message=str(exc),
                    index=1,
                )
            )

            return CustomExtractionResult(
                page_id=page_id,
                page_url=page_url,
                extracted_at=utc_now(),
                source=source,
                diagnostics=diagnostics,
                summary=build_summary(
                    records,
                    diagnostics,
                    len(normalized_rules),
                ),
                extraction_status="partial",
            )

        text = soup.get_text(
            separator="\n",
            strip=True,
        )

        # ----------------------------------------------------
        # Rule execution
        # ----------------------------------------------------

        for rule_index, rule in enumerate(
            normalized_rules,
            start=1,
        ):

            (
                rule_records,
                rule_diagnostics,
            ) = self.process_rule(
                rule,
                soup=soup,
                html=html_value,
                text=text,
                page_id=page_id,
                page_url=page_url,
                source=source,
                rule_index=rule_index,
            )

            records.extend(
                rule_records
            )

            diagnostics.extend(
                rule_diagnostics
            )

        # ----------------------------------------------------
        # Diagnostic limit
        # ----------------------------------------------------

        if len(diagnostics) > self.max_diagnostics:

            omitted = (
                len(diagnostics)
                - self.max_diagnostics
            )

            diagnostics = diagnostics[
                :self.max_diagnostics
            ]

            diagnostics.append(
                create_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    category="diagnostic_limit_reached",
                    severity="warning",
                    message=(
                        "Custom extraction diagnostic limit was reached."
                    ),
                    index=self.max_diagnostics,
                    details={
                        "omitted_diagnostics": omitted,
                        "configured_limit": self.max_diagnostics,
                    },
                )
            )

        # ----------------------------------------------------
        # Result status
        # ----------------------------------------------------

        has_errors = any(
            item.status == ExtractionStatus.ERROR.value
            for item in records
        )

        has_partial = any(
            item.status == ExtractionStatus.PARTIAL.value
            for item in records
        )

        if has_errors or has_partial:

            extraction_status = "partial"

        elif diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        summary = build_summary(
            records,
            diagnostics,
            len(normalized_rules),
        )

        return CustomExtractionResult(
            page_id=page_id,
            page_url=page_url,
            extracted_at=utc_now(),
            source=source,
            records=records,
            diagnostics=diagnostics,
            summary=summary,
            extraction_status=extraction_status,
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def extract_custom_fields(
    *,
    page_url: str,
    rules: Sequence[
        CustomExtractionRule | Mapping[str, Any]
    ],
    html: str | bytes | None = None,
    response: Any = None,
    page_id: str | None = None,
    source: str = "source",
    parser: str = DEFAULT_PARSER,
    max_regex_input_chars: int | None = DEFAULT_REGEX_INPUT_LIMIT,
) -> CustomExtractionResult:
    """Convenience function for extracting custom page fields."""

    extractor = CustomExtractor(
        parser=parser,
        max_regex_input_chars=max_regex_input_chars,
    )

    return extractor.extract(
        page_url=page_url,
        rules=rules,
        html=html,
        response=response,
        page_id=page_id,
        source=source,
    )


def custom_result_to_dict(
    result: CustomExtractionResult,
) -> dict[str, Any]:

    return result.to_dict()


def load_rules_from_json(
    json_text: str,
) -> list[CustomExtractionRule]:
    """
    Load extraction rules from JSON.

    JSON is parsed as data only. No code is executed.
    """

    try:

        data = json.loads(
            json_text
        )

    except json.JSONDecodeError as exc:

        raise ValueError(
            f"Invalid custom extraction JSON: {exc}"
        ) from exc

    if not isinstance(data, list):

        raise ValueError(
            "Custom extraction JSON must contain a list of rules."
        )

    return [
        CustomExtractionRule.from_dict(item)
        for item in data
    ]


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "ExtractionMethod",
    "ExtractionStatus",
    "CustomExtractionRule",
    "CustomExtractionRecord",
    "CustomExtractionDiagnostic",
    "CustomExtractionResult",
    "CustomExtractor",
    "extract_custom_fields",
    "custom_result_to_dict",
    "load_rules_from_json",
    "validate_rule",
    "select_css",
    "select_xpath",
    "extract_regex_matches",
    "extract_element_value",
    "build_summary",
    "stable_id",
    "utc_now",
]
