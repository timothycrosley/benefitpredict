"""Report unreachable reviewed member links. Some insurers block automated requests."""
import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

SITE = Path("site/wa/king")
PAGES = ("authorizations.js", "appeals.js", "coverage.js", "complaints.js", "areas.js", "rewards.js")
# Medical rule hints cite the April 2026 CHPW table. Recheck those hints when the file changes.
CHPW_SHA = "8c151f8c5b8e2f93047a9db57dac73403510a1b05465914b455ac11d1ff9b229"


def sources():
    urls = set()
    for page in PAGES:
        for url in re.findall(r'"(https://[^"$\\\s]+)"', (SITE / page).read_text()):
            if not url.endswith("/cascade-select/content"):  # prefix for year-specific PDFs
                urls.add(url.split("#")[0])
    return sorted(urls)


def check(url):
    try:
        with httpx.stream("GET", url, timeout=20, follow_redirects=True) as r:
            if r.status_code >= 400:
                return f"HTTP {r.status_code}"
            if url.endswith("/Prior-Authorization-List-and-Utilization-Guidelines-Medical-Surgical.pdf"):
                if hashlib.sha256(r.read()).hexdigest() != CHPW_SHA:
                    return "Review updated CHPW rules before publishing"
    except httpx.HTTPError as error:
        return type(error).__name__
    return None


if __name__ == "__main__":
    urls = sources()
    print(f"\n### Insurer and government links\n\nChecked {len(urls)} static URLs. "
          "Open flagged pages manually. Some sites restrict automated requests.\n")
    with ThreadPoolExecutor(max_workers=4) as pool:
        for url, problem in zip(urls, pool.map(check, urls), strict=True):
            if problem:
                print(f"- {problem} · <{url}>")
