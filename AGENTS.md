# Substrate collaboration entrypoint

The project keeps its own governing record using the native substrate.
Before changing code or policy, run from the repository root:

    python -m luria_substrate.project_record publish PUB-CONTRIBUTOR --stdout
    python -m luria_substrate.project_record list

Use `python -m luria_substrate.project_record publications` to discover other
scoped publications, or `publish PUB-RECORD --stdout` for the full record context.
Use `python -m luria_substrate.project_record show CODE` and `search QUERY`
to inspect the relevant choices, provenance and unresolved questions.
Read the derived style guide with `python -m luria_substrate.project_record
publish PUB-STYLE-GUIDE --stdout`.
[Working with the native record](docs/project-record.md) explains how to
file and validate a contribution using the native transaction API.

This file is a bootloader, not a separate policy store. The native
working-context view supplies the current record; proposed entries
are not governing instructions.

For the implementation map, see [system architecture and diagrams](docs/architecture.md).
For orientation, see [handoff](docs/handoff.md), [requirements](docs/requirements.md),
[roadmap](docs/roadmap.md), and the [issue backlog](https://github.com/dmarx/luria-substrate/issues).
