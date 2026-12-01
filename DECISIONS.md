# 0.5.0 worktree candidate decisions

- Baseline: marketplace worktree at 1850d2c differed from cache 0.4.0 in Python, overlay, tests, docs and CI. This branch was overlaid with the 0.4.0 cache, excluding `.in_use`, `.orphaned_at`, `.pytest_cache` and build artifacts. It is not a clean continuation of marketplace HEAD.
- `--host`: reads the SSH alias in CrossLab `ops/machines.yaml`; falls back to the supplied `mac1`/`mac2`/`mac3` alias. Read-only commands stream this Python script to the target over SSH, so target rollout logs are read on the target. Exit 6 means SSH or remote process failure. Remote send remains unimplemented and is rejected.
- `doctor`: read-only SSH Python probe. App and cua checks are warnings; missing Codex CLI or sessions are failures. It checks cache presence/version, not whether a plugin is enabled. Codex App process detection via `pgrep` may underreport a running App and needs validation.
- `compose`: requires four line-start fields, `action`, `target`, `params`, `evidence_required`. This is syntax validation only. Source token verification against the registry is not yet implemented.
- `wait`: missing method/evidence/causality headings warn by default to preserve compatibility with historical replies. `--sections fail` makes them fatal; `--sections off` suppresses the check. This does not verify truth.
- P0 still open: remote send with target-host verify, persistent number-to-ID binding and duplicate rejection, token identity, single dispatcher, App writer cross-host recovery, handoff and in-flight ID. Do not deploy this candidate.
- P1/P2 TODO: AX/focus regression, overlay disconnected state and launch behavior.
