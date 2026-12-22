#!/bin/bash
# mac_github_boost.command - One-click GitHub access setup for macOS
# Double-click this file in Finder, or run: bash assets/mac_github_boost.command
# It diagnoses/benchmarks real IPs, writes optimal hosts entries, and disables
# browser Secure DNS (DoH) so the hosts file actually takes effect.

set -u
cd "$(dirname "$0")/.." || exit 1
ROOT="$(pwd)"

echo "============================================================"
echo "  GitHub Access Boost - macOS one-click setup"
echo "============================================================"
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "[!] python3 not found. Install it first:"
  echo "      xcode-select --install"
  echo "    (or: brew install python3)"
  read -r -p "Press Enter to exit..." _
  exit 1
fi

PY="scripts/github_boost.py"
if [ ! -f "$PY" ]; then
  echo "[!] Cannot find $PY relative to $ROOT"
  echo "    Keep this .command file inside github-access-boost/assets/"
  read -r -p "Press Enter to exit..." _
  exit 1
fi

echo "[1/3] Diagnose and apply optimal hosts entries"
echo "      (macOS will ask for your sudo password)"
echo
python3 "$PY" all --yes
STATUS=$?
if [ "$STATUS" -ne 0 ]; then
  echo "[!] The hosts step exited with code $STATUS. See messages above."
fi

echo
echo "[2/3] Disable Secure DNS (DoH) in Chrome / Edge"
echo "      (browser DoH bypasses /etc/hosts)"
echo
if pgrep -qi "Google Chrome" || pgrep -qi "Microsoft Edge"; then
  echo "[!] Chrome or Edge is still running; quit may overwrite Preferences."
  echo "    Please quit all Chrome / Edge windows, then press Enter to continue..."
  read -r _ || true
fi

python3 - <<'PYCODE'
import glob
import json
import os
import shutil

roots = [
    ("Chrome", os.path.expanduser("~/Library/Application Support/Google/Chrome")),
    ("Edge", os.path.expanduser("~/Library/Application Support/Microsoft Edge")),
]
count = 0
for name, root in roots:
    if not os.path.isdir(root):
        continue
    profiles = [os.path.join(root, "Default")] + sorted(glob.glob(os.path.join(root, "Profile *")))
    for prof in profiles:
        pref = os.path.join(prof, "Preferences")
        if not os.path.isfile(pref):
            continue
        bak = pref + ".wb-bak"
        if not os.path.exists(bak):
            shutil.copy2(pref, bak)
        try:
            with open(pref, encoding="utf-8") as fp:
                data = json.load(fp)
            data["dns_over_https"] = {"mode": "off", "templates": ""}
            data["async_dns"] = {"enabled": False}
            with open(pref, "w", encoding="utf-8") as fp:
                json.dump(data, fp, separators=(",", ":"), ensure_ascii=False)
            print("  [OK] %s: %s" % (name, pref))
            count += 1
        except Exception as exc:
            print("  [!] %s failed: %s" % (name, exc))
print("  Patched %d browser profile(s)." % count)
PYCODE

echo
echo "[3/3] Safari and final checks"
echo "  - Safari (macOS 14+): Settings > DNS > turn OFF 'Encrypt DNS' if enabled."
echo "  - Reopen Chrome/Edge/Safari, then visit: https://github.com/octocat/Hello-World"
echo "  - Quick speed check:"
echo "      curl -w '%{http_code} %{time_total}s\\n' -o /dev/null \\"
echo "        https://github.githubassets.com/favicon.ico"
echo "  - Roll back hosts any time: python3 scripts/github_boost.py restore"
echo
echo "============================================================"
read -r -p "Done. Press Enter to close..." _
