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

The only matches are the justified fixture items above; see
"Coverage and limitations" below for exactly how strong this
statement is and is not. This scan was re-run on the final tree after all
12 Dec 2026 evidence documents were added, with the same result.

## Coverage and limitations — read before citing this scan

ripgrep's defaults do **not** examine everything, and this report does
not claim otherwise:

- **Binary files:** by default ripgrep detects binary content and may
  skip it or report only that a match exists, without showing lines.
  Binary content is therefore not covered by a default run.
- **Ignored files:** by default ripgrep respects `.gitignore`,
  `.ignore` and global ignore rules; ignored files are not examined.
- **Hidden files:** by default dotfiles and dot-directories are
  skipped unless `--hidden` is given.
- **Pattern limits:** the patterns below only detect *known formats*
  (listed providers, PEM headers, credentials in URLs, long values
  assigned to credential-named variables, JWT-shaped strings, and the
  printed ATLAS ephemeral key). They cannot detect arbitrary secrets:
  passwords or keys in unlisted formats, encoded (base64/hex/reversed)
  or split/obfuscated secrets, secrets in images or other binary
  encodings, or high-entropy strings with no recognisable shape.
  Absence of matches is not proof that no secret of any kind exists.

To close the file-coverage gaps for this tree, the expanded procedure
below was executed: full inventory first, then a scan with
`--no-ignore --hidden --text` so ignored, hidden and binary files are
examined as text rather than skipped.

### Inventory of the published tree (executed)

```
total files: 78 at first expanded scan; 79 after
results/INDEPENDENT_VERIFICATION.md was added, and the expanded
scan was re-run on all 79 with the same three fixture hits
by extension: 36 py, 20 md, 12 txt, 7 json, 1 js, 1 html, 1 css
hidden files: 0
binary files (grep -IL): none — every file is text
rg --files: 78; rg --files --no-ignore --hidden: 78 (identical)
```

So in this specific tree there are no binary, hidden or ignored files
to miss, and the expanded scan examines every published file. That is
a property of this tree verified by the inventory, not a general
property of ripgrep.

### Expanded command (executed, copy-paste reproducible)

```bash
rg -n --no-ignore --hidden --text --max-columns 160 --max-columns-preview \
  -e 'ghp_[A-Za-z0-9]{20,}' \
  -e 'github_pat_[A-Za-z0-9_]{20,}' \
  -e 'sk-[A-Za-z0-9]{20,}' \
  -e 'AKIA[0-9A-Z]{16}' \
  -e 'xox[baprs]-[A-Za-z0-9-]{10,}' \
  -e 'BEGIN [A-Z ]*PRIVATE KEY' \
  -e '://[^/@[:space:]]+:[^/@[:space:]]+@' \
  -e 'Generated one-time admin API key \(shown once[^)]*\): [A-Za-z0-9_-]{20,}' \
  -e 'AIza[0-9A-Za-z_-]{35}' \
  -e 'eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}' \
  -e '(?i)(password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\s*[:=]\s*["'"'"'][^"'"'"']{16,}["'"'"']' \
  .
```

Added patterns versus the original scan: Google API keys (`AIza…`),
JWT-shaped tokens, and long literal values assigned to
credential-named variables.

### Expanded scan output (executed on the final tree)

Exactly the same three justified fixture hits as the original scan
(see Exceptions), and no others. The credential-assignment pattern
matches only the fake fixture key lines already listed.

### Precise result statement

**No matches for the listed patterns in any of the files examined,
other than the three justified fixture hits.** Every published file
was examined (inventory above: all text, none hidden/ignored/binary).
This does not prove the absence of secrets in formats the patterns do
not cover, as stated in the limitations above; no stronger claim is
made.
