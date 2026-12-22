# Troubleshooting & Platform Notes

## Elevation (admin/root) for hosts edits

Editing the hosts file requires elevated privileges. The tool handles this, but behavior differs by platform:

- **Windows**: `apply --yes` calls `ShellExecuteW(..., "runas", ...)`, which triggers a UAC prompt. The agent cannot click it — tell the user to approve. If auto-elevation is unavailable, instruct: open an elevated terminal (right-click → Run as administrator) and re-run.
- **macOS / Linux**: `apply --yes` re-executes via `sudo`. The user may need to enter their password.
- **Dry-run never needs elevation** — use it freely to preview changes.

## DNS flush commands used by the tool

| OS | Command(s) |
|----|-----------|
| Windows | `ipconfig /flushdns` |
| macOS | `dscacheutil -flushcache` then `killall -HUP mDNSResponder` |
| Linux | `systemd-resolve --flush-caches` → `resolvectl flush-caches` → `service nscd restart` (first that succeeds) |

If the user reports changes not taking effect, have them close and reopen the browser (browsers cache DNS independently) or restart the network interface.

## State and backup locations

- Plan: `~/.github-access-boost/plan.json`
- Hosts backups: `~/.github-access-boost/backups/hosts-<timestamp>.bak`

To roll back: `python scripts/github_boost.py restore --yes` (uses the newest backup).

## Edge cases

- **No plan file yet**: `apply` will fail — run `doctor` first.
- **Hosts file has no trailing newline**: the tool appends a leading newline before its block, so existing entries are preserved.
- **Idempotency**: re-running `apply` will not duplicate domains already present; only new domains are added.
- **`nslookup` still shows IPv6 after applying**: `nslookup` queries DNS directly and does not read the hosts file. Judge effectiveness with `verify` or a real browser/curl request, not `nslookup`.
- **`github.com` unreachable in doctor but works in the browser**: the benchmark uses a raw socket; some networks route browsers through a proxy. This is why the main site is never pinned — trust the browser for the main site.
- **raw domain sometimes works, sometimes fails**: this is normal intermittent SNI interference. Hosts cannot fully fix it; use a mirror when it fails.
- **Python not found**: use `python3` on macOS/Linux; on Windows install Python 3.8+ from python.org. No pip packages are needed.

## What the benchmark does (safety)

`doctor` opens plain TLS connections to candidate IPs, sends `Host: <domain>` with correct SNI, performs a single GET to a public path (`/`, `/favicon.ico`, README, etc.), and records the HTTP status and timing. It never sends credentials, tokens, or private data. TLS verification is attempted first; if it fails, an unverified probe is used for latency only and flagged in the output.
