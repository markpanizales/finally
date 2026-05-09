# Review: Changes Since Last Commit

## Findings

### High: Stop hook will run a repo-mutating Codex review after every Claude response

`.claude/settings.json:7-18` adds a shared `Stop` hook that runs:

```bash
codex exec "Review changes since last commit and write results to a file name planning/REVIEW.md"
```

That means every Claude Stop event in this repo will spawn another agent and rewrite `planning/REVIEW.md`, even when the user did not ask for a review. This is surprising, expensive, and leaves normal conversation mutating the working tree. It can also overwrite a human-authored or agent-authored review after unrelated work.

Recommendation: remove this from shared `.claude/settings.json`, or make review an explicit command/agent action only. If an automatic review artifact is required, write to a timestamped path rather than a stable project file.

### High: Massive API docs now describe nanosecond `sip_timestamp`, but the implementation still reads millisecond `timestamp`

The new `planning/MASSIVE_API.md` says the current-price timestamp is `last_trade.sip_timestamp`, mapped from `lastTrade.t`, and that it is nanoseconds (`planning/MASSIVE_API.md:120-129`). Its polling example correctly stores `s.last_trade.sip_timestamp / 1e9` (`planning/MASSIVE_API.md:254-260`).

The existing client still reads `snap.last_trade.timestamp / 1000.0` and comments that Massive timestamps are Unix milliseconds (`backend/app/market/massive_client.py:101-103`). The tests reinforce that stale contract by building mocks with `last_trade.timestamp` in milliseconds and asserting millisecond-to-second conversion (`backend/tests/market/test_massive.py:11-18`, `backend/tests/market/test_massive.py:86-104`).

This is now a user-visible correctness risk because `README.md:20` says the Massive client is complete. Against real Massive snapshot objects, the poller can skip valid snapshots because `timestamp` is missing, or record incorrect times if a compatibility alias exists but is actually nanoseconds.

Recommendation: update `MassiveDataSource._poll_once()` and `backend/tests/market/test_massive.py` to use `snap.last_trade.sip_timestamp / 1e9`, then keep the README completion claim.

### Medium: The authoritative plan now contains unresolved review feedback as if it were implementation spec

`planning/PLAN.md:460-539` appends questions, contradictions, and simplification ideas directly to the project plan. The section says the items should be resolved before downstream agents lock implementation choices (`planning/PLAN.md:462`), but it sits in the same document as the source-of-truth spec.

Several entries conflict with earlier planned scope, including dropping Massive from the core deliverable, dropping the heatmap, replacing portfolio snapshots, and removing start scripts in favor of Docker Compose (`planning/PLAN.md:516-528`). Agents reading `planning/PLAN.md` may implement the original requirements, the review suggestions, or a mixed version.

Recommendation: move this section to a separate decision/review log, or convert accepted items into concrete edits in the relevant spec sections and remove/defer rejected items.

### Medium: README advertises planned top-level folders that do not exist

`README.md:24-31` lists `frontend/`, `scripts/`, `test/`, and `db/` in the repo layout. In the current working tree, those top-level directories are absent; the existing top-level project directories are `.claude/`, `.github/`, `backend/`, and `planning/`.

Because the README is the project entry point, readers may look for commands or implementation under paths that have not been created yet.

Recommendation: mark absent paths inline as planned/not yet created, or omit them until they exist.

## Verification Notes

- Reviewed tracked diffs in `.claude/settings.json`, `README.md`, and `planning/PLAN.md`.
- Reviewed untracked files under `.claude/agents/`, `.claude/commands/`, `backend/planning/`, and the new root `planning/` docs.
- Ran `UV_CACHE_DIR=/private/tmp/uv-cache uv run pytest` from `backend/`; `uv` panicked in macOS system configuration before tests started, so the test suite did not run.
