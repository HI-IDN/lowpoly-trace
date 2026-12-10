#!/bin/sh
# Render docs/ and publish the site to the `docs` branch (GitHub Pages: Deploy from a branch,
# docs / (root)), as one new commit on that branch (no force push). Run from the repository
# root: sh docs/publish.sh
set -eu
root=$(pwd)
# The Benchmark page shows the latest toad round trip from main (the roundtrip.yml artifact).
run=$(gh run list --workflow roundtrip.yml --branch main --status success --limit 1 \
      --json databaseId --jq '.[0].databaseId' 2>/dev/null || true)
rm -rf docs/roundtrip
if [ -n "$run" ]; then gh run download "$run" --name toad-roundtrip --dir docs/roundtrip; \
else echo "no toad round trip on main yet: the Benchmark page says so"; fi
quarto render docs
url=$(git remote get-url origin)
work=$(mktemp -d)
if git ls-remote --exit-code --heads "$url" docs >/dev/null 2>&1; then
  git clone -q --depth 1 --branch docs "$url" "$work"
else
  git init -q -b docs "$work"
fi
find "$work" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -r docs/_site/. "$work/"
touch "$work/.nojekyll"
cd "$work"
git add -A
if git diff --cached --quiet; then echo "docs branch already up to date"; exit 0; fi
git commit -q -m "Docs site built from $(git -C "$root" rev-parse --short HEAD)"
git push -q "$url" docs
echo "published to the docs branch of $url"
