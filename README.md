# GitHub Access Boost

**中文说明见下方 [中文版](#中文版) · English below**

A portable **Agent Skill** that diagnoses and fixes slow or blocked GitHub access in mainland China (and other restricted networks). Zero third-party dependencies, works on **Windows, macOS and Linux**, usable by both AI agents and humans.

> **Core finding from real-world testing:** `github.com` itself is usually fine. The slowness comes from **static-asset / raw-file domains being resolved to unreachable IPs** (often IPv6 like `2606:50c0::`), plus **browser Secure DNS (DoH) bypassing the hosts file**. This tool benchmarks real IPs via DNS-over-HTTPS, pins only the domains that genuinely need it, and tells you how to turn off browser DoH.

| Symptom | Cause | Fix |
|---|---|---|
| Homepage opens but images / scripts / README hang | Asset domains resolve to unreachable IPv6 | Pin tested IPv4 via hosts |
| `raw.githubusercontent.com` fails even with hosts | SNI-based blocking of the domain itself | `mirror` subcommand / interactive converter |
| hosts is set but the browser still feels slow | Browser DoH bypasses system hosts | Disable Secure DNS in Chrome/Edge/Safari |
| `git clone` hangs | `codeload.github.com` / `api.github.com` slow | Pin tested IPv4 via hosts |

---

## Quick Install (for humans)

### Option A — Download the Release zip (easiest)

1. Go to [Releases](https://github.com/ksw3186/github-access-boost/releases/latest) and download `github-access-boost.zip`.
2. Unzip it. You get the folder `github-access-boost/`.
3. **macOS:** double-click **`assets/mac_github_boost.command`** in Finder → one-click setup (see below).
   - The Release zip already marks it executable. If you got the files via `git clone`, run `chmod +x assets/mac_github_boost.command` once first.
   - If macOS says "cannot be opened because it is from an unidentified developer": right-click the file → **Open** → **Open**.
4. **Windows / Linux:** open a terminal in the folder and run the one-shot command (Python 3.8+ required):

```bash
python scripts/github_boost.py all --yes        # Windows: python
python3 scripts/github_boost.py all --yes       # macOS / Linux
```

You will be asked once for **admin/root** permission (UAC "Yes" on Windows, `sudo` password on macOS/Linux). That is the OS requiring it to edit the hosts file; no agent can bypass it.

### Option B — Install as an Agent Skill

Works with any agent following the `SKILL.md` convention (WorkBuddy, Claude Code, and compatible tools). Copy the **whole folder** into your agent's skills directory and restart the agent:

```bash
# WorkBuddy
cp -r github-access-boost ~/.workbuddy/skills/

# Claude Code / generic agents
cp -r github-access-boost ~/.claude/skills/
```

Once installed, just tell the agent something like *"GitHub 打不开/很慢，帮我修一下"* or *"diagnose and fix GitHub access"* — it will read `SKILL.md` and follow the diagnosis-first workflow automatically.

> Even for agents that do **not** auto-load `SKILL.md`, the bundled `scripts/github_boost.py` is a plain CLI tool any agent can execute directly.

### Option C — Git clone

```bash
git clone https://github.com/ksw3186/github-access-boost.git
cd github-access-boost
python3 scripts/github_boost.py all --yes
```

---

## macOS One-Click Package

`assets/mac_github_boost.command` does everything in one双击:

1. Runs `doctor` — queries A records via 3 DoH providers and benchmarks candidate IPs with real HTTPS requests.
2. Runs `apply --yes` — automatically requests `sudo`, backs up `/etc/hosts`, writes only the domains needing a pin, flushes DNS cache.
3. Disables Chrome / Edge **Secure DNS (DoH)** in every profile (`dns_over_https.mode = off`, `async_dns.enabled = false`), backing up each `Preferences` file first. If a browser is running, it asks you to quit it first so the change is not overwritten.
4. Prints Safari instructions and a one-line speed check.

Safari (macOS 14+): **Settings → DNS → turn OFF "Encrypt DNS"** if enabled. Older macOS versions do not have built-in DoH in Safari.

---

## Command Reference

Requires Python 3.8+ (standard library only — no `pip install`).

```bash
python3 scripts/github_boost.py doctor                    # 1. Diagnose (read-only, no elevation)
python3 scripts/github_boost.py apply --dry-run           # 2. Preview what would be written
python3 scripts/github_boost.py apply --yes               # 3. Apply (UAC / sudo prompt)
python3 scripts/github_boost.py verify                    # 4. Verify real speed
python3 scripts/github_boost.py all --yes                 # doctor + apply + verify
python3 scripts/github_boost.py restore                   # List backups (read-only)
python3 scripts/github_boost.py restore --yes             # Roll back to latest backup
python3 scripts/github_boost.py mirror "<github-url>"     # Convert a blocked raw/blob URL
```

| Command | What it does |
|---|---|
| `doctor` | DoH lookup + parallel HTTPS benchmark + local resolver comparison, saves plan to `~/.github-access-boost/plan.json` |
| `apply` | Appends a marked, idempotent block to hosts; auto-backup + DNS flush. Flags: `--dry-run`, `--yes`, `--no-elevate` |
| `verify` | Shows system-resolved IPs and real HTTPS latency |
| `restore` | Rolls back hosts from `~/.github-access-boost/backups/` (`--file <name>` to pick one, `--yes` to confirm) |
| `mirror` | Converts `raw.githubusercontent.com` or `github.com/.../blob/...` to a working mirror URL |
| `all` | Runs `doctor` → `apply` → `verify` in one shot |

For blocked raw files you can also open `assets/raw_mirror_tool.html` in a browser: paste link → convert → click to copy.

---

## Project Structure

```
github-access-boost/
├── SKILL.md                         # Agent workflow & decision rules
├── README.md                        # This file
├── LICENSE                          # MIT
├── .gitignore
├── scripts/
│   └── github_boost.py              # Entire zero-dependency cross-platform tool
├── references/
│   ├── domains.md                   # Domain roles, failure modes, pin policy
│   ├── mirrors.md                   # Mirror list, caveats, security notes
│   └── troubleshooting.md           # Elevation, DNS flush, edge cases
└── assets/
    ├── mac_github_boost.command     # macOS one-click setup (hosts + DoH)
    └── raw_mirror_tool.html         # Interactive raw-link converter
```

---

## Safety & Caveats

- **Never pin `github.com` itself.** Real-world tests show the main site is already fast via the ISP resolver; pinning it can pick a worse or questionable IP. Only asset/API/codeload/raw domains are considered.
- **Automatic backup & idempotent write.** Hosts edits are marked with a comment block and never duplicate entries. `restore --yes` rolls back cleanly.
- **Benchmarks only hit public GET paths — no credentials, no private data.**
- **Never send private-repository URLs to mirrors.** Mirrors are third-party proxies; use a mobile hotspot or VPN for private repos.
- **IPs are not permanent.** Re-run `doctor` whenever problems come back.
- **Browser DoH must be off** for hosts to take effect in Chrome/Edge/Safari. The macOS one-click package handles Chrome/Edge automatically; on Windows turn off "Use secure DNS" in browser settings.
- **raw.githubusercontent.com SNI blocking** cannot be fixed by hosts; use the `mirror` fallback when all candidate IPs are unreachable.

## License

MIT — see [LICENSE](LICENSE).

---

---

# 中文版

一个可便携、**任意兼容 Agent Skills 的智能体都能用**的 GitHub 加速 Skill。零第三方依赖，支持 **Windows / macOS / Linux**，既能被 AI 智能体自动调用，也能人手动跑。

> **实测核心结论：`github.com` 主站本身通常不慢。** 真正拖慢页面的是资源域名（`github.githubassets.com` 等）被解析到国内连不通的 IPv6，以及 **浏览器「安全 DNS（DoH）」会绕过系统 hosts**。本工具通过 DoH 查真实 IP、并发测速、只钉需要钉的域名，并帮你关闭浏览器 DoH。

## 一分钟安装

### 方式一：下载 Release zip（最省事）

1. 打开 [最新版 Release](https://github.com/ksw3186/github-access-boost/releases/latest)，下载 `github-access-boost.zip` 并解压。
2. **Mac 用户**：在 Finder 里双击 **`assets/mac_github_boost.command`**，一键完成全部配置。
   - Release zip 里已带可执行权限；若是通过 `git clone` 获取，先执行一次 `chmod +x assets/mac_github_boost.command`。
   - 若提示"来自身份不明的开发者"：右键点文件 → **打开** → **打开**。
3. **Windows / Linux 用户**：在解压目录打开终端，执行：

```bash
python scripts/github_boost.py all --yes     # Windows
python3 scripts/github_boost.py all --yes    # macOS / Linux
```

中途会弹一次**管理员/root 授权**（Windows 点「是」，Mac 输开机密码）——这是操作系统改 hosts 的硬性要求，任何工具都无法静默跳过。

### 方式二：装进 AI 智能体（自动触发）

把**整个 `github-access-boost/` 文件夹**复制到对应目录，重启智能体：

| 智能体 | 安装路径 |
|---|---|
| WorkBuddy | `~/.workbuddy/skills/github-access-boost/` |
| Claude Code | `~/.claude/skills/github-access-boost/` |
| 其他兼容 `SKILL.md` 规范的智能体 | 该智能体的 `skills/` 目录 |

装好后直接对智能体说「GitHub 打不开/很慢，帮我修一下」或「diagnose and fix GitHub access」，它会自动按 `SKILL.md` 的流程先诊断再修改。

> 即使某个智能体不支持自动加载 `SKILL.md`，也可以直接让它执行 `scripts/github_boost.py`，照样能用。

## Mac 一键包做了什么

双击 `assets/mac_github_boost.command` 会自动完成：

1. **现场测速**：通过 3 个 DoH 源查询真实 IPv4，并发 HTTPS 实测，挑出你这台机器、这条网络下最快的 IP（**不会照搬别人电脑的 IP**）。
2. **写入 hosts**：自动请求 `sudo`、备份 `/etc/hosts`、只写需要钉的域名、刷新 DNS 缓存。
3. **关闭浏览器 DoH**：把 Chrome / Edge 所有配置文件的「安全 DNS」设为关闭（先备份 `Preferences`）。如果浏览器还开着，会提示你先退出，避免退出时把改动覆盖回去。
4. **提示收尾**：Safari（macOS 14+）到「设置 → DNS」关掉「加密 DNS」，重开浏览器即可生效。

## 常用命令（需 Python 3.8+）

| 命令 | 用途 |
|---|---|
| `doctor` | 只诊断测速，不改任何东西，生成推荐方案 |
| `apply --dry-run` | 预览将要写入的内容（不需要权限） |
| `apply --yes` | 备份并写入 hosts、刷新 DNS |
| `verify` | 实测各域名当前解析 IP 与访问耗时 |
| `restore` / `restore --yes` | 查看备份 / 一键回滚 |
| `mirror "<链接>"` | 把打不开的 raw/blob 链接转成可用镜像地址 |
| `all --yes` | 诊断 + 应用 + 验证一条龙 |

raw 文件打不开还可以用浏览器打开 `assets/raw_mirror_tool.html`：粘贴链接 → 一键转换 → 点击复制。

## 注意事项

- **不要钉主站 `github.com`**：实测本地 DNS 就够快，乱钉反而可能更慢。
- **写入前自动备份、重复运行不会重复追加**，随时 `restore --yes` 回滚。
- **测速只访问公开路径，不涉及任何账号凭证。**
- **私有仓库绝对不要用镜像**：镜像是第三方代理，有泄露风险，请用手机热点或合规网络直连。
- **IP 会随时间变化**：以后又变慢，重新跑一次 `doctor` 即可。
- **浏览器 DoH 必须关闭**，否则 hosts 对浏览器不生效；Mac 一键包会自动处理 Chrome/Edge，Windows 请在浏览器设置里关「使用安全 DNS」。
- **`raw.githubusercontent.com` 被按域名 SNI 阻断时**，hosts 救不了，用 `mirror` 兜底。

## 协议

MIT — 见 [LICENSE](LICENSE)。
