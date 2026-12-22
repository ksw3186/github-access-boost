# GitHub Mirror Reference

Use mirrors only when direct access fails — especially for `raw.githubusercontent.com`, which is often blocked by SNI regardless of hosts entries.

## Current mirrors (verified 2026-12)

| Mirror | Prefix | Notes |
|--------|--------|-------|
| ghproxy.net | `https://ghproxy.net/https://raw.githubusercontent.com/` | Recommended; fastest in testing (~0.9 s) |
| gh-proxy.com | `https://gh-proxy.com/https://raw.githubusercontent.com/` | Backup when ghproxy.net is down |

## URL format

Original:
```
https://raw.githubusercontent.com/<user>/<repo>/<branch>/<path>
```

Mirrored:
```
https://ghproxy.net/https://raw.githubusercontent.com/<user>/<repo>/<branch>/<path>
```

The tool also converts browser blob URLs:
```
https://github.com/<user>/<repo>/blob/<branch>/<path>
   ↓
https://ghproxy.net/https://raw.githubusercontent.com/<user>/<repo>/<branch>/<path>
```

## CLI

```bash
python scripts/github_boost.py mirror "https://github.com/user/repo/blob/main/file.txt"
python scripts/github_boost.py mirror "https://raw.githubusercontent.com/user/repo/main/file.txt"
```

Open `assets/raw_mirror_tool.html` in a browser for an interactive paste-and-copy converter.

## Limitations and caveats

- **Cache delay**: mirrors sync asynchronously. A file committed moments ago may 404; wait a few minutes.
- **Security**: mirrors are third-party proxies. **Never use them for private repositories or authenticated content** — doing so can leak code or tokens. For private repos, use a mobile hotspot or a legitimate network accelerator instead.
- **Not a full GitHub replacement**: mirrors proxy raw files, not the web UI, issues, PRs or git push.
- **Availability changes**: mirror domains get blocked or shut down. Re-test before recommending one; do not rely on the static list forever.

## Testing a mirror

A quick reachability check:

```bash
curl -s -o /dev/null -w "%{http_code} %{time_total}s\n" \
  "https://ghproxy.net/https://raw.githubusercontent.com/octocat/Hello-World/master/README"
```

HTTP 200 with low latency means the mirror is working.
