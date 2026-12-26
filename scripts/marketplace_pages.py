"""Bounded public landing-page and TOC index discovery, opt-in only."""

import gzip
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from scripts.marketplace_discovery import category, clean
from scripts.wa_storage import ROOT, data_directory

AGENT = "BenefitPredict"
PUBLISHERS_FILE = Path(__file__).with_name("marketplace_publishers.json")


def load_publishers(path=PUBLISHERS_FILE):
    if path.is_file():
        data = json.loads(path.read_bytes())
        return {clean(u) for u in data.get("publishers", []) if clean(u)}
    return set()


def load_toc_indexes(path=PUBLISHERS_FILE):
    if path.is_file():
        data = json.loads(path.read_bytes())
        return [clean(u) for u in data.get("toc_indexes", []) if clean(u)]
    return []


PAGES = load_publishers() or {
    "https://exchange.imperialhealthplan.com/utah/transparency-in-coverage/",
    "https://22healthplan.com/for-members/documents/toc/",
    "https://capitalhealth.com/legal/transparency-in-coverage/",
    "https://coaccesschoice.com/transparency-coverage",
    "https://exchange.communityfirsthealthplans.com/transparency-in-coverage/",
    "https://metroplus.org/machine-readable-files/",
    "https://networkhealth.com/individual/transparency",
    "https://www.cdphp.com/interoperability/machine-readable-pricing-data-files",
    "https://www.deancare.com/legal/transparency-in-coverage.html",
    "https://www.mercycarehealthplans.com/transparency-in-coverage/",
    "https://www.uhc.com/transparency",
    "https://www.mymedicalshopper.com/mrf/harbor-health-texas-ifp",
    "https://www.amerihealthcaritasnext.com/in/transparency-in-coverage-2027.aspx",
    "https://www.aspirushealthplan.com/insurance/transparencyInCoverage/",
}


