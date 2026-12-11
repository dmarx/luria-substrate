# luria_substrate/documentation/profile.py
"""Caller-supplied vocabulary for documentation pages and attribution."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from ..journal import JournalError


@dataclass(frozen=True)
class DocProfile:
    """Codes of the record objects that the documentation tooling reads.

    The objects themselves are ordinary ontology definitions in the
    caller's record: a section type with a route field and an optional
    reason field, an attribution predicate whose target types decide what
    a section may be attributed to, and a query binding over the section
    type. ``current_standing``, if given, makes the audit report
    attributions whose target has any other standing term.
    """
    section_type: str
    path_field: str
    reason_field: str
    attribution: str
    catalog_binding: str
    page_prefix: str = "PAGE/"
    generated: frozenset[str] = frozenset()
    current_standing: str | None = None

    def route(self, path):
        """Generic route shape; a project may impose a stricter policy."""
        pure = PurePosixPath(path)
        if (path in self.generated or pure.is_absolute() or ".." in pure.parts
                or pure.suffix != ".md" or str(pure) != path):
            raise JournalError(f"invalid authored documentation route: {path}")
        return path


def resolve(record, code):
    oid = record.resolve(code)
    if oid is None:
        raise JournalError(f"unknown code: {code}")
    return oid


def members(record, type_code):
    return {oid for _, oid in record.lookup("type_members", (resolve(record, type_code),))}
