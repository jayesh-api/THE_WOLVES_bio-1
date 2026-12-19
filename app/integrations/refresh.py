from __future__ import annotations

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.olostep import OlostepProtocol, ScrapeResult, build_default_olostep_client
from app.integrations.sources_config import ReferenceSourceConfig, load_reference_sources
from app.models import AgentRun, AuditLog, ReferenceSnapshot

FETCH_BUDGET_SECONDS = 45.0
MAX_CONCURRENCY = 3
EXCERPT_MAX_CHARS = 600

_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_HTML_IMG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?:)?//[^)]*\)|\[([^\]]+)\]\([^)]*\)")
_BARE_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


def normalize_markdown_for_hash(markdown: str) -> str:
    """Remove images and normalize whitespace for stable content_hash comparison."""
    cleaned = _MD_IMAGE_RE.sub(" ", markdown)
    cleaned = _HTML_IMG_RE.sub(" ", cleaned)
    return _WS_RE.sub(" ", cleaned).strip()


def compute_content_hash(markdown: str) -> str:
    norm = normalize_markdown_for_hash(markdown)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def build_excerpt(markdown: str, max_chars: int = EXCERPT_MAX_CHARS) -> str:
    """First 600 chars of markdown with images and link URLs removed and whitespace collapsed."""
    text = _MD_IMAGE_RE.sub(" ", markdown)
    text = _HTML_IMG_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(lambda m: m.group(1) or m.group(2) or "", text)
    text = _BARE_URL_RE.sub("", text)
    text = _WS_RE.sub(" ", text).strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip()


class RefreshState(TypedDict, total=False):
    now_iso: str
    sources: list[ReferenceSourceConfig]
    results: dict[str, ScrapeResult]
    snapshot_ids: list[int]
    scrape_ids: list[str]
    comparisons: dict[str, str]
    counts: dict[str, int]
    agent_run_id: int | None
    node_path: list[str]


def _format_utc_iso(now: datetime | None) -> str:
    dt = now if now is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


def _compare_source(db: Session, source_id: str) -> str:
    attempts = db.scalars(
        select(ReferenceSnapshot)
        .where(ReferenceSnapshot.source_id == source_id)
        .order_by(ReferenceSnapshot.id.desc())
    ).all()
    if not attempts:
        return "not_fetched"
    if attempts[0].outcome != "ok":
        return "fetch_failed"
    ok_rows = [a for a in attempts if a.outcome == "ok"]
    if len(ok_rows) == 1:
        return "new"
    return "unchanged" if ok_rows[0].content_hash == ok_rows[1].content_hash else "changed"


