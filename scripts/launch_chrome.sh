#!/bin/bash
# launch_chrome.sh
# Run this ONCE before starting AutoApply

CHROME_PATH="/usr/bin/google-chrome"
PROFILE_DIR="$HOME/.config/google-chrome"
PROFILE_NAME="Profile 1"

"$CHROME_PATH" \
  --remote-debugging-port=9222 \
  --user-data-dir="$PROFILE_DIR" \
  --profile-directory="$PROFILE_NAME" \
  --no-first-run \
  --no-default-browser-check \
  &

echo "Chrome launched with debug port 9222"
echo "Visit http://localhost:9222 to verify CDP is active"
