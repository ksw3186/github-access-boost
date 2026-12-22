#!/usr/bin/env python3
"""
github_boost.py - Cross-platform GitHub access diagnosis & acceleration.

Zero third-party dependencies (Python 3.8+ standard library only).
Works on Windows, macOS and Linux.

Subcommands:
    doctor   Diagnose DNS/IPv6 issues, benchmark candidate IPs via DoH, write a plan
    apply    Apply the plan to the system hosts file (auto-elevates when possible)
    verify   Verify actual access latency through the system resolver
    restore  Restore the hosts file from the backup taken by apply
    mirror   Convert a GitHub raw/blob URL to a working mirror URL
    all      doctor -> apply -> verify in one shot

Safety notes:
    - Benchmarking uses plain HTTPS GETs to public paths only; no credentials are sent.
    - TLS certificate verification is attempted first; if it fails, a second
      unverified probe is used for latency measurement only and flagged in output.
    - apply always creates a timestamped backup and is idempotent (marker based).
    - Private repositories must NOT use mirrors (code could leak to third parties).
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import platform
import shlex
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

VERSION = "1.0.0"
MARKER = "github-access-boost"
PLAN_VERSION = 1

STATE_DIR = os.path.join(os.path.expanduser("~"), ".github-access-boost")
PLAN_FILE = os.path.join(STATE_DIR, "plan.json")
BACKUP_DIR = os.path.join(STATE_DIR, "backups")

# Target domains, the public path used for benchmarking, and whether the
# domain is commonly a CDN/static-resource host (safe to pin to IPv4).
DOMAIN_TARGETS = {
    "github.com": {
        "path": "/",
        "role": "main site",
        # Real-world finding: the main site is usually already fast via the ISP
        # resolver, and DoH sometimes returns questionable IPs. Never pin it.
        "pin": "never",
    },
    "github.githubassets.com": {
        "path": "/favicon.ico",
        "role": "static assets (images, JS, CSS)",
        "pin": "always",
    },
    "assets-cdn.github.com": {
        "path": "/",
        "role": "legacy static assets",
        "pin": "always",
    },
    "api.github.com": {
        "path": "/",
        "role": "REST API",
        "pin": "conditional",
    },
    "codeload.github.com": {
        "path": "/octocat/Hello-World/tar.gz/refs/heads/master",
        "role": "repository download / clone",
        "pin": "conditional",
    },
    "raw.githubusercontent.com": {
        "path": "/octocat/Hello-World/master/README",
        "role": "raw file content",
        "pin": "conditional",
    },
}

# Fallback IPs used when DNS-over-HTTPS is unreachable.
# These are known-good addresses as of 2026-12; doctor always prefers live DoH data.
FALLBACK_IPS = {
    "github.com": ["140.82.112.3", "140.82.113.4", "140.82.114.4", "140.82.116.4"],
    "github.githubassets.com": ["185.199.108.215", "185.199.109.215", "185.199.110.215", "185.199.111.215"],
    "assets-cdn.github.com": ["185.199.108.153", "185.199.109.153", "185.199.110.153", "185.199.111.153"],
    "api.github.com": ["20.205.243.168", "140.82.112.6", "140.82.113.6"],
    "codeload.github.com": ["20.6.7.16", "20.205.243.165", "140.82.112.10"],
    "raw.githubusercontent.com": ["185.199.108.133", "185.199.109.133", "185.199.110.133", "185.199.111.133"],
}

DOH_ENDPOINTS = [
    ("aliyun", "https://223.5.5.5/resolve?name={domain}&type=A", "json"),
    ("cloudflare", "https://cloudflare-dns.com/dns-query?name={domain}&type=A", "json"),
    ("google", "https://dns.google/resolve?name={domain}&type=A", "json"),
]

# Mirrors that proxy raw.githubusercontent.com. Verified 2026-12.
RAW_MIRRORS = [
    {"name": "ghproxy.net", "prefix": "https://ghproxy.net/https://raw.githubusercontent.com/", "recommended": True},
    {"name": "gh-proxy.com", "prefix": "https://gh-proxy.com/https://raw.githubusercontent.com/", "recommended": False},
]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def hosts_path() -> str:
    """Return the platform-specific absolute hosts file path."""
    system = platform.system()
    if system == "Windows":
        windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
        return os.path.join(windir, "System32", "drivers", "etc", "hosts")
    if system == "Darwin":
        return "/etc/hosts"
    return "/etc/hosts"


def is_admin() -> bool:
    """Return True when the process has administrator/root privileges."""
    if platform.system() == "Windows":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def elevate() -> None:
    """Re-launch the current script with elevated privileges, then exit."""
    system = platform.system()
    args = sys.argv[1:]
    # Drop flags that would cause loops or unwanted side effects after elevation.
    args = [a for a in args if a not in ("--no-elevate",)]
    if system == "Windows":
        def win_quote(value: str) -> str:
            return '"' + value.replace('"', '\\"') + '"'
        cmd = " ".join(win_quote(a) for a in [sys.executable, os.path.abspath(__file__)] + args)
        try:
            result = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, cmd, None, 1)
            if int(result) > 32:
                print("[i] Administrator consent granted; elevated process started.")
                sys.exit(0)
        except Exception as exc:
            print(f"[!] Auto-elevation failed: {exc}", file=sys.stderr)
        print("[!] Please right-click a terminal and choose 'Run as administrator', then re-run this command.", file=sys.stderr)
        sys.exit(3)
    # POSIX: use sudo.
    sudo = shutil_which("sudo")
    if sudo:
        os.execvp(sudo, [sudo, sys.executable, os.path.abspath(__file__)] + args)
    print("[!] Root privileges required. Re-run with: sudo python3 github_boost.py " + " ".join(args), file=sys.stderr)
    sys.exit(3)


def shutil_which(name: str):
    """Minimal cross-platform which() to avoid importing shutil unnecessarily."""
    path_var = os.environ.get("PATH", "")
    sep = ";" if platform.system() == "Windows" else ":"
    for directory in path_var.split(sep):
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
        if platform.system() == "Windows":
            candidate_exe = candidate + ".exe"
            if os.path.isfile(candidate_exe):
                return candidate_exe
    return None


def ensure_state_dirs() -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    os.makedirs(BACKUP_DIR, exist_ok=True)


def doh_query(domain: str, timeout: float = 6.0):
    """Query A records through DNS-over-HTTPS. Returns (ips, provider_name)."""
    for name, template, _ in DOH_ENDPOINTS:
        url = template.format(domain=urllib.parse.quote(domain))
        try:
            req = urllib.request.Request(url, headers={
                "Accept": "application/dns-json",
                "User-Agent": "github-access-boost/" + VERSION,
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", "replace"))
            answers = payload.get("Answer") or []
            ips = []
            for item in answers:
                if item.get("type") == 1 and item.get("data"):
                    ip = str(item["data"]).strip()
                    if ip not in ips:
                        ips.append(ip)
            if ips:
                return ips, name
        except Exception:
            continue
    return [], None


def local_resolve(domain: str):
    """Resolve using the system resolver (this reads the hosts file)."""
    try:
        infos = socket.getaddrinfo(domain, 443, socket.AF_UNSPEC, socket.SOCK_STREAM)
        ips = []
        for info in infos:
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
        return ips
    except Exception:
        return []


def http_probe(domain: str, ip: str, path: str = "/", timeout: float = 8.0):
    """
    Measure a plain HTTPS GET to `ip` while sending SNI/Host = `domain`.
    Returns a dict with http code, connect ms, total ms and optional error.
    """
    result = {"ip": ip, "code": 0, "connect_ms": None, "total_ms": None,
              "tls_verified": True, "error": None}
    t0 = time.perf_counter()
    raw_sock = None
    tls_sock = None
    try:
        raw_sock = socket.create_connection((ip, 443), timeout=timeout)
        t_conn = time.perf_counter()
        result["connect_ms"] = round((t_conn - t0) * 1000, 1)
        context = ssl.create_default_context()
        try:
            tls_sock = context.wrap_socket(raw_sock, server_hostname=domain)
            raw_sock = None
        except ssl.SSLCertVerificationError:
            # Latency-only fallback; no credentials are transmitted.
            context = ssl._create_unverified_context()
            raw_sock = socket.create_connection((ip, 443), timeout=timeout)
            tls_sock = context.wrap_socket(raw_sock, server_hostname=domain)
            raw_sock = None
            result["tls_verified"] = False
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {domain}\r\n"
            f"User-Agent: Mozilla/5.0 (github-access-boost/{VERSION})\r\n"
            "Accept: */*\r\n"
            "Connection: close\r\n\r\n"
        ).encode("ascii")
        tls_sock.sendall(request)
        header = b""
        while b"\r\n" not in header and len(header) < 8192:
            chunk = tls_sock.recv(4096)
            if not chunk:
                break
            header += chunk
        first_line = header.split(b"\r\n", 1)[0].decode("ascii", "replace")
        parts = first_line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            result["code"] = int(parts[1])
        result["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"[:240]
        result["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    finally:
        for sock in (tls_sock, raw_sock):
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
    return result


def probe_domain(domain: str, timeout: float = 8.0, workers: int = 8):
    """Probe all candidate IPs for one domain and pick the best reachable one."""
    meta = DOMAIN_TARGETS.get(domain, {"path": "/", "role": "unknown", "pin": "conditional"})
    path = meta["path"]

    doh_ips, provider = doh_query(domain)
    candidates = list(dict.fromkeys(doh_ips + FALLBACK_IPS.get(domain, [])))
    local_ips = local_resolve(domain)
    # Also benchmark the locally resolved IP so we can compare fairly.
    all_ips = list(dict.fromkeys(candidates + local_ips))
    if not all_ips:
        all_ips = local_ips or candidates

    measured = []
    with ThreadPoolExecutor(max_workers=min(workers, max(1, len(all_ips)))) as pool:
        futures = {pool.submit(http_probe, domain, ip, path, timeout): ip for ip in all_ips}
        for future in as_completed(futures):
            measured.append(future.result())

    reachable = [m for m in measured if m["code"] > 0]
    reachable.sort(key=lambda m: (m["total_ms"] if m["total_ms"] is not None else 1e9))
    local_reachable = [m for m in reachable if m["ip"] in local_ips]

    best = reachable[0] if reachable else None
    best_local = local_reachable[0] if local_reachable else None

    return {
        "domain": domain,
        "role": meta["role"],
        "pin": meta["pin"],
        "doh_provider": provider,
        "doh_ips": doh_ips,
        "local_ips": local_ips,
        "local_ip_is_ipv6": any(":" in ip for ip in local_ips),
        "measurements": sorted(measured, key=lambda m: (m["ip"], m["code"])),
        "best": best,
        "best_local": best_local,
    }


def fmt_ms(value) -> str:
    if value is None:
        return "  -  "
    return f"{value:>7.1f}ms"


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def cmd_doctor(args) -> int:
    print(f"github-access-boost v{VERSION} - doctor")
    print(f"OS: {platform.system()} {platform.release()} | Python {platform.python_version()}")
    print(f"Hosts file: {hosts_path()}")
    print(f"Admin/root: {'yes' if is_admin() else 'no'}")
    print()

    results = []
    with ThreadPoolExecutor(max_workers=min(args.workers, len(DOMAIN_TARGETS))) as pool:
        futures = {d: pool.submit(probe_domain, d, args.timeout, args.workers)
                   for d in DOMAIN_TARGETS}
        for domain in DOMAIN_TARGETS:
            results.append(futures[domain].result())

    print(f"{'Domain':<30} {'Local IP':<22} {'Local':>10} {'Best IP':<20} {'Best':>10} {'Code':>6}")
    print("-" * 106)
    for r in results:
        local = r["best_local"]
        best = r["best"]
        local_ip = (r["local_ips"][0] if r["local_ips"] else "-")
        if len(local_ip) > 21:
            local_ip = local_ip[:18] + "..."
        print(f"{r['domain']:<30} {local_ip:<22} {fmt_ms(local['total_ms']) if local else 'unreachable':>10} "
              f"{(best['ip'] if best else '-'):<20} {fmt_ms(best['total_ms']) if best else 'unreachable':>10} "
              f"{(best['code'] if best else 0):>6}")

    print()
    entries = []
    skipped = []
    blocked = []
    for r in results:
        domain = r["domain"]
        best = r["best"]
        local = r["best_local"]
        if best is None:
            blocked.append({"domain": domain, "role": r["role"],
                            "reason": "no reachable candidate IP (SNI/DNS interference)"})
            hint = " Use a mirror for raw-file downloads." if "raw" in domain else ""
            print(f"[!] {domain}: no reachable IP - likely blocked by the network.{hint}")
            continue

        # Decision rule: pin when the best IP is clearly better than local,
        # or when local resolution is IPv6 (common cause of "slow/broken" pages).
        local_ms = local["total_ms"] if local else None
        if r["pin"] == "never":
            should_pin = False
        else:
            should_pin = (
                r["pin"] == "always"
                or local is None
                or (local_ms is not None and best["total_ms"] is not None
                    and best["total_ms"] * 1.35 < local_ms)
            )
        if not should_pin:
            skipped.append({"domain": domain, "role": r["role"],
                            "reason": f"local DNS already fast ({fmt_ms(local_ms).strip()}); leave untouched"})
            print(f"[i] {domain}: local DNS is already fine ({fmt_ms(local_ms).strip()}) - no hosts entry needed.")
            continue

        entries.append({
            "domain": domain,
            "ip": best["ip"],
            "role": r["role"],
            "latency_ms": best["total_ms"],
            "local_latency_ms": local_ms,
            "reason": ("local resolution is IPv6/unreachable" if r["local_ip_is_ipv6"] or local is None
                       else "candidate IP is significantly faster"),
        })
        print(f"[+] {domain}: pin {best['ip']} ({fmt_ms(best['total_ms']).strip()})")

    plan = {
        "plan_version": PLAN_VERSION,
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": VERSION,
        "os": platform.system(),
        "hosts_path": hosts_path(),
        "entries": entries,
        "skipped": skipped,
        "blocked": blocked,
        "raw_mirrors": RAW_MIRRORS,
    }
    ensure_state_dirs()
    with open(PLAN_FILE, "w", encoding="utf-8") as handle:
        json.dump(plan, handle, indent=2, ensure_ascii=False)

    print()
    print(f"[i] Plan written to {PLAN_FILE} ({len(entries)} entries, {len(skipped)} skipped, {len(blocked)} blocked)")
    print("[i] Next: run `apply` to write these entries to the hosts file.")
    return 0


def load_plan() -> dict:
    if not os.path.isfile(PLAN_FILE):
        raise FileNotFoundError(f"No plan found at {PLAN_FILE}. Run `doctor` first.")
    with open(PLAN_FILE, "r", encoding="utf-8") as handle:
        return json.load(handle)


def flush_dns() -> bool:
    system = platform.system()
    commands = {
        "Windows": [["ipconfig", "/flushdns"]],
        "Darwin": [["dscacheutil", "-flushcache"], ["killall", "-HUP", "mDNSResponder"]],
        "Linux": [["systemd-resolve", "--flush-caches"],
                  ["resolvectl", "flush-caches"],
                  ["service", "nscd", "restart"]],
    }.get(system, [])
    ok = False
    for command in commands:
        try:
            completed = subprocess.run(command, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=20)
            if completed.returncode == 0:
                ok = True
                break
        except Exception:
            continue
    return ok


def cmd_apply(args) -> int:
    # Dry-run is read-only and must work without elevation.
    if getattr(args, "dry_run", False):
        return _apply_core(args)
    if not args.no_elevate and not is_admin():
        print("[i] Administrator/root privileges are required to edit the hosts file.")
        if args.yes:
            elevate()
        print("[!] Re-run with administrator privileges, or pass --yes to request elevation automatically.")
        return 3
    return _apply_core(args)


def _apply_core(args) -> int:
    plan = load_plan()
    entries = plan.get("entries") or []
    if not entries:
        print("[i] Plan contains no hosts entries; nothing to apply.")
        return 0

    path = hosts_path()
    if not os.path.isfile(path):
        print(f"[!] Hosts file not found: {path}", file=sys.stderr)
        return 2

    with open(path, "r", encoding="utf-8", errors="surrogateescape") as handle:
        current = handle.read()

    block_lines = [
        "",
        f"# ===== {MARKER} (generated {plan.get('generated_at', 'unknown')}) =====",
    ]
    for item in entries:
        host = item["domain"]
        ip = item["ip"]
        line = f"{ip}\t{host}"
        if MARKER in current and f"\t{host}" in current:
            # Already pinned - keep the existing line, do not duplicate.
            print(f"[i] {host}: already present, skipped.")
            continue
        block_lines.append(line)
        print(f"[+] {host} -> {ip}")
    block_lines.append(f"# ===== end {MARKER} =====")
    block = "\n".join(block_lines) + "\n"

    if args.dry_run:
        print("\n[dry-run] Block that would be appended:\n")
        print(block)
        return 0

    # Backup before any write.
    ensure_state_dirs()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(BACKUP_DIR, f"hosts-{stamp}.bak")
    with open(backup, "w", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(current)
    print(f"[i] Backup saved to {backup}")

    if MARKER in current:
        print("[i] Existing marker found; appending only new entries.")
    with open(path, "a", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(block)

    flushed = flush_dns()
    print(f"[i] DNS cache flushed: {'yes' if flushed else 'not confirmed (restart network if needed)'}")
    print("[OK] hosts file updated. Run `verify` to check the result.")
    return 0


def cmd_verify(args) -> int:
    print(f"github-access-boost v{VERSION} - verify")
    print(f"Hosts file: {hosts_path()}")
    print()
    rows = []
    with ThreadPoolExecutor(max_workers=min(args.workers, len(DOMAIN_TARGETS))) as pool:
        futures = {d: pool.submit(local_resolve, d) for d in DOMAIN_TARGETS}
        for domain in DOMAIN_TARGETS:
            rows.append((domain, futures[domain].result()))

    print(f"{'Domain':<30} {'System-resolved IP':<26} {'Status':>10}")
    print("-" * 70)
    all_ok = True
    for domain, ips in rows:
        display = ", ".join(ips[:2]) if ips else "FAILED"
        if len(display) > 25:
            display = display[:22] + "..."
        known = domain in DOMAIN_TARGETS
        status = "resolved" if ips else "ERR"
        if not ips:
            all_ok = False
        print(f"{domain:<30} {display:<26} {status:>10}")

    print()
    print("[i] Measuring actual HTTPS connections through the system resolver...")
    with ThreadPoolExecutor(max_workers=min(args.workers, len(DOMAIN_TARGETS))) as pool:
        futures = {d: pool.submit(http_probe, d, (local_resolve(d) or ["127.0.0.1"])[0],
                                  DOMAIN_TARGETS[d]["path"], args.timeout) for d in DOMAIN_TARGETS}
        for domain in DOMAIN_TARGETS:
            r = futures[domain].result()
            flag = "OK" if r["code"] > 0 else "FAIL"
            if r["code"] <= 0:
                all_ok = False
            print(f"  {domain:<30} HTTP {r['code']:<4} {fmt_ms(r['total_ms'])}  [{flag}]")

    return 0 if all_ok else 1


def cmd_restore(args) -> int:
    # Listing backups / previewing is read-only and needs no elevation.
    if not os.path.isdir(BACKUP_DIR):
        print("[!] No backups directory found.", file=sys.stderr)
        return 2
    backups = sorted(f for f in os.listdir(BACKUP_DIR) if f.startswith("hosts-") and f.endswith(".bak"))
    if not backups:
        print("[!] No backup files found.", file=sys.stderr)
        return 2
    target = args.file or backups[-1]
    source = os.path.join(BACKUP_DIR, target)
    if not os.path.isfile(source):
        print(f"[!] Backup not found: {source}", file=sys.stderr)
        return 2
    if not args.yes:
        print(f"[i] Available backups: {', '.join(backups[-5:])}")
        print(f"[i] Would restore {source} -> {hosts_path()}. Pass --yes to confirm.")
        return 0
    # Only the actual write requires elevation.
    if not args.no_elevate and not is_admin():
        elevate()
    if not is_admin() and not args.no_elevate:
        return 3
    with open(source, "r", encoding="utf-8", errors="surrogateescape") as handle:
        content = handle.read()
    with open(hosts_path(), "w", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(content)
    flush_dns()
    print(f"[OK] Restored hosts file from {target}")
    return 0


def to_mirror_url(url: str) -> str:
    """Convert a raw/blob GitHub URL to the recommended mirror URL."""
    normalized = url.strip()
    if "raw.githubusercontent.com/" in normalized:
        path = normalized.split("raw.githubusercontent.com/", 1)[1]
    elif "github.com/" in normalized:
        tail = normalized.split("github.com/", 1)[1].strip("/")
        parts = tail.split("/")
        if len(parts) >= 5 and parts[2] in ("blob", "raw"):
            path = f"{parts[0]}/{parts[1]}/{parts[3]}/" + "/".join(parts[4:])
        else:
            raise ValueError("Unrecognized GitHub URL (expected raw/... or blob/...)")
    else:
        raise ValueError("Unrecognized URL (expected raw.githubusercontent.com or github.com/.../blob/...)")
    return RAW_MIRRORS[0]["prefix"] + path


def cmd_mirror(args) -> int:
    if args.url:
        try:
            print(to_mirror_url(args.url))
        except ValueError as exc:
            print(f"[!] {exc}", file=sys.stderr)
            return 2
        return 0
    html = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "raw_mirror_tool.html")
    html = os.path.abspath(html)
    if os.path.isfile(html):
        print(f"[i] Open this local tool to convert links interactively:\n{html}")
        for mirror in RAW_MIRRORS:
            tag = " (recommended)" if mirror["recommended"] else ""
            print(f"  {mirror['name']}{tag}: {mirror['prefix']}")
    else:
        print("[!] Mirror tool asset not found; use the prefixes below:")
        for mirror in RAW_MIRRORS:
            print(f"  {mirror['name']}: {mirror['prefix']}")
    return 0


def cmd_all(args) -> int:
    rc = cmd_doctor(args)
    if rc != 0:
        return rc
    rc = cmd_apply(args)
    if rc != 0:
        return rc
    return cmd_verify(args)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="github_boost.py",
        description="Diagnose and fix slow/blocked GitHub access on Windows, macOS and Linux.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="command")

    def add_common(p):
        p.add_argument("--timeout", type=float, default=8.0, help="Per-request timeout in seconds (default: 8)")
        p.add_argument("--workers", type=int, default=8, help="Parallel probe workers (default: 8)")

    p_doctor = sub.add_parser("doctor", aliases=["probe"], help="Diagnose and benchmark, then save a plan")
    add_common(p_doctor)
    p_doctor.set_defaults(func=cmd_doctor)

    p_apply = sub.add_parser("apply", help="Write the saved plan into the hosts file")
    p_apply.add_argument("--dry-run", action="store_true", help="Show what would be written without writing")
    p_apply.add_argument("--yes", action="store_true", help="Request elevation automatically and confirm restore")
    p_apply.add_argument("--no-elevate", action="store_true", help="Do not attempt auto-elevation")
    p_apply.set_defaults(func=cmd_apply)

    p_verify = sub.add_parser("verify", help="Verify access through the system resolver")
    add_common(p_verify)
    p_verify.set_defaults(func=cmd_verify)

    p_restore = sub.add_parser("restore", help="Restore the hosts file from a backup")
    p_restore.add_argument("--file", help="Specific backup filename (default: most recent)")
    p_restore.add_argument("--yes", action="store_true", help="Confirm the restore and allow elevation")
    p_restore.add_argument("--no-elevate", action="store_true", help="Do not attempt auto-elevation")
    p_restore.set_defaults(func=cmd_restore)

    p_mirror = sub.add_parser("mirror", help="Convert a raw/blob URL to a mirror URL")
    p_mirror.add_argument("url", nargs="?", help="A raw.githubusercontent.com or github.com/.../blob/... URL")
    p_mirror.set_defaults(func=cmd_mirror)

    p_all = sub.add_parser("all", help="Run doctor, apply and verify in sequence")
    add_common(p_all)
    p_all.add_argument("--yes", action="store_true", help="Request elevation automatically")
    p_all.add_argument("--no-elevate", action="store_true", help="Do not attempt auto-elevation")
    p_all.add_argument("--dry-run", action="store_true", help="Do not write hosts file")
    p_all.set_defaults(func=cmd_all)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("\n[!] Interrupted.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"[!] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
