# Git evidence: ATLAS 1.0 preserved in the bundle

## Why `atlas-1.0` is not a ref of this GitHub repository

This GitHub repository is the **sanitised public delivery** of ATLAS
2.0: it was recreated clean on 12 Dec 2026 to purge a credential that
had been published in a generated results file, so its history starts
fresh and it carries no `atlas-1.0` tag. The **complete original
history**, including the `atlas-1.0` tag and the `atlas-2.0` branch, is
preserved in `atlas-2.0.bundle`, attached to the Release:

- Release: https://github.com/PyAutoSolutions/atlas-2.0/releases/tag/v2.0
- Bundle SHA-256:
  `ad384dd46b10246b1e113c815e19ba1edfc0501a445e5904c40c152cba4e0cd9`
- Bundle size: 132,844 bytes

Nothing about ATLAS 1.0 was modified: the tag still points at the
original commit, as shown below.

## Reproducible verification

Download `atlas-2.0.bundle` from the Release, then run (recorded
12 Dec 2026, git 2.43.0):

```bash
sha256sum atlas-2.0.bundle
git bundle list-heads atlas-2.0.bundle
git clone atlas-2.0.bundle atlas-check
cd atlas-check
git bundle verify ../atlas-2.0.bundle
git tag -l
git rev-list -n 1 atlas-1.0
git log --oneline atlas-1.0..atlas-2.0
```

Recorded output:

```
$ sha256sum atlas-2.0.bundle
ad384dd46b10246b1e113c815e19ba1edfc0501a445e5904c40c152cba4e0cd9  atlas-2.0.bundle

$ git bundle list-heads atlas-2.0.bundle
8d7ed92998af17aa19f97ac245f8704eac9538de refs/heads/atlas-2.0
b2a039a345b877052b578a37322eb6d62cfa67b8 refs/heads/master
b2a039a345b877052b578a37322eb6d62cfa67b8 refs/tags/atlas-1.0
8d7ed92998af17aa19f97ac245f8704eac9538de HEAD

$ git bundle verify ../atlas-2.0.bundle
The bundle contains these 4 refs:
8d7ed92998af17aa19f97ac245f8704eac9538de refs/heads/atlas-2.0
b2a039a345b877052b578a37322eb6d62cfa67b8 refs/heads/master
b2a039a345b877052b578a37322eb6d62cfa67b8 refs/tags/atlas-1.0
8d7ed92998af17aa19f97ac245f8704eac9538de HEAD
The bundle records a complete history.
The bundle uses this hash algorithm: sha1
../atlas-2.0.bundle is okay

$ git tag -l
atlas-1.0

$ git rev-list -n 1 atlas-1.0
b2a039a345b877052b578a37322eb6d62cfa67b8

$ git log --oneline atlas-1.0..atlas-2.0
8d7ed92 ATLAS 2.0 closure: concurrent idempotency fix (check+insert in BEGIN IMMEDIATE, 409 on incompatible key reuse, 10/50/100 thread+process regression tests)
5a3b328 ATLAS 2.0 phase 5: orphan-child recovery, codeintel cache, validation messages, docs/CHANGELOG/ADR
26a29d8 ATLAS 2.0 phase 4: bm25 normalisation fix, coordination level (synonym P@1 0.50->1.00), regression suite
51f7110 ATLAS 2.0 phase 2/5: rate limiting, security headers, SSE tokens, verifiable agents, honest LLM labelling
98aa395 ATLAS 2.0 phase 1-3: atomic persistence, recovery, idempotency, no default key, rigorous evaluation, semantic retrieval
```

## Conclusion

- `atlas-1.0` exists in the bundle and points at the original commit
  `b2a039a345b877052b578a37322eb6d62cfa67b8`.
- `atlas-2.0` in the bundle contains the five subsequent commits,
  ending at `8d7ed92998af17aa19f97ac245f8704eac9538de`.
- The bundle records a complete history and verifies as okay.
