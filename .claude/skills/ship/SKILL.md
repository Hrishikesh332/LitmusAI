---
name: ship
description: Use when the owner has tried a reviewed branch and said ship, or on a request to merge a reviewed branch.
---

# Ship

Outcome: one squash commit on `main`, pushed; the branch deleted locally and remotely.

The owner's "ship" approves the merge, push and branch delete; don't re-ask.

1. Run the gate on the branch (see `/build`).
2. `git switch main && git pull --ff-only`, `git merge --squash <branch>`, commit with a conventional-commit message saying what it delivers and how it was verified, gate again, `git push origin main`.
3. `git branch -D <branch>` once `[ "$(git merge-tree --write-tree main <branch>)" = "$(git rev-parse 'main^{tree}')" ]` passes; `git push origin --delete <branch>` if it was pushed.

Done: squash commit reported; `git status -sb` in sync with `origin/main`.
