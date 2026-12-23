#!/bin/bash
# Commits whatever the builder changed. The request checker's own files are never included.
set -e
git config user.name "github-actions[bot]"; git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -A apps art shots cache catalog.json
git diff --cached --quiet && { echo "nothing changed"; exit 0; }
git commit -qm "$1"; git pull -q --rebase origin main; git push -q origin HEAD:main
