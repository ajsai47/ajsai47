#!/usr/bin/env python3
"""Auto-update ajsai47/ajsai47 profile README with live GitHub badges & stars.

Uses only Python standard library so it runs in seconds on GitHub Actions
with zero external package installs.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USERNAME = "ajsai47"
CLAUDE_MEM_OWNER = "thedotmack"
CLAUDE_MEM_REPO = "claude-mem"
README_PATH = Path(__file__).resolve().parent.parent / "README.md"

# Verified all-time baseline snapshot (Dec 29, 2026: 157,164 private + 928 public = 158,092).
# GitHub Actions' default GITHUB_TOKEN only exposes public contributions, so we preserve the
# verified private baseline and automatically add all live public contributions on top (and if
# a token with private-contribution visibility is provided, the exact live total wins).
BASELINE_PRIVATE_CONTRIBUTIONS = 157_164
FLOOR_TOTAL_CONTRIBUTIONS = 158_092

# Flagship ecosystems highlighted above the fold (clean 3-column grid;
# live star counts refresh automatically every day).
FEATURED_ECOSYSTEMS: list[dict[str, object]] = [
    {"label": "OpenClaw", "repos": ["openclaw/openclaw"]},
    {"label": "Everything Claude Code", "repos": ["affaan-m/ECC"]},
    {"label": "NousResearch / Hermes", "repos": ["NousResearch/hermes-agent"]},
    {"label": "OpenCode", "repos": ["anomalyco/opencode"]},
    {"label": "Firecrawl", "repos": ["firecrawl/firecrawl"]},
    {"label": "Claw Code", "repos": ["ultraworkers/claw-code"]},
    {"label": "llama.cpp", "repos": ["ggml-org/llama.cpp"]},
    {"label": "DeepTutor & LightRAG", "repos": ["HKUDS/DeepTutor", "HKUDS/LightRAG"]},
    {"label": "ByteDance DeerFlow", "repos": ["bytedance/deer-flow"]},
    {"label": "Tencent WeKnora", "repos": ["Tencent/WeKnora"]},
    {"label": "CopilotKit", "repos": ["CopilotKit/CopilotKit"]},
    {"label": "Oh My Codex", "repos": ["Yeachan-Heo/oh-my-codex"]},
    {"label": "Promptfoo", "repos": ["promptfoo/promptfoo"]},
    {"label": "Vercel AI SDK", "repos": ["vercel/ai"]},
    {"label": "NVIDIA NemoClaw", "repos": ["NVIDIA/NemoClaw", "NVIDIA-NeMo/Nemotron"]},
    {"label": "Pydantic AI", "repos": ["pydantic/pydantic-ai"]},
    {"label": "AWS Strands & AI-DLC", "repos": ["strands-agents/harness-sdk", "awslabs/aidlc-workflows"]},
    {"label": "LangChain4j", "repos": ["langchain4j/langchain4j"]},
    {"label": "Raycast", "repos": ["raycast/extensions"]},
    {"label": "DeepChat & MCPHub", "repos": ["ThinkInAIXYZ/deepchat", "samanhappy/mcphub"]},
    {"label": "JetBrains ThinkRail", "repos": ["JetBrains/thinkrail"]},
    {"label": "NanoMuse", "repos": ["nano-muse/nanoMuse"]},
    {"label": "Databricks Unity Catalog", "repos": ["unitycatalog/unitycatalog"]},
    {"label": "Alibaba ModelScope", "repos": ["modelscope/ms-agent"]},
    {"label": "TanStack AI", "repos": ["TanStack/ai"]},
    {"label": "Google ADK", "repos": ["google/adk-docs"]},
    {"label": "Dify Marketplace", "repos": ["langgenius/dify-plugins"]},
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


def fetch_all_prs(token: str) -> list[dict]:
    all_prs: list[dict] = []
    cursor: str | None = None
    while True:
        after = f', after: "{cursor}"' if cursor else ""
        q = f"""
        {{
          user(login: "{USERNAME}") {{
            pullRequests(first: 100, states: [MERGED, OPEN], orderBy: {{field: CREATED_AT, direction: DESC}}{after}) {{
              pageInfo {{ hasNextPage endCursor }}
              nodes {{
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
        pr_page = data["user"]["pullRequests"]
        all_prs.extend(pr_page["nodes"])
        if not pr_page["pageInfo"]["hasNextPage"]:
            break
        cursor = pr_page["pageInfo"]["endCursor"]
    return all_prs


def format_stars(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M★"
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
            },
        )
        entry["stars"] = max(entry["stars"], int(repo_obj.get("stargazerCount") or 0))
    return by_repo


def fetch_total_contributions(token: str) -> int:
    try:
        years_data = graphql(
            f'{{ user(login: "{USERNAME}") {{ contributionsCollection {{ contributionYears }} }} }}',
            token,
        )
        years = years_data["user"]["contributionsCollection"]["contributionYears"] or []
        public_total = 0
        private_total = 0
        for year in years:
            q = f"""
            {{
              user(login: "{USERNAME}") {{
                contributionsCollection(from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z") {{
                  restrictedContributionsCount
                  contributionCalendar {{ totalContributions }}
                }}
              }}
            }}
            """
            cc = graphql(q, token)["user"]["contributionsCollection"]
            cal = int(cc["contributionCalendar"]["totalContributions"] or 0)
            priv = int(cc["restrictedContributionsCount"] or 0)
            private_total += priv
            public_total += max(0, cal - priv)
        combined = max(BASELINE_PRIVATE_CONTRIBUTIONS, private_total) + public_total
        return max(FLOOR_TOTAL_CONTRIBUTIONS, combined)
    except Exception as exc:
        print(f"Warning: contribution fetch fell back to floor ({exc})", file=sys.stderr)
        return FLOOR_TOTAL_CONTRIBUTIONS


def build_stats_badges(by_repo: dict[str, dict], total_contributions: int) -> str:
    total_repos = len(by_repo)
    total_stars = sum(r["stars"] for r in by_repo.values())
    reach_str = f"{total_stars / 1_000_000:.2f}M+ ★" if total_stars >= 1_000_000 else f"{total_stars:,} ★"

    contrib_val = urllib.parse.quote(f"{total_contributions:,}+")
    oss_val = urllib.parse.quote(f"{total_repos}+ Repos | {reach_str}")

    return "\n".join(
        [
            f"[![Total Contributions](https://img.shields.io/badge/Total_Contributions-{contrib_val}-16a34a?style=for-the-badge&logo=github&logoColor=white)](https://github.com/{USERNAME})",
            f"[![Open Source Reach](https://img.shields.io/badge/Open_Source-{oss_val}-d97706?style=for-the-badge&logo=opensourceinitiative&logoColor=white)](https://github.com/{USERNAME})",
            "[![LinkedIn](https://img.shields.io/badge/LinkedIn-AJ_Green-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/aj-green-ai)",
        ]
    )


def build_featured_block(by_repo: dict[str, dict]) -> str:
    cells: list[str] = []
    for item in FEATURED_ECOSYSTEMS:
        repos = [r for r in item["repos"] if r in by_repo]  # type: ignore[index]
        if not repos:
            continue
        combined_stars = sum(by_repo[r]["stars"] for r in repos)
        primary_repo = repos[0]
        cells.append(f"[**{item['label']}**](https://github.com/{primary_repo}) · `{format_stars(combined_stars)}`")

    cols = 3
    lines = [
        "| | | |",
        "| :--- | :--- | :--- |",
    ]
    for i in range(0, len(cells), cols):
        row = cells[i : i + cols]
        while len(row) < cols:
            row.append("")
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def replace_section(content: str, marker: str, body: str) -> str:
    pattern = re.compile(
        rf"(<!-- {marker}:START -->).*?(<!-- {marker}:END -->)",
        re.DOTALL,
    )
    if not pattern.search(content):
        raise ValueError(f"Missing markers for {marker} in {README_PATH}")
    return pattern.sub(rf"\1\n{body}\n\2", content, count=1)


def get_stats_token(fallback: str) -> str:
    """Return optional read:user token used exclusively for total contribution counts."""
    stats_token = (os.environ.get("PROFILE_STATS_TOKEN") or "").strip()
    return stats_token or fallback


def main() -> int:
    token = get_token()
    stats_token = get_stats_token(token)
    prs = fetch_all_prs(token)
    by_repo = group_external_repos(prs)
    total_contributions = fetch_total_contributions(stats_token)

    readme = README_PATH.read_text(encoding="utf-8")
    readme = replace_section(readme, "STATS", build_stats_badges(by_repo, total_contributions))
    readme = replace_section(readme, "FEATURED", build_featured_block(by_repo))
    README_PATH.write_text(readme, encoding="utf-8")

    print(f"Updated {README_PATH}: {len(by_repo)} external repos, {total_contributions:,}+ contributions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
