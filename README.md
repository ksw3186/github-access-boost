# GitHub Access Boost

A portable **Agent Skill** that diagnoses and fixes slow or blocked GitHub access (mainland China and other restricted networks). Zero dependencies, works on Windows, macOS and Linux.

> Core finding from real-world testing: the main site is usually fine. The slowness comes from **static-asset and raw-file domains resolved to unreachable IPs** (often IPv6 like `2606:50c0::`). This tool benchmarks real IPs via DNS-over-HTTPS and pins only the domains that actually need it.

## What it does

- **Diagnose** — queries A records through 3 DoH providers, benchmarks every candidate IP with real HTTPS requests (correct SNI), and compares against your local resolver.
- **Fix safely** — writes only the domains that need pinning to the hosts file, with an automatic backup. Never touches `github.com` itself.
- **Mirror fallback** — converts blocked `raw.githubusercontent.com` links into working mirror URLs.
- **Cross-platform** — one Python 3 script, no pip packages.

## Install as an Agent Skill

Compatible with any agent that supports the `SKILL.md` convention (Claude Code, WorkBuddy, and others).

```bash
# Claude Code / generic agents
cp -r github-access-boost ~/.claude/skills/

# WorkBuddy
cp -r github-access-boost ~/.workbuddy/skills/
```

Or download the packaged `github-access-boost.zip`, unzip it into your skills directory, and restart the agent.

## Usage

```bash
cd github-access-boost

# 1. Diagnose (read-only)
python scripts/github_boost.py doctor

# 2. Preview changes
python scripts/github_boost.py apply --dry-run

# 3. Apply (triggers UAC / sudo prompt)
python scripts/github_boost.py apply --yes

# 4. Verify
python scripts/github_boost.py verify

# One-shot
python scripts/github_boost.py all --yes

# Convert a blocked raw link
python scripts/github_boost.py mirror "https://github.com/user/repo/blob/main/file.txt"
```

On macOS/Linux use `python3`. Requires Python 3.8+.

## Commands

| Command | Description |
|---------|-------------|
| `doctor` | Benchmark IPs, save a plan to `~/.github-access-boost/plan.json` |
| `apply` | Write the plan to hosts (`--dry-run`, `--yes`, `--no-elevate`) |
| `verify` | Check system-resolved IPs and real latency |
| `restore` | Roll back hosts from the latest backup (`--yes`) |
| `mirror` | Convert a raw/blob URL to a mirror URL |
| `all` | doctor → apply → verify |

## Files

```
github-access-boost/
├── SKILL.md                       # Skill instructions for the agent
├── README.md
├── LICENSE
├── scripts/
│   └── github_boost.py            # The complete zero-dependency tool
├── references/
│   ├── domains.md                 # Domain roles and pin policy
│   ├── mirrors.md                 # Mirror list and caveats
│   └── troubleshooting.md         # Platform notes and edge cases
└── assets/
    └── raw_mirror_tool.html       # Interactive link converter
```

## Safety

- Hosts edits require admin/root; the tool backs up before writing and is idempotent.
- Benchmarking sends only plain GETs to public paths — no credentials.
- **Never use mirrors for private repositories** — they are third-party proxies.
- IPs change over time; re-run `doctor` if problems return.

## License

MIT — see [LICENSE](LICENSE).
