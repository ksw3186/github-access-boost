---
name: github-access-boost
description: Diagnose and fix slow, blocked, or failing access to github.com in mainland China (or other restricted networks). Use when the user reports GitHub pages not loading, images/scripts not rendering, git clone/push hanging, raw.githubusercontent.com downloads failing, or asks to speed up GitHub / edit hosts for GitHub / find a GitHub mirror. Benchmarks real IPs via DNS-over-HTTPS, safely pins only the domains that need it, and provides mirror fallbacks for blocked raw files. Works on Windows, macOS and Linux.
agent_created: true
---

# GitHub Access Boost

## Overview

Fix GitHub access problems caused by DNS pollution, unreachable IPv6 resolution, and blocked CDN nodes. The core insight from real-world testing: **the main site is usually fine; the slowness comes from static-asset and raw-file domains being resolved to unreachable IPs** (often IPv6 like `2606:50c0::`). This skill benchmarks candidate IPs and pins only the domains that genuinely need it.

The bundled tool is a single zero-dependency Python 3 script that runs on Windows, macOS and Linux.

## Quick Start

```bash
# 1. Diagnose and benchmark (read-only, no elevation needed)
python scripts/github_boost.py doctor

# 2. Preview what would be written (read-only)
python scripts/github_boost.py apply --dry-run

# 3. Apply to the hosts file (requests admin/root automatically)
python scripts/github_boost.py apply --yes

# 4. Verify real access latency
python scripts/github_boost.py verify

# Or run all three steps at once:
python scripts/github_boost.py all --yes
```

Use `python3` instead of `python` on macOS/Linux.

**macOS one-click option:** double-click `assets/mac_github_boost.command` in Finder (or run `bash assets/mac_github_boost.command`). It runs `all --yes`, then disables Chrome/Edge Secure DNS (DoH) so `/etc/hosts` actually takes effect, and prints Safari/verification steps.

## Workflow Decision Tree

Follow this order. Do not skip diagnosis.

1. **User reports GitHub slow/blocked?** → Run `doctor`.
2. **Doctor shows a domain "unreachable" or blocked?** → Check `references/domains.md` for what that domain does. If it is `raw.githubusercontent.com`, go to the Mirror Fallback step.
3. **Doctor recommends hosts entries?** → Show the user the plan, then run `apply --dry-run` to preview.
4. **User confirms?** → Run `apply --yes`. On Windows a UAC prompt appears; tell the user to click "Yes".
5. **Always verify** with `verify`.
6. **User says "hosts is set but the browser still feels slow"?** → Suspect **browser Secure DNS (DoH)** bypassing the hosts file. Chromium's default "automatic" DoH mode skips system hosts. Disable it (`dns_over_https.mode = "off"`, `async_dns.enabled = false` in Chrome/Edge `Preferences`, after closing the browser), or suggest `assets/mac_github_boost.command` on macOS. Also note that the main site `github.com` is usually already fast — the visible gain is on page assets (images/scripts), not the homepage.
7. **Something went wrong?** → `restore` rolls back hosts from the automatic backup.

## Core Concepts (read before acting)

- **Never pin `github.com` itself.** Real-world data shows the main site is usually already fast via the ISP resolver. DoH may return questionable IPs. The script sets this domain to `pin: never` — respect that.
- **IPv6 resolution is the usual culprit.** When `doctor` reports `local_ip_is_ipv6` for asset/raw domains and they are unreachable, pinning them to a tested IPv4 fixes the "page loads but images/scripts hang" symptom.
- **IPs are not permanent.** Always run `doctor` to get fresh data; never hardcode IPs from an old session. The script's fallback IPs are a last resort only.
- **`raw.githubusercontent.com` may be blocked by SNI**, which hosts cannot fix. If all its candidate IPs are unreachable, use a mirror (see below). This is expected and not a bug.
- **Never send private-repository URLs to mirrors.** Mirrors are third-party proxies. Warn the user explicitly.

## Commands Reference

### doctor
Runs DoH queries (Aliyun → Cloudflare → Google), benchmarks every candidate IP in parallel using real HTTPS GETs with correct SNI, compares against the system resolver, and writes a plan to `~/.github-access-boost/plan.json`.

Decision rule baked into the script: pin a domain only when its role requires it, local resolution fails/is IPv6, or a candidate is >35% faster. `github.com` is always skipped.

### apply
Reads the plan and appends a marked, idempotent block to the hosts file. Creates a timestamped backup under `~/.github-access-boost/backups/` before writing, then flushes the DNS cache (platform-appropriate command). Re-running will not duplicate entries.

Flags: `--dry-run` (preview, no elevation), `--yes` (auto-request elevation), `--no-elevate`.

### verify
Shows which IP the system resolver returns for each domain and measures real HTTPS latency, so the user sees actual improvement.

### restore
Rolls back the hosts file from the newest backup (or `--file <name>`). Requires `--yes` to actually write.

### mirror
With a URL argument, converts a `raw.githubusercontent.com` or `github.com/<user>/<repo>/blob/...` URL into a working mirror URL. Without arguments, prints the local interactive converter tool path and current mirror prefixes.

## Mirror Fallback (blocked raw files)

When raw downloads fail even after hosts are pinned:

```bash
# Convert a single link
python scripts/github_boost.py mirror "https://github.com/user/repo/blob/main/file.txt"
# -> https://ghproxy.net/https://raw.githubusercontent.com/user/repo/main/file.txt
```

Open `assets/raw_mirror_tool.html` in a browser for an interactive converter (paste → convert → click to copy).

Reference `references/mirrors.md` for the full mirror list, cache-delay caveats, and the private-repository warning.

## Resources

- `scripts/github_boost.py` — the entire tool. Read it only when patching or debugging; otherwise invoke it directly.
- `references/domains.md` — what each GitHub domain does, why it breaks, expected latency, and the reasoning behind pin/never-pin decisions.
- `references/mirrors.md` — mirror list, how to use them, limitations and security notes.
- `references/troubleshooting.md` — platform-specific elevation, DNS flush commands, and edge cases.
- `assets/raw_mirror_tool.html` — interactive raw-link converter for end users.
- `assets/mac_github_boost.command` — macOS double-click one-click setup (hosts + browser DoH off).

## Safety Rules

1. Always back up before touching hosts (the script does this automatically).
2. Never edit hosts without the user's go-ahead — show the `doctor` plan and `dry-run` output first.
3. Never route private or authenticated repository content through mirrors.
4. Treat benchmark IPs as fresh data, not permanent configuration; recommend re-running `doctor` if problems return.
5. Keep the user informed about the UAC / sudo prompt — the agent cannot click it for them.
