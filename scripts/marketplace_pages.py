"""Bounded public landing-page and TOC index discovery, opt-in only."""

import gzip
import hashlib
import json
import re
import time
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from io import BytesIO
from itertools import chain
from pathlib import Path
from threading import Lock
from urllib.parse import unquote, urljoin, urlsplit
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
            r"""href=["'](https://[^"'<>\s]+\.(?:json|zip|gz))["']""",
            data,
            re.IGNORECASE,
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


# Reviewed issuer-specific redirect. Do not infer trust from a shared DNS suffix.
REDIRECTS = {("www.bcbstx.com", "cdn.bcbstx.com")}


def _host(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (
            parsed.scheme == "https"
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", host)
            and not re.search(r"[\s\\]", url)
            and not re.search(r"(^|/)\.{1,2}(/|$)|[\\%]", unquote(parsed.path))
            and not parsed.query
            and not parsed.fragment
        ):
            return host
    except ValueError:
        pass
    return ""


def _bounded_read(response, limit, deadline):
    # HTTPX may already have consumed a synthetic or cached response.
    if response.is_stream_consumed:
        if len(response.content) > limit:
            raise ValueError("Unsupported format size")
        return response.content
    encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
    if encoding not in ("", "identity", "gzip", "deflate"):
        raise ValueError("Unsupported format encoding")
    decoder = (
        zlib.decompressobj(31 if encoding == "gzip" else 15)
        if encoding in ("gzip", "deflate")
        else None
    )
    body = bytearray()
    received = 0
    for chunk in response.iter_raw(65536):
        if time.monotonic() > deadline:
            raise TimeoutError("deadline")
        received += len(chunk)
        if received > limit:
            raise ValueError("Unsupported format size")
        body.extend(
            decoder.decompress(chunk, limit - len(body) + 1) if decoder else chunk
        )
        if len(body) > limit:
            raise ValueError("Unsupported format size")
    if decoder and (not decoder.eof or decoder.unused_data):
        raise ValueError("Invalid encoding")
    return bytes(body)


class PublisherSession:
    """Serialize requests per host, including robots, redirects and indexes."""

    def __init__(self, client, db=None):
        self.client = client
        self.locks = defaultdict(Lock)
        self.next_allowed = {}
        self.policies = {}
        self.blocked = set()
        if db is not None:
            self.blocked.update(
                url
                for (url,) in db.execute(
                    "select distinct url from attempts where reason='access restriction' or status in (401,403,407,429,451)"
                )
            )

    def _read(self, url, stage, limit, events, deadline, delay=2):
        host = _host(url)
        wait = self.next_allowed.get(host, 0) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        then = time.time()
        status = None
        data = b""
        location = ""
        error = ""
        try:
            if time.monotonic() > deadline:
                raise TimeoutError("deadline")
            with self.client.stream(
                "GET",
                url,
                headers={"User-Agent": AGENT, "Accept-Encoding": "gzip, deflate"},
                follow_redirects=False,
            ) as response:
                status = response.status_code
                if status == 200:
                    data = _bounded_read(response, limit, deadline)
                    if not data:
                        raise ValueError("Empty response format")
                    if re.search(
                        rb"captcha|access denied|verify you are human",
                        data[:100000].lower(),
                    ):
                        raise ValueError("Publisher access denied")
                elif status in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location", "")
        except (httpx.HTTPError, ValueError, TimeoutError, OSError, zlib.error) as exc:
            error = f"{type(exc).__name__} {exc}"[:180]
        self.next_allowed[host] = time.monotonic() + delay
        reason = category(status, error)
        if reason == "access restriction":
            self.blocked.add(url)
            if status == 429:
                self.blocked.add(urljoin(url, "/robots.txt"))
        events.append(
            [
                url,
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
        return data, location

    def _policy(self, url, events, deadline):
        host = _host(url)
        robots = urljoin(url, "/robots.txt")
        if url in self.blocked or robots in self.blocked:
            return None
        if host not in self.policies:
            body, _ = self._read(robots, "robots", 512000, events, deadline)
            status, reason = events[-1][3:5]
            self.policies[host] = None
            if status == 404:
                self.policies[host] = (None, 2)
            elif (
                status == 200
                and not reason
                and not body.lstrip().startswith((b"<", b"{", b"["))
            ):
                policy = RobotFileParser()
                try:
                    lines = body.decode("utf-8-sig").splitlines()
                    # Do not ignore wildcard restrictions unsupported by robotparser.
                    if any(
                        re.match(r"(?i)^\s*disallow\s*:[^#]*[*$]", line)
                        for line in lines
                    ):
                        return None
                    # robotparser silently ignores fractional crawl delays and
                    # malformed rates. Hold these instead of guessing a delay.
                    for line in lines:
                        name, _, value = line.split("#", 1)[0].partition(":")
                        if (
                            name.strip().lower() == "crawl-delay"
                            and not value.strip().isdigit()
                        ):
                            return None
                        if name.strip().lower() == "request-rate" and not re.fullmatch(
                            r"[1-9][0-9]*/[1-9][0-9]*", value.strip()
                        ):
                            return None
                    policy.parse(lines)
                    rate = policy.request_rate(AGENT)
                    delay = max(
                        2, policy.crawl_delay(AGENT) or 0, rate.seconds if rate else 0
                    )
                except (ValueError, OverflowError):
                    return None
                if delay <= 15:
                    self.next_allowed[host] = time.monotonic() + delay
                    self.policies[host] = (policy, delay)
        decision = self.policies[host]
        if decision is not None:
            policy, delay = decision
            if policy is None or policy.can_fetch(AGENT, url):
                return delay
        return None

    def fetch(self, url, stage, limit, max_redirects=3):
        events = []
        current = url
        deadline = time.monotonic() + 35
        for hop in range(max_redirects + 1):
            host = _host(current)
            if not host:
                break
            with self.locks[host]:
                delay = self._policy(current, events, deadline)
                if delay is None:
                    break
                data, location = self._read(
                    current, stage, limit, events, deadline, delay
                )
            if not location:
                if events[-1][4] is None and events[-1][3] != 200:
                    events[-1][4] = "HTTP status"
                return events, data, current
            try:
                nxt = urljoin(current, location)
                target = _host(nxt)
            except ValueError:
                break
            if not target or (host != target and (host, target) not in REDIRECTS):
                break
            if hop == max_redirects:
                break
            current = nxt
        events.append(
            [
                current,
                stage,
                time.time(),
                None,
                "access restriction",
                "Publisher policy unavailable, restrictive or redirect unreviewed",
                None,
                0,
                0,
            ]
        )
        return events, b"", current


def page(url, client, folder, allowed=None, max_redirects=3, session=None):
    if url not in (PAGES if allowed is None else allowed):
        raise ValueError("Unreviewed endpoint")
    events, body, final_url = (session or PublisherSession(client)).fetch(
        url, "page", 5_000_000, max_redirects
    )
    status, reason = events[-1][3:5]
    links = Links(final_url)
    if status == 200 and not reason:
        sha = hashlib.sha256(body).hexdigest()
        target = folder / sha
        if not target.exists():
            tmp = folder / (sha + "-" + str(time.time_ns()) + ".part")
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


def parse_toc_index(raw_bytes, target_plans, target_products, max_bytes=25_000_000):
    """Keep individual base identifiers separate from product and variant leads."""
    if len(raw_bytes) > max_bytes:
        raise ValueError("Unsupported TOC size format")
    if raw_bytes[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=BytesIO(raw_bytes)) as stream:
            raw_bytes = stream.read(max_bytes + 1)
        if len(raw_bytes) > max_bytes:
            raise ValueError("Unsupported decompressed TOC size format")
    doc = json.loads(raw_bytes)
    if not isinstance(doc, dict) or not isinstance(
        doc.get("reporting_structure"), list
    ):
        raise TypeError("Unsupported JSON TOC structure")
    matches = []
    leads = []
    for sid, struct in enumerate(doc["reporting_structure"]):
        if not isinstance(struct, dict):
            continue
        matched_ids = set()
        for plan in struct.get("reporting_plans") or []:
            if (
                not isinstance(plan, dict)
                or str(plan.get("plan_id_type")).lower() != "hios"
                or str(plan.get("plan_market_type")).lower() != "individual"
            ):
                continue
            pid = str(plan.get("plan_id") or "").strip().upper()
            if (
                re.fullmatch(r"[0-9]{5}[A-Z]{2}[0-9]{7}(?:-?0[0-6])?", pid)
                and pid[:14] in target_plans
            ) or (
                re.fullmatch(r"[0-9]{5}[A-Z]{2}[0-9]{3}", pid)
                and pid in target_products
            ):
                matched_ids.add(pid)
        if not matched_ids:
            continue
        files = set()
        for item in struct.get("in_network_files") or []:
            if isinstance(item, dict):
                loc = clean(str(item.get("location") or ""))
                if _host(loc):
                    files.add(loc)
        if len(matches) + len(leads) + len(files) * len(matched_ids) > 100000:
            raise ValueError("Unsupported TOC format expansion")
        ordered = sorted(files)
        for pid in sorted(matched_ids):
            bucket = matches if len(pid) == 14 else leads
            bucket.extend((pid, loc, sid) for loc in ordered)
    return {
        "entity": str(doc.get("reporting_entity_name") or ""),
        "updated": str(doc.get("last_updated_on") or ""),
        "matches": matches,
        "leads": leads,
    }


def quarantine_legacy(db):
    """Preserve old ambiguous discoveries for audit, outside price evidence."""
    with db:
        db.execute("""create table if not exists toc_hold(
            plan,reference,basis,kind,primary key(plan,reference,basis,kind)) without rowid""")
        # Early TOC parsing also wrote collapsed IDs to disclosure. Remove
        # only those backed by a legacy TOC receipt and a legacy route.
        if db.execute("select 1 from sqlite_master where name='disclosure'").fetchone():
            db.execute("""create table if not exists toc_disclosure_hold(
                id,url,sha,sid,primary key(id,url,sha,sid)) without rowid""")
            db.execute("""insert or ignore into toc_disclosure_hold
                select d.* from disclosure d where d.sha in (
                    select sha from attempts where origin='public' and stage='toc'
                    and sha is not null
                ) and exists(select 1 from routes r where r.url=d.url and (
                    (r.basis='discovered index ID' and r.plan=d.id) or
                    (r.basis='discovered index product' and substr(r.plan,1,10)=d.id)))""")
            db.execute("""delete from disclosure where (id,url,sha,sid) in
                (select id,url,sha,sid from toc_disclosure_hold)""")
        for table, field in (("routes", "url"), ("evidence", "sha")):
            predicate = "basis in ('discovered index ID','discovered index product')"
            db.execute(f"""insert or ignore into toc_hold select plan,{field},basis,'{table}'
                          from {table} where {predicate}""")
            db.execute(f"delete from {table} where {predicate}")


def discover_indexes(db, client, folder, limit=25, max_bytes=25_000_000, session=None):
    """Fetch reviewed TOCs under the same policy as landing pages."""
    session = session or PublisherSession(client, db)
    target_plans = {p for (p,) in db.execute("select distinct plan from offering")}
    target_products = {p[:10] for p in target_plans}
    configured = load_toc_indexes()
    hosts = {_host(u) for u in PAGES}
    candidates = []
    reviewed = db.execute("""select distinct r.url from page_review r
        where r.decision='review file' and (lower(r.url) like '%.json' or lower(r.url) like '%.json.gz')
        order by r.url""")
    for url in chain(configured, (row[0] for row in reviewed)):
        if len(candidates) >= limit:
            break
        if (
            url in candidates
            or not _host(url)
            or (url not in configured and _host(url) not in hosts)
        ):
            continue
        if (
            url in session.blocked
            or db.execute(
                """select 1 from attempts where url=? and origin='public' and stage='toc'
               union all select 1 from source where url=? limit 1""",
                (url, url),
            ).fetchone()
        ):
            continue
        candidates.append(url)
    db.execute("""create table if not exists toc_lead(
        id,url,sha,sid,primary key(id,url,sha,sid)) without rowid""")
    found_links = 0
    for url in candidates:
        events, data, _final_url = session.fetch(url, "toc", max_bytes)
        event = events[-1]
        if event[3] == 200 and not event[4]:
            try:
                parsed = parse_toc_index(data, target_plans, target_products, max_bytes)
                sha = hashlib.sha256(data).hexdigest()
                target = folder / sha
                if not target.exists():
                    tmp = folder / (sha + ".toc.part")
                    tmp.write_bytes(data)
                    tmp.replace(target)
                if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
                    raise ValueError("TOC checksum mismatch")
                with db:
                    db.execute("insert or ignore into source values(?,?)", (url, sha))
                    db.execute(
                        "insert into insurer_index values(?,?,?,?,?)",
                        (url, sha, "", parsed["entity"], parsed["updated"]),
                    )
                    for pid, loc, sid in parsed["matches"]:
                        db.execute(
                            "insert or ignore into disclosure values(?,?,?,?)",
                            (pid, loc, sha, sid),
                        )
                        db.execute(
                            "insert or ignore into routes values(?,?,?)",
                            (pid, loc, "individual base TOC lead"),
                        )
                    db.executemany(
                        "insert or ignore into toc_lead values(?,?,?,?)",
                        ((pid, loc, sha, sid) for pid, loc, sid in parsed["leads"]),
                    )
                event[6] = sha
                found_links += len(parsed["matches"])
                if not parsed["matches"]:
                    event[4] = "insufficient matching evidence"
            except (
                ValueError,
                TypeError,
                RecursionError,
                EOFError,
                OSError,
                zlib.error,
            ) as exc:
                event[5] = f"TOC JSON format {type(exc).__name__} {exc}"[:180]
                event[4] = category(event[3], event[5])
        with db:
            for entry in events:
                db.execute(
                    "insert into attempts values('public',?,?,?,?,?,?,?,?,?,?)",
                    (time.time_ns(), *entry),
                )
    return {"checked_tocs": len(candidates), "discovered_links": found_links}


def discover(db, include_leads=False, fetch_indexes=False, max_pages=50):
    folder = data_directory(ROOT / "raw/national-coverage/issuer-pages")
    db.execute(
        "create table if not exists outbound(parent,url,sha,primary key(parent,url,sha)) without rowid"
    )
    reviewed_hosts = {_host(u) for u in PAGES}
    allowed = set(PAGES)
    candidates = []
    seen = set()
    if db.execute("select 1 from sqlite_master where name='cached_page'").fetchone():
        seen.update(url for url, in db.execute("select url from cached_page"))
    for url, _score in db.execute(
        """select url,sum(potential) from lead join gap using(plan) group by url order by 2 desc"""
    ):
        if url in seen:
            continue
        if not include_leads and url not in allowed:
            continue
        if include_leads:
            cleaned = clean(url)
            if not _host(cleaned) or _host(cleaned) not in reviewed_hosts:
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
        session = PublisherSession(client, db)
        pending = {
            pool.submit(page, url, client, folder, allowed, session=session): url
            for url in candidates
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
            toc_stats = discover_indexes(db, client, folder, session=session)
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
