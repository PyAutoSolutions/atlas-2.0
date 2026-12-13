# Secret scan report — ATLAS 2.0 public tree

Date: 12 Dec 2026. This report lives in `audit/` because it is audit
evidence about the published tree, not product documentation.

## Tool

- ripgrep 14.1.0 (`rg --version` → `ripgrep 14.1.0`)
- GNU grep 3.11 was used for the fixture-key count below.

## Scope (exact)

The entire published tree, run from the repository root: source code
(`atlas/`), tests (`tests/`), scripts (`scripts/`), examples
(`examples/`), documentation (`docs/`), audit material (`audit/`,
including this report), generated results (`results/`, `.txt` and
`.json`), and root files (`README.md`, `CHANGELOG.md`,
`CLOSURE_REPORT.md`). No file type or directory is excluded; `--hidden`
includes dotfiles if any exist.

File count at scan time:

```bash
rg --files | wc -l
# 78
```

## Command (copy-paste reproducible)

```bash
rg -n --hidden --max-columns 160 --max-columns-preview \
  -e 'ghp_[A-Za-z0-9]{20,}' \
  -e 'github_pat_[A-Za-z0-9_]{20,}' \
  -e 'sk-[A-Za-z0-9]{20,}' \
  -e 'AKIA[0-9A-Z]{16}' \
  -e 'xox[baprs]-[A-Za-z0-9-]{10,}' \
  -e 'BEGIN [A-Z ]*PRIVATE KEY' \
  -e '://[^/@[:space:]]+:[^/@[:space:]]+@' \
  -e 'Generated one-time admin API key \(shown once[^)]*\): [A-Za-z0-9_-]{20,}' \
  .
```

Patterns cover, respectively: GitHub classic tokens, GitHub
fine-grained tokens, OpenAI-style keys, AWS access key IDs, Slack
tokens, PEM private-key headers, credentials embedded in URLs, and a
printed ATLAS ephemeral admin key (the exact failure mode that caused
the 12 Dec 2026 repository recreation; `results/tests-67.txt` now
contains that line redacted and does not match).

## Recorded output (12 Dec 2026, final tree)

```
./results/agents.json:47:      "detail_excerpt": "### Patch for mod.py (bare except -> except Exception x1, eval -> ast.literal_eval x1, added import ast; AST-verified: True)\n```diff\n [... omitted end of long line]
./results/agents.json:94:            "diff": "--- a/mod.py\n+++ b/mod.py\n@@ -1,9 +1,10 @@\n+import ast\n import os\n API_KEY = '<redacted>'\n def risky(x):\n     try:\ [... omitted end of long line]
./audit/scripts/agents_verify.py:14:"import os\nAPI_KEY = '<redacted>'\n"
```

(The `<redacted>` above stands for a deliberately fake key embedded in
an audit fixture; see Exceptions. It is not reproduced in full here so
this report does not itself spread a key-shaped string.)

## Exceptions (justified, counted)

1. **Fake fixture key (3 hits above).** `audit/scripts/agents_verify.py`
   builds a deliberately insecure sample module containing a fake
   OpenAI-style key so the security/code-review agents can be tested on
   detecting it; the two `results/agents.json` hits are that same
   fixture echoed in recorded agent output. It was invented for the
   fixture, was never issued by any provider, and grants access to
   nothing.
2. **Obvious disposable test keys.** Local test/audit fixtures use
   literal keys such as `akey`, `vkey`, `viewkey` (32 mentions:
   `rg -c -w -e 'akey|vkey|viewkey' .`) and `test-admin` in documented
   reproduction commands. These are credentials only for ephemeral
   localhost test servers created and destroyed inside the tests.

No other exceptions. In particular there is no allowlist file and no
excluded path: re-running the command above on this tree must produce
exactly the three fixture hits.

## Result

**Zero real secrets.** The only matches are the justified fixture
items above. This scan was re-run on the final tree after all
12 Dec 2026 evidence documents were added, with the same result.