def _build_refresh_graph(db: Session, client: OlostepProtocol):
    def load_allowlist_node(state: RefreshState) -> RefreshState:
        cfg = load_reference_sources()
        return {
            "node_path": [*state.get("node_path", []), "load_allowlist"],
            "sources": list(cfg.sources),
        }

    def fetch_node(state: RefreshState) -> RefreshState:
        sources = state.get("sources", [])
        results: dict[str, ScrapeResult] = {}

        if not sources:
            return {
                "node_path": [*state.get("node_path", []), "fetch"],
                "results": results,
            }

        with ThreadPoolExecutor(max_workers=min(MAX_CONCURRENCY, len(sources))) as pool:
            future_map = {
                pool.submit(client.scrape_markdown, src.url, src.id): src
                for src in sources
            }
            try:
                for fut in as_completed(future_map, timeout=FETCH_BUDGET_SECONDS):
                    src = future_map[fut]
                    try:
                        results[src.id] = fut.result()
                    except Exception:
                        results[src.id] = ScrapeResult(
                            ok=False,
                            scrape_id=None,
                            title=None,
                            status_code=None,
                            markdown=None,
                            credits=None,
                            error_code="upstream",
                        )
            except TimeoutError:
                pass

            for fut, src in future_map.items():
                if src.id not in results:
                    fut.cancel()
                    results[src.id] = ScrapeResult(
                        ok=False,
                        scrape_id=None,
                        title=None,
                        status_code=None,
                        markdown=None,
                        credits=None,
                        error_code="timeout",
                    )

        return {
            "node_path": [*state.get("node_path", []), "fetch"],
            "results": results,
        }

    def snapshot_node(state: RefreshState) -> RefreshState:
        now_iso = state["now_iso"]
        sources = state.get("sources", [])
        results = state.get("results", {})
        snap_ids: list[int] = []
        scrape_ids: list[str] = []

        for src in sources:
            res = results.get(src.id)
            if res is None:
                res = ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=None,
                    markdown=None,
                    credits=None,
                    error_code="upstream",
                )

            if res.ok and res.markdown:
                norm_len = len(normalize_markdown_for_hash(res.markdown))
                c_hash = compute_content_hash(res.markdown)
                excerpt = build_excerpt(res.markdown, EXCERPT_MAX_CHARS)
                row = ReferenceSnapshot(
                    source_id=src.id,
                    url=src.url,
                    outcome="ok",
                    error_code=None,
                    olostep_scrape_id=res.scrape_id,
                    title=res.title or src.title,
                    excerpt=excerpt,
                    content_hash=c_hash,
                    content_chars=norm_len,
                    credits_consumed=res.credits,
                    retrieved_at=now_iso,
                )
            else:
                row = ReferenceSnapshot(
                    source_id=src.id,
                    url=src.url,
                    outcome="failed",
                    error_code=res.error_code or "upstream",
                    olostep_scrape_id=res.scrape_id,
                    title=None,
                    excerpt=None,
                    content_hash=None,
                    content_chars=None,
                    credits_consumed=res.credits,
                    retrieved_at=now_iso,
                )

            db.add(row)
            db.flush()
            snap_ids.append(row.id)
            if res.scrape_id:
                scrape_ids.append(res.scrape_id)

        return {
            "node_path": [*state.get("node_path", []), "snapshot"],
            "snapshot_ids": snap_ids,
            "scrape_ids": scrape_ids,
        }

    def compare_node(state: RefreshState) -> RefreshState:
        sources = state.get("sources", [])
        results = state.get("results", {})
        comparisons: dict[str, str] = {}
        ok_count = 0
        changed_count = 0
        failed_count = 0

        for src in sources:
            c_state = _compare_source(db, src.id)
            comparisons[src.id] = c_state
            res = results.get(src.id)
            if res and res.ok:
                ok_count += 1
                if c_state == "changed":
                    changed_count += 1
            else:
                failed_count += 1

        return {
            "node_path": [*state.get("node_path", []), "compare"],
            "comparisons": comparisons,
            "counts": {
                "total": len(sources),
                "ok": ok_count,
                "changed": changed_count,
                "failed": failed_count,
            },
        }

    def finish_node(state: RefreshState) -> RefreshState:
        path = [*state.get("node_path", []), "finish"]
        now_iso = state["now_iso"]
        counts = state.get("counts", {"total": 0, "ok": 0, "changed": 0, "failed": 0})
        scrape_ids = state.get("scrape_ids", [])

        outcome_meta = {
            "counts": counts,
            "scrape_ids": scrape_ids,
            "comparisons": state.get("comparisons", {}),
        }
        run = AgentRun(
            trigger="sources",
            started_at=now_iso,
            node_path_json=json.dumps(path),
            outcome_json=json.dumps(outcome_meta),
        )
        db.add(run)
        db.flush()

        db.add(
            AuditLog(
                ts=now_iso,
                actor="system",
                patient_id=None,
                action="sources_refreshed",
                reason=(
                    f"Public sources refresh: {counts['ok']} ok, "
                    f"{counts['changed']} changed, {counts['failed']} failed."
                ),
                ref_json=json.dumps(
                    {
                        "agent_run_id": run.id,
                        "counts": counts,
                        "scrape_ids": scrape_ids,
                    }
                ),
            )
        )
        db.commit()
        return {"node_path": path, "agent_run_id": run.id}

    graph = StateGraph(RefreshState)
    graph.add_node("load_allowlist", load_allowlist_node)
    graph.add_node("fetch", fetch_node)
    graph.add_node("snapshot", snapshot_node)
    graph.add_node("compare", compare_node)
    graph.add_node("finish", finish_node)

    graph.set_entry_point("load_allowlist")
    graph.add_edge("load_allowlist", "fetch")
    graph.add_edge("fetch", "snapshot")
    graph.add_edge("snapshot", "compare")
    graph.add_edge("compare", "finish")
    graph.add_edge("finish", END)
    return graph.compile()


def _format_ref_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%d %b %Y").lstrip("0")
    except ValueError:
        return iso_str[:10]


