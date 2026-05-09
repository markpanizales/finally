# Review: Changes Since Last Commit

## Findings

### High: Stop hook will run a repo-mutating Codex review after every Claude response

`.claude/settings.json:7-18` adds a global `Stop` hook that runs:

```bash
codex exec "Review changes since last commit and write results to a file name planning/REVIEW.md"
```

That means every Claude Stop event will spawn Codex and rewrite `planning/REVIEW.md`, even when the user did not ask for a review. This is expensive, surprising, and can overwrite a human-authored or agent-authored review file after unrelated work. It also makes normal conversation mutate the working tree, which will keep the repo dirty and can create confusing follow-up diffs.

Recommendation: remove this from shared `.claude/settings.json`, or move it behind an explicit command/agent invocation. If automatic review is needed, write to a timestamped temp/artifact path rather than a stable tracked planning file.

### High: New docs correctly describe Massive timestamps, but the implementation/tests still use the wrong field and unit

The new `planning/MASSIVE_API.md` says `last_trade.sip_timestamp` maps to `lastTrade.t` and is nanoseconds (`planning/MASSIVE_API.md:120-123`), and the polling example converts it with `/ 1e9` (`planning/MASSIVE_API.md:254-260`). The existing client still reads `snap.last_trade.timestamp / 1000.0` and comments that Massive timestamps are milliseconds (`backend/app/market/massive_client.py:101-103`). The tests reinforce the stale behavior by mocking `last_trade.timestamp` in milliseconds (`backend/tests/market/test_massive.py:9-15`, `backend/tests/market/test_massive.py:86-101`).

This matters because `README.md:20` now presents the market data subsystem, including Massive, as complete. With a real Massive response, the current code is likely to skip snapshots because `timestamp` is missing, or record wildly incorrect timestamps if an alias exists with nanosecond values. Either way, the new documentation and the shipped behavior disagree on a user-visible integration point.

Recommendation: update `MassiveDataSource._poll_once()` and `test_massive.py` to use `snap.last_trade.sip_timestamp / 1e9`, then keep the README "complete" claim.

### Medium: The authoritative plan now contains unresolved review feedback as if it were part of the spec

`planning/PLAN.md:460-539` appends questions, contradictions, and simplification ideas directly to the project plan. The section explicitly says it should be resolved before downstream agents lock choices (`planning/PLAN.md:462`), but it sits in the same document as the implementation spec. Several items conflict with earlier planned scope, such as dropping Massive from the core deliverable, dropping the heatmap, changing portfolio history design, and replacing start scripts with Docker Compose.

Downstream agents reading `planning/PLAN.md` as the source of truth may implement the original spec, the review suggestions, or a mix of both.

Recommendation: either move this section to a separate review/decision log, or convert each accepted item into concrete edits in the relevant spec sections and remove/defer rejected items.

### Medium: README advertises planned top-level folders that do not exist

`README.md:24-31` shows `frontend/`, `scripts/`, `test/`, and `db/` in the repo layout. In the current working tree those directories are absent; only `backend/`, `planning/`, `.claude/`, `.github/`, and git metadata exist at that level.

Because this README is now the project entry point, readers may assume those paths are available and start looking for implementation or commands that have not been created yet.

Recommendation: either mark each missing path inline as "planned/not yet created" in the tree, or omit absent directories until they exist.

## Verification Notes

- Reviewed tracked diffs in `.claude/settings.json`, `README.md`, and `planning/PLAN.md`.
- Reviewed untracked files under `.claude/agents/`, `.claude/commands/`, and new planning docs.
- Attempted `uv run pytest`; sandbox denied access to the global uv cache.
- Retried with `UV_CACHE_DIR=/private/tmp/uv-cache uv run pytest`; `uv` panicked in macOS system configuration code before tests started.
- Attempted `./.venv/bin/pytest`; no pytest executable exists in the local virtualenv path.
