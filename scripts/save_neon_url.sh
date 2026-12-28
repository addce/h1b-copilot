#!/usr/bin/env bash
# Save the Neon address from the Windows clipboard to .env without showing it:  make neon-url
set -euo pipefail
cd "$(dirname "$0")/.."
CLIPBOARD=${CLIPBOARD:-/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -Command Get-Clipboard}

echo 'In Neon, click "Copy connection string". Then come back and press Enter. Do not paste anything.'
read -rs _     # -s hides the input, so a password pasted by mistake never shows on screen
url=$($CLIPBOARD | grep -o "postgres[a-z]*://[^'\"[:space:]]*" || true)
if [[ "$url" != *:*@* || "$url" == *'***'* ]]; then
    echo "NOT SAVED: there is no Neon address in the clipboard. Run make neon-url again."
    exit 1
fi
sed -i '/^NEON_URL=/d' .env
sed -i '$a\' .env
echo "NEON_URL=$url" >> .env
echo "SAVED. Testing the connection..."
if ${PSQL_BIN:-docker compose exec -T db psql} -qAt "$url" -c "SELECT 'CONNECTED'" < /dev/null 2> /dev/null; then
    exit 0
fi
echo "Saved, but the database did not accept it. Copy the address again after resetting the password."
exit 1
