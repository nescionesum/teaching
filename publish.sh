#!/usr/bin/env bash
# One command: stage tagged notes, check for identifiers, build locally, push.
set -euo pipefail
cd "$(dirname "$0")"

echo "== Staging tagged notes from the vault =="
python3 scripts/stage.py "$@"

echo "== Test build =="
npx quartz build
python3 scripts/pwa_inject.py

echo "== Final check: no blocked folders in output =="
if find content public -ipath '*private*' -o -ipath '*daily notes*' -o -ipath '*hermes-automation*' | grep -q .; then
  echo "STOP: a blocked folder name appeared in content/ or public/. Nothing pushed."
  exit 1
fi

echo "== Pushing to GitHub =="
npx quartz sync --no-pull

# quartz sync does not stop on push errors, so verify GitHub actually has our commit.
LOCAL=$(git rev-parse HEAD)
REMOTE=$(git ls-remote origin v5 | cut -f1)
if [ "$LOCAL" != "$REMOTE" ]; then
  echo "STOP: push did not reach GitHub. Site NOT updated. See the error above."
  exit 1
fi
echo "Done. Site updates at https://nescionesum.github.io/teaching in about 1-2 minutes."
