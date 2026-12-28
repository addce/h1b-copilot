#!/usr/bin/env bash
# Look for the passwords and keys from .env anywhere in the git history:  make check-secrets
# Run this before making the repository public. It prints names, never values.
set -euo pipefail
cd "$(dirname "$0")/.."
found=0
history=$(mktemp)
trap 'rm -f "$history"' EXIT
git log --all -p --format=%B > "$history"

if [ -n "$(git log --all --oneline -- .env)" ]; then
    echo "FOUND: .env itself was committed"
    found=1
fi
checked=0
while IFS='=' read -r name value; do
    case "$name" in
        *PASSWORD | *KEY) ;;
        *URL) value=$(sed -nE 's#.*://[^:]+:([^@]+)@.*#\1#p' <<< "$value") ;;
        *) continue ;;
    esac
    [ -n "$value" ] || continue
    checked=$((checked + 1))
    if grep -qF -- "$value" "$history"; then
        echo "FOUND: the value of $name is in the git history"
        found=1
    fi
done < <(tr -d '\r' < .env)
if grep -qE 'AIza[0-9A-Za-z_-]{35}|npg_[0-9A-Za-z]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY' "$history"; then
    echo "FOUND: something that looks like a key"
    found=1
fi
[ "$found" = 0 ] && echo "CLEAN: checked $checked secrets in $(git rev-list --all --count) commits"
echo "Commits show this name and email to everyone:"
git log --all --format='  %an <%ae>' | sort -u
exit "$found"
