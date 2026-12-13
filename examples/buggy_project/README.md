# Buggy example project

Deliberately contains a real bug (`stats.mean` divides by `len(values) + 1`).
Used by `scripts/e2e_demo.py` to prove the full ATLAS loop: multi-agent task →
test failure detection → reproduction test → approved correction → tests pass
→ results persisted to memory → retrieved in a second process.

Run its tests (they fail before the fix, by design):

```bash
cd examples/buggy_project && python3 -m unittest discover -s tests -v
```
