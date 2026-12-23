
"""
SEO Auditor - Forms and Interactive Elements Extraction.

File: extraction/forms.py
Module: F036

Responsibilities:
- Extract every HTML form.
- Extract form action, method, enctype and attributes.
- Extract input, textarea, select and button controls.
- Extract submit controls without submitting anything.
- Extract explicit and implicit labels.
- Associate controls with forms, including form="id".
- Extract fieldsets, legends and select options.
- Extract validation and autocomplete attributes.
- Extract iframe and embedded application details.
- Identify basic form accessibility issues.
- Preserve raw observations and duplicate occurrences.
- Support source and rendered HTML extraction.
- Generate stable record identifiers and diagnostics.

Security:
- NEVER submit forms.
- NEVER trigger form actions.
- NEVER click submit controls.
- NEVER execute JavaScript from extracted markup.
- NEVER capture user-entered form values.
- NEVER export password, authentication or hidden token values.

This module extracts observations only. It does not crawl
form destinations or make SEO severity decisions.

Dependencies:
- beautifulsoup4
- Python standard library
"""

from __future__ import annotations

import hashlib
import logging
import re

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

SUPPORTED_CONTROL_TAGS = {
    "input",
    "textarea",
    "select",
    "button",
}

INPUT_TYPES = {
    "text",
    "password",
    "email",
    "number",
    "tel",
    "url",
    "search",
    "hidden",
    "checkbox",
    "radio",
    "file",
    "submit",
    "image",
    "reset",
    "button",
    "date",
    "datetime-local",
    "month",
    "week",
    "time",
    "color",
    "range",
}

SUBMIT_INPUT_TYPES = {
    "submit",
    "image",
}

SENSITIVE_INPUT_TYPES = {
    "password",
}

MAX_FORMS = 100000
MAX_CONTROLS = 500000
MAX_OPTIONS = 1000000
MAX_LABELS = 500000
MAX_IFRAMES = 100000
MAX_DIAGNOSTICS = 200000

MAX_TEXT_LENGTH = 100000

SENSITIVE_NAME_PATTERN = re.compile(
    r"password|passwd|secret|token|"
    r"csrf|xsrf|auth|authorization|"
    r"session|credential|api[_-]?key|"
    r"access[_-]?key|private[_-]?key",
    re.IGNORECASE,
)

URL_ATTRIBUTES = {
    "action",
    "formaction",
    "src",
}