def get_sources_status(db: Session) -> dict[str, Any]:
    """Read current config + latest reference_snapshots without triggering any network fetch."""
    cfg = load_reference_sources()
    items: list[dict[str, Any]] = []
    ok_latest_count = 0
    changed_count = 0
    failed_latest_count = 0
    latest_retrieved_at: str | None = None

    for src in cfg.sources:
        attempts = db.scalars(
            select(ReferenceSnapshot)
            .where(ReferenceSnapshot.source_id == src.id)
            .order_by(ReferenceSnapshot.id.desc())
        ).all()
        latest_attempt = attempts[0] if attempts else None
        good_rows = [a for a in attempts if a.outcome == "ok"]
        latest_good = good_rows[0] if good_rows else None

        if latest_attempt and (latest_retrieved_at is None or latest_attempt.retrieved_at > latest_retrieved_at):
            latest_retrieved_at = latest_attempt.retrieved_at

        change_state = _compare_source(db, src.id)
        if change_state == "not_fetched":
            chip_state = "not_fetched"
            chip_label = "Not fetched"
        elif change_state == "fetch_failed":
            chip_state = "fetch_failed"
            chip_label = "Fetch failed"
            failed_latest_count += 1
        elif change_state == "changed":
            chip_state = "changed"
            chip_label = f"Changed since {_format_ref_date(good_rows[1].retrieved_at)}" if len(good_rows) > 1 else "Changed"
            ok_latest_count += 1
            changed_count += 1
        else:
            chip_state = "up_to_date"
            chip_label = "Up to date"
            ok_latest_count += 1

        retrieved_date_lbl = _format_ref_date(latest_good.retrieved_at) if latest_good else None
        if latest_good is None and latest_attempt is not None:
            meta_status = "Last fetch failed. Nothing to show yet."
        elif latest_good is None:
            meta_status = "Not fetched yet"
        elif change_state == "fetch_failed":
            meta_status = f"Last fetch failed. Showing the copy from {retrieved_date_lbl}."
        else:
            meta_status = f"Retrieved {retrieved_date_lbl} via Olostep"

        items.append(
            {
                "id": src.id,
                "topics": list(src.topics),
                "publisher": src.publisher,
                "title": latest_good.title if (latest_good and latest_good.title) else src.title,
                "config_title": src.title,
                "url": src.url,
                "host": src.host,
                "change_state": change_state,
                "chip_state": chip_state,
                "chip_label": chip_label,
                "retrieved_at": latest_good.retrieved_at if latest_good else None,
                "retrieved_date_label": retrieved_date_lbl,
                "meta_status": meta_status,
                "excerpt": latest_good.excerpt if latest_good else None,
                "scrape_id": latest_good.olostep_scrape_id if latest_good else None,
                "last_error_code": latest_attempt.error_code if (latest_attempt and latest_attempt.outcome != "ok") else None,
                "has_copy": latest_good is not None,
            }
        )

    if latest_retrieved_at is None:
        header_summary = "Not fetched yet"
    else:
        header_summary = (
            f"Last refreshed {_format_ref_date(latest_retrieved_at)}: "
            f"{ok_latest_count} ok, {changed_count} changed"
        )

    return {
        "sources": items,
        "header_summary": header_summary,
        "last_refreshed_at": latest_retrieved_at,
        "counts": {
            "total": len(cfg.sources),
            "ok": ok_latest_count,
            "changed": changed_count,
            "failed": failed_latest_count,
        },
    }


def get_references_for_topics(db: Session, topics: list[str], limit: int = 3) -> list[dict[str, Any]]:
    """Return matching public reference cards for clinician views (never called for patient views)."""
    if not topics:
        return []
    topic_set = set(topics)
    status = get_sources_status(db)
    matched = [s for s in status["sources"] if topic_set.intersection(s["topics"])]
    return matched[:limit]


def on_refresh_sources(
    db: Session,
    now: datetime | None = None,
    client: OlostepProtocol | None = None,
) -> dict[str, Any]:
    """Explicit LangGraph entry point to fetch public reference sources via Olostep."""
    active_client = client if client is not None else build_default_olostep_client()
    now_iso = _format_utc_iso(now)
    compiled = _build_refresh_graph(db, active_client)
    final_state = compiled.invoke(
        {
            "now_iso": now_iso,
            "node_path": [],
        }
    )
    status = get_sources_status(db)
    return {
        **status,
        "agent_run_id": final_state.get("agent_run_id"),
        "node_path": final_state.get("node_path", []),
        "run_counts": final_state.get("counts", {}),
    }


def main() -> int:
    from app.db import get_engine, get_session_factory, init_db
    from seed.seed_data import ensure_seeded

    engine = get_engine()
    init_db(engine)
    factory = get_session_factory()
    with factory() as db:
        ensure_seeded(db)
        res = on_refresh_sources(db, now=datetime.now(timezone.utc))
        counts = res.get("run_counts", {})
        print(
            f"Olostep refresh complete: {counts.get('ok', 0)} ok, "
            f"{counts.get('changed', 0)} changed, {counts.get('failed', 0)} failed"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
