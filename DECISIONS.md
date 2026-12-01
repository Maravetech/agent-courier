# 0.5.0 worktree candidate decisions

## 2026-11-30 continuation

- `send --new` omits `-s` unless `--sandbox` is explicit, so Codex reads its own config. `resume` now passes `--skip-git-repo-check`; explicit sandbox on resume uses `-c sandbox_mode=...` because its CLI has no `-s` flag. Doctor reports configured sandbox, not effective rollout sandbox.
- Cross-host `send` streams a Python worker over SSH and invokes the target's absolute Codex binary. It reads the target rollout with a separate SSH `verify`. Normal sends require `Claude Code·001/002/003` matching the target machine and write `~/.local/state/courier/dispatcher.json` for single-dispatcher ownership; no courier code is installed on the target. `--probe` bypasses the claim for a no-side-effect self-check. This state write is the minimum exception needed for the single-dispatcher rule. Ownership is based on the header sender label. The initial claim is atomic via hard link; subsequent reads are not a full transaction. Manual reset requires operator review.
- Mac2 has courier 0.4.0 in Claude's cache and a Codex binary at `~/.local/bin/codex`; SSH's non-login PATH previously hid it. Cache existence alone does not establish enabled plugin status. Doctor separately reports cache and unknown activation status.
- Persistent `bindings.json` records number-to-ID on compose and local resume. A duplicate number in the current index or recorded bindings rejects number/title routing; full ID remains available. It is not a complete historical scan of all machines, and concurrent local writers are not locked.
- `compose` requires the Claude Code machine token from `ops/machines.yaml` via `--source-token`; the header retains its app/session label. This checks asserted origin, not cryptographic identity.

- Baseline: marketplace worktree at 1850d2c differed from cache 0.4.0 in Python, overlay, tests, docs and CI. This branch was overlaid with the 0.4.0 cache, excluding `.in_use`, `.orphaned_at`, `.pytest_cache` and build artifacts. It is not a clean continuation of marketplace HEAD.
- `--host`: reads the SSH alias in CrossLab `ops/machines.yaml`; falls back to the supplied `mac1`/`mac2`/`mac3` alias. Read-only commands stream this Python script to the target over SSH, so target rollout logs are read on the target. Exit 6 means SSH or remote process failure. Remote send is described above.
- `doctor`: read-only SSH Python probe. App and cua checks are warnings; missing Codex CLI or sessions are failures. It checks cache presence/version, not whether a plugin is enabled. App detection uses the exact `Codex.app/Contents/MacOS/Codex` process path from `ps`, so ChatGPT helper processes do not count.
- `compose`: requires four line-start fields, `action`, `target`, `params`, `evidence_required`. Claude Code source token is checked against the machine registry; other field semantics remain syntax validation only.
- `wait`: missing method/evidence/causality headings warn by default to preserve compatibility with historical replies. `--sections fail` makes them fatal; `--sections off` suppresses the check. This does not verify truth.
- P0 still open: App writer cross-host recovery, handoff and in-flight ID, complete historical number binding and concurrent binding writes. Do not deploy this candidate.
- P1/P2 TODO: AX/focus regression, overlay disconnected state and launch behavior.
