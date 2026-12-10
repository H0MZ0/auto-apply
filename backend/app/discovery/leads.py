"""Owner-authorized feed reads produce suggestions. Linked external pages are never fetched."""

import ipaddress
import os
import re
import socket
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx
from fastapi import APIRouter, HTTPException
from sqlalchemy import Boolean, DateTime, String, Text, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db import Base, get_engine
from app.discovery.ats import html_text
from app.discovery.eligibility import canonical_url
from app.discovery.identity import vacancy_identity
from app.operations import record
from app.profile import Database, read_profile

router = APIRouter(prefix="/api/leads")


class Lead(Base):
    __tablename__ = "discovery_leads"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    origin: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(String(2100))
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str] = mapped_column(Text)
    closed: Mapped[bool] = mapped_column(Boolean, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FeedCursor(Base):
    __tablename__ = "feed_cursors"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    cursor: Mapped[str] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def record_lead(session, origin, url, title, detail):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or len(url) > 2100
    ):
        return
    key = sha256(
        (origin + "\n" + (url if origin == "Gmail alert" else canonical_url(url))).encode()
    ).hexdigest()
    fields = dict(
        origin=origin[:300],
        url=url,
        title=title[:300],
        detail=detail[:1000],
        updated_at=datetime.now(UTC),
    )
    session.execute(
        insert(Lead)
        .values(key=key, **fields)
        .on_conflict_do_update(index_elements=[Lead.key], set_=fields)
    )


@router.get("")
def list_leads(session: Database) -> list[dict]:
    rows = session.scalars(
        select(Lead).where(~Lead.closed).order_by(Lead.updated_at.desc()).limit(100)
    )
    return [
        dict(
            key=r.key,
            origin=r.origin,
            title=r.title,
            url=r.url,
            detail=r.detail,
            board=vacancy_identity(r.url),
        )
        for r in rows
    ]


@router.post("/{key}/dismiss")
def dismiss(key: str, session: Database) -> dict:
    row = session.get(Lead, key)
    if row is None:
        raise HTTPException(404, "Suggestion not found")
    row.closed = True
    session.commit()
    return {"closed": True}


def public_bytes(url: str, params=None) -> bytes:
    """Connect directly to a validated public IP while verifying TLS against the original name."""
    target = httpx.URL(url)
    if (
        target.scheme != "https"
        or target.port not in (None, 443)
        or target.userinfo
        or target.fragment
        or not target.host
    ):
        raise ValueError("Only public HTTPS feeds on port 443 are supported")
    addresses = {
        entry[4][0] for entry in socket.getaddrinfo(target.host, 443, type=socket.SOCK_STREAM)
    }
    if not addresses or any(
        not ipaddress.ip_address(a).is_global or ipaddress.ip_address(a).is_multicast
        for a in addresses
    ):
        raise ValueError("Feed host must resolve only to public unicast addresses")
    deadline = monotonic() + 20
    with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as http:
        with http.stream(
            "GET",
            target.copy_with(host=sorted(addresses)[0]),
            params=params,
            headers={"Host": target.raw_host.decode("ascii"), "Accept-Encoding": "identity"},
            extensions={"sni_hostname": target.raw_host.decode("ascii")},
        ) as response:
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("Feed must support uncompressed responses")
            data = bytearray()
            for chunk in response.iter_raw(chunk_size=65536):
                data.extend(chunk)
                if len(data) > 2_000_000 or monotonic() > deadline:
                    raise ValueError("Feed exceeded its response budget")
    return bytes(data)


def rss_items(data: bytes):
    # Require UTF-8 before checking declarations (including exports that advertise UTF-16).
    xml = data.decode("utf-8-sig")
    if "\x00" in xml or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I):
        raise ValueError("Unsupported feed declaration")
    root = ElementTree.fromstring(xml)
    for element in list(root.iterfind(".//item"))[:100] + list(root.iterfind("{*}entry"))[:100]:
        link = element.find("{*}link")
        if link is None:
            continue
        yield (
            link.get("href") or link.text or "",
            element.findtext("{*}title") or "Recruitment announcement",
            html_text(element.findtext("{*}description") or element.findtext("{*}summary") or ""),
        )


def poll_feeds():
    import json

    feeds = [
        ("RSS", url.strip())
        for url in os.getenv("APPROVED_RSS_FEEDS", "").split(",")
        if url.strip()
    ][:12]
    if os.getenv("REMOTIVE_SEARCH_ENABLED", "").lower() == "true":
        feeds.append(("Remotive", "https://remotive.com/api/remote-jobs"))
    with Session(get_engine()) as session:
        for origin, url in feeds:
            now = datetime.now(UTC)
            key = sha256(url.encode()).hexdigest()
            state = session.get(FeedCursor, key)
            if state and now - state.checked_at < timedelta(hours=6):
                continue
            seq = int(state.cursor) if state else 0
            session.merge(FeedCursor(key=key, cursor=str(seq + 1), checked_at=now))
            session.commit()
            try:
                if origin == "RSS":
                    items = rss_items(public_bytes(url))
                else:
                    languages = read_profile(session).preferences.languages
                    terms = (["internship", "intern"] if "en" in languages else []) + (
                        ["stage", "stagiaire"] if "fr" in languages else []
                    )
                    configured = os.getenv("REMOTIVE_SEARCH_TERMS", "")
                    if configured.strip():
                        terms = [t.strip()[:80] for t in configured.split(",") if t.strip()][
                            :20
                        ] or terms
                    payload = json.loads(
                        public_bytes(
                            url,
                            {
                                "search": terms[seq % len(terms)],
                                "category": "software-dev",
                                "limit": 50,
                            },
                        )
                    )
                    items = (
                        (
                            r["url"],
                            r["title"],
                            r["company_name"] + " · " + r.get("candidate_required_location", ""),
                        )
                        for r in payload["jobs"][:50]
                    )
                count = 0
                for link, title, detail in items:
                    record_lead(
                        session,
                        origin if origin == "Remotive" else urlsplit(url).hostname,
                        link,
                        title,
                        detail,
                    )
                    count += 1
                record(session, "discovery", f"{origin} feed returned {count} suggestions.")
                session.commit()
            except (
                OSError,
                httpx.HTTPError,
                ValueError,
                ElementTree.ParseError,
                KeyError,
                TypeError,
                AttributeError,
            ):
                session.rollback()
                record(
                    session,
                    "discovery",
                    f"{origin} feed could not be read. Check the approved feed URL, availability or rate limit.",
                    level="warning",
                )
                session.commit()
