# Project style guide

The [published style guide](https://dmarx.github.io/luria-substrate/style-guide.html)
is derived from the native project record, rather than maintained as a
second source of rules. Preview the current checkout:

    python -m luria_substrate.project_record publish PUB-STYLE-GUIDE --stdout

The guide selects principles, guidelines and decisions whose native
style-guide field is true. Active and Proposed rules appear separately;
Proposed rules are not governing. To add, change or retire a rule, use
native semantic transactions to classify, revise or supersede the entry.
See [project record](project-record.md) for the collaboration workflow.

This follows [Nucleation's derived style-guide template](https://github.com/dmarx/Nucleation/blob/44ca87077b4f7766f425fb6334bf59cd4f77aa4b/record/views.d/style-guide.md.j2): classify rules, publish their current wording, and separate proposals from rules in force. Substrate uses native maintained views rather than Jinja as the semantic selection mechanism.
