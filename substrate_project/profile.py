# substrate_project/profile.py
"""Codes this project uses for its documentation pages and attribution."""
from luria_substrate.documentation import DocProfile

CATALOG = "docs/README.md"
GOVERNANCE = "docs/governance.md"

PROFILE = DocProfile(
    section_type="DOCUMENTATION-SECTION",
    path_field="documentation-path",
    reason_field="unattributed-reason",
    attribution="attributed-to",
    catalog_binding="DOCUMENTATION-CATALOG",
    page_prefix="PAGE/",
    generated=frozenset((CATALOG, GOVERNANCE)),
    current_standing="Active",
)
