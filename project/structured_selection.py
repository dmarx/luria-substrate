"""Compatibility imports for the earlier project structured-selection pilot.

The bounded selection/realization adapter is shared by native row publication.
The immutable fragment capture convention is still a pilot, not a new kind.
"""
from luria_substrate.structured_selection import (
    FORMAT, digest, validate_passages, capture_selection, stage_capture,
    read_capture, freshness, render,
)
