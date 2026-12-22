# GitHub Domain Reference

Use this to interpret `doctor` output and decide which domains are safe to pin.

## Domain roles

| Domain | Role | Typical failure | Pin policy |
|--------|------|-----------------|------------|
| `github.com` | Main website / HTML | Rarely the problem; often already fast via ISP DNS | **Never pin** — DoH sometimes returns questionable IPs, and the main site usually resolves fine locally |
| `github.githubassets.com` | Static assets (JS, CSS, images, avatars) | Resolved to unreachable IPv6 (`2606:50c0::`) → page renders but stays "loading" forever | **Always pin** to a tested IPv4 — this is the #1 cause of "GitHub is slow" |
| `assets-cdn.github.com` | Legacy static asset CDN | Same as above | Pin to tested IPv4 |
| `api.github.com` | REST API | Occasionally resolves to a slow node | Conditional — pin only if a candidate is clearly faster |
| `codeload.github.com` | Repository ZIP/tarball download, backs `git clone` over HTTPS | Slow or hanging clones | Conditional |
| `raw.githubusercontent.com` | Raw file content | Frequently SNI-blocked; hosts may not help at all | Conditional + mirror fallback |

## Why the main site is fast but the page is slow

A GitHub page pulls its CSS, JS and images from `github.githubassets.com`, not from `github.com`. When that asset domain resolves to an IPv6 address the local network cannot reach, the HTML arrives instantly but the page spins. Users describe this as "GitHub 打不开 / 进去特别慢". Pinning the asset domains fixes it; pinning the main site does nothing.

## Why IPv6 is often the culprit

Some local resolvers return GitHub's Fastly IPv6 addresses (e.g. `2606:50c0:8001::215`) even on networks without working IPv6 transit. The TCP connection to these addresses times out. `doctor` flags this via `local_ip_is_ipv6` and recommends an IPv4 pin.

## Interpreting benchmark results

- `code=200` → reachable. Lower `total_ms` is better.
- `code=404` on `assets-cdn.github.com/favicon.ico` → still reachable; 404 is expected for that path, only latency matters.
- `code=000` with a tiny `connect`/`total` → connection reset, typical of SNI blocking.
- `code=000` with `total` near the timeout → unreachable node.
- `raw.githubusercontent.com` being unreachable across all IP candidates → network-level interference, not a DNS issue. Switch to a mirror.

## Typical healthy latencies (measured from mainland China, 2026-12)

| Domain | Good | Acceptable | Problematic |
|--------|------|-----------|-------------|
| github.githubassets.com | < 200 ms | < 500 ms | > 1 s or timeout |
| api.github.com | < 300 ms | < 1 s | timeout |
| codeload.github.com | < 1 s | < 3 s | timeout |
| raw.githubusercontent.com | < 500 ms | intermittent | all IPs timeout |

These are reference values only. Always trust the fresh `doctor` run on the user's actual network.
