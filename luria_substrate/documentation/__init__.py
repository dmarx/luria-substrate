# luria_substrate/documentation/__init__.py
"""Reusable documentation tooling: pages as native views over sections.

Every vocabulary code comes from a DocProfile supplied by the caller. This
package defines no ontology and imports no project configuration.
"""
from .profile import DocProfile, members, resolve
from .sections import (
    attribution_edges, audit, documented_by, heading, page_sections, pages,
    split_sections, stage_sections)
from .authoring import attribute, stage_attribution, stage_page, write_document
from .publish import build

__all__ = [
    "DocProfile", "attribute", "attribution_edges", "audit", "build", "documented_by",
    "heading", "members", "page_sections", "pages", "resolve", "split_sections",
    "stage_attribution", "stage_page", "stage_sections", "write_document",
]
