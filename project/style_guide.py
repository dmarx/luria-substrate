"""Native classification and maintained view validation for the style guide.

The rules themselves live in the governing entries. No duplicate prose.
"""
from luria_substrate.journal import JournalError

FIELD = "style-guide"
CODE = "PUB-STYLE-GUIDE"
KINDS = ("PRINCIPLE", "GUIDELINE", "DECISION")
SECTIONS = (("Active", "Rules in force"), ("Proposed", "Proposed rules — not in force"))


def selection(record):
    oid = record.resolve(CODE)
    if oid is None:
        return None
    from luria_substrate.publication_profiles import select
    return select(record, oid)


def validate_style_guide(record):
    oid = record.resolve(CODE)
    field = record.resolve(FIELD)
    if oid is None and field is None:
        return  # historical journal before introduction
    if oid is None or field is None:
        raise JournalError("incomplete native style guide")
    from luria_substrate.publication_profiles import specification
    _, spec = specification(record, oid)
    if spec.get("scope") != "views" or len(spec["sections"]) != len(SECTIONS):
        raise JournalError("style guide needs active and proposed views")
    for section, (standing, title) in zip(spec["sections"], SECTIONS):
        if section["title"] != title:
            raise JournalError("style guide section standing label differs")
        preview = record.preview(section["view"])
        if preview.status != "ok":
            raise JournalError("blocked style guide")
        status = record.resolve(standing)
        expected = {member for kind in KINDS for _, member in record.lookup("type_members", (record.resolve(kind),))
                    if record.get(member).data["standing"] == status
                    and record.get(member).data["properties"].get(field) is True}
        actual = [member for q in preview.manifest["queries"].values() for member in q["members"]]
        # Only query segments are permitted, so a manually included rule
        # cannot slip into the wrong standing section or omit provenance.
        view = record.get(section["view"]).data["realization"]["segments"]
        if any(row[2] != "query" for row in view) or set(actual) != expected or len(actual) != len(expected):
            raise JournalError("style guide membership differs from tagged standing rules")
