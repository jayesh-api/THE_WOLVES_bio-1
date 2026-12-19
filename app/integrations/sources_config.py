from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import yaml

from app.config import BASE_DIR

MAX_SOURCES = 8
VALID_TOPICS = {"red_flag", "discomfort"}


@dataclass(frozen=True)
class ReferenceSourceConfig:
    id: str
    topics: tuple[str, ...]
    publisher: str
    title: str
    url: str
    host: str


@dataclass(frozen=True)
class ReferenceSourcesConfig:
    allowed_hosts: tuple[str, ...]
    sources: tuple[ReferenceSourceConfig, ...]


def load_reference_sources(config_path: Path | None = None) -> ReferenceSourcesConfig:
    """Load and strictly validate config/reference_sources.yml; fails loudly on invalid entries."""
    path = config_path or (BASE_DIR / "config" / "reference_sources.yml")
    if not path.exists():
        raise ValueError(f"Missing reference_sources.yml at {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("reference_sources.yml must parse to a mapping")

    raw_hosts = raw.get("allowed_hosts")
    if not isinstance(raw_hosts, list) or not raw_hosts:
        raise ValueError("reference_sources.yml must define a non-empty allowed_hosts list")

    allowed_hosts = tuple(str(h).strip().lower() for h in raw_hosts if str(h).strip())
    if not allowed_hosts:
        raise ValueError("allowed_hosts cannot be empty")

    raw_sources = raw.get("sources")
    if not isinstance(raw_sources, list):
        raise ValueError("reference_sources.yml must define a sources list")
    if len(raw_sources) > MAX_SOURCES:
        raise ValueError(f"At most {MAX_SOURCES} reference sources are allowed (got {len(raw_sources)})")

    seen_ids: set[str] = set()
    parsed_sources: list[ReferenceSourceConfig] = []
    for item in raw_sources:
        if not isinstance(item, dict):
            raise ValueError("Each entry in sources must be a mapping")
        sid = str(item.get("id", "")).strip()
        publisher = str(item.get("publisher", "")).strip()
        title = str(item.get("title", "")).strip()
        url = str(item.get("url", "")).strip()
        topics_raw = item.get("topics") or []

        if not sid or sid in seen_ids:
            raise ValueError(f"Invalid or duplicate source id: {sid!r}")
        seen_ids.add(sid)

        if not publisher or not title or not url:
            raise ValueError(f"Source {sid} must define publisher, title, and url")

        parsed = urlparse(url)
        if parsed.scheme != "https":
            raise ValueError(f"Source {sid} URL must use https: {url}")
        host = (parsed.hostname or "").lower()
        if host not in allowed_hosts:
            raise ValueError(f"Source {sid} host {host!r} is not in allowed_hosts {allowed_hosts}")

        topics = tuple(str(t).strip() for t in topics_raw if str(t).strip())
        invalid_topics = [t for t in topics if t not in VALID_TOPICS]
        if invalid_topics:
            raise ValueError(f"Source {sid} has unsupported topics: {invalid_topics}")

        parsed_sources.append(
            ReferenceSourceConfig(
                id=sid,
                topics=topics,
                publisher=publisher,
                title=title,
                url=url,
                host=host,
            )
        )

    return ReferenceSourcesConfig(
        allowed_hosts=allowed_hosts,
        sources=tuple(parsed_sources),
    )


def validate_allowlisted_url(url: str, config_path: Path | None = None) -> ReferenceSourceConfig:
    """Validate that url is https, on an allowed host, and explicitly configured in reference_sources.yml."""
    cfg = load_reference_sources(config_path)
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Disallowed URL scheme for Olostep: {url}")
    host = (parsed.hostname or "").lower()
    if host not in cfg.allowed_hosts:
        raise ValueError(f"Host {host!r} not in allowed_hosts")
    for src in cfg.sources:
        if src.url == url:
            return src
    raise ValueError(f"URL {url!r} is not in configured reference_sources.yml")
