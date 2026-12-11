# Substrate collaboration entrypoint

The project keeps its own governing record using the native substrate.
Before changing code or policy, run from the repository root:

    python -m luria_substrate.project_record context --publication PUB-CONTRIBUTOR
    python -m luria_substrate.project_record list

Use `python -m luria_substrate.project_record publications` to discover other
scoped contexts, or `context` without a publication for the full record context.
Use `python -m luria_substrate.project_record show CODE` and `search QUERY`
to inspect the relevant choices, provenance and unresolved questions.
[Working with the native record](docs/project-record.md) explains how to
file and validate a contribution using the native transaction API.

This file is a bootloader, not a separate policy store. The native
working-context view supplies the current record; proposed entries
are not governing instructions.

For orientation, see [handoff](docs/handoff.md), [requirements](docs/requirements.md),
[roadmap](docs/roadmap.md), and the [issue backlog](https://github.com/dmarx/luria-substrate/issues).
