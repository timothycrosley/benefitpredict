"""Resumable downloads for dated Sapphire network archives."""

import gzip
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def transfer(client, url, path, chunk=32 * 1024 * 1024):
    """Continue only with a matching strong entity tag and byte offsets."""
    partial = path.with_suffix(".gz.part")
    marker = path.with_suffix(".gz.etag")
    tag = marker.read_text() if marker.exists() else ""
    offset = partial.stat().st_size if tag and partial.exists() else 0
    total = None
    while total is None or offset < total:
        end = offset + chunk - 1
        headers = {"Range": f"bytes={offset}-{end}", "Accept-Encoding": "identity"}
        if offset:
            headers["If-Range"] = tag
        with client.stream("GET", url, headers=headers) as response:
            if response.status_code == 416 and offset:
                # A prior interruption could be between the last byte and rename.
                marker.unlink(missing_ok=True)
                return False
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("Unexpected content encoding for network archive")
            current = response.headers.get("etag", "")
            if response.status_code == 206:
                r = re.fullmatch(
                    r"bytes (\d+)-(\d+)/(\d+)",
                    response.headers.get("content-range", ""),
                )
                if not r or not re.fullmatch(r'"[^"]+"', current):
                    raise ValueError("Missing archive range or strong entity tag")
                begin, last, size = map(int, r.groups())
                if offset and (tag != current or total not in (None, size)):
                    marker.unlink(missing_ok=True)
                    return False
                if begin != offset or last != min(end, size - 1) or last < begin:
                    raise ValueError("Wrong archive byte range")
                total = size
            elif response.status_code == 200:
                # If-Range can return a complete replacement file.
                offset = 0
                total = int(response.headers["content-length"])
                last = total - 1
            else:
                raise ValueError("Unexpected network archive response")
            with partial.open("ab" if offset else "wb") as stream:
                if not offset:
                    tag = current if response.status_code == 206 else ""
                    marker.write_text(tag)
                for block in response.iter_raw(1024 * 1024):
                    stream.write(block)
                offset = stream.tell()
            if offset != last + 1:
                raise ValueError("Truncated archive range")
    marker.unlink(missing_ok=True)
    # Verify gzip framing, checksum and completion before publishing the cache.
    with gzip.open(partial) as data:
        if not data.read(1):
            raise ValueError("Empty archive")
        while data.read(4 * 1024 * 1024):
            pass
    partial.replace(path)
    return True


def archive(root, url, download):
    location = urlsplit(url)
    if (
        location.hostname not in {"bcbsla.sapphiremrfhub.com", "bci.sapphiremrfhub.com"}
        or location.scheme != "https"
    ):
        raise ValueError("Unexpected network archive host")
    path = root / Path(location.path).name
    if not download or path.exists():
        return path
    with httpx.Client(timeout=httpx.Timeout(45, read=90)) as client:
        for attempt in range(5):
            try:
                if transfer(client, url, path):
                    return path
            except httpx.TransportError:
                if attempt == 4:
                    raise
            time.sleep(2**attempt)
    raise ValueError("Network archive changed repeatedly")