FORM_CONTROL_TAGS = {
    "input",
    "textarea",
    "select",
    "button",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return a UTC ISO-8601 timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_text(
    value: Any,
    *,
    max_length: int = MAX_TEXT_LENGTH,
) -> str:
    """Normalize whitespace while preserving readable text."""

    if value is None:
        return ""

    text = " ".join(
        str(value).replace(
            "\u00a0",
            " ",
        ).split()
    )

    return text[:max_length]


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

    identity = "|".join(
        str(part)
        for part in parts
    )

    return (
        prefix
        + "_"
        + sha256_text(identity)[:24]
    )


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read values from dictionaries or object attributes."""

    if obj is None:
        return default

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    for name in names:

        try:

            value = getattr(
                obj,
                name,
            )

            if value is not None:
                return value

        except (
            AttributeError,
            TypeError,
        ):
            continue

    return default


def extract_html(
    value: Any,
) -> str | None:
    """Accept strings, bytes and common fetcher response objects."""

    if value is None:
        return None

    if isinstance(value, str):
        return value

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    for attribute in (
        "rendered_html",
        "html",
        "body",
        "content",
        "text",
    ):

        candidate = get_value(
            value,
            attribute,
        )

        if isinstance(candidate, str):
            return candidate

        if isinstance(candidate, bytes):

            return candidate.decode(
                "utf-8",
                errors="replace",
            )

    return None


def safe_dom_path(
    tag: Tag,
) -> str:
    """Build a readable DOM path for an element."""

    parts = []

    current: Any = tag

    while isinstance(current, Tag):

        name = current.name or "unknown"

        element_id = current.get("id")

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

                    index = siblings.index(
                        current
                    ) + 1

                except ValueError:

                    index = 1

                name += (
                    f":nth-of-type({index})"
                )

        parts.append(name)

        current = parent

    return " > ".join(
        reversed(parts)
    )


def is_sensitive_field(
    *,
    input_type: str = "",
    name: str = "",
    field_id: str = "",
    autocomplete: str = "",
) -> bool:
    """
    Identify sensitive controls.

    Values are not extracted from controls, regardless of
    whether this function identifies them as sensitive.
    """

    if input_type.lower() in SENSITIVE_INPUT_TYPES:
        return True

    combined = " ".join((
        name,
        field_id,
        autocomplete,
    ))

    return bool(
        SENSITIVE_NAME_PATTERN.search(
            combined
        )
    )


def normalize_action_url(
    raw_action: str | None,
    page_url: str,
) -> str | None:
    """Resolve a form action without fetching or executing it."""

    if raw_action is None:
        return None

    raw_action = str(
        raw_action
    ).strip()

    if not raw_action:
        return page_url

    try:

        resolved = urljoin(
            page_url,
            raw_action,
        )

        parts = urlsplit(
            resolved
        )

        if parts.scheme.lower() not in {
            "http",
            "https",
        }:

            return resolved

        if not parts.hostname:
            return None

        return resolved

    except (
        ValueError,
        TypeError,
    ):

        return None


def get_boolean_attribute(
    tag: Tag,
    attribute: str,
) -> bool:

    return tag.has_attr(
        attribute
    )


def get_attribute_string(
    tag: Tag,
    attribute: str,
) -> str | None:

    value = tag.get(
        attribute
    )

    if value is None:
        return None

    if isinstance(value, list):

        return " ".join(
            str(item)
            for item in value
        )

    return str(value)


def extract_attributes(
    tag: Tag,
) -> dict[str, Any]:
    """Preserve HTML attributes without capturing control values."""

    result = {}

    for key, value in tag.attrs.items():

        key = str(key).lower()

        # Do not collect form field values.
        if key == "value" and tag.name in FORM_CONTROL_TAGS:
            continue

        if isinstance(value, list):

            result[key] = [
                str(item)
                for item in value
            ]

        elif value is None:

            result[key] = None

        else:

            result[key] = str(value)[:MAX_TEXT_LENGTH]

    return result


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class FormRecord:
    """One observed HTML form."""

    form_id: str

    page_id: str | None

    page_url: str

    occurrence_index: int

    html_id: str | None

    name: str | None

    action_raw: str | None

    action_url: str | None

    method_raw: str | None

    method: str

    enctype: str

    accept_charset: str | None

    target: str | None

    autocomplete: str | None

    novalidate: bool

    rel: list[str]

    control_count: int

    submit_control_count: int

    fieldset_count: int

    disabled: bool

    dom_path: str

    source: str

    raw_attributes: dict[str, Any]

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FormControlRecord:
    """One observed form control."""

    control_id: str

    page_id: str | None

    form_id: str | None

    form_html_id: str | None

    page_url: str

    occurrence_index: int

    tag_name: str

    input_type: str | None

    html_id: str | None

    name: str | None

    form_attribute: str | None

    label_text: str | None

    label_ids: list[str]

    aria_label: str | None

    aria_labelledby: str | None

    placeholder: str | None

    title: str | None

    autocomplete: str | None

    required: bool

    disabled: bool

    readonly: bool

    checked: bool | None

    multiple: bool

    autofocus: bool

    minlength: str | None

    maxlength: str | None

    min_value: str | None

    max_value: str | None

    step: str | None

    pattern: str | None

    rows: str | None

    cols: str | None

    selected_option_count: int

    option_count: int

    is_submit_control: bool

    is_sensitive: bool

    has_associated_label: bool

    dom_path: str

    source: str

    raw_attributes: dict[str, Any]

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FormLabelRecord:
    """One label element."""

    label_id: str

    page_id: str | None

    page_url: str

    occurrence_index: int

    html_for: str | None

    text: str

    associated_control_ids: list[str]

    is_associated: bool

    dom_path: str

    source: str

    raw_attributes: dict[str, Any]

    extraction_timestamp: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FormOptionRecord:
    """One option inside a select element."""

    option_id: str

    page_id: str | None

    form_id: str | None

    control_id: str

    page_url: str

    occurrence_index: int

    option_value: str | None

    text: str

    selected: bool

    disabled: bool

    group_label: str | None

    dom_path: str

    source: str

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FormFieldsetRecord:
    """One fieldset and its legend."""

    fieldset_id: str

    page_id: str | None

    form_id: str | None

    page_url: str

    occurrence_index: int

    html_id: str | None

    legend_text: str | None

    disabled: bool

    control_count: int

    dom_path: str

    source: str

    raw_attributes: dict[str, Any]

    extraction_timestamp: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class IframeRecord:
    """One iframe or embedded application."""

    iframe_id: str

    page_id: str | None

    page_url: str

    occurrence_index: int

    html_id: str | None

    name: str | None

    src_raw: str | None

    src_url: str | None

    srcdoc_present: bool

    title: str | None

    width: str | None

    height: str | None

    loading: str | None

    sandbox: list[str] | None

    allow: str | None

    referrerpolicy: str | None

    is_lazy_loaded: bool

    dom_path: str

    source: str

    raw_attributes: dict[str, Any]

    extraction_timestamp: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FormDiagnostic:
    """An extraction or form accessibility diagnostic."""

    diagnostic_id: str

    category: str

    severity: str

    message: str

    page_id: str | None

    page_url: str

    form_id: str | None

    control_id: str | None

    source: str

    dom_path: str | None

    extraction_timestamp: str

    details: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FormExtractionResult:
    """Complete form extraction result for one page."""

    page_id: str | None

    page_url: str

    extracted_at: str

    forms: list[FormRecord] = field(
        default_factory=list
    )

    controls: list[FormControlRecord] = field(
        default_factory=list
    )

    labels: list[FormLabelRecord] = field(
        default_factory=list
    )

    options: list[FormOptionRecord] = field(
        default_factory=list
    )

    fieldsets: list[FormFieldsetRecord] = field(
        default_factory=list
    )

    iframes: list[IframeRecord] = field(
        default_factory=list
    )

    diagnostics: list[FormDiagnostic] = field(
        default_factory=list
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    source: str = "source"

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# DIAGNOSTICS
# ============================================================

def make_diagnostic(
    *,
    category: str,
    severity: str,
    message: str,
    page_id: str | None,
    page_url: str,
    source: str,
    index: int,
    form_id: str | None = None,
    control_id: str | None = None,
    dom_path: str | None = None,
    details: dict[str, Any] | None = None,
) -> FormDiagnostic:

    return FormDiagnostic(
        diagnostic_id=stable_id(
            "form_diagnostic",
            page_url,
            category,
            source,
            index,
            message,
        ),
        category=category,
        severity=severity,
        message=message,
        page_id=page_id,
        page_url=page_url,
        form_id=form_id,
        control_id=control_id,
        source=source,
        dom_path=dom_path,
        extraction_timestamp=utc_now(),
        details=details or {},
    )


# ============================================================
# LABEL EXTRACTION
# ============================================================

def get_label_text(
    label: Tag,
) -> str:
    """Extract readable label text."""

    return normalize_text(
        label.get_text(
            " ",
            strip=True,
        )
    )


def extract_label_map(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
) -> tuple[
    list[FormLabelRecord],
    dict[int, list[tuple[str, str]]],
    list[FormDiagnostic],
]:
    """
    Extract labels and build control associations.

    Explicit labels use the for attribute.
    Implicit labels contain the control inside the label.
    """

    labels = []

    label_map = defaultdict(list)

    diagnostics = []

    controls_by_id = defaultdict(list)

    for control in soup.find_all(
        list(FORM_CONTROL_TAGS)
    ):

        control_id = control.get("id")

        if control_id:

            controls_by_id[
                str(control_id)
            ].append(
                control
            )

    for index, label in enumerate(
        soup.find_all("label"),
        start=1,
    ):

        if not isinstance(label, Tag):
            continue

        html_for = get_attribute_string(
            label,
            "for",
        )

        text = get_label_text(
            label
        )

        associated_controls = []

        association_type = None

        if html_for:

            matching_controls = controls_by_id.get(
                html_for,
                [],
            )

            associated_controls.extend(
                matching_controls
            )

            association_type = "explicit"

            if not matching_controls:

                diagnostics.append(
                    make_diagnostic(
                        category="broken_label_reference",
                        severity="warning",
                        message=(
                            "Label references a control ID that does not exist."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        index=index,
                        dom_path=safe_dom_path(label),
                        details={
                            "for": html_for,
                        },
                    )
                )

            elif len(matching_controls) > 1:

                diagnostics.append(
                    make_diagnostic(
                        category="duplicate_control_id",
                        severity="warning",
                        message=(
                            "Label target ID is used by multiple controls."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        index=index,
                        dom_path=safe_dom_path(label),
                        details={
                            "for": html_for,
                            "matching_control_count": len(matching_controls),
                        },
                    )
                )

        else:

            nested = label.find(
                list(FORM_CONTROL_TAGS)
            )

            if isinstance(nested, Tag):

                associated_controls.append(
                    nested
                )

                association_type = "implicit"

        associated_ids = []

        for control in associated_controls:

            associated_ids.append(
                str(control.get("id") or "")
            )

            label_map[
                id(control)
            ].append((
                stable_id(
                    "form_label",
                    page_url,
                    index,
                    html_for,
                    text,
                ),
                text,
            ))

        label_id = stable_id(
            "form_label",
            page_url,
            index,
            html_for,
            text,
        )

        labels.append(
            FormLabelRecord(
                label_id=label_id,
                page_id=page_id,
                page_url=page_url,
                occurrence_index=index,
                html_for=html_for,
                text=text,
                associated_control_ids=associated_ids,
                is_associated=bool(associated_controls),
                dom_path=safe_dom_path(label),
                source=source,
                raw_attributes=extract_attributes(
                    label
                ),
                extraction_timestamp=utc_now(),
            )
        )

        if not text:

            diagnostics.append(
                make_diagnostic(
                    category="empty_label",
                    severity="warning",
                    message=(
                        "Label element has no readable text."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    dom_path=safe_dom_path(label),
                )
            )

    return (
        labels,
        label_map,
        diagnostics,
    )


# ============================================================
# FORM EXTRACTION
# ============================================================

def extract_forms(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
) -> tuple[
    list[FormRecord],
    list[FormDiagnostic],
    dict[int, str],
]:
    """Extract all form elements."""

    forms = []

    diagnostics = []

    form_element_map = {}

    form_tags = soup.find_all(
        "form"
    )

    if len(form_tags) > MAX_FORMS:

        diagnostics.append(
            make_diagnostic(
                category="form_limit_reached",
                severity="warning",
                message=(
                    "Form processing limit was reached."
                ),
                page_id=page_id,
                page_url=page_url,
                source=source,
                index=1,
                details={
                    "observed": len(form_tags),
                    "maximum": MAX_FORMS,
                },
            )
        )

        form_tags = form_tags[
            :MAX_FORMS
        ]

    for index, form in enumerate(
        form_tags,
        start=1,
    ):

        if not isinstance(form, Tag):
            continue

        html_id = get_attribute_string(
            form,
            "id",
        )

        name = get_attribute_string(
            form,
            "name",
        )

        raw_action = get_attribute_string(
            form,
            "action",
        )

        action_url = normalize_action_url(
            raw_action,
            page_url,
        )

        method_raw = get_attribute_string(
            form,
            "method",
        )

        method = (
            method_raw.strip().upper()
            if method_raw
            else "GET"
        )

        enctype = (
            get_attribute_string(
                form,
                "enctype",
            )
            or "application/x-www-form-urlencoded"
        )

        form_id = stable_id(
            "form",
            page_url,
            index,
            html_id,
            name,
            safe_dom_path(form),
        )

        form_element_map[
            id(form)
        ] = form_id

        forms.append(
            FormRecord(
                form_id=form_id,
                page_id=page_id,
                page_url=page_url,
                occurrence_index=index,
                html_id=html_id,
                name=name,
                action_raw=raw_action,
                action_url=action_url,
                method_raw=method_raw,
                method=method,
                enctype=enctype,
                accept_charset=get_attribute_string(
                    form,
                    "accept-charset",
                ),
                target=get_attribute_string(
                    form,
                    "target",
                ),
                autocomplete=get_attribute_string(
                    form,
                    "autocomplete",
                ),
                novalidate=get_boolean_attribute(
                    form,
                    "novalidate",
                ),
                rel=(
                    list(form.get("rel") or [])
                    if not isinstance(form.get("rel"), str)
                    else form.get("rel").split()
                ),
                control_count=0,
                submit_control_count=0,
                fieldset_count=len(
                    form.find_all("fieldset")
                ),
                disabled=False,
                dom_path=safe_dom_path(form),
                source=source,
                raw_attributes=extract_attributes(
                    form
                ),
                extraction_timestamp=utc_now(),
                metadata={
                    "method_was_explicit": (
                        method_raw is not None
                    ),
                    "action_was_explicit": (
                        raw_action is not None
                    ),
                    "action_is_same_page": (
                        action_url == page_url
                    ),
                },
            )
        )

        if method not in {
            "GET",
            "POST",
            "DIALOG",
        }:

            diagnostics.append(
                make_diagnostic(
                    category="unusual_form_method",
                    severity="info",
                    message=(
                        "Form declares a non-standard or unusual method."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    form_id=form_id,
                    dom_path=safe_dom_path(form),
                    details={
                        "method": method,
                    },
                )
            )

        if not action_url:

            diagnostics.append(
                make_diagnostic(
                    category="invalid_form_action",
                    severity="warning",
                    message=(
                        "Form action URL could not be resolved."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    form_id=form_id,
                    dom_path=safe_dom_path(form),
                )
            )

    return (
        forms,
        diagnostics,
        form_element_map,
    )


# ============================================================
# CONTROL EXTRACTION
# ============================================================

def get_control_form(
    control: Tag,
    form_by_html_id: Mapping[str, list[Tag]],
) -> Tag | None:
    """Resolve a control's owning form."""

    explicit_form = get_attribute_string(
        control,
        "form",
    )

    if explicit_form:

        matches = form_by_html_id.get(
            explicit_form,
            [],
        )

        return (
            matches[0]
            if matches
            else None
        )

    parent = control.find_parent(
        "form"
    )

    return (
        parent
        if isinstance(parent, Tag)
        else None
    )


def get_control_type(
    control: Tag,
) -> str | None:

    if control.name == "input":

        return (
            get_attribute_string(
                control,
                "type",
            )
            or "text"
        ).lower()

    if control.name == "button":

        return (
            get_attribute_string(
                control,
                "type",
            )
            or "submit"
        ).lower()

    return control.name


def extract_control_text(
    control: Tag,
) -> str:
    """Extract button text without collecting input values."""

    return normalize_text(
        control.get_text(
            " ",
            strip=True,
        )
    )


def extract_controls(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
    form_element_map: Mapping[int, str],
    form_records: list[FormRecord],
    label_map: Mapping[int, list[tuple[str, str]]],
) -> tuple[
    list[FormControlRecord],
    list[FormDiagnostic],
]:
    """Extract every supported form control."""

    controls = []

    diagnostics = []

    form_by_html_id = defaultdict(list)

    for form in soup.find_all("form"):

        html_id = get_attribute_string(
            form,
            "id",
        )

        if html_id:

            form_by_html_id[
                html_id
            ].append(
                form
            )

    tags = soup.find_all(
        list(SUPPORTED_CONTROL_TAGS)
    )

    if len(tags) > MAX_CONTROLS:

        diagnostics.append(
            make_diagnostic(
                category="control_limit_reached",
                severity="warning",
                message=(
                    "Form control processing limit was reached."
                ),
                page_id=page_id,
                page_url=page_url,
                source=source,
                index=1,
                details={
                    "observed": len(tags),
                    "maximum": MAX_CONTROLS,
                },
            )
        )

        tags = tags[
            :MAX_CONTROLS
        ]

    form_records_by_id = {
        item.form_id: item
        for item in form_records
    }

    form_control_counts = Counter()

    form_submit_counts = Counter()

    for index, control in enumerate(
        tags,
        start=1,
    ):

        if not isinstance(control, Tag):
            continue

        owner = get_control_form(
            control,
            form_by_html_id,
        )

        form_id = (
            form_element_map.get(
                id(owner)
            )
            if owner is not None
            else None
        )

        form_html_id = (
            get_attribute_string(
                owner,
                "id",
            )
            if owner is not None
            else None
        )

        input_type = get_control_type(
            control
        )

        html_id = get_attribute_string(
            control,
            "id",
        )

        name = get_attribute_string(
            control,
            "name",
        )

        autocomplete = get_attribute_string(
            control,
            "autocomplete",
        )

        associated_labels = label_map.get(
            id(control),
            [],
        )

        label_ids = [
            item[0]
            for item in associated_labels
        ]

        label_texts = [
            item[1]
            for item in associated_labels
            if item[1]
        ]

        aria_label = get_attribute_string(
            control,
            "aria-label",
        )

        aria_labelledby = get_attribute_string(
            control,
            "aria-labelledby",
        )

        # A control can be named through an explicit label,
        # aria-label, or aria-labelledby. Actual ID resolution
        # is checked separately.
        has_associated_label = bool(
            label_texts
            or aria_label
            or aria_labelledby
        )

        is_submit = (
            (
                control.name == "input"
                and input_type in SUBMIT_INPUT_TYPES
            )
            or (
                control.name == "button"
                and input_type == "submit"
            )
        )

        sensitive = is_sensitive_field(
            input_type=input_type or "",
            name=name or "",
            field_id=html_id or "",
            autocomplete=autocomplete or "",
        )

        checked = None

        if (
            control.name == "input"
            and input_type in {
                "checkbox",
                "radio",
            }
        ):

            checked = control.has_attr(
                "checked"
            )

        options = []

        if control.name == "select":

            options = control.find_all(
                "option"
            )

        selected_options = [
            option
            for option in options
            if option.has_attr("selected")
        ]

        control_id = stable_id(
            "form_control",
            page_url,
            index,
            control.name,
            input_type,
            html_id,
            name,
            safe_dom_path(control),
        )

        record = FormControlRecord(
            control_id=control_id,
            page_id=page_id,
            form_id=form_id,
            form_html_id=form_html_id,
            page_url=page_url,
            occurrence_index=index,
            tag_name=control.name,
            input_type=input_type,
            html_id=html_id,
            name=name,
            form_attribute=get_attribute_string(
                control,
                "form",
            ),
            label_text=" | ".join(
                label_texts
            ) or None,
            label_ids=label_ids,
            aria_label=aria_label,
            aria_labelledby=aria_labelledby,
            placeholder=get_attribute_string(
                control,
                "placeholder",
            ),
            title=get_attribute_string(
                control,
                "title",
            ),
            autocomplete=autocomplete,
            required=control.has_attr(
                "required"
            ),
            disabled=control.has_attr(
                "disabled"
            ),
            readonly=control.has_attr(
                "readonly"
            ),
            checked=checked,
            multiple=control.has_attr(
                "multiple"
            ),
            autofocus=control.has_attr(
                "autofocus"
            ),
            minlength=get_attribute_string(
                control,
                "minlength",
            ),
            maxlength=get_attribute_string(
                control,
                "maxlength",
            ),
            min_value=get_attribute_string(
                control,
                "min",
            ),
            max_value=get_attribute_string(
                control,
                "max",
            ),
            step=get_attribute_string(
                control,
                "step",
            ),
            pattern=get_attribute_string(
                control,
                "pattern",
            ),
            rows=get_attribute_string(
                control,
                "rows",
            ),
            cols=get_attribute_string(
                control,
                "cols",
            ),
            selected_option_count=len(
                selected_options
            ),
            option_count=len(
                options
            ),
            is_submit_control=is_submit,
            is_sensitive=sensitive,
            has_associated_label=has_associated_label,
            dom_path=safe_dom_path(
                control
            ),
            source=source,
            raw_attributes=extract_attributes(
                control
            ),
            extraction_timestamp=utc_now(),
            metadata={
                "button_text": (
                    extract_control_text(control)
                    if control.name == "button"
                    else None
                ),
                "textarea_text_length": (
                    len(
                        normalize_text(
                            control.get_text()
                        )
                    )
                    if control.name == "textarea"
                    else None
                ),
                "select_is_multiple": (
                    control.has_attr("multiple")
                    if control.name == "select"
                    else False
                ),
                "input_type_is_known": (
                    input_type in INPUT_TYPES
                    if control.name == "input"
                    else True
                ),
                "value_captured": False,
            },
        )

        controls.append(
            record
        )

        if form_id:

            form_control_counts[
                form_id
            ] += 1

            if is_submit:

                form_submit_counts[
                    form_id
                ] += 1

        # ----------------------------------------------------
        # Accessibility diagnostics
        # ----------------------------------------------------

        if not has_associated_label:

            if input_type not in {
                "hidden",
                "submit",
                "reset",
                "button",
                "image",
            }:

                diagnostics.append(
                    make_diagnostic(
                        category="missing_form_label",
                        severity="warning",
                        message=(
                            "Form control has no associated label or ARIA naming attribute."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        index=index,
                        form_id=form_id,
                        control_id=control_id,
                        dom_path=record.dom_path,
                        details={
                            "tag": control.name,
                            "type": input_type,
                            "name": name,
                        },
                    )
                )

        if (
            aria_labelledby
            and not all(
                soup.find(id=identifier) is not None
                for identifier in aria_labelledby.split()
            )
        ):

            diagnostics.append(
                make_diagnostic(
                    category="broken_aria_labelledby",
                    severity="warning",
                    message=(
                        "aria-labelledby references one or more missing element IDs."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    form_id=form_id,
                    control_id=control_id,
                    dom_path=record.dom_path,
                    details={
                        "aria_labelledby": aria_labelledby,
                    },
                )
            )

        if (
            control.name == "input"
            and input_type not in INPUT_TYPES
        ):

            diagnostics.append(
                make_diagnostic(
                    category="unknown_input_type",
                    severity="info",
                    message=(
                        "Input declares an unknown or non-standard type."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    form_id=form_id,
                    control_id=control_id,
                    dom_path=record.dom_path,
                    details={
                        "input_type": input_type,
                    },
                )
            )

        if (
            control.name == "input"
            and input_type == "file"
            and form_id
        ):

            owner_record = form_records_by_id.get(
                form_id
            )

            if (
                owner_record
                and owner_record.enctype
                != "multipart/form-data"
            ):

                diagnostics.append(
                    make_diagnostic(
                        category="file_upload_enctype",
                        severity="warning",
                        message=(
                            "File input belongs to a form without multipart/form-data encoding."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        index=index,
                        form_id=form_id,
                        control_id=control_id,
                        dom_path=record.dom_path,
                    )
                )

        if (
            control.name == "button"
            and not extract_control_text(control)
            and not control.get("aria-label")
            and not control.get("aria-labelledby")
        ):

            diagnostics.append(
                make_diagnostic(
                    category="unnamed_button",
                    severity="warning",
                    message=(
                        "Button has no readable text or ARIA naming attribute."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    form_id=form_id,
                    control_id=control_id,
                    dom_path=record.dom_path,
                )
            )

    # Update form counts after all controls have been extracted.
    for form in form_records:

        form.control_count = (
            form_control_counts[
                form.form_id
            ]
        )

        form.submit_control_count = (
            form_submit_counts[
                form.form_id
            ]
        )

    return (
        controls,
        diagnostics,
    )


# ============================================================
# SELECT OPTION EXTRACTION
# ============================================================

def extract_select_options(
    controls: Sequence[FormControlRecord],
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
) -> list[FormOptionRecord]:
    """Extract every option occurrence from select controls."""

    records = []

    index = 0

    for control_record in controls:

        if control_record.tag_name != "select":
            continue

        tag = soup.find(
            lambda element: (
                isinstance(element, Tag)
                and element.name == "select"
                and safe_dom_path(element)
                == control_record.dom_path
            )
        )

        if not isinstance(tag, Tag):
            continue

        for option in tag.find_all(
            "option"
        ):

            if len(records) >= MAX_OPTIONS:
                LOGGER.warning(
                    "Select option processing limit reached."
                )
                return records

            index += 1

            parent_group = option.find_parent(
                "optgroup"
            )

            group_label = (
                get_attribute_string(
                    parent_group,
                    "label",
                )
                if isinstance(parent_group, Tag)
                else None
            )

            records.append(
                FormOptionRecord(
                    option_id=stable_id(
                        "form_option",
                        page_url,
                        control_record.control_id,
                        index,
                        get_attribute_string(
                            option,
                            "value",
                        ),
                    ),
                    page_id=page_id,
                    form_id=control_record.form_id,
                    control_id=control_record.control_id,
                    page_url=page_url,
                    occurrence_index=index,
                    option_value=get_attribute_string(
                        option,
                        "value",
                    ),
                    text=normalize_text(
                        option.get_text(
                            " ",
                            strip=True,
                        )
                    ),
                    selected=option.has_attr(
                        "selected"
                    ),
                    disabled=option.has_attr(
                        "disabled"
                    ),
                    group_label=group_label,
                    dom_path=safe_dom_path(
                        option
                    ),
                    source=source,
                    extraction_timestamp=utc_now(),
                    metadata={
                        "value_attribute_present": (
                            option.has_attr("value")
                        ),
                        "effective_value_is_text": (
                            not option.has_attr("value")
                        ),
                    },
                )
            )

    return records


# ============================================================
# FIELDSET EXTRACTION
# ============================================================

def extract_fieldsets(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
    form_element_map: Mapping[int, str],
) -> list[FormFieldsetRecord]:
    """Extract fieldsets and their legend text."""

    records = []

    for index, fieldset in enumerate(
        soup.find_all("fieldset"),
        start=1,
    ):

        if not isinstance(fieldset, Tag):
            continue

        owner = fieldset.find_parent(
            "form"
        )

        form_id = (
            form_element_map.get(
                id(owner)
            )
            if isinstance(owner, Tag)
            else None
        )

        legend = fieldset.find(
            "legend",
            recursive=False,
        )

        records.append(
            FormFieldsetRecord(
                fieldset_id=stable_id(
                    "form_fieldset",
                    page_url,
                    index,
                    get_attribute_string(
                        fieldset,
                        "id",
                    ),
                ),
                page_id=page_id,
                form_id=form_id,
                page_url=page_url,
                occurrence_index=index,
                html_id=get_attribute_string(
                    fieldset,
                    "id",
                ),
                legend_text=(
                    normalize_text(
                        legend.get_text(
                            " ",
                            strip=True,
                        )
                    )
                    if isinstance(legend, Tag)
                    else None
                ),
                disabled=fieldset.has_attr(
                    "disabled"
                ),
                control_count=len(
                    fieldset.find_all(
                        list(FORM_CONTROL_TAGS)
                    )
                ),
                dom_path=safe_dom_path(
                    fieldset
                ),
                source=source,
                raw_attributes=extract_attributes(
                    fieldset
                ),
                extraction_timestamp=utc_now(),
            )
        )

    return records


# ============================================================
# IFRAME EXTRACTION
# ============================================================

def extract_iframes(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
) -> list[IframeRecord]:
    """Extract iframe and embedded application references."""

    records = []

    for index, iframe in enumerate(
        soup.find_all("iframe"),
        start=1,
    ):

        if not isinstance(iframe, Tag):
            continue

        raw_src = get_attribute_string(
            iframe,
            "src",
        )

        try:

            resolved_src = (
                urljoin(
                    page_url,
                    raw_src,
                )
                if raw_src
                else None
            )

        except ValueError:

            resolved_src = None

        sandbox = iframe.get(
            "sandbox"
        )

        if isinstance(sandbox, str):

            sandbox_values = sandbox.split()

        elif isinstance(sandbox, list):

            sandbox_values = [
                str(item)
                for item in sandbox
            ]

        else:

            sandbox_values = None

        loading = get_attribute_string(
            iframe,
            "loading",
        )

        records.append(
            IframeRecord(
                iframe_id=stable_id(
                    "iframe",
                    page_url,
                    index,
                    get_attribute_string(
                        iframe,
                        "id",
                    ),
                    raw_src,
                ),
                page_id=page_id,
                page_url=page_url,
                occurrence_index=index,
                html_id=get_attribute_string(
                    iframe,
                    "id",
                ),
                name=get_attribute_string(
                    iframe,
                    "name",
                ),
                src_raw=raw_src,
                src_url=resolved_src,
                srcdoc_present=iframe.has_attr(
                    "srcdoc"
                ),
                title=get_attribute_string(
                    iframe,
                    "title",
                ),
                width=get_attribute_string(
                    iframe,
                    "width",
                ),
                height=get_attribute_string(
                    iframe,
                    "height",
                ),
                loading=loading,
                sandbox=sandbox_values,
                allow=get_attribute_string(
                    iframe,
                    "allow",
                ),
                referrerpolicy=get_attribute_string(
                    iframe,
                    "referrerpolicy",
                ),
                is_lazy_loaded=(
                    (loading or "").lower()
                    == "lazy"
                ),
                dom_path=safe_dom_path(
                    iframe
                ),
                source=source,
                raw_attributes=extract_attributes(
                    iframe
                ),
                extraction_timestamp=utc_now(),
            )
        )

    return records


# ============================================================
# DUPLICATE ID AND FORM ASSOCIATION DIAGNOSTICS
# ============================================================

def inspect_form_structure(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
    form_element_map: Mapping[int, str],
) -> list[FormDiagnostic]:

    diagnostics = []

    # Duplicate HTML IDs can cause ambiguous label and
    # form-owner associations.
    id_counts = Counter(
        str(tag.get("id"))
        for tag in soup.find_all(attrs={"id": True})
    )

    for html_id, count in id_counts.items():

        if count > 1:

            diagnostics.append(
                make_diagnostic(
                    category="duplicate_html_id",
                    severity="warning",
                    message=(
                        "HTML ID is duplicated within the page."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=len(diagnostics) + 1,
                    details={
                        "html_id": html_id,
                        "occurrences": count,
                    },
                )
            )

    # Explicit form ownership references must resolve.
    forms_by_id = defaultdict(list)

    for form in soup.find_all("form"):

        form_html_id = get_attribute_string(
            form,
            "id",
        )

        if form_html_id:

            forms_by_id[
                form_html_id
            ].append(form)

    for index, control in enumerate(
        soup.find_all(
            list(FORM_CONTROL_TAGS)
        ),
        start=1,
    ):

        explicit_form = get_attribute_string(
            control,
            "form",
        )

        if not explicit_form:
            continue

        matches = forms_by_id.get(
            explicit_form,
            [],
        )

        if not matches:

            diagnostics.append(
                make_diagnostic(
                    category="broken_form_owner_reference",
                    severity="warning",
                    message=(
                        "Control references a form ID that does not exist."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    dom_path=safe_dom_path(
                        control
                    ),
                    details={
                        "form_attribute": explicit_form,
                    },
                )
            )

        elif len(matches) > 1:

            diagnostics.append(
                make_diagnostic(
                    category="ambiguous_form_owner_reference",
                    severity="warning",
                    message=(
                        "Control references a duplicated form ID."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=index,
                    dom_path=safe_dom_path(
                        control
                    ),
                    details={
                        "form_attribute": explicit_form,
                        "matching_forms": len(matches),
                    },
                )
            )

    return diagnostics


# ============================================================
# SUMMARY
# ============================================================

def build_form_summary(
    forms: Sequence[FormRecord],
    controls: Sequence[FormControlRecord],
    labels: Sequence[FormLabelRecord],
    options: Sequence[FormOptionRecord],
    fieldsets: Sequence[FormFieldsetRecord],
    iframes: Sequence[IframeRecord],
    diagnostics: Sequence[FormDiagnostic],
) -> dict[str, Any]:

    controls_by_tag = Counter(
        item.tag_name
        for item in controls
    )

    controls_by_type = Counter(
        item.input_type or "unknown"
        for item in controls
    )

    forms_by_method = Counter(
        item.method
        for item in forms
    )

    return {
        "form_count": len(forms),
        "control_count": len(controls),
        "label_count": len(labels),
        "associated_label_count": sum(
            item.is_associated
            for item in labels
        ),
        "unassociated_label_count": sum(
            not item.is_associated
            for item in labels
        ),
        "option_count": len(options),
        "fieldset_count": len(fieldsets),
        "iframe_count": len(iframes),
        "submit_control_count": sum(
            item.is_submit_control
            for item in controls
        ),
        "required_control_count": sum(
            item.required
            for item in controls
        ),
        "disabled_control_count": sum(
            item.disabled
            for item in controls
        ),
        "readonly_control_count": sum(
            item.readonly
            for item in controls
        ),
        "sensitive_control_count": sum(
            item.is_sensitive
            for item in controls
        ),
        "unlabelled_control_count": sum(
            not item.has_associated_label
            and item.input_type not in {
                "hidden",
                "submit",
                "reset",
                "button",
                "image",
            }
            for item in controls
        ),
        "controls_by_tag": dict(
            controls_by_tag
        ),
        "controls_by_type": dict(
            controls_by_type
        ),
        "forms_by_method": dict(
            forms_by_method
        ),
        "diagnostic_count": len(diagnostics),
        "diagnostics_by_category": dict(
            Counter(
                item.category
                for item in diagnostics
            )
        ),
    }


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class FormExtractor:
    """
    Extract forms and interactive elements from one page.

    Supports source HTML and browser-rendered HTML.

    This class is read-only. It never submits or interacts
    with any extracted form.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
    ) -> None:

        if not isinstance(
            parser,
            str,
        ) or not parser.strip():

            raise ValueError(
                "parser must be a non-empty string."
            )

        self.parser = parser.strip()

    def extract(
        self,
        *,
        page_url: str,
        page_id: str | None = None,
        html: str | bytes | None = None,
        response: Any = None,
        source: str = "source",
    ) -> FormExtractionResult:
        """
        Extract forms and interactive elements.

        Parameters
        ----------
        page_url:
            URL of the page being analyzed.

        page_id:
            Optional stable page identifier.

        html:
            Source or rendered HTML.

        response:
            Optional fetcher response object.

        source:
            "source" or "rendered".

        Returns
        -------
        FormExtractionResult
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

        if html is None and response is not None:

            html = extract_html(
                response
            )

        html_value = extract_html(
            html
        )

        if html_value is None:

            diagnostic = make_diagnostic(
                category="html_unavailable",
                severity="warning",
                message=(
                    "HTML was unavailable for form extraction."
                ),
                page_id=page_id,
                page_url=page_url,
                source=source,
                index=1,
            )

            return FormExtractionResult(
                page_id=page_id,
                page_url=page_url,
                extracted_at=utc_now(),
                diagnostics=[
                    diagnostic
                ],
                summary={
                    "form_count": 0,
                    "control_count": 0,
                    "label_count": 0,
                    "iframe_count": 0,
                    "diagnostic_count": 1,
                },
                source=source,
                extraction_status="partial",
            )

        soup = BeautifulSoup(
            html_value,
            self.parser,
        )

        diagnostics = []

        # ----------------------------------------------------
        # Labels
        # ----------------------------------------------------

        (
            labels,
            label_map,
            label_diagnostics,
        ) = extract_label_map(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
        )

        diagnostics.extend(
            label_diagnostics
        )

        if len(labels) > MAX_LABELS:

            labels = labels[
                :MAX_LABELS
            ]

            diagnostics.append(
                make_diagnostic(
                    category="label_limit_reached",
                    severity="warning",
                    message=(
                        "Label processing limit was reached."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=1,
                )
            )

        # ----------------------------------------------------
        # Forms
        # ----------------------------------------------------

        (
            forms,
            form_diagnostics,
            form_element_map,
        ) = extract_forms(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
        )

        diagnostics.extend(
            form_diagnostics
        )

        # ----------------------------------------------------
        # Controls
        # ----------------------------------------------------

        (
            controls,
            control_diagnostics,
        ) = extract_controls(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
            form_element_map=form_element_map,
            form_records=forms,
            label_map=label_map,
        )

        diagnostics.extend(
            control_diagnostics
        )

        # ----------------------------------------------------
        # Select options
        # ----------------------------------------------------

        options = extract_select_options(
            controls,
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
        )

        # ----------------------------------------------------
        # Fieldsets
        # ----------------------------------------------------

        fieldsets = extract_fieldsets(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
            form_element_map=form_element_map,
        )

        # ----------------------------------------------------
        # Iframes
        # ----------------------------------------------------

        iframes = extract_iframes(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
        )

        # ----------------------------------------------------
        # Structure diagnostics
        # ----------------------------------------------------

        diagnostics.extend(
            inspect_form_structure(
                soup,
                page_id=page_id,
                page_url=page_url,
                source=source,
                form_element_map=form_element_map,
            )
        )

        # ----------------------------------------------------
        # Iframe accessibility
        # ----------------------------------------------------

        for iframe in iframes:

            if not iframe.title:

                diagnostics.append(
                    make_diagnostic(
                        category="iframe_missing_title",
                        severity="warning",
                        message=(
                            "Iframe has no title attribute."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        index=iframe.occurrence_index,
                        dom_path=iframe.dom_path,
                        details={
                            "iframe_src": iframe.src_url,
                        },
                    )
                )

        # ----------------------------------------------------
        # Form-specific diagnostics
        # ----------------------------------------------------

        for form in forms:

            if not form.name and not form.html_id:

                diagnostics.append(
                    make_diagnostic(
                        category="form_without_identifier",
                        severity="info",
                        message=(
                            "Form has neither a name nor an HTML ID."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        index=form.occurrence_index,
                        form_id=form.form_id,
                        dom_path=form.dom_path,
                    )
                )

            if (
                form.method == "GET"
                and form.enctype != "application/x-www-form-urlencoded"
            ):

                diagnostics.append(
                    make_diagnostic(
                        category="get_form_enctype",
                        severity="info",
                        message=(
                            "GET form declares a non-default enctype."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        index=form.occurrence_index,
                        form_id=form.form_id,
                        dom_path=form.dom_path,
                        details={
                            "enctype": form.enctype,
                        },
                    )
                )

        # ----------------------------------------------------
        # Diagnostic limit
        # ----------------------------------------------------

        if len(diagnostics) > MAX_DIAGNOSTICS:

            omitted = (
                len(diagnostics)
                - MAX_DIAGNOSTICS
            )

            diagnostics = diagnostics[
                :MAX_DIAGNOSTICS
            ]

            diagnostics.append(
                make_diagnostic(
                    category="diagnostic_limit_reached",
                    severity="warning",
                    message=(
                        "Form diagnostic processing limit was reached."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    index=MAX_DIAGNOSTICS,
                    details={
                        "omitted_diagnostics": omitted,
                        "maximum": MAX_DIAGNOSTICS,
                    },
                )
            )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summary = build_form_summary(
            forms,
            controls,
            labels,
            options,
            fieldsets,
            iframes,
            diagnostics,
        )

        return FormExtractionResult(
            page_id=page_id,
            page_url=page_url,
            extracted_at=utc_now(),
            forms=forms,
            controls=controls,
            labels=labels,
            options=options,
            fieldsets=fieldsets,
            iframes=iframes,
            diagnostics=diagnostics,
            summary=summary,
            source=source,
            extraction_status=(
                "complete_with_diagnostics"
                if diagnostics
                else "complete"
            ),
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def extract_page_forms(
    *,
    page_url: str,
    page_id: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    source: str = "source",
    parser: str = DEFAULT_PARSER,
) -> FormExtractionResult:
    """Convenience function for extracting one page."""

    extractor = FormExtractor(
        parser=parser
    )

    return extractor.extract(
        page_url=page_url,
        page_id=page_id,
        html=html,
        response=response,
        source=source,
    )


def form_result_to_dict(
    result: FormExtractionResult,
) -> dict[str, Any]:

    return result.to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "FormRecord",
    "FormControlRecord",
    "FormLabelRecord",
    "FormOptionRecord",
    "FormFieldsetRecord",
    "IframeRecord",
    "FormDiagnostic",
    "FormExtractionResult",
    "FormExtractor",
    "extract_page_forms",
    "extract_forms",
    "extract_controls",
    "extract_label_map",
    "extract_select_options",
    "extract_fieldsets",
    "extract_iframes",
    "inspect_form_structure",
    "build_form_summary",
    "normalize_action_url",
    "is_sensitive_field",
    "stable_id",
    "utc_now",
    "form_result_to_dict",
]
