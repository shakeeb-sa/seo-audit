
"""
SEO Auditor - Structured Data Extraction

File: extraction/schema.py
Module: F033

Responsibilities:
- Extract JSON-LD structured data.
- Extract Microdata.
- Extract RDFa.
- Preserve raw markup blocks.
- Parse JSON-LD objects and arrays.
- Extract @graph entities and nested entities.
- Extract Schema.org types and entity identifiers.
- Preserve property paths and values.
- Track nested entity relationships.
- Support Microdata itemref references.
- Extract RDFa vocabulary, prefixes, properties and relationships.
- Preserve duplicate markup blocks.
- Compare source HTML and rendered HTML observations.
- Generate parse and extraction diagnostics.
- Preserve evidence and extraction provenance.

Supported formats:
- application/ld+json
- Microdata HTML attributes
- RDFa HTML attributes

Python: 3.11+
HTML parser: BeautifulSoup
JSON parser: Python standard library

This module does not:
- Perform network requests.
- Fetch external JSON-LD contexts.
- Claim Google rich-result eligibility.
- Perform authoritative Schema.org validation.
- Modify or discard original markup.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

JSONLD_MIME_TYPES = {
    "application/ld+json",
    "application/json+ld",
}

JSONLD_TYPE_PATTERN = re.compile(
    r"^\s*application/(?:ld\+json|json\+ld)"
    r"(?:\s*;.*)?$",
    re.IGNORECASE,
)

MAX_PROPERTY_DEPTH = 100

MAX_ENTITY_COUNT = 100000

MAX_PROPERTY_COUNT = 250000

MAX_JSON_NESTING_DEPTH = 100

WHITESPACE_PATTERN = re.compile(
    r"\s+"
)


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

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFC",
        str(value),
    )

    return WHITESPACE_PATTERN.sub(
        " ",
        value.replace("\u00a0", " "),
    ).strip()


def sha256_text(
    value: str | bytes,
) -> str:

    if isinstance(value, str):

        value = value.encode(
            "utf-8",
            errors="replace",
        )

    return hashlib.sha256(
        value
    ).hexdigest()


def _get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    if obj is not None:

        for name in names:

            if hasattr(obj, name):

                try:

                    value = getattr(
                        obj,
                        name,
                    )

                    if value is not None:
                        return value

                except Exception:

                    continue

    return default


def _extract_html(
    value: Any,
) -> str | None:

    if value is None:
        return None

    if isinstance(value, str):
        return value

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    for name in (
        "html",
        "rendered_html",
        "body",
        "content",
        "text",
    ):

        candidate = _get_value(
            value,
            name,
        )

        if isinstance(candidate, str):
            return candidate

        if isinstance(candidate, bytes):

            return candidate.decode(
                "utf-8",
                errors="replace",
            )

    return None


def _as_list(
    value: Any,
) -> list[Any]:

    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, tuple):
        return list(value)

    return [value]


def _string_value(
    value: Any,
) -> str | None:

    if value is None:
        return None

    if isinstance(value, str):
        return value

    if isinstance(value, (int, float, bool)):
        return str(value)

    return None


def _attribute_tokens(
    tag: Tag,
    attribute: str,
) -> list[str]:

    value = tag.get(
        attribute
    )

    if value is None:
        return []

    if isinstance(value, (list, tuple)):
        return [
            str(item)
            for item in value
        ]

    return str(value).split()


def _safe_selector(
    tag: Tag,
) -> str:
    """Build a practical CSS-like DOM location."""

    parts = []

    current: Any = tag

    while isinstance(current, Tag):

        name = current.name or "unknown"

        element_id = current.get("id")

        if element_id:

            name += (
                f"#{str(element_id)}"
            )

            parts.append(name)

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

                    index = next(
                        index
                        for index, sibling in enumerate(
                            siblings,
                            start=1,
                        )
                        if sibling is current
                    )

                except StopIteration:

                    index = 1

                name += (
                    f":nth-of-type({index})"
                )

        parts.append(name)

        if name == "html":
            break

        current = parent

    return " > ".join(
        reversed(parts)
    )


def _safe_json_value(
    value: Any,
) -> str:

    try:

        return json.dumps(
            value,
            ensure_ascii=False,
            default=str,
            separators=(",", ":"),
        )

    except (TypeError, ValueError):

        return str(value)


def _is_jsonld_script(
    tag: Tag,
) -> bool:

    if tag.name != "script":
        return False

    content_type = str(
        tag.get("type", "")
    ).strip()

    return bool(
        JSONLD_TYPE_PATTERN.fullmatch(
            content_type
        )
    )


def _resolve_document_url(
    raw_url: str | None,
    base_url: str,
) -> str | None:

    if raw_url is None:
        return None

    raw_url = str(
        raw_url
    ).strip()

    if not raw_url:
        return None

    try:

        return urljoin(
            base_url,
            raw_url,
        )

    except ValueError:

        return raw_url


def _deduplicate_strings(
    values: Iterable[Any],
) -> list[str]:

    result = []

    seen = set()

    for value in values:

        if value is None:
            continue

        text = str(value)

        if text not in seen:

            seen.add(text)

            result.append(text)

    return result


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class SchemaMarkupBlock:
    """One original structured-data markup block."""

    block_id: str

    page_id: str | None

    page_url: str

    source: str

    format: str

    occurrence_index: int

    raw_markup: str

    markup_hash: str

    parse_status: str

    content_type: str | None

    dom_path: str | None

    schema_types: list[str]

    entity_ids: list[str]

    entity_count: int

    property_count: int

    duplicate_of_block_id: str | None

    parser_name: str

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SchemaEntity:
    """One identified structured-data entity."""

    entity_id: str

    block_id: str

    page_id: str | None

    page_url: str

    source: str

    format: str

    entity_index: int

    schema_types: list[str]

    entity_identifier: str | None

    entity_name: str | None

    parent_entity_id: str | None

    relationship_type: str | None

    property_path: str

    raw_entity: Any

    normalized_entity: dict[str, Any]

    dom_path: str | None

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SchemaProperty:
    """One structured-data property observation."""

    property_id: str

    block_id: str

    entity_id: str

    page_id: str | None

    page_url: str

    source: str

    format: str

    property_index: int

    property_name: str

    property_path: str

    raw_value: Any

    normalized_value: str | None

    value_type: str

    value_is_entity: bool

    referenced_entity_id: str | None

    parent_property_path: str | None

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SchemaRelationship:
    """Relationship between two structured-data entities."""

    relationship_id: str

    block_id: str

    source_entity_id: str

    target_entity_id: str

    relationship_type: str

    property_path: str

    source: str

    page_url: str

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SchemaDiagnostic:
    """Structured-data parsing or extraction diagnostic."""

    diagnostic_id: str

    category: str

    severity: str

    message: str

    page_id: str | None

    page_url: str

    block_id: str | None

    source: str

    format: str | None

    extraction_timestamp: str

    dom_path: str | None = None

    line_number: int | None = None

    column_number: int | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SchemaExtractionResult:
    """Complete structured-data extraction result."""

    page_id: str | None

    page_url: str

    extracted_at: str

    blocks: list[SchemaMarkupBlock] = field(
        default_factory=list
    )

    entities: list[SchemaEntity] = field(
        default_factory=list
    )

    properties: list[SchemaProperty] = field(
        default_factory=list
    )

    relationships: list[SchemaRelationship] = field(
        default_factory=list
    )

    diagnostics: list[SchemaDiagnostic] = field(
        default_factory=list
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    source_html_available: bool = False

    rendered_html_available: bool = False

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# IDENTIFIERS
# ============================================================

def _block_id(
    page_url: str,
    source: str,
    index: int,
    raw_markup: str,
) -> str:

    identity = "|".join([
        page_url,
        source,
        str(index),
        sha256_text(raw_markup),
    ])

    return (
        "schema_block_"
        + sha256_text(identity)[:20]
    )


def _entity_id(
    block_id: str,
    entity_index: int,
    property_path: str,
) -> str:

    identity = "|".join([
        block_id,
        str(entity_index),
        property_path,
    ])

    return (
        "schema_entity_"
        + sha256_text(identity)[:20]
    )


def _property_id(
    entity_id: str,
    property_index: int,
    property_path: str,
) -> str:

    identity = "|".join([
        entity_id,
        str(property_index),
        property_path,
    ])

    return (
        "schema_property_"
        + sha256_text(identity)[:20]
    )


def _relationship_id(
    source_entity_id: str,
    target_entity_id: str,
    relationship_type: str,
    property_path: str,
) -> str:

    identity = "|".join([
        source_entity_id,
        target_entity_id,
        relationship_type,
        property_path,
    ])

    return (
        "schema_relationship_"
        + sha256_text(identity)[:20]
    )


def _diagnostic_id(
    page_url: str,
    category: str,
    source: str,
    index: int,
    message: str,
) -> str:

    identity = "|".join([
        page_url,
        category,
        source,
        str(index),
        message,
    ])

    return (
        "schema_diagnostic_"
        + sha256_text(identity)[:20]
    )


# ============================================================
# DIAGNOSTIC FACTORY
# ============================================================

def _make_diagnostic(
    *,
    page_id: str | None,
    page_url: str,
    category: str,
    severity: str,
    message: str,
    source: str,
    format: str | None,
    index: int,
    block_id: str | None = None,
    dom_path: str | None = None,
    details: dict[str, Any] | None = None,
) -> SchemaDiagnostic:

    return SchemaDiagnostic(
        diagnostic_id=_diagnostic_id(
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
        block_id=block_id,
        source=source,
        format=format,
        extraction_timestamp=utc_now(),
        dom_path=dom_path,
        details=details or {},
    )


# ============================================================
# SCHEMA TYPE AND VALUE HELPERS
# ============================================================

def _extract_schema_types(
    value: Any,
) -> list[str]:

    if isinstance(value, Mapping):

        return _deduplicate_strings(
            _as_list(
                value.get("@type")
            )
        )

    return []


def _extract_entity_identifier(
    value: Any,
) -> str | None:

    if not isinstance(value, Mapping):
        return None

    identifier = value.get("@id")

    if identifier is None:
        return None

    return str(identifier)


def _extract_entity_name(
    value: Any,
) -> str | None:

    if not isinstance(value, Mapping):
        return None

    name = value.get("name")

    if isinstance(name, str):
        return normalize_text(name)

    return None


def _value_type(
    value: Any,
) -> str:

    if value is None:
        return "null"

    if isinstance(value, bool):
        return "boolean"

    if isinstance(value, int):
        return "integer"

    if isinstance(value, float):
        return "number"

    if isinstance(value, str):
        return "string"

    if isinstance(value, list):
        return "array"

    if isinstance(value, Mapping):
        return "object"

    return type(value).__name__


def _normalized_value(
    value: Any,
) -> str | None:

    if value is None:
        return None

    if isinstance(value, str):
        return normalize_text(value)

    if isinstance(value, (int, float, bool)):
        return str(value)

    return _safe_json_value(
        value
    )


# ============================================================
# JSON-LD EXTRACTION
# ============================================================

class _JsonLdParser:
    """Parse JSON-LD while preserving entities and property paths."""

    def __init__(
        self,
        *,
        page_id: str | None,
        page_url: str,
        source: str,
        block_id: str,
        timestamp: str,
    ) -> None:

        self.page_id = page_id

        self.page_url = page_url

        self.source = source

        self.block_id = block_id

        self.timestamp = timestamp

        self.entities = []

        self.properties = []

        self.relationships = []

        self.diagnostics = []

        self.entity_counter = 0

        self.property_counter = 0

        self.visited_objects = set()

        self.node_identifiers = {}

        self.entity_limit_reached = False

        self.property_limit_reached = False

    def _add_entity(
        self,
        value: Mapping[str, Any],
        *,
        parent_entity_id: str | None,
        relationship_type: str | None,
        property_path: str,
        raw_entity: Any,
    ) -> SchemaEntity | None:

        if len(self.entities) >= MAX_ENTITY_COUNT:

            if not self.entity_limit_reached:

                self.entity_limit_reached = True

                self.diagnostics.append(
                    _make_diagnostic(
                        page_id=self.page_id,
                        page_url=self.page_url,
                        category="entity_extraction_limit",
                        severity="warning",
                        message=(
                            "Structured-data entity extraction reached its safety limit."
                        ),
                        source=self.source,
                        format="jsonld",
                        index=len(self.entities) + 1,
                        block_id=self.block_id,
                        details={
                            "limit": MAX_ENTITY_COUNT,
                        },
                    )
                )

            return None

        self.entity_counter += 1

        identifier = _entity_id(
            self.block_id,
            self.entity_counter,
            property_path,
        )

        schema_types = _extract_schema_types(
            value
        )

        entity_identifier = _extract_entity_identifier(
            value
        )

        entity = SchemaEntity(
            entity_id=identifier,
            block_id=self.block_id,
            page_id=self.page_id,
            page_url=self.page_url,
            source=self.source,
            format="jsonld",
            entity_index=self.entity_counter,
            schema_types=schema_types,
            entity_identifier=entity_identifier,
            entity_name=_extract_entity_name(
                value
            ),
            parent_entity_id=parent_entity_id,
            relationship_type=relationship_type,
            property_path=property_path,
            raw_entity=raw_entity,
            normalized_entity=dict(value),
            dom_path=None,
            extraction_timestamp=self.timestamp,
            metadata={
                "context": value.get("@context"),
                "type_count": len(schema_types),
                "has_identifier": entity_identifier is not None,
            },
        )

        self.entities.append(
            entity
        )

        if entity_identifier:

            self.node_identifiers[
                entity_identifier
            ] = identifier

        return entity

    def _add_property(
        self,
        *,
        entity: SchemaEntity,
        name: str,
        path: str,
        value: Any,
        parent_path: str | None,
        referenced_entity_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:

        if len(self.properties) >= MAX_PROPERTY_COUNT:

            if not self.property_limit_reached:

                self.property_limit_reached = True

                self.diagnostics.append(
                    _make_diagnostic(
                        page_id=self.page_id,
                        page_url=self.page_url,
                        category="property_extraction_limit",
                        severity="warning",
                        message=(
                            "Structured-data property extraction reached its safety limit."
                        ),
                        source=self.source,
                        format="jsonld",
                        index=len(self.properties) + 1,
                        block_id=self.block_id,
                        details={
                            "limit": MAX_PROPERTY_COUNT,
                        },
                    )
                )

            return

        self.property_counter += 1

        property_record = SchemaProperty(
            property_id=_property_id(
                entity.entity_id,
                self.property_counter,
                path,
            ),
            block_id=self.block_id,
            entity_id=entity.entity_id,
            page_id=self.page_id,
            page_url=self.page_url,
            source=self.source,
            format="jsonld",
            property_index=self.property_counter,
            property_name=name,
            property_path=path,
            raw_value=value,
            normalized_value=_normalized_value(
                value
            ),
            value_type=_value_type(
                value
            ),
            value_is_entity=isinstance(
                value,
                Mapping,
            ),
            referenced_entity_id=referenced_entity_id,
            parent_property_path=parent_path,
            extraction_timestamp=self.timestamp,
            metadata=metadata or {},
        )

        self.properties.append(
            property_record
        )

    def _add_relationship(
        self,
        source_entity_id: str,
        target_entity_id: str,
        relationship_type: str,
        property_path: str,
    ) -> None:

        self.relationships.append(
            SchemaRelationship(
                relationship_id=_relationship_id(
                    source_entity_id,
                    target_entity_id,
                    relationship_type,
                    property_path,
                ),
                block_id=self.block_id,
                source_entity_id=source_entity_id,
                target_entity_id=target_entity_id,
                relationship_type=relationship_type,
                property_path=property_path,
                source=self.source,
                page_url=self.page_url,
                extraction_timestamp=self.timestamp,
            )
        )

    def walk(
        self,
        value: Any,
        *,
        parent_entity_id: str | None = None,
        relationship_type: str | None = None,
        property_path: str = "$",
        depth: int = 0,
    ) -> None:

        if depth > MAX_PROPERTY_DEPTH:

            self.diagnostics.append(
                _make_diagnostic(
                    page_id=self.page_id,
                    page_url=self.page_url,
                    category="jsonld_depth_limit",
                    severity="warning",
                    message=(
                        "JSON-LD traversal reached the configured depth safety limit."
                    ),
                    source=self.source,
                    format="jsonld",
                    index=len(self.diagnostics) + 1,
                    block_id=self.block_id,
                    details={
                        "property_path": property_path,
                        "maximum_depth": MAX_PROPERTY_DEPTH,
                    },
                )
            )

            return

        if isinstance(value, list):

            for index, item in enumerate(value):

                self.walk(
                    item,
                    parent_entity_id=parent_entity_id,
                    relationship_type=relationship_type,
                    property_path=(
                        f"{property_path}[{index}]"
                    ),
                    depth=depth + 1,
                )

            return

        if not isinstance(value, Mapping):
            return

        object_identity = id(value)

        if object_identity in self.visited_objects:
            return

        self.visited_objects.add(
            object_identity
        )

        entity = self._add_entity(
            value,
            parent_entity_id=parent_entity_id,
            relationship_type=relationship_type,
            property_path=property_path,
            raw_entity=value,
        )

        if entity is None:
            return

        if parent_entity_id:

            self._add_relationship(
                parent_entity_id,
                entity.entity_id,
                relationship_type or "nested_entity",
                property_path,
            )

        for key, property_value in value.items():

            property_name = str(key)

            if property_name in {
                "@context",
                "@type",
                "@id",
            }:
                continue

            current_path = (
                f"{property_path}.{property_name}"
            )

            self._add_property(
                entity=entity,
                name=property_name,
                path=current_path,
                value=property_value,
                parent_path=property_path,
            )

            if isinstance(property_value, Mapping):

                target = self.walk_nested(
                    property_value,
                    parent_entity_id=entity.entity_id,
                    relationship_type=property_name,
                    property_path=current_path,
                    depth=depth + 1,
                )

                if target is not None:

                    self.properties[-1].referenced_entity_id = (
                        target
                    )

            elif isinstance(property_value, list):

                for index, item in enumerate(
                    property_value
                ):

                    if isinstance(item, Mapping):

                        self.walk_nested(
                            item,
                            parent_entity_id=entity.entity_id,
                            relationship_type=property_name,
                            property_path=(
                                f"{current_path}[{index}]"
                            ),
                            depth=depth + 1,
                        )

    def walk_nested(
        self,
        value: Mapping[str, Any],
        *,
        parent_entity_id: str,
        relationship_type: str,
        property_path: str,
        depth: int,
    ) -> str | None:

        if depth > MAX_PROPERTY_DEPTH:
            return None

        existing_identifier = value.get(
            "@id"
        )

        if existing_identifier is not None:

            existing = self.node_identifiers.get(
                str(existing_identifier)
            )

            if existing:

                self._add_relationship(
                    parent_entity_id,
                    existing,
                    relationship_type,
                    property_path,
                )

                return existing

        previous_count = len(
            self.entities
        )

        self.walk(
            value,
            parent_entity_id=parent_entity_id,
            relationship_type=relationship_type,
            property_path=property_path,
            depth=depth,
        )

        if len(self.entities) > previous_count:

            return self.entities[-1].entity_id

        return None


def _parse_jsonld_block(
    *,
    raw_markup: str,
    block: SchemaMarkupBlock,
    page_id: str | None,
    page_url: str,
    source: str,
    timestamp: str,
) -> tuple[
    list[SchemaEntity],
    list[SchemaProperty],
    list[SchemaRelationship],
    list[SchemaDiagnostic],
    str,
]:
    """Parse one JSON-LD script block."""

    entities = []

    properties = []

    relationships = []

    diagnostics = []

    try:

        parsed = json.loads(
            raw_markup
        )

    except json.JSONDecodeError as exc:

        diagnostics.append(
            _make_diagnostic(
                page_id=page_id,
                page_url=page_url,
                category="jsonld_parse_error",
                severity="error",
                message=exc.msg,
                source=source,
                format="jsonld",
                index=block.occurrence_index,
                block_id=block.block_id,
                dom_path=block.dom_path,
                details={
                    "line": exc.lineno,
                    "column": exc.colno,
                    "position": exc.pos,
                    "error": str(exc),
                },
            )
        )

        return (
            entities,
            properties,
            relationships,
            diagnostics,
            "parse_error",
        )

    except (
        TypeError,
        ValueError,
        RecursionError,
    ) as exc:

        diagnostics.append(
            _make_diagnostic(
                page_id=page_id,
                page_url=page_url,
                category="jsonld_parse_error",
                severity="error",
                message=str(exc),
                source=source,
                format="jsonld",
                index=block.occurrence_index,
                block_id=block.block_id,
                dom_path=block.dom_path,
            )
        )

        return (
            entities,
            properties,
            relationships,
            diagnostics,
            "parse_error",
        )

    parser = _JsonLdParser(
        page_id=page_id,
        page_url=page_url,
        source=source,
        block_id=block.block_id,
        timestamp=timestamp,
    )

    parser.walk(
        parsed
    )

    entities.extend(
        parser.entities
    )

    properties.extend(
        parser.properties
    )

    relationships.extend(
        parser.relationships
    )

    diagnostics.extend(
        parser.diagnostics
    )

    if not entities:

        diagnostics.append(
            _make_diagnostic(
                page_id=page_id,
                page_url=page_url,
                category="jsonld_no_entities",
                severity="warning",
                message=(
                    "JSON-LD was valid JSON but no entity objects were extracted."
                ),
                source=source,
                format="jsonld",
                index=block.occurrence_index,
                block_id=block.block_id,
                dom_path=block.dom_path,
            )
        )

    return (
        entities,
        properties,
        relationships,
        diagnostics,
        "parsed",
    )


# ============================================================
# JSON-LD BLOCK DISCOVERY
# ============================================================

def extract_jsonld_blocks(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
    parser_name: str,
    timestamp: str,
) -> tuple[
    list[SchemaMarkupBlock],
    list[SchemaEntity],
    list[SchemaProperty],
    list[SchemaRelationship],
    list[SchemaDiagnostic],
]:
    """Find and parse all JSON-LD script elements."""

    blocks = []

    entities = []

    properties = []

    relationships = []

    diagnostics = []

    seen_hashes = {}

    scripts = [
        tag
        for tag in soup.find_all("script")
        if isinstance(tag, Tag)
        and _is_jsonld_script(tag)
    ]

    for index, tag in enumerate(
        scripts,
        start=1,
    ):

        raw_markup = tag.string

        if raw_markup is None:

            raw_markup = tag.get_text(
                strip=False
            )

        raw_markup = str(
            raw_markup or ""
        )

        markup_hash = sha256_text(
            raw_markup
        )

        block_id = _block_id(
            page_url,
            source,
            index,
            raw_markup,
        )

        duplicate_of = seen_hashes.get(
            markup_hash
        )

        if duplicate_of is None:

            seen_hashes[
                markup_hash
            ] = block_id

        block = SchemaMarkupBlock(
            block_id=block_id,
            page_id=page_id,
            page_url=page_url,
            source=source,
            format="jsonld",
            occurrence_index=index,
            raw_markup=raw_markup,
            markup_hash=markup_hash,
            parse_status="pending",
            content_type=str(
                tag.get("type", "")
            ),
            dom_path=_safe_selector(tag),
            schema_types=[],
            entity_ids=[],
            entity_count=0,
            property_count=0,
            duplicate_of_block_id=duplicate_of,
            parser_name=parser_name,
            extraction_timestamp=timestamp,
            metadata={
                "script_id": tag.get("id"),
                "script_class": _attribute_tokens(
                    tag,
                    "class",
                ),
                "async": tag.has_attr("async"),
                "defer": tag.has_attr("defer"),
            },
        )

        if not raw_markup.strip():

            block.parse_status = "empty"

            diagnostics.append(
                _make_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    category="empty_jsonld_block",
                    severity="warning",
                    message=(
                        "JSON-LD script element is empty."
                    ),
                    source=source,
                    format="jsonld",
                    index=index,
                    block_id=block_id,
                    dom_path=block.dom_path,
                )
            )

            blocks.append(block)

            continue

        (
            block_entities,
            block_properties,
            block_relationships,
            block_diagnostics,
            parse_status,
        ) = _parse_jsonld_block(
            raw_markup=raw_markup,
            block=block,
            page_id=page_id,
            page_url=page_url,
            source=source,
            timestamp=timestamp,
        )

        block.parse_status = parse_status

        block.schema_types = _deduplicate_strings(
            schema_type
            for entity in block_entities
            for schema_type in entity.schema_types
        )

        block.entity_ids = [
            entity.entity_id
            for entity in block_entities
        ]

        block.entity_count = len(
            block_entities
        )

        block.property_count = len(
            block_properties
        )

        entities.extend(
            block_entities
        )

        properties.extend(
            block_properties
        )

        relationships.extend(
            block_relationships
        )

        diagnostics.extend(
            block_diagnostics
        )

        if duplicate_of:

            diagnostics.append(
                _make_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    category="duplicate_schema_block",
                    severity="info",
                    message=(
                        "Identical JSON-LD markup was found more than once."
                    ),
                    source=source,
                    format="jsonld",
                    index=index,
                    block_id=block_id,
                    dom_path=block.dom_path,
                    details={
                        "duplicate_of_block_id": duplicate_of,
                    },
                )
            )

        blocks.append(
            block
        )

    return (
        blocks,
        entities,
        properties,
        relationships,
        diagnostics,
    )


# ============================================================
# MICRODATA VALUE EXTRACTION
# ============================================================

def _microdata_property_value(
    tag: Tag,
) -> tuple[Any, str]:

    name = tag.name.lower()

    if name == "meta":

        return (
            tag.get("content"),
            "content",
        )

    if name in {
        "audio",
        "embed",
        "iframe",
        "img",
        "source",
        "track",
        "video",
    }:

        return (
            tag.get("src"),
            "src",
        )

    if name in {
        "a",
        "area",
        "link",
    }:

        return (
            tag.get("href"),
            "href",
        )

    if name == "object":

        return (
            tag.get("data"),
            "data",
        )

    if name in {
        "data",
        "meter",
        "progress",
    }:

        return (
            tag.get("value"),
            "value",
        )

    if name == "time":

        value = tag.get("datetime")

        if value is not None:
            return value, "datetime"

    if name == "del" or name == "ins":

        value = tag.get("datetime")

        if value is not None:
            return value, "datetime"

    if name == "input":

        return (
            tag.get("value"),
            "value",
        )

    return (
        tag.get_text(
            " ",
            strip=True,
        ),
        "text",
    )


def _microdata_scope_roots(
    soup: BeautifulSoup,
) -> list[Tag]:

    return [
        tag
        for tag in soup.find_all(
            itemscope=True
        )
        if isinstance(tag, Tag)
    ]


def _belongs_to_nested_scope(
    tag: Tag,
    root: Tag,
) -> bool:
    """Check whether a descendant belongs to another item scope."""

    parent = tag.parent

    while isinstance(parent, Tag) and parent is not root:

        if parent.has_attr("itemscope"):
            return True

        parent = parent.parent

    return False


def _find_itemref_elements(
    soup: BeautifulSoup,
    root: Tag,
) -> list[Tag]:
    """Resolve Microdata itemref IDs within the parsed document."""

    results = []

    seen = set()

    for identifier in _attribute_tokens(
        root,
        "itemref",
    ):

        for candidate in soup.find_all(
            id=identifier
        ):

            if not isinstance(candidate, Tag):
                continue

            marker = id(candidate)

            if marker not in seen:

                seen.add(marker)

                results.append(candidate)

    return results


# ============================================================
# MICRODATA ENTITY AND PROPERTY EXTRACTION
# ============================================================

def extract_microdata(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
    timestamp: str,
) -> tuple[
    list[SchemaMarkupBlock],
    list[SchemaEntity],
    list[SchemaProperty],
    list[SchemaRelationship],
    list[SchemaDiagnostic],
]:
    """Extract Microdata scopes and property relationships."""

    blocks = []

    entities = []

    properties = []

    relationships = []

    diagnostics = []

    roots = _microdata_scope_roots(
        soup
    )

    entity_by_tag = {}

    entity_by_id = {}

    # --------------------------------------------------------
    # First pass: identify all item scopes.
    # --------------------------------------------------------

    for index, root in enumerate(
        roots,
        start=1,
    ):

        raw_markup = str(
            root
        )

        block_id = _block_id(
            page_url,
            source,
            index,
            raw_markup,
        )

        identifier = _entity_id(
            block_id,
            index,
            "$",
        )

        item_types = _attribute_tokens(
            root,
            "itemtype",
        )

        item_identifier = root.get(
            "itemid"
        )

        entity = SchemaEntity(
            entity_id=identifier,
            block_id=block_id,
            page_id=page_id,
            page_url=page_url,
            source=source,
            format="microdata",
            entity_index=index,
            schema_types=item_types,
            entity_identifier=(
                str(item_identifier)
                if item_identifier is not None
                else None
            ),
            entity_name=None,
            parent_entity_id=None,
            relationship_type=None,
            property_path="$",
            raw_entity=raw_markup,
            normalized_entity={
                "itemtype": item_types,
                "itemid": item_identifier,
                "itemref": _attribute_tokens(
                    root,
                    "itemref",
                ),
            },
            dom_path=_safe_selector(root),
            extraction_timestamp=timestamp,
            metadata={
                "itemscope": True,
                "itemprop": _attribute_tokens(
                    root,
                    "itemprop",
                ),
            },
        )

        entity_by_tag[
            id(root)
        ] = entity

        if item_identifier:

            entity_by_id[
                str(item_identifier)
            ] = entity

        entities.append(
            entity
        )

        blocks.append(
            SchemaMarkupBlock(
                block_id=block_id,
                page_id=page_id,
                page_url=page_url,
                source=source,
                format="microdata",
                occurrence_index=index,
                raw_markup=raw_markup,
                markup_hash=sha256_text(
                    raw_markup
                ),
                parse_status="parsed",
                content_type=None,
                dom_path=_safe_selector(root),
                schema_types=item_types,
                entity_ids=[identifier],
                entity_count=1,
                property_count=0,
                duplicate_of_block_id=None,
                parser_name="BeautifulSoup",
                extraction_timestamp=timestamp,
                metadata={
                    "itemid": item_identifier,
                },
            )
        )

    # --------------------------------------------------------
    # Second pass: extract properties and relationships.
    # --------------------------------------------------------

    property_index = 0

    for root in roots:

        entity = entity_by_tag[
            id(root)
        ]

        candidate_elements = [
            element
            for element in root.find_all(True)
            if isinstance(element, Tag)
            and element.has_attr("itemprop")
            and not _belongs_to_nested_scope(
                element,
                root,
            )
        ]

        # itemref properties are also part of the item.
        referenced_elements = _find_itemref_elements(
            soup,
            root,
        )

        for referenced_root in referenced_elements:

            candidates = [
                referenced_root,
                *[
                    child
                    for child in referenced_root.find_all(True)
                    if isinstance(child, Tag)
                ],
            ]

            for candidate in candidates:

                if candidate.has_attr("itemprop"):

                    candidate_elements.append(
                        candidate
                    )

        seen_elements = set()

        for tag in candidate_elements:

            if id(tag) in seen_elements:
                continue

            seen_elements.add(
                id(tag)
            )

            property_names = _attribute_tokens(
                tag,
                "itemprop",
            )

            if not property_names:
                continue

            nested_scope = (
                tag.has_attr("itemscope")
            )

            nested_entity = (
                entity_by_tag.get(
                    id(tag)
                )
                if nested_scope
                else None
            )

            raw_value, value_source = (
                _microdata_property_value(
                    tag
                )
            )

            if nested_entity:

                raw_value = {
                    "entity_id": nested_entity.entity_id,
                    "itemtype": nested_entity.schema_types,
                    "itemid": nested_entity.entity_identifier,
                }

            elif isinstance(raw_value, str):

                raw_value = normalize_text(
                    raw_value
                )

            for property_name in property_names:

                property_index += 1

                property_path = (
                    f"$.{property_name}"
                    f"[{property_index}]"
                )

                properties.append(
                    SchemaProperty(
                        property_id=_property_id(
                            entity.entity_id,
                            property_index,
                            property_path,
                        ),
                        block_id=entity.block_id,
                        entity_id=entity.entity_id,
                        page_id=page_id,
                        page_url=page_url,
                        source=source,
                        format="microdata",
                        property_index=property_index,
                        property_name=property_name,
                        property_path=property_path,
                        raw_value=raw_value,
                        normalized_value=_normalized_value(
                            raw_value
                        ),
                        value_type=_value_type(
                            raw_value
                        ),
                        value_is_entity=(
                            nested_entity is not None
                        ),
                        referenced_entity_id=(
                            nested_entity.entity_id
                            if nested_entity
                            else None
                        ),
                        parent_property_path="$",
                        extraction_timestamp=timestamp,
                        metadata={
                            "value_source": value_source,
                            "dom_path": _safe_selector(
                                tag
                            ),
                            "itemprop_tokens": property_names,
                            "is_nested_scope": nested_scope,
                        },
                    )
                )

                if nested_entity:

                    nested_entity.parent_entity_id = (
                        entity.entity_id
                    )

                    nested_entity.relationship_type = (
                        property_name
                    )

                    relationships.append(
                        SchemaRelationship(
                            relationship_id=_relationship_id(
                                entity.entity_id,
                                nested_entity.entity_id,
                                property_name,
                                property_path,
                            ),
                            block_id=entity.block_id,
                            source_entity_id=entity.entity_id,
                            target_entity_id=nested_entity.entity_id,
                            relationship_type=property_name,
                            property_path=property_path,
                            source=source,
                            page_url=page_url,
                            extraction_timestamp=timestamp,
                        )
                    )

        block = next(
            (
                item
                for item in blocks
                if item.block_id == entity.block_id
            ),
            None,
        )

        if block:

            block.property_count = sum(
                1
                for item in properties
                if item.entity_id == entity.entity_id
            )

    # --------------------------------------------------------
    # Diagnose incomplete item declarations.
    # --------------------------------------------------------

    for index, root in enumerate(
        roots,
        start=1,
    ):

        if not root.has_attr("itemtype"):

            diagnostics.append(
                _make_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    category="microdata_missing_itemtype",
                    severity="warning",
                    message=(
                        "Microdata item scope has no itemtype attribute."
                    ),
                    source=source,
                    format="microdata",
                    index=index,
                    dom_path=_safe_selector(root),
                )
            )

    return (
        blocks,
        entities,
        properties,
        relationships,
        diagnostics,
    )


# ============================================================
# RDFa VALUE EXTRACTION
# ============================================================

def _rdfa_property_value(
    tag: Tag,
) -> tuple[Any, str]:

    for attribute in (
        "content",
        "datetime",
        "value",
        "resource",
        "href",
        "src",
    ):

        if tag.has_attr(attribute):

            return (
                tag.get(attribute),
                attribute,
            )

    return (
        normalize_text(
            tag.get_text(
                " ",
                strip=True,
            )
        ),
        "text",
    )


def _rdfa_context(
    soup: BeautifulSoup,
) -> dict[str, Any]:

    prefixes = {}

    vocabularies = []

    for tag in soup.find_all(True):

        if tag.has_attr("prefix"):

            tokens = _attribute_tokens(
                tag,
                "prefix",
            )

            for index in range(
                0,
                len(tokens) - 1,
                2,
            ):

                prefix = tokens[index].rstrip(":")

                uri = tokens[index + 1]

                prefixes[prefix] = uri

        if tag.has_attr("vocab"):

            vocab = str(
                tag.get("vocab", "")
            ).strip()

            if vocab:
                vocabularies.append(vocab)

    return {
        "prefixes": prefixes,
        "vocabularies": _deduplicate_strings(
            vocabularies
        ),
    }


# ============================================================
# RDFa EXTRACTION
# ============================================================

def extract_rdfa(
    soup: BeautifulSoup,
    *,
    page_id: str | None,
    page_url: str,
    source: str,
    timestamp: str,
) -> tuple[
    list[SchemaMarkupBlock],
    list[SchemaEntity],
    list[SchemaProperty],
    list[SchemaRelationship],
    list[SchemaDiagnostic],
]:
    """Extract RDFa entities, properties and relationships."""

    blocks = []

    entities = []

    properties = []

    relationships = []

    diagnostics = []

    context = _rdfa_context(
        soup
    )

    # Elements declaring RDFa types.
    roots = [
        tag
        for tag in soup.find_all(True)
        if (
            isinstance(tag, Tag)
            and (
                tag.has_attr("typeof")
                or tag.has_attr("about")
                or tag.has_attr("typeof")
                or tag.has_attr("resource")
                or tag.has_attr("property")
                or tag.has_attr("rel")
                or tag.has_attr("rev")
            )
        )
    ]

    entity_by_tag = {}

    property_index = 0

    # --------------------------------------------------------
    # Identify RDFa entities.
    # --------------------------------------------------------

    for index, root in enumerate(
        roots,
        start=1,
    ):

        types = _attribute_tokens(
            root,
            "typeof",
        )

        about = root.get(
            "about"
        )

        resource = root.get(
            "resource"
        )

        entity_reference = (
            about
            if about is not None
            else resource
        )

        raw_markup = str(
            root
        )

        block_id = _block_id(
            page_url,
            source,
            index,
            raw_markup,
        )

        identifier = _entity_id(
            block_id,
            index,
            "$",
        )

        entity = SchemaEntity(
            entity_id=identifier,
            block_id=block_id,
            page_id=page_id,
            page_url=page_url,
            source=source,
            format="rdfa",
            entity_index=index,
            schema_types=types,
            entity_identifier=(
                str(entity_reference)
                if entity_reference is not None
                else None
            ),
            entity_name=None,
            parent_entity_id=None,
            relationship_type=None,
            property_path="$",
            raw_entity=raw_markup,
            normalized_entity={
                "typeof": types,
                "about": about,
                "resource": resource,
                "vocab": root.get("vocab"),
                "prefix": root.get("prefix"),
                "lang": root.get("lang"),
            },
            dom_path=_safe_selector(root),
            extraction_timestamp=timestamp,
            metadata={
                "typeof": types,
                "property": _attribute_tokens(
                    root,
                    "property",
                ),
                "rel": _attribute_tokens(
                    root,
                    "rel",
                ),
                "rev": _attribute_tokens(
                    root,
                    "rev",
                ),
            },
        )

        entity_by_tag[
            id(root)
        ] = entity

        if types or about is not None or resource is not None:

            entities.append(
                entity
            )

            blocks.append(
                SchemaMarkupBlock(
                    block_id=block_id,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    format="rdfa",
                    occurrence_index=index,
                    raw_markup=raw_markup,
                    markup_hash=sha256_text(
                        raw_markup
                    ),
                    parse_status="parsed",
                    content_type=None,
                    dom_path=_safe_selector(root),
                    schema_types=types,
                    entity_ids=[identifier],
                    entity_count=1,
                    property_count=0,
                    duplicate_of_block_id=None,
                    parser_name="BeautifulSoup",
                    extraction_timestamp=timestamp,
                    metadata={
                        **context,
                    },
                )
            )

    # --------------------------------------------------------
    # Extract RDFa properties and rel/rev relationships.
    # --------------------------------------------------------

    for root in roots:

        entity = entity_by_tag.get(
            id(root)
        )

        if entity is None:
            continue

        property_names = _attribute_tokens(
            root,
            "property",
        )

        relationship_names = _attribute_tokens(
            root,
            "rel",
        )

        reverse_names = _attribute_tokens(
            root,
            "rev",
        )

        if not (
            property_names
            or relationship_names
            or reverse_names
        ):
            continue

        raw_value, value_source = (
            _rdfa_property_value(
                root
            )
        )

        if isinstance(raw_value, str):

            raw_value = normalize_text(
                raw_value
            )

        for property_name in property_names:

            property_index += 1

            path = (
                f"$.{property_name}"
                f"[{property_index}]"
            )

            properties.append(
                SchemaProperty(
                    property_id=_property_id(
                        entity.entity_id,
                        property_index,
                        path,
                    ),
                    block_id=entity.block_id,
                    entity_id=entity.entity_id,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    format="rdfa",
                    property_index=property_index,
                    property_name=property_name,
                    property_path=path,
                    raw_value=raw_value,
                    normalized_value=_normalized_value(
                        raw_value
                    ),
                    value_type=_value_type(
                        raw_value
                    ),
                    value_is_entity=False,
                    referenced_entity_id=None,
                    parent_property_path="$",
                    extraction_timestamp=timestamp,
                    metadata={
                        "value_source": value_source,
                        "dom_path": _safe_selector(root),
                        "datatype": root.get("datatype"),
                        "content": root.get("content"),
                        "lang": root.get("lang"),
                        "prefixes": context["prefixes"],
                        "vocab": root.get("vocab"),
                    },
                )
            )

        # RDFa rel and rev declarations are retained as
        # property observations. Their target can be a URI
        # rather than an entity represented in this document.

        for relationship_type in (
            relationship_names + reverse_names
        ):

            property_index += 1

            is_reverse = (
                relationship_type in reverse_names
            )

            relationship_value = (
                root.get("resource")
                or root.get("href")
                or root.get("src")
            )

            path = (
                f"$.{relationship_type}"
                f"[{property_index}]"
            )

            properties.append(
                SchemaProperty(
                    property_id=_property_id(
                        entity.entity_id,
                        property_index,
                        path,
                    ),
                    block_id=entity.block_id,
                    entity_id=entity.entity_id,
                    page_id=page_id,
                    page_url=page_url,
                    source=source,
                    format="rdfa",
                    property_index=property_index,
                    property_name=relationship_type,
                    property_path=path,
                    raw_value=relationship_value,
                    normalized_value=_normalized_value(
                        relationship_value
                    ),
                    value_type=_value_type(
                        relationship_value
                    ),
                    value_is_entity=False,
                    referenced_entity_id=None,
                    parent_property_path="$",
                    extraction_timestamp=timestamp,
                    metadata={
                        "relationship_direction": (
                            "reverse"
                            if is_reverse
                            else "forward"
                        ),
                        "target_uri": relationship_value,
                        "typeof": _attribute_tokens(
                            root,
                            "typeof",
                        ),
                    },
                )
            )

    # --------------------------------------------------------
    # Update block property counts.
    # --------------------------------------------------------

    for block in blocks:

        block.property_count = sum(
            1
            for item in properties
            if item.block_id == block.block_id
        )

    # --------------------------------------------------------
    # RDFa diagnostics.
    # --------------------------------------------------------

    for index, root in enumerate(
        roots,
        start=1,
    ):

        if (
            root.has_attr("property")
            and not (
                root.has_attr("content")
                or root.has_attr("resource")
                or root.has_attr("href")
                or root.has_attr("src")
            )
            and not normalize_text(
                root.get_text(
                    " ",
                    strip=True,
                )
            )
        ):

            diagnostics.append(
                _make_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    category="rdfa_empty_property",
                    severity="warning",
                    message=(
                        "RDFa property has no observable value."
                    ),
                    source=source,
                    format="rdfa",
                    index=index,
                    dom_path=_safe_selector(root),
                )
            )

    return (
        blocks,
        entities,
        properties,
        relationships,
        diagnostics,
    )


# ============================================================
# SOURCE / RENDERED COMPARISON
# ============================================================

def compare_schema_observations(
    source_blocks: list[SchemaMarkupBlock],
    rendered_blocks: list[SchemaMarkupBlock],
) -> dict[str, Any]:
    """Compare markup block counts and fingerprints."""

    def signature(
        block: SchemaMarkupBlock,
    ) -> tuple[str, str]:

        return (
            block.format,
            block.markup_hash,
        )

    source_signatures = [
        signature(item)
        for item in source_blocks
    ]

    rendered_signatures = [
        signature(item)
        for item in rendered_blocks
    ]

    source_counts = Counter(
        source_signatures
    )

    rendered_counts = Counter(
        rendered_signatures
    )

    added = []

    removed = []

    for key in dict.fromkeys(
        source_signatures + rendered_signatures
    ):

        difference = (
            rendered_counts[key]
            - source_counts[key]
        )

        if difference > 0:

            added.extend(
                [key] * difference
            )

        elif difference < 0:

            removed.extend(
                [key] * abs(difference)
            )

    return {
        "source_block_count": len(
            source_blocks
        ),
        "rendered_block_count": len(
            rendered_blocks
        ),
        "added_block_count": len(added),
        "removed_block_count": len(removed),
        "sequence_changed": (
            source_signatures != rendered_signatures
        ),
        "added_in_rendered": [
            {
                "format": item[0],
                "markup_hash": item[1],
            }
            for item in added
        ],
        "missing_from_rendered": [
            {
                "format": item[0],
                "markup_hash": item[1],
            }
            for item in removed
        ],
    }


# ============================================================
# SUMMARY
# ============================================================

def build_schema_summary(
    blocks: list[SchemaMarkupBlock],
    entities: list[SchemaEntity],
    properties: list[SchemaProperty],
    relationships: list[SchemaRelationship],
    diagnostics: list[SchemaDiagnostic],
) -> dict[str, Any]:

    return {
        "total_markup_blocks": len(blocks),
        "total_entities": len(entities),
        "total_properties": len(properties),
        "total_relationships": len(relationships),
        "total_diagnostics": len(diagnostics),
        "jsonld_blocks": sum(
            1
            for item in blocks
            if item.format == "jsonld"
        ),
        "microdata_blocks": sum(
            1
            for item in blocks
            if item.format == "microdata"
        ),
        "rdfa_blocks": sum(
            1
            for item in blocks
            if item.format == "rdfa"
        ),
        "parsed_blocks": sum(
            1
            for item in blocks
            if item.parse_status == "parsed"
        ),
        "failed_blocks": sum(
            1
            for item in blocks
            if item.parse_status == "parse_error"
        ),
        "empty_blocks": sum(
            1
            for item in blocks
            if item.parse_status == "empty"
        ),
        "duplicate_blocks": sum(
            1
            for item in blocks
            if item.duplicate_of_block_id is not None
        ),
        "schema_type_counts": dict(
            Counter(
                schema_type
                for entity in entities
                for schema_type in entity.schema_types
            )
        ),
        "format_entity_counts": dict(
            Counter(
                entity.format
                for entity in entities
            )
        ),
        "format_property_counts": dict(
            Counter(
                prop.format
                for prop in properties
            )
        ),
        "diagnostic_category_counts": dict(
            Counter(
                item.category
                for item in diagnostics
            )
        ),
        "severity_counts": dict(
            Counter(
                item.severity
                for item in diagnostics
            )
        ),
        "unique_schema_types": sorted({
            schema_type
            for entity in entities
            for schema_type in entity.schema_types
        }),
    }


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class SchemaExtractor:
    """
    Extract structured data from source and rendered HTML.

    The module preserves raw markup and separates:
    - markup blocks
    - entities
    - properties
    - relationships
    - diagnostics

    No external context resolution or network requests occur.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
    ) -> None:

        if not isinstance(parser, str) or not parser.strip():

            raise ValueError(
                "parser must be a non-empty string."
            )

        self.parser = parser.strip()

    def _extract_document(
        self,
        *,
        html: str,
        page_url: str,
        page_id: str | None,
        source: str,
        timestamp: str,
    ) -> tuple[
        list[SchemaMarkupBlock],
        list[SchemaEntity],
        list[SchemaProperty],
        list[SchemaRelationship],
        list[SchemaDiagnostic],
    ]:

        soup = BeautifulSoup(
            html,
            self.parser,
        )

        results = (
            [],
            [],
            [],
            [],
            [],
        )

        # ----------------------------------------------------
        # JSON-LD
        # ----------------------------------------------------

        jsonld_results = extract_jsonld_blocks(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
            parser_name=self.parser,
            timestamp=timestamp,
        )

        for target, incoming in zip(
            results,
            jsonld_results,
        ):

            target.extend(
                incoming
            )

        # ----------------------------------------------------
        # Microdata
        # ----------------------------------------------------

        microdata_results = extract_microdata(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
            timestamp=timestamp,
        )

        for target, incoming in zip(
            results,
            microdata_results,
        ):

            target.extend(
                incoming
            )

        # ----------------------------------------------------
        # RDFa
        # ----------------------------------------------------

        rdfa_results = extract_rdfa(
            soup,
            page_id=page_id,
            page_url=page_url,
            source=source,
            timestamp=timestamp,
        )

        for target, incoming in zip(
            results,
            rdfa_results,
        ):

            target.extend(
                incoming
            )

        return results

    def extract(
        self,
        *,
        page_url: str,
        page_id: str | None = None,
        html: str | bytes | None = None,
        response: Any = None,
        rendered_html: str | bytes | None = None,
        rendered: Any = None,
    ) -> SchemaExtractionResult:
        """
        Extract all supported structured-data formats.

        html:
            Original HTTP/source HTML.

        response:
            Compatible fetcher response object.

        rendered_html:
            Browser-rendered DOM HTML.

        rendered:
            Compatible renderer result object.
        """

        if not page_url:

            raise ValueError(
                "page_url is required."
            )

        extracted_at = utc_now()

        all_blocks = []

        all_entities = []

        all_properties = []

        all_relationships = []

        all_diagnostics = []

        source_available = False

        rendered_available = False

        # ----------------------------------------------------
        # Source HTML
        # ----------------------------------------------------

        source_html = _extract_html(
            html
        )

        if source_html is None:

            source_html = _extract_html(
                response
            )

        source_blocks = []

        source_entities = []

        source_properties = []

        source_relationships = []

        source_diagnostics = []

        if source_html is not None:

            source_available = True

            try:

                (
                    source_blocks,
                    source_entities,
                    source_properties,
                    source_relationships,
                    source_diagnostics,
                ) = self._extract_document(
                    html=source_html,
                    page_url=page_url,
                    page_id=page_id,
                    source="source_html",
                    timestamp=extracted_at,
                )

                all_blocks.extend(
                    source_blocks
                )

                all_entities.extend(
                    source_entities
                )

                all_properties.extend(
                    source_properties
                )

                all_relationships.extend(
                    source_relationships
                )

                all_diagnostics.extend(
                    source_diagnostics
                )

            except Exception as exc:

                LOGGER.exception(
                    "Structured-data extraction failed for source HTML."
                )

                all_diagnostics.append(
                    _make_diagnostic(
                        page_id=page_id,
                        page_url=page_url,
                        category="source_schema_extraction_error",
                        severity="error",
                        message=str(exc),
                        source="source_html",
                        format=None,
                        index=1,
                    )
                )

        # ----------------------------------------------------
        # Rendered HTML
        # ----------------------------------------------------

        rendered_value = _extract_html(
            rendered_html
        )

        if rendered_value is None:

            rendered_value = _extract_html(
                rendered
            )

        rendered_blocks = []

        rendered_entities = []

        rendered_properties = []

        rendered_relationships = []

        rendered_diagnostics = []

        if rendered_value is not None:

            rendered_available = True

            try:

                (
                    rendered_blocks,
                    rendered_entities,
                    rendered_properties,
                    rendered_relationships,
                    rendered_diagnostics,
                ) = self._extract_document(
                    html=rendered_value,
                    page_url=page_url,
                    page_id=page_id,
                    source="rendered_html",
                    timestamp=extracted_at,
                )

                all_blocks.extend(
                    rendered_blocks
                )

                all_entities.extend(
                    rendered_entities
                )

                all_properties.extend(
                    rendered_properties
                )

                all_relationships.extend(
                    rendered_relationships
                )

                all_diagnostics.extend(
                    rendered_diagnostics
                )

            except Exception as exc:

                LOGGER.exception(
                    "Structured-data extraction failed for rendered HTML."
                )

                all_diagnostics.append(
                    _make_diagnostic(
                        page_id=page_id,
                        page_url=page_url,
                        category="rendered_schema_extraction_error",
                        severity="error",
                        message=str(exc),
                        source="rendered_html",
                        format=None,
                        index=1,
                    )
                )

        # ----------------------------------------------------
        # Source / rendered comparison
        # ----------------------------------------------------

        if source_available and rendered_available:

            comparison = compare_schema_observations(
                source_blocks,
                rendered_blocks,
            )

            if comparison["sequence_changed"]:

                all_diagnostics.append(
                    _make_diagnostic(
                        page_id=page_id,
                        page_url=page_url,
                        category="source_rendered_schema_difference",
                        severity="info",
                        message=(
                            "Structured-data markup differs between source HTML and rendered HTML."
                        ),
                        source="combined",
                        format=None,
                        index=1,
                        details=comparison,
                    )
                )

        # ----------------------------------------------------
        # Missing source diagnostics
        # ----------------------------------------------------

        if not source_available:

            all_diagnostics.append(
                _make_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    category="source_html_unavailable",
                    severity="warning",
                    message=(
                        "Source HTML was not supplied. Source structured-data extraction was unavailable."
                    ),
                    source="source_html",
                    format=None,
                    index=1,
                )
            )

        if not rendered_available:

            all_diagnostics.append(
                _make_diagnostic(
                    page_id=page_id,
                    page_url=page_url,
                    category="rendered_html_unavailable",
                    severity="info",
                    message=(
                        "Rendered HTML was not supplied. Rendered structured-data extraction was unavailable."
                    ),
                    source="rendered_html",
                    format=None,
                    index=1,
                )
            )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summary = build_schema_summary(
            all_blocks,
            all_entities,
            all_properties,
            all_relationships,
            all_diagnostics,
        )

        # ----------------------------------------------------
        # Extraction status
        # ----------------------------------------------------

        has_errors = any(
            item.severity == "error"
            for item in all_diagnostics
        )

        if has_errors:

            extraction_status = "partial"

        elif not source_available and not rendered_available:

            extraction_status = "partial"

        elif all_diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        return SchemaExtractionResult(
            page_id=page_id,
            page_url=page_url,
            extracted_at=extracted_at,
            blocks=all_blocks,
            entities=all_entities,
            properties=all_properties,
            relationships=all_relationships,
            diagnostics=all_diagnostics,
            summary=summary,
            source_html_available=source_available,
            rendered_html_available=rendered_available,
            extraction_status=extraction_status,
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def extract_page_schema(
    *,
    page_url: str,
    page_id: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    rendered_html: str | bytes | None = None,
    rendered: Any = None,
    parser: str = DEFAULT_PARSER,
) -> SchemaExtractionResult:
    """Convenience function for complete structured-data extraction."""

    extractor = SchemaExtractor(
        parser=parser,
    )

    return extractor.extract(
        page_url=page_url,
        page_id=page_id,
        html=html,
        response=response,
        rendered_html=rendered_html,
        rendered=rendered,
    )


def extract_jsonld_from_html(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[
    list[SchemaMarkupBlock],
    list[SchemaEntity],
    list[SchemaProperty],
    list[SchemaRelationship],
    list[SchemaDiagnostic],
]:
    """Extract JSON-LD blocks from one HTML document."""

    html_value = _extract_html(
        html
    )

    if html_value is None:
        return [], [], [], [], []

    soup = BeautifulSoup(
        html_value,
        parser,
    )

    return extract_jsonld_blocks(
        soup,
        page_id=page_id,
        page_url=page_url,
        source="source_html",
        parser_name=parser,
        timestamp=utc_now(),
    )


def extract_microdata_from_html(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[
    list[SchemaMarkupBlock],
    list[SchemaEntity],
    list[SchemaProperty],
    list[SchemaRelationship],
    list[SchemaDiagnostic],
]:

    html_value = _extract_html(
        html
    )

    if html_value is None:
        return [], [], [], [], []

    soup = BeautifulSoup(
        html_value,
        parser,
    )

    return extract_microdata(
        soup,
        page_id=page_id,
        page_url=page_url,
        source="source_html",
        timestamp=utc_now(),
    )


def extract_rdfa_from_html(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[
    list[SchemaMarkupBlock],
    list[SchemaEntity],
    list[SchemaProperty],
    list[SchemaRelationship],
    list[SchemaDiagnostic],
]:

    html_value = _extract_html(
        html
    )

    if html_value is None:
        return [], [], [], [], []

    soup = BeautifulSoup(
        html_value,
        parser,
    )

    return extract_rdfa(
        soup,
        page_id=page_id,
        page_url=page_url,
        source="source_html",
        timestamp=utc_now(),
    )


def schema_result_to_dict(
    result: SchemaExtractionResult,
) -> dict[str, Any]:
    """Convert the complete result into export-ready dictionaries."""

    return result.to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "SchemaMarkupBlock",
    "SchemaEntity",
    "SchemaProperty",
    "SchemaRelationship",
    "SchemaDiagnostic",
    "SchemaExtractionResult",
    "SchemaExtractor",
    "extract_page_schema",
    "extract_jsonld_from_html",
    "extract_microdata_from_html",
    "extract_rdfa_from_html",
    "extract_jsonld_blocks",
    "extract_microdata",
    "extract_rdfa",
    "compare_schema_observations",
    "build_schema_summary",
    "schema_result_to_dict",
    "normalize_text",
    "sha256_text",
    "utc_now",
]
