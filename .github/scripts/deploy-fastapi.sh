#!/usr/bin/env bash
# Runs on the server over SSH: fast-forwards the checkout to the target commit
# and restarts fastapi. Only fastapi code (bind-mounted into the container) is
# deployed this way; anything that needs a rebuild or touches other services
# must be deployed by hand, so the script stops before pulling such changes.
set -euo pipefail

target="${1:?usage: deploy-fastapi.sh <commit-sha>}"
repo_dir="$HOME/newmantle-game"

fail() {
  echo "::error::$*"
  exit 1
}

cd "$repo_dir"

branch="$(git rev-parse --abbrev-ref HEAD)"
[ "$branch" = "main" ] || fail "server checkout is on '$branch', expected 'main'"

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  git status --short --untracked-files=no
  fail "server checkout has local changes to tracked files"
fi

git fetch --quiet origin main
git merge-base --is-ancestor "$target" origin/main ||
  fail "$target is not on origin/main"

current="$(git rev-parse HEAD)"

# Already deployed, e.g. by hand or by a newer run: nothing to restart.
if git merge-base --is-ancestor "$target" "$current"; then
  echo "server is already at or past $target ($current); skipping restart"
  exit 0
fi

git merge-base --is-ancestor "$current" "$target" ||
  fail "server HEAD $current cannot fast-forward to $target"

changed="$(git diff --name-only "$current" "$target")"

# Files that are safe to pull: fastapi code (picked up by a restart) and files
# the running services never read (docs, CI, the test compose file, and the
# reference-only .env.example and table SQL). The requirements files and the
# Dockerfile change the image, so they need a manual rebuild.
blocked="$(
  printf '%s\n' "$changed" |
    grep -Ev '^(fastapi/|docs/|\.github/|docker-compose\.test\.yml$|\.env\.example$|postgres/create_tables\.sql$)|\.md$' || true
  printf '%s\n' "$changed" |
    grep -E '^fastapi/(requirements[^/]*\.txt|Dockerfile)$' || true
)"
if [ -n "$blocked" ]; then
  echo "changes that need a manual deploy:"
  printf '%s\n' "$blocked" | sed 's/^/  /'
  fail "stopping before pull; deploy these changes by hand"
fi

git merge --ff-only --quiet "$target"
echo "fast-forwarded $current -> $target"

if printf '%s\n' "$changed" | grep -q '^fastapi/'; then
  # restart keeps the container, so its IP and nginx's upstream stay valid.
  sudo -n docker compose restart fastapi
else
  echo "no fastapi changes; skipping restart"
fi
