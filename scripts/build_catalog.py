#!/usr/bin/env python3
"""Generate skills/README.md, catalog.json, and llms-full.txt from repo truth.

Stdlib only, deterministic output (no volatile timestamps). Usage:
  python3 scripts/build_catalog.py           # (re)write all 3 catalog artifacts
  python3 scripts/build_catalog.py --check   # exit 1 if any artifact is stale
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SKILLS_REL = "skills"
SKILLS_README_REL = "skills/README.md"
CATALOG_JSON_REL = "catalog.json"
LLMS_FULL_REL = "llms-full.txt"

REPO_SLUG = "JerryLiu369/awesome-quant-skills"
REPO_URL = f"https://github.com/{REPO_SLUG}"
MAX_DESC = 140
MAX_LLMS_DESC = 65

CATEGORIES = {
    "alpha-factors": ("🧬", "Alpha & Factors", "因子与阿尔法"),
    "backtesting-audit": ("🧪", "Backtesting & Audit", "回测与审计"),
    "china-markets": ("🇨🇳", "China Markets", "中国市场 (A 股 / 期货)"),
    "crypto-web3": ("🪙", "Crypto & Web3", "加密与 Web3"),
    "global-equities": ("🌍", "Global Equities", "美股与全球权益"),
    "portfolio-risk": ("🛡️", "Portfolio & Risk", "组合与风控"),
}

COMPANION_RE = re.compile(
    r"(?<![A-Za-z0-9_:])(?:\.\./|\./)*((?:scripts|references|assets|workflows|examples|templates)/[A-Za-z0-9_./-]*)"
)
REL_LINK_RE = re.compile(r"\[[^\]]+\]\(\./([^)#\s]+)\)")
URL_RE = re.compile(r"https?://\S+")

GLANCE_ROW_RE = re.compile(
    r"^\|[^|\n]*\]\(#([^)]+)\)[^|\n]*\|[^|\n]*\|\s*(\d+)\s*\|\s*$",
    re.M,
)
ENTRY_RE = re.compile(
    r"^- \[((?:[^\[\]]|\[[^\]]*\])+)\]\(([^)]+)\)\s*[-–—]\s*(.+)$"
)
GITHUB_URL_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/.*)?$"
)
MIRROR_PATH_RE = re.compile(r"skills/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/SKILL\.md")


def github_heading_slug(heading_text: str) -> str:
    """Convert a Markdown heading into a GitHub-compatible anchor slug."""
    text = heading_text.strip()
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("`", "").lower()
    cleaned: list[str] = []
    for ch in text:
        if ch == " " or ch == "-" or ch == "_" or ch.isalnum():
            cleaned.append(ch)
    return "".join(cleaned).replace(" ", "-")


def parse_frontmatter(text: str) -> dict[str, str]:
    """Minimal YAML subset: `key: value`, quoted values, and | / > blocks."""
    m = re.search(r"^---\s*\n(.*?)\n---\s*$", text, re.S | re.M)
    if not m:
        return {}
    out: dict[str, str] = {}
    lines = m.group(1).splitlines()
    i = 0
    while i < len(lines):
        km = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", lines[i])
        i += 1
        if not km:
            continue
        key, val = km.group(1), km.group(2).strip()
        if val in ("|", ">", "|-", ">-", "|+", ">+"):
            block = []
            while i < len(lines) and (not lines[i].strip() or lines[i][:1] in " \t"):
                block.append(lines[i].strip())
                i += 1
            val = " ".join(b for b in block if b)
        else:
            cont = []
            while i < len(lines) and lines[i][:1] in " \t" and lines[i].strip():
                cont.append(lines[i].strip())
                i += 1
            if cont:
                val = " ".join([val, *cont])
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
        out[key] = val
    return out


def detect_companion_refs(text: str) -> list[str]:
    """Detect relative companion file/dir references in SKILL.md body (outside URLs)."""
    body = re.sub(r"<!--.*?-->", "", text, count=1, flags=re.S)
    body = re.sub(r"^---\s*\n.*?\n---\s*$", "", body.lstrip(), count=1, flags=re.S | re.M)
    body_no_urls = URL_RE.sub(" ", body)
    raw = COMPANION_RE.findall(body_no_urls) + REL_LINK_RE.findall(body_no_urls)
    cleaned: set[str] = set()
    for ref in raw:
        r = ref.rstrip(".,;:)'\"`")
        if r:
            cleaned.add(r)
    return sorted(cleaned)


def clean_trim(desc: str, max_len: int = MAX_DESC, md_table: bool = False) -> str:
    """Word/sentence-boundary trim without dangling backticks or openers."""
    desc = re.sub(r"\s+", " ", desc).strip()
    if len(desc) > max_len:
        cut = desc[: max_len - 1]
        # Prefer sentence boundary if reasonably far into the budget
        best_sent = -1
        for sep in (". ", "。", "；", "; "):
            idx = cut.rfind(sep)
            if idx >= int(max_len * 0.55):
                best_sent = max(best_sent, idx + (1 if sep in ("。", "；") else 0))
        if best_sent > 0:
            cut = cut[:best_sent]
        elif " " in cut and not re.search(r"[\u4e00-\u9fff]", cut[-3:]):
            sp = cut.rsplit(" ", 1)[0]
            if len(sp) >= int(max_len * 0.4):
                cut = sp
        # Strip dangling trailing punctuation or open brackets
        cut = cut.rstrip(" ,;:.-\u2014/\u3001\uff0c\u3002\uff1b\uff1a(\uff08[\u3010*_")
        # Fix unbalanced backticks left by truncation
        if cut.count("`") % 2 == 1:
            cut = cut[: cut.rfind("`")].rstrip(
                " ,;:.-\u2014/\u3001\uff0c\u3002\uff1b\uff1a(\uff08[\u3010*_"
            )
        desc = cut + "…"
    if md_table:
        desc = desc.replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")
    else:
        desc = desc.replace("|", "/")
    return desc


def trim(desc: str) -> str:
    """Backward-compatible alias for clean_trim for markdown tables."""
    return clean_trim(desc, max_len=MAX_DESC, md_table=True)


def parse_notice(root: Path = ROOT) -> dict[str, tuple[str, str]]:
    """local path -> (upstream slug, license label)."""
    info: dict[str, tuple[str, str]] = {}
    notice_file = root / "NOTICE.md"
    if not notice_file.is_file():
        return info
    for line in notice_file.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*`(skills/[^`]+)`\s*\|([^|]*)\|(.*)\|\s*$", line)
        if not m:
            continue
        path, up, lic = m.group(1), m.group(2).strip(), m.group(3).strip()
        slug = re.match(r"[\w.-]+/[\w.-]+", up)
        lic = lic.replace("**", "")
        if lic.startswith("Retains upstream"):
            lic = "Upstream license"
        else:
            lic = re.split(r"\s*[(;]", lic)[0].strip() or "See NOTICE"
        info[path] = (slug.group(0) if slug else up, lic)
    return info


def collect_mirrored_skills(root: Path = ROOT) -> list[dict[str, Any]]:
    """Scan skills/*/*/SKILL.md and return deterministic sorted skill records."""
    notice = parse_notice(root)
    skills_dir = root / SKILLS_REL
    records: list[dict[str, Any]] = []
    for f in sorted(skills_dir.glob("*/*/SKILL.md")):
        text = f.read_text(encoding="utf-8", errors="replace")
        fm = parse_frontmatter(text)
        rel = f.relative_to(root).as_posix()
        cat, dirname = f.parent.parent.name, f.parent.name
        fm_name = fm.get("name") or dirname
        imp = re.search(r"Imported from:\s*(\S+)", text)
        slug, lic = notice.get(rel, ("", "See NOTICE"))
        url = imp.group(1).rstrip("/") if imp else (f"https://github.com/{slug}" if slug else "")
        companion_refs = detect_companion_refs(text)
        records.append(
            {
                "install_id": dirname,
                "frontmatter_name": fm_name,
                "category": cat,
                "path": rel,
                "upstream_url": url,
                "upstream_slug": slug or re.sub(r"^https?://(www\.)?github\.com/", "", url),
                "license": lic,
                "standalone": len(companion_refs) == 0,
                "companion_refs": companion_refs,
                "description": re.sub(r"\s+", " ", fm.get("description", "")).strip(),
            }
        )
    records.sort(key=lambda r: (r["category"], r["install_id"]))
    return records


def build_skills_readme(root: Path = ROOT) -> str:
    """Build skills/README.md content deterministically."""
    skills = collect_mirrored_skills(root)
    cats: dict[str, list[dict[str, Any]]] = {}
    for sk in skills:
        cats.setdefault(sk["category"], []).append(sk)

    total = len(skills)
    standalone_count = sum(1 for s in skills if s["standalone"])
    companion_count = total - standalone_count

    L = [
        "<!-- GENERATED by scripts/build_catalog.py - DO NOT EDIT BY HAND. -->",
        "<!-- Regenerate: python3 scripts/build_catalog.py -->",
        "",
        "# Mirrored Skills Catalog / 镜像技能目录",
        "",
        f"> **{total} skills** in **{len(cats)} categories** "
        f"(**{standalone_count} standalone**, **{companion_count} with upstream companion refs**), "
        "mirrored as `SKILL.md`-only excerpts from upstream projects. Each keeps its original license "
        "(see [NOTICE.md](../NOTICE.md)); companion code lives upstream.",
        f"> 本目录由脚本生成，共收录 **{total}** 个镜像技能（仅 `SKILL.md`，其中 {standalone_count} 个自包含、{companion_count} 个引用上游配套文件），许可证沿用上游，详见 NOTICE.md。",
        "",
        "_Generated file — do not edit by hand. Run `python3 scripts/build_catalog.py`._",
        "",
        "## Install / 安装",
        "",
        "```bash",
        "./scripts/install_skill.sh --list                               # list skills / 列出全部",
        "./scripts/install_skill.sh --list --json                        # machine-readable list",
        "./scripts/install_skill.sh <id-or-name> --target claude         # install by dir or frontmatter name",
        "./scripts/install_skill.sh <id1> <id2> --target hermes          # install multiple skills",
        "./scripts/install_skill.sh <category> --target cursor --symlink # symlink whole category",
        "```",
        "",
        "Targets: `claude`, `hermes`, `codex`, `opencode`, `cursor`, `openclaw`, `gemini`, `agents`, `custom:<path>`. "
        "Add `--dry-run` to preview, `--force` to overwrite, `--symlink` to link live.",
        "",
        "## Categories / 分类",
        "",
    ]
    for cat in sorted(cats):
        e, en, zh = CATEGORIES.get(cat, ("📦", cat, cat))
        L.append(f"- {e} [{en} / {zh}](#{cat}) ({len(cats[cat])})")
    L.append("")
    for cat in sorted(cats):
        e, en, zh = CATEGORIES.get(cat, ("📦", cat, cat))
        rows = sorted(cats[cat], key=lambda r: r["install_id"].lower())
        L += [
            f'<a id="{cat}"></a>',
            "",
            f"## {e} {en} / {zh} ({len(rows)})",
            "",
            f"Install all: `./scripts/install_skill.sh {cat} --target claude`",
            "",
            "| Install ID (`frontmatter` if different) | Self-Contained | What it does | Upstream | License |",
            "|---|---|---|---|---|",
        ]
        for sk in rows:
            rel_inside_skills = f"{sk['category']}/{sk['install_id']}/SKILL.md"
            if sk["frontmatter_name"] != sk["install_id"]:
                skill_cell = f"[`{sk['install_id']}`]({rel_inside_skills}) (`{sk['frontmatter_name']}`)"
            else:
                skill_cell = f"[`{sk['install_id']}`]({rel_inside_skills})"
            sc_cell = "Standalone" if sk["standalone"] else "Companion refs"
            desc_cell = clean_trim(sk["description"], max_len=MAX_DESC, md_table=True)
            url = sk["upstream_url"]
            slug = sk["upstream_slug"]
            up_cell = f"[{slug}]({url})" if url else "n/a"
            lic_cell = sk["license"]
            L.append(f"| {skill_cell} | {sc_cell} | {desc_cell} | {up_cell} | {lic_cell} |")
        L.append("")
    L += [
        "---",
        "",
        f"Back to the [main directory]({REPO_URL}#readme) / "
        "[返回主目录](../README.zh-CN.md). Contributing: [CONTRIBUTING.md](../CONTRIBUTING.md).",
        "",
    ]
    return "\n".join(L)


def build(root: Path = ROOT) -> str:
    """Backward-compatible alias returning skills/README.md content."""
    return build_skills_readme(root)


def _normalize_join_key(url: str) -> str:
    u = url.strip().rstrip("/")
    if u.lower().endswith(".git"):
        u = u[:-4]
    return u.lower()


def _extract_repo_slug(label: str, url: str) -> str:
    m = GITHUB_URL_RE.match(url.strip())
    if m:
        owner, repo = m.group(1), m.group(2)
        if repo.endswith(".git"):
            repo = repo[:-4]
        return f"{owner}/{repo}"
    clean_label = re.sub(r"\[[^\]]*\]", "", label).strip()
    sm = re.search(r"[\w.-]+/[\w.-]+", clean_label)
    return sm.group(0) if sm else clean_label


def parse_readme_entries(markdown_text: str) -> list[dict[str, str]]:
    """Parse directory entries from README.md / README.zh-CN.md under At-a-glance sections."""
    glance_anchors = {m.group(1) for m in GLANCE_ROW_RE.finditer(markdown_text)}
    entries: list[dict[str, str]] = []
    section = ""
    subsection = ""
    in_dir = False
    in_fence = False

    for line in markdown_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("## "):
            h2 = line[3:].strip()
            slug = github_heading_slug(h2)
            if glance_anchors:
                in_dir = slug in glance_anchors
            else:
                low = h2.lower()
                in_dir = not any(
                    low.startswith(p)
                    for p in (
                        "at a glance",
                        "一览",
                        "📌",
                        "📦",
                        "🚀",
                        "📑",
                        "🧭",
                        "🤝",
                        "⚠",
                        "📄",
                        "star history",
                        "star 趋势",
                    )
                )
            section = h2
            subsection = ""
            continue
        if line.startswith("### ") and in_dir:
            subsection = line[4:].strip()
            continue
        if in_dir and line.startswith("- ["):
            m = ENTRY_RE.match(line)
            if not m:
                continue
            label, url, desc = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
            entries.append(
                {
                    "section": section,
                    "subsection": subsection,
                    "label": label,
                    "url": url,
                    "join_key": _normalize_join_key(url),
                    "description": desc,
                }
            )
    return entries


def infer_types(section: str, subsection: str, label: str, url: str, desc: str) -> list[str]:
    """Infer structured types from [skill, mcp, cli, framework, benchmark]."""
    text = f"{section} {subsection} {label} {url} {desc}".lower()
    sec_low = section.lower()
    desc_low = desc.lower()
    types: list[str] = []

    if any(
        k in text
        for k in (
            "skill.md",
            "skills",
            " skill",
            "skill ",
            "agentskills.io",
            "claude code",
            "plugin",
            "mirrored at",
        )
    ):
        types.append("skill")
    if (
        "mcp" in sec_low
        or "mcp" in desc_low
        or "mcp" in label.lower()
        or "model context protocol" in desc_low
        or "fastmcp" in desc_low
    ):
        types.append("mcp")
    if any(k in text for k in (" cli", "cli ", "cli,", "cli.", "command-line", "command line", "uvx ", "npx ")):
        types.append("cli")
    if "skill-native quant frameworks" in sec_low or any(
        k in desc_low
        for k in (
            "framework",
            "multi-agent platform",
            "operating system",
            "trading engine",
            "backtesting engine",
        )
    ):
        types.append("framework")
    if "benchmark" in sec_low or any(
        k in desc_low
        for k in (
            "benchmark",
            "eval harness",
            "evaluation harness",
            "evaluation environment",
            "leaderboard",
        )
    ):
        types.append("benchmark")

    if not types:
        types.append("skill")
    return types


def infer_auth_hint(desc_en: str, desc_zh: str = "") -> str:
    """Infer auth_hint in {keyless, api_key, paid, broker_account, unspecified}."""
    d = desc_en.lower()
    dz = desc_zh.lower()

    # Explicit standardized tags first if present
    if re.search(r"\[(?:keyless|free/keyless)\]", d):
        return "keyless"
    if re.search(r"\[(?:paid|paid/api)\]", d):
        return "paid"
    if re.search(r"\[(?:broker|broker account)\]", d):
        return "broker_account"
    if re.search(r"\[(?:free key|api key|freemium)\]", d):
        return "api_key"

    if any(
        k in d
        for k in (
            "brokerage account",
            "ibkr account",
            "ib gateway",
            "running ib gateway or tws",
            "schwab developer",
            "avanza brokerage",
            "mt5 terminal",
            "mt5 broker",
            "robinhood account",
            "tastytrade oauth",
            "bybit api",
            "okx api",
            "bitmex api",
            "alpaca api",
            "mexc api",
            "gate api",
            "exchange api key",
            "wallet credentials",
            "broker credentials",
            "longbridge account",
            "ninjatrader account",
            "kalshi api key",
            "hyperliquid api wallet",
        )
    ):
        return "broker_account"

    if any(
        k in d
        for k in (
            "paid plan",
            "paid subscription",
            "paid blave",
            "paid coinglass",
            "paid financial datasets",
            "billed per",
            "commercial api",
            "commercial use",
            "noncommercial use only",
            "metered credits",
            "19.99",
            "paid api key",
            "paid)",
        )
    ):
        return "paid"

    if any(
        k in d
        for k in (
            "no api key",
            "without api key",
            "without an api key",
            "no registration",
            "keyless",
            "zero-auth",
            "zero-key",
            "no signup",
            "free without signup",
            "free public",
            "public apis without",
        )
    ) or any(k in dz for k in ("无需 key", "免 key", "无需 api", "免注册")):
        return "keyless"

    if any(
        k in d
        for k in (
            "api key",
            "api token",
            "pro token",
            "oauth",
            "credentials",
            "byok",
            "free tier",
            "freemium",
            "trial",
            "license required",
            "licence required",
            "institutional license",
            "x402",
        )
    ):
        return "api_key"

    return "unspecified"


def build_catalog_data(root: Path = ROOT) -> dict[str, Any]:
    """Assemble full structured catalog dict from README.md, README.zh-CN.md, NOTICE.md, and skills/."""
    readme_en = (root / "README.md").read_text(encoding="utf-8")
    readme_zh = (root / "README.zh-CN.md").read_text(encoding="utf-8")

    en_raw = parse_readme_entries(readme_en)
    zh_raw = parse_readme_entries(readme_zh)
    zh_by_key = {e["join_key"]: e for e in zh_raw}

    mirrored_skills = collect_mirrored_skills(root)
    skills_by_upstream: dict[str, list[str]] = {}
    for sk in mirrored_skills:
        if sk["upstream_url"]:
            skills_by_upstream.setdefault(_normalize_join_key(sk["upstream_url"]), []).append(sk["path"])

    entries: list[dict[str, Any]] = []
    sections_count: dict[str, int] = {}
    subsections_count: dict[str, int] = {}

    for e in en_raw:
        zh_match = zh_by_key.get(e["join_key"], {})
        desc_en = e["description"]
        desc_zh = zh_match.get("description", "")
        url = e["url"]
        repo = _extract_repo_slug(e["label"], url)
        entry_id = repo.lower()

        # Match local mirrored SKILL.md paths
        matched_paths: list[str] = []
        if url.startswith("skills/") and url.endswith("/SKILL.md"):
            matched_paths.append(url)
        for mp in MIRROR_PATH_RE.findall(desc_en):
            if mp not in matched_paths:
                matched_paths.append(mp)
        # Also join by upstream GitHub repo slug URL
        if GITHUB_URL_RE.match(url):
            base_repo_url = _normalize_join_key(f"https://github.com/{repo}")
            for mp in skills_by_upstream.get(base_repo_url, []):
                if mp not in matched_paths:
                    matched_paths.append(mp)

        archived = (
            "[archived" in e["label"].lower()
            or desc_en.lower().startswith("[archived]")
            or "archived mirror" in e["label"].lower()
            or (url.startswith("skills/") and "offline/private" in desc_en.lower())
        )

        sec = e["section"]
        sub = e["subsection"]
        sections_count[sec] = sections_count.get(sec, 0) + 1
        if sub:
            sub_key = f"{sec} > {sub}"
            subsections_count[sub_key] = subsections_count.get(sub_key, 0) + 1

        entries.append(
            {
                "id": entry_id,
                "repo": repo,
                "url": url,
                "section": sec,
                "subsection": sub or None,
                "description_en": desc_en,
                "description_zh": desc_zh,
                "types": infer_types(sec, sub, e["label"], url, desc_en),
                "auth_hint": infer_auth_hint(desc_en, desc_zh),
                "mirrored_path": matched_paths[0] if matched_paths else None,
                "mirrored_paths": matched_paths,
                "archived": archived,
            }
        )

    # Strip internal-only helper field from mirrored_skills output
    mirrored_out = [
        {
            "install_id": sk["install_id"],
            "frontmatter_name": sk["frontmatter_name"],
            "category": sk["category"],
            "path": sk["path"],
            "upstream_url": sk["upstream_url"],
            "license": sk["license"],
            "standalone": sk["standalone"],
            "companion_refs": sk["companion_refs"],
            "description": sk["description"],
        }
        for sk in mirrored_skills
    ]

    return {
        "schema_version": "1.0",
        "repo": REPO_SLUG,
        "stats": {
            "total_entries": len(entries),
            "mirrored_skills": len(mirrored_out),
            "sections": sections_count,
            "subsections": subsections_count,
        },
        "entries": entries,
        "mirrored_skills": mirrored_out,
    }


def build_catalog_json(root: Path = ROOT) -> str:
    """Build deterministic catalog.json content."""
    data = build_catalog_data(root)
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def build_llms_full(root: Path = ROOT) -> str:
    """Build compact, token-efficient llms-full.txt index (~35-55 KB)."""
    data = build_catalog_data(root)
    stats = data["stats"]
    mirrored = data["mirrored_skills"]
    entries = data["entries"]

    standalone_cnt = sum(1 for s in mirrored if s["standalone"])
    companion_cnt = len(mirrored) - standalone_cnt

    lines: list[str] = [
        f"# Awesome Quant Skills — Full Compact Index ({stats['total_entries']} entries, {stats['mirrored_skills']} mirrored skills)",
        "",
        f"> Repo: {REPO_URL}",
        "> Research & educational use only — default to paper trading and human approval (SECURITY.md).",
        f"> Structured JSON index: catalog.json | Overview: llms.txt | EN/ZH docs: README.md, README.zh-CN.md",
        f"> Mirrored pack: {stats['mirrored_skills']} SKILL.md files ({standalone_cnt} standalone, {companion_cnt} with upstream companion refs).",
        "",
        "## Quick Install (Mirrored Skills)",
        "",
        "```bash",
        "./scripts/install_skill.sh --list --json",
        "./scripts/install_skill.sh <install_id_or_frontmatter_name> --target <claude|hermes|codex|opencode|cursor|openclaw|gemini|agents> [--symlink]",
        "```",
        "",
        f"## Mirrored Skills ({stats['mirrored_skills']})",
        "",
        "install_id | frontmatter_name | category | self_contained | license | path",
        "---|---|---|---|---|---",
    ]
    for sk in mirrored:
        sc = "standalone" if sk["standalone"] else "companion-refs"
        lines.append(
            f"{sk['install_id']} | {sk['frontmatter_name']} | {sk['category']} | {sc} | {sk['license']} | {sk['path']}"
        )

    lines += [
        "",
        f"## Directory Entries ({stats['total_entries']})",
        "",
        "Format: `- Owner/Repo | [types] | [auth] | URL | concise description`",
    ]

    cur_sec = None
    cur_sub = None
    for ent in entries:
        if ent["section"] != cur_sec:
            cur_sec = ent["section"]
            cur_sub = None
            lines += ["", f"### {cur_sec}"]
        if ent["subsection"] != cur_sub:
            cur_sub = ent["subsection"]
            if cur_sub:
                lines += ["", f"#### {cur_sub}"]
        types_str = ",".join(ent["types"])
        auth_str = ent["auth_hint"]
        concise = clean_trim(ent["description_en"], max_len=MAX_LLMS_DESC, md_table=False)
        extra = " [ARCHIVED]" if ent["archived"] else ""
        if ent["mirrored_path"]:
            extra += f" [mirror:{ent['mirrored_path']}]"
        lines.append(
            f"- {ent['repo']} | [{types_str}] | [{auth_str}] | {ent['url']} | {concise}{extra}"
        )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if skills/README.md, catalog.json, or llms-full.txt is stale",
    )
    ap.add_argument(
        "--root",
        default=str(ROOT),
        help="Repository root directory (default: script parent)",
    )
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()

    targets = [
        (root / SKILLS_README_REL, build_skills_readme(root)),
        (root / CATALOG_JSON_REL, build_catalog_json(root)),
        (root / LLMS_FULL_REL, build_llms_full(root)),
    ]

    if args.check:
        stale: list[str] = []
        for path, expected in targets:
            rel = path.relative_to(root).as_posix()
            cur = path.read_text(encoding="utf-8") if path.is_file() else None
            if cur != expected:
                status = "missing" if cur is None else "stale"
                stale.append(f"{rel} ({status})")
        if stale:
            print(
                "Catalog artifact(s) out of date: "
                + ", ".join(stale)
                + "; run: python3 scripts/build_catalog.py",
                file=sys.stderr,
            )
            return 1
        print("All catalog artifacts (skills/README.md, catalog.json, llms-full.txt) are up to date.")
        return 0

    for path, content in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"Wrote {path.relative_to(root).as_posix()} ({len(content.encode('utf-8'))} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
