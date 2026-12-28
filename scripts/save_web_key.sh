#!/usr/bin/env bash
# Save the website's Gemini key from the Windows clipboard to .env without showing it:  make web-key
set -euo pipefail
cd "$(dirname "$0")/.."
CLIPBOARD=${CLIPBOARD:-/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoProfile -Command Get-Clipboard}
GEMINI=${GEMINI_BASE_URL:-https://generativelanguage.googleapis.com}

echo "In Google AI Studio (personal Gmail), copy the API key. Then come back and press Enter. Do not paste anything."
read -rs _     # -s hides the input, so a key pasted by mistake never shows on screen
key=$($CLIPBOARD | tr -d '[:space:]')
if [[ ! "$key" =~ ^[A-Za-z0-9._-]{30,80}$ ]]; then
    echo "NOT SAVED: there is no API key in the clipboard. Run make web-key again."
    exit 1
fi
if [ "$key" = "${GOOGLE_API_KEY:-}" ]; then
    echo "NOT SAVED: this is the key you already use on this computer (school account). Make a new one with your personal Gmail."
    exit 1
fi
status=$(curl -s -o /dev/null -w "%{http_code}" -H @- "$GEMINI/v1beta/models/gemini-3.5-flash-lite" <<< "x-goog-api-key: $key" || true)
if [ "$status" != 200 ]; then
    echo "NOT SAVED: Google did not accept this key (status $status)."
    exit 1
fi
sed -i '/^WEB_GOOGLE_API_KEY=/d' .env
sed -i '$a\' .env
echo "WEB_GOOGLE_API_KEY=$key" >> .env
echo "SAVED. Google accepts the key."
