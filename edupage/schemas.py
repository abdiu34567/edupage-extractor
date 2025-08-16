# edupage/schemas.py
from typing import Any, Dict

# ---- JSON Schemas ----
EDU_PAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "meta": {
            "type": "object",
            "properties": {
                "book_id": {"type": "string"},
                "unit_label": {"type": "string"},
                "page_number": {"type": "string"},
            },
            "required": ["book_id", "unit_label", "page_number"],
        },
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "subtitle": {"type": "string"},
                    "regions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string", "enum": ["grid"]},
                                "columns": {
                                    "type": "integer",
                                    "minimum": 1,
                                    "maximum": 3,
                                },
                                "rows": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "cells": {
                                                "type": "array",
                                                "minItems": 1,
                                                "maxItems": 3,
                                                "items": {
                                                    "type": "object",
                                                    "properties": {
                                                        "spans": {
                                                            "type": "array",
                                                            "minItems": 1,
                                                            "items": {
                                                                "type": "object",
                                                                "properties": {
                                                                    "kind": {
                                                                        "type": "string",
                                                                        "enum": [
                                                                            "text",
                                                                            "blank",
                                                                        ],
                                                                    },
                                                                    "text": {
                                                                        "type": "string"
                                                                    },
                                                                },
                                                                "required": ["kind"],
                                                            },
                                                        }
                                                    },
                                                    "required": ["spans"],
                                                },
                                            }
                                        },
                                        "required": ["cells"],
                                    },
                                },
                            },
                            "required": ["type", "columns", "rows"],
                        },
                    },
                },
                "required": ["title", "regions"],
            },
        },
        "footer": {
            "type": "object",
            "properties": {
                "logo_text": {"type": "string"},
                "slogan": {"type": "string"},
                "book_info": {"type": "string"},
                "page_no": {"type": "string"},
            },
            "required": ["book_info", "page_no"],
        },
    },
    "required": ["meta", "sections", "footer"],
}


HEADER_ONLY_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "headings": {"type": "array", "items": {"type": "string"}},
        "book_id": {"type": "string"},
        "unit_label": {"type": "string"},
        "page_number": {"type": "string"},
    },
    "required": ["headings"],
}

# ---- sanitizers ----
_UNSUPPORTED_KEYS = {
    "additionalProperties",
    "unevaluatedProperties",
    "patternProperties",
    "$schema",
    "$id",
    "$defs",
    "definitions",
}


def _coerce_sets_to_lists(x):
    if isinstance(x, dict):
        return {k: _coerce_sets_to_lists(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_coerce_sets_to_lists(v) for v in x]
    if isinstance(x, set):
        return [_coerce_sets_to_lists(v) for v in x]
    return x


def _strip_unsupported_schema_keys(x):
    if isinstance(x, dict):
        return {
            k: _strip_unsupported_schema_keys(v)
            for k, v in x.items()
            if k not in _UNSUPPORTED_KEYS
        }
    if isinstance(x, list):
        return [_strip_unsupported_schema_keys(v) for v in x]
    return x


def sanitize_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    return _strip_unsupported_schema_keys(_coerce_sets_to_lists(schema))
