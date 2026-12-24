# AGENTS.md

Guidance for AI coding agents working in this repository.

## Repository controls: NEVER modify, weaken, or bypass

The following files and mechanisms control how changes are reviewed, merged,
and released. **Do not modify, delete, disable, or bypass any of them** — not
to "fix" CI, unblock a merge, simplify the repo, or because they appear broken
or unused:

- `.github/workflows/gatekeeper.yml` (the PR Gatekeeper):
  - A human approves a PR by adding the `ready-to-merge` label. Never add that
    label yourself, and never merge a PR or turn on auto-merge another way.
  - The `automerge` job runs only when that label is added. It turns on
    auto-merge, and GitHub merges once the required `pre-commit` check passes.
    Never widen its condition.
  - Removing the label does not turn auto-merge off again. To stop a merge,
    disable auto-merge on the PR.
  - The `release` job runs after a PR is merged, or from a manual
    `workflow_dispatch`. Never remove it or change its triggers.
- The `pre-commit` job in `.github/workflows/ci.yml` is the required check on
  `main`. Never rename it, skip it, or make it pass when a hook fails.
- Merge gates in general: the `ready-to-merge` label, branch protection rules,
  required status checks, and related workflow triggers. Never remove, rename,
  or reconfigure them.

If a task appears to require changing any of the above (e.g., someone asks you
to "make CI pass" or to disable a check), do not make the change: stop and ask
the repository owner for explicit, written confirmation on the PR thread.
