"""Checked, narrow boundary for the version-5 material selection result."""
from typing import TypedDict

class MaterialSelection(TypedDict):
    query: str
    query_revision: int
    binding_revision: int
    members: list[str]

def material_selection(value: object) -> MaterialSelection:
    if not isinstance(value, dict):
        raise TypeError("material selection must be a mapping")
    query: object = value.get("query")
    qrev: object = value.get("query_revision")
    brev: object = value.get("binding_revision")
    members: object = value.get("members")
    if not isinstance(query, str) or not isinstance(qrev, int) or not isinstance(brev, int):
        raise TypeError("material selection requires query ID and revision pins")
    if not isinstance(members, list):
        raise TypeError("material selection requires a list of identity strings")
    checked: list[str] = []
    for member in members:
        if not isinstance(member, str):
            raise TypeError("material selection member must be an identity string")
        checked.append(member)
    return {"query": query, "query_revision": qrev, "binding_revision": brev, "members": checked}