class Links(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.found = set()

    def handle_data(self, data):
        # Publishers sometimes construct anchor tags as script literals. Never
        # execute the script or interpolate partial links.
        for link in re.findall(
            r"""href=["'](https://[^"'<>\s]+\.(?:json|zip|gz))["']""", data, re.IGNORECASE
        ):
            if re.search(r"in.network|index|table.of.contents", link, re.IGNORECASE):
                self.handle_starttag("a", [("href", link)])

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        link = clean(urljoin(self.url, dict(attrs).get("href") or ""))
        if (
            link
            and link != self.url
            and re.search(
                r"machine.readable|transparen|mrf|\.json|in.network|table.of.contents|\.zip|\.gz",
                link,
                re.IGNORECASE,
            )
        ):
            self.found.add(link)


def _same_site(origin, target):
    """Allow redirects on the same host or same registrable domain over HTTPS."""
    a, b = urlsplit(origin), urlsplit(target)
    if b.scheme != "https" or not b.hostname or b.username or b.password:
        return False
    if a.hostname == b.hostname:
        return True
    parts_a = (a.hostname or "").lower().split(".")
    parts_b = (b.hostname or "").lower().split(".")
    return len(parts_a) >= 2 and len(parts_b) >= 2 and parts_a[-2:] == parts_b[-2:]


def page(url, client, folder, allowed=None, max_redirects=3):
    allowlist = PAGES if allowed is None else allowed
    if allowlist is not None and url not in allowlist:
        raise ValueError("Unreviewed endpoint")
    start = time.time()
    events = []

    def read(target, stage, limit):
        status = None
        data = bytearray()
        error = ""
        then = time.time()
        current = target
        try:
            for hop in range(max_redirects + 1):
                with client.stream("GET", current) as response:
                    status = response.status_code
                    if status in (301, 302, 303, 307, 308):
                        loc = response.headers.get("Location")
                        if not loc or hop >= max_redirects:
                            raise ValueError("Redirect limit exceeded")
                        nxt = urljoin(current, loc)
                        if not _same_site(current, nxt):
                            raise ValueError("Cross-site redirect held")
                        current = nxt
                        continue
                    if status == 200:
                        encoding = (
                            response.headers.get("Content-Encoding", "identity")
                            .strip()
                            .lower()
                        )
                        if encoding not in ("", "identity", "gzip", "deflate", "br"):
                            raise ValueError("Unsupported format encoding")
                        for block in response.iter_bytes(65536):
                            if time.time() - start > 35:
                                raise TimeoutError("deadline")
                            if len(data) + len(block) > limit:
                                raise ValueError("Unsupported format size")
                            data.extend(block)
                        if not data:
                            raise ValueError("Empty HTML")
                    break
        except (httpx.HTTPError, ValueError, TimeoutError) as exc:
            error = f"{type(exc).__name__} {exc}"[:180]
        reason = category(status, error)
        events.append(
            [
                current,
                stage,
                then,
                status,
                reason,
                error,
                None,
                len(data),
                time.time() - then,
            ]
        )
        return status, reason, data, current

    robots = urljoin(url, "/robots.txt")
    status, reason, body, _ = read(robots, "robots", 512000)
    policy = RobotFileParser()
    delay = 2
    if status != 404:
        policy.parse(body.decode("utf-8", "replace").splitlines())
        rate = policy.request_rate(AGENT)
        delay = max(delay, policy.crawl_delay(AGENT) or 0, rate.seconds if rate else 0)
        if (
            reason
            or status != 200
            or not policy.can_fetch(AGENT, url)
            or delay > 15
            or b"<html" in body.lower()
        ):
            events.append(
                [
                    url,
                    "policy",
                    time.time(),
                    None,
                    reason or "access restriction",
                    "Publisher policy unavailable or restrictive",
                    None,
                    0,
                    0,
                ]
            )
            return events, set()
    time.sleep(delay)
    status, reason, body, final_url = read(url, "page", 5_000_000)
    links = Links(final_url)
    if status == 200 and not reason:
        sha = hashlib.sha256(body).hexdigest()
        target = folder / sha
        if not target.exists():
            tmp = folder / (sha + "-" + urlsplit(final_url).hostname + ".part")
            tmp.write_bytes(body)
            tmp.replace(target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
            raise ValueError("Page checksum mismatch")
        events[-1][6] = sha
        if re.search(rb"captcha|access denied|verify you are human", body.lower()):
            events[-1][4] = "access restriction"
        else:
            links.feed(body.decode("utf-8", "replace"))
            if not links.found:
                events[-1][4] = "insufficient matching evidence"
    return events, links.found


def parse_toc_index(raw_bytes, target_plans, target_products):
    """Parse a Transparency in Coverage TOC JSON (raw or gzip) for matching HIOS plans."""
    if raw_bytes[:2] == b"\x1f\x8b":
        raw_bytes = gzip.decompress(raw_bytes)
    doc = json.loads(raw_bytes)
    if not isinstance(doc, dict) or not isinstance(doc.get("reporting_structure"), list):
        raise ValueError("Unsupported JSON TOC structure")
    entity = str(doc.get("reporting_entity_name") or "")
    updated = str(doc.get("last_updated_on") or "")
    matches = []
    for sid, struct in enumerate(doc["reporting_structure"]):
        if not isinstance(struct, dict):
            continue
        matched_ids = set()
        for plan in struct.get("reporting_plans") or []:
            if not isinstance(plan, dict):
                continue
            if str(plan.get("plan_id_type") or "").lower() != "hios":
                continue
            market = str(plan.get("plan_market_type") or "").lower()
            if market and market != "individual":
                continue
            pid = str(plan.get("plan_id") or "").strip().upper()
            if len(pid) == 14 and pid in target_plans:
                matched_ids.add(pid)
            elif len(pid) == 10 and pid in target_products:
                matched_ids.add(pid)
            elif len(pid) >= 14 and pid[:14] in target_plans:
                matched_ids.add(pid[:14])
        if not matched_ids:
            continue
        files = []
        for item in struct.get("in_network_files") or []:
            if not isinstance(item, dict):
                continue
            loc = clean(str(item.get("location") or ""))
            if loc:
                files.append(loc)
        for pid in sorted(matched_ids):
            for loc in sorted(set(files)):
                matches.append((pid, loc, sid))
    return {"entity": entity, "updated": updated, "matches": matches}


def discover_indexes(db, client, folder, limit=25, max_bytes=25_000_000):
    """Fetch and parse newly discovered TOC/index JSONs from page_review."""
    target_plans = {p for (p,) in db.execute("select distinct plan from offering")}
    target_products = {p[:10] for p in target_plans}
    candidates = [
        url
        for (url,) in db.execute(
            """select distinct r.url from page_review r
               where r.decision='review file'
                 and (lower(r.url) like '%.json' or lower(r.url) like '%.json.gz')
                 and not exists(select 1 from attempts a where a.url=r.url and a.origin='public' and a.stage='toc')
               order by r.url limit ?""",
            (limit,),
        ).fetchall()
    ]
    seen_tocs = set(candidates)
    for url in load_toc_indexes():
        if len(candidates) >= limit:
            break
        if url in seen_tocs:
            continue
        if db.execute(
            "select 1 from attempts where url=? and origin='public' and stage='toc'",
            (url,),
        ).fetchone():
            continue
        seen_tocs.add(url)
        candidates.append(url)
    found_links = 0
    for url in candidates:
        then = time.time()
        status = None
        error = ""
        sha = None
        data = bytearray()
        try:
            with client.stream("GET", url) as response:
                status = response.status_code
                if status == 200:
                    for block in response.iter_bytes(65536):
                        if len(data) + len(block) > max_bytes:
                            raise ValueError("Unsupported format size")
                        data.extend(block)
            if status == 200 and data:
                sha = hashlib.sha256(data).hexdigest()
                parsed = parse_toc_index(bytes(data), target_plans, target_products)
                target = folder / sha
                if not target.exists():
                    tmp = folder / (sha + ".toc.part")
                    tmp.write_bytes(data)
                    tmp.replace(target)
                with db:
                    db.execute(
                        "insert or ignore into source values(?,?)", (url, sha)
                    )
                    db.execute(
                        "insert into insurer_index values(?,?,?,?,?)",
                        (url, sha, "", parsed["entity"], parsed["updated"]),
                    )
                    for pid, loc, sid in parsed["matches"]:
                        db.execute(
                            "insert or ignore into disclosure values(?,?,?,?)",
                            (pid, loc, sha, sid),
                        )
                        if len(pid) == 14:
                            db.execute(
                                "insert or ignore into routes values(?,?,?)",
                                (pid, loc, "discovered index ID"),
                            )
                        else:
                            db.execute(
                                """insert or ignore into routes
                                   select distinct plan,?,'discovered index product'
                                   from offering where substr(plan,1,10)=?""",
                                (loc, pid),
                            )
                        found_links += 1
        except (httpx.HTTPError, ValueError, TimeoutError, OSError) as exc:
            error = f"{type(exc).__name__} {exc}"[:180]
        reason = category(status, error)
        with db:
            db.execute(
                "insert into attempts values('public',?,?,?,?,?,?,?,?,?,?)",
                (
                    time.time_ns(),
                    url,
                    "toc",
                    then,
                    status,
                    reason,
                    error,
                    sha,
                    len(data),
                    time.time() - then,
                ),
            )
    with db:
        db.execute("""
            insert or ignore into evidence
            select distinct r.plan, s.sha, r.basis
            from routes r
            join source s on s.url = r.url
            join asset a on a.sha = s.sha
            where r.basis like 'discovered index%'
        """)
    return {"checked_tocs": len(candidates), "discovered_links": found_links}


def discover(db, include_leads=False, fetch_indexes=False, max_pages=50):
    folder = data_directory(ROOT / "raw/national-coverage/issuer-pages")
    db.execute(
        "create table if not exists outbound(parent,url,sha,primary key(parent,url,sha)) without rowid"
    )
    allowed = set(PAGES)
    candidates = []
    seen = set()
    for url, _score in db.execute(
        """select url,sum(potential) from lead join gap using(plan) group by url order by 2 desc"""
    ):
        if url in seen:
            continue
        if not include_leads and url not in allowed:
            continue
        if include_leads:
            cleaned = clean(url)
            if not cleaned or not cleaned.startswith("https://"):
                continue
            allowed.add(cleaned)
            url = cleaned
        if db.execute(
            """select 1 from attempts where url=? and
            (origin='public' or reason='access restriction')""",
            (url,),
        ).fetchone():
            continue
        seen.add(url)
        candidates.append(url)
        if len(candidates) >= max_pages:
            break
    for url in sorted(PAGES):
        if len(candidates) >= max_pages:
            break
        if url in seen:
            continue
        if db.execute(
            """select 1 from attempts where url=? and
            (origin='public' or reason='access restriction')""",
            (url,),
        ).fetchone():
            continue
        seen.add(url)
        candidates.append(url)
    with (
        httpx.Client(
            timeout=10,
            headers={"User-Agent": AGENT, "Accept-Encoding": "gzip, deflate"},
            follow_redirects=False,
        ) as client,
        ThreadPoolExecutor(max_workers=6) as pool,
    ):
        pending = {
            pool.submit(page, url, client, folder, allowed): url for url in candidates
        }
        for future in as_completed(pending):
            url = pending[future]
            events, links = future.result()
            with db:
                for event in events:
                    db.execute(
                        "insert into attempts values('public',?,?,?,?,?,?,?,?,?,?)",
                        (time.time_ns(), *event),
                    )
                sha = events[-1][6]
                if sha:
                    db.execute("insert or ignore into source values(?,?)", (url, sha))
                    db.executemany(
                        "insert or ignore into outbound values(?,?,?)",
                        ((url, link, sha) for link in links),
                    )
            print(urlsplit(url).hostname, events[-1][4], len(links), flush=True)
        if fetch_indexes:
            replay(db)
            toc_stats = discover_indexes(db, client, folder)
            print("TOC discovery", toc_stats, flush=True)


def replay(db):
    """Re-evaluate public page evidence offline without retrying failed requests."""
    folder = ROOT / "raw/national-coverage/issuer-pages"
    db.executescript("""
    create table if not exists outbound(parent,url,sha,primary key(parent,url,sha)) without rowid;
    create table if not exists page_review(parent,url,sha,decision,primary key(parent,url,sha)) without rowid;
    """)
    with db:
        for (
            url,
            sha,
        ) in db.execute("""select distinct url,sha from attempts where origin='public' and stage='page'
            and sha is not null and coalesce(reason,'')!='access restriction'""").fetchall():
            body = (folder / sha).read_bytes()
            if hashlib.sha256(body).hexdigest() != sha:
                raise ValueError("Stored page checksum")
            parser = Links(url)
            parser.feed(body.decode("utf-8", "replace"))
            for link in sorted(parser.found):
                prior = db.execute(
                    "select 1 from source join asset using(sha) where url=?", (link,)
                ).fetchone()
                if re.search(r"/20(?:1[0-9]|2[0-5])-\d\d-", link):
                    decision = "stale source"
                elif prior:
                    decision = "retained file"
                elif re.search(r"\.(json|zip|gz)$", link, re.IGNORECASE):
                    decision = "review file"
                else:
                    decision = "review portal"
                db.execute(
                    "insert or ignore into outbound values(?,?,?)", (url, link, sha)
                )
                db.execute(
                    "replace into page_review values(?,?,?,?)",
                    (url, link, sha, decision),
                )
