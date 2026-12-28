#!/usr/bin/env python3
"""Auto-update ajsai47/ajsai47 profile README with live GitHub PR & star stats.

Uses only Python standard library so it runs in seconds on GitHub Actions
with zero external package installs.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

USERNAME = "ajsai47"
CLAUDE_MEM_OWNER = "thedotmack"
CLAUDE_MEM_REPO = "claude-mem"
README_PATH = Path(__file__).resolve().parent.parent / "README.md"

# Verified permanent 2026 baseline snapshot (includes private + public contributions
# that GitHub's rolling 12-month graph gradually ages out starting in 2027).
SNAPSHOT_2026_CONTRIBUTIONS = 157_879
ALL_TIME_MERGED_PRS_FLOOR = 1_072

# Flagship ecosystems highlighted above the fold (shown in curated order; live
# stars, PR links, and Merged/Open status are refreshed automatically).
FEATURED_ECOSYSTEMS: list[dict[str, object]] = [
    {"label": "OpenClaw", "repos": ["openclaw/openclaw"], "summary": "Native memory plugin & skill"},
    {"label": "Everything Claude Code", "repos": ["affaan-m/ECC"], "summary": "Claude-Mem plugin & skill integration"},
    {"label": "NousResearch / Hermes Agent", "repos": ["NousResearch/hermes-agent"], "summary": "Persistent memory provider plugin"},
    {"label": "OpenCode", "repos": ["anomalyco/opencode"], "summary": "Local MCP & persistent memory docs/config"},
    {"label": "Firecrawl", "repos": ["firecrawl/firecrawl"], "summary": "Claude-Mem MCP integration"},
    {"label": "Claw Code", "repos": ["ultraworkers/claw-code"], "summary": "Local stdio MCP integration"},
    {"label": "llama.cpp", "repos": ["ggml-org/llama.cpp"], "summary": "Local memory integration guide & MCP setup"},
    {"label": "HKUDS (DeepTutor & LightRAG)", "repos": ["HKUDS/DeepTutor", "HKUDS/LightRAG"], "summary": "Opt-in memory tool & RAG bridge"},
    {"label": "ByteDance DeerFlow", "repos": ["bytedance/deer-flow"], "summary": "Persistent memory MCP integration"},
    {"label": "Tencent WeKnora", "repos": ["Tencent/WeKnora"], "summary": "MCP memory integration"},
    {"label": "CopilotKit", "repos": ["CopilotKit/CopilotKit"], "summary": "Claude-Mem integration"},
    {"label": "Oh My Codex", "repos": ["Yeachan-Heo/oh-my-codex"], "summary": "Opt-in MCP registry integration"},
    {"label": "Promptfoo", "repos": ["promptfoo/promptfoo"], "summary": "Agent memory eval integration"},
    {"label": "Vercel AI SDK", "repos": ["vercel/ai"], "summary": "Persistent memory provider & docs"},
    {"label": "NVIDIA (NemoClaw & Nemotron)", "repos": ["NVIDIA/NemoClaw", "NVIDIA-NeMo/Nemotron"], "summary": "Opt-in Claude-Mem MCP integration"},
    {"label": "Pydantic AI", "repos": ["pydantic/pydantic-ai"], "summary": "Persistent memory integration"},
    {"label": "AWS (Strands & AI-DLC)", "repos": ["strands-agents/harness-sdk", "awslabs/aidlc-workflows"], "summary": "Agent harness & workflow memory skill"},
    {"label": "LangChain4j", "repos": ["langchain4j/langchain4j"], "summary": "MCP persistent memory integration"},
    {"label": "DeepChat & MCPHub", "repos": ["ThinkInAIXYZ/deepchat", "samanhappy/mcphub"], "summary": "Built-in MCP server presets"},
    {"label": "JetBrains ThinkRail", "repos": ["JetBrains/thinkrail"], "summary": "Opt-in Claude-Mem provider"},
    {"label": "Raycast Extensions", "repos": ["raycast/extensions"], "summary": "Claude-Mem Raycast extension"},
    {"label": "NanoMuse", "repos": ["nano-muse/nanoMuse"], "summary": "Opt-in memory integration"},
    {"label": "Databricks Unity Catalog", "repos": ["unitycatalog/unitycatalog"], "summary": "MCP memory integration"},
    {"label": "Alibaba ModelScope (ms-agent)", "repos": ["modelscope/ms-agent"], "summary": "Opt-in persistent memory tool"},
    {"label": "TanStack AI", "repos": ["TanStack/ai"], "summary": "Official memory docs, Intent skill & CLI add-on"},
    {"label": "Google ADK", "repos": ["google/adk-docs"], "summary": "ADK persistent memory docs & adapter"},
    {"label": "Dify Official Marketplace", "repos": ["langgenius/dify-plugins"], "summary": "[Official Claude-Mem Plugin](https://marketplace.dify.ai/plugin/ajsai47/claude-mem) *(Dify ecosystem)*"},
]


def get_token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    return subprocess.check_output(["gh", "auth", "token"], text=True).strip()


def graphql(query: str, token: str, retries: int = 3) -> dict:
    payload = json.dumps({"query": query}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "ajsai47-profile-updater/1.0",
        },
        method="POST",
    )
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                if "errors" in body:
                    raise RuntimeError(f"GraphQL errors: {body['errors']}")
                return body["data"]
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            last_err = exc
            if attempt + 1 < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GraphQL request failed after {retries} attempts: {last_err}")


def fetch_all_prs(token: str) -> tuple[int, list[dict]]:
    all_prs: list[dict] = []
    cursor: str | None = None
    cmem_stars = 124_000
    while True:
        after = f', after: "{cursor}"' if cursor else ""
        cmem_block = (
            f'cmem: repository(owner: "{CLAUDE_MEM_OWNER}", name: "{CLAUDE_MEM_REPO}") {{ stargazerCount }}'
            if cursor is None
            else ""
        )
        q = f"""
        {{
          {cmem_block}
          user(login: "{USERNAME}") {{
            pullRequests(first: 100, states: [MERGED, OPEN], orderBy: {{field: CREATED_AT, direction: DESC}}{after}) {{
              pageInfo {{ hasNextPage endCursor }}
              nodes {{
                number
                title
                url
                state
                repository {{
                  nameWithOwner
                  isPrivate
                  stargazerCount
                }}
              }}
            }}
          }}
        }}
        """
        data = graphql(q, token)
        if cursor is None and data.get("cmem"):
            cmem_stars = int(data["cmem"]["stargazerCount"])
        pr_page = data["user"]["pullRequests"]
        all_prs.extend(pr_page["nodes"])
        if not pr_page["pageInfo"]["hasNextPage"]:
            break
        cursor = pr_page["pageInfo"]["endCursor"]
    return cmem_stars, all_prs


def format_stars(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M★"
    if n >= 10_000:
        return f"{n / 1_000:.1f}k★"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k★"
    return f"{n:,}★"


def group_external_repos(prs: list[dict]) -> dict[str, dict]:
    by_repo: dict[str, dict] = {}
    for p in prs:
        repo_obj = p.get("repository")
        if not repo_obj or repo_obj.get("isPrivate"):
            continue
        name = repo_obj["nameWithOwner"]
        lower = name.lower()
        if lower.startswith(f"{USERNAME.lower()}/") or lower.startswith(f"{CLAUDE_MEM_OWNER.lower()}/"):
            continue
        entry = by_repo.setdefault(
            name,
            {
                "repo": name,
                "stars": int(repo_obj.get("stargazerCount") or 0),
                "merged": [],
                "open": [],
            },
        )
        entry["stars"] = max(entry["stars"], int(repo_obj.get("stargazerCount") or 0))
        bucket = "merged" if p["state"] == "MERGED" else "open"
        entry[bucket].append({"number": p["number"], "url": p["url"]})
    # Sort PR numbers descending inside each bucket
    for entry in by_repo.values():
        entry["merged"].sort(key=lambda x: x["number"], reverse=True)
        entry["open"].sort(key=lambda x: x["number"], reverse=True)
    return by_repo


def status_badge(has_merged: bool, has_open: bool) -> str:
    if has_merged and has_open:
        return "🟣 **Merged** · 🟢 Open"
    if has_merged:
        return "🟣 **Merged**"
    return "🟢 Open"


def build_stats_block(cmem_stars: int, by_repo: dict[str, dict]) -> str:
    total_repos = len(by_repo)
    merged_repos = sum(1 for r in by_repo.values() if r["merged"])
    open_only_repos = sum(1 for r in by_repo.values() if not r["merged"] and r["open"])
    total_stars = sum(r["stars"] for r in by_repo.values())
    reach_str = f"{total_stars / 1_000_000:.2f}M+ ★" if total_stars >= 1_000_000 else f"{total_stars:,} ★"
    cmem_k = f"{cmem_stars // 1_000}k+★"

    return "\n".join(
        [
            "| 2026 Snapshot | All-Time Merged PRs | External Ecosystems | Combined Repo Reach |",
            "| :---: | :---: | :---: | :---: |",
            (
                f"| **{SNAPSHOT_2026_CONTRIBUTIONS:,}** contributions | "
                f"**{ALL_TIME_MERGED_PRS_FLOOR:,}+** merged *(78+ in [`claude-mem`](https://github.com/thedotmack/claude-mem), {cmem_k})* | "
                f"**{total_repos} repos** *({merged_repos} merged · {open_only_repos} open)* | "
                f"**{reach_str}** |"
            ),
        ]
    )


def build_featured_block(by_repo: dict[str, dict]) -> str:
    lines = [
        "| Ecosystem | Stars | Integration | PR(s) | Status |",
        "| :--- | :---: | :--- | :--- | :--- |",
    ]
    for item in FEATURED_ECOSYSTEMS:
        repos = [r for r in item["repos"] if r in by_repo]  # type: ignore[index]
        if not repos:
            continue
        combined_stars = sum(by_repo[r]["stars"] for r in repos)
        has_merged = any(by_repo[r]["merged"] for r in repos)
        has_open = any(by_repo[r]["open"] for r in repos)

        pr_links: list[str] = []
        for r in repos:
            short = r.split("/", 1)[1]
            entry = by_repo[r]
            chosen = entry["merged"][:2] if entry["merged"] else entry["open"][:2]
            for pr in chosen:
                label = f"{short}#{pr['number']}" if len(repos) > 1 else f"#{pr['number']}"
                pr_links.append(f"[`{label}`]({pr['url']})")

        primary_repo = repos[0]
        eco_link = f"[**{item['label']}**](https://github.com/{primary_repo})"
        lines.append(
            f"| {eco_link} | `{format_stars(combined_stars)}` | {item['summary']} | {', '.join(pr_links)} | {status_badge(has_merged, has_open)} |"
        )
    return "\n".join(lines)


def build_all_repos_block(by_repo: dict[str, dict]) -> str:
    ordered = sorted(by_repo.values(), key=lambda x: (-x["stars"], x["repo"].lower()))
    total_repos = len(ordered)
    total_stars = sum(x["stars"] for x in ordered)
    reach_str = f"{total_stars / 1_000_000:.2f}M+" if total_stars >= 1_000_000 else f"{total_stars:,}"
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    lines = [
        "<details>",
        f"<summary><strong>View all {total_repos} contributed open-source repositories ({reach_str} combined stars)</strong></summary>",
        "",
        "| # | Repository | Stars | PR(s) | Status |",
        "| :---: | :--- | :---: | :--- | :--- |",
    ]
    for idx, entry in enumerate(ordered, 1):
        repo = entry["repo"]
        prs = entry["merged"] + entry["open"]
        pr_str = ", ".join(f"[`#{p['number']}`]({p['url']})" for p in prs[:3])
        st = status_badge(bool(entry["merged"]), bool(entry["open"]))
        lines.append(
            f"| {idx} | [`{repo}`](https://github.com/{repo}) | `{format_stars(entry['stars'])}` | {pr_str} | {st} |"
        )
    lines.extend(
        [
            "",
            f"_Auto-synced daily via GitHub Actions · Last updated {today} UTC._",
            "</details>",
        ]
    )
    return "\n".join(lines)


def replace_section(content: str, marker: str, body: str) -> str:
    pattern = re.compile(
        rf"(<!-- {marker}:START -->).*?(<!-- {marker}:END -->)",
        re.DOTALL,
    )
    if not pattern.search(content):
        raise ValueError(f"Missing markers for {marker} in {README_PATH}")
    return pattern.sub(rf"\1\n{body}\n\2", content, count=1)


def main() -> int:
    token = get_token()
    cmem_stars, prs = fetch_all_prs(token)
    by_repo = group_external_repos(prs)

    readme = README_PATH.read_text(encoding="utf-8")
    readme = replace_section(readme, "STATS", build_stats_block(cmem_stars, by_repo))
    readme = replace_section(readme, "FEATURED", build_featured_block(by_repo))
    readme = replace_section(readme, "ALL_REPOS", build_all_repos_block(by_repo))
    README_PATH.write_text(readme, encoding="utf-8")

    merged_repos = sum(1 for r in by_repo.values() if r["merged"])
    print(
        f"Updated {README_PATH}: {len(by_repo)} external repos "
        f"({merged_repos} merged, {len(by_repo) - merged_repos} open), "
        f"claude-mem={cmem_stars:,}★"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
