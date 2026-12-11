# luria_substrate/documentation/publish.py
"""Write or check rendered Markdown against a native record."""
from __future__ import annotations

from pathlib import Path

from ..journal import JournalError


def build(root, record, render, *, stamp, check_only=False):
    """Publish ``render(record)`` (route -> text) below ``root``, each prefixed by ``stamp``.

    A stamped file in a published directory without a current output is an
    orphan. With ``check_only`` nothing is written and stale routes raise.
    """
    root = Path(root)
    outputs = {path: stamp + text for path, text in render(record).items()}
    marker = stamp.encode("utf-8")
    directories = {(root / path).parent for path in outputs}
    published = {path for directory in directories for path in directory.glob("*.md")}
    orphaned = sorted(name for path in published if path.is_file()
                      and (name := path.relative_to(root).as_posix()) not in outputs
                      and path.read_bytes().startswith(marker))
    if orphaned:
        raise JournalError("orphaned generated documentation: " + ", ".join(orphaned))
    stale = []
    for name, text in sorted(outputs.items()):
        path = root / name
        raw = text.encode("utf-8")
        if path.is_file() and path.read_bytes() == raw:
            continue
        if check_only:
            stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
    if stale:
        raise JournalError("stale documentation: " + ", ".join(stale))
