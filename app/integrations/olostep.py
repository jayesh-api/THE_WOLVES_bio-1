from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import settings
from app.integrations.sources_config import validate_allowlisted_url

OLOSTEP_SCRAPES_URL = "https://api.olostep.com/v1/scrapes"
RETRYABLE_STATUS_CODES = {502, 504}


@dataclass(frozen=True)
class ScrapeResult:
    ok: bool
    scrape_id: str | None
    title: str | None
    status_code: int | None
    markdown: str | None
    credits: int | None
    error_code: str | None  # not_configured | timeout | payment_required | bad_request | upstream | invalid_response


class OlostepProtocol(Protocol):
    def scrape_markdown(self, url: str, source_id: str = "") -> ScrapeResult: ...


class NullOlostep:
    """Fallback client when OLOSTEP_API_KEY is not configured."""

    def scrape_markdown(self, url: str, source_id: str = "") -> ScrapeResult:
        return ScrapeResult(
            ok=False,
            scrape_id=None,
            title=None,
            status_code=None,
            markdown=None,
            credits=None,
            error_code="not_configured",
        )


class OlostepClient:
    """Fetch-only Olostep markdown client (POST /v1/scrapes). Never sends patient data and never raises."""

    def __init__(
        self,
        api_key: str | None = None,
        timeout_s: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else settings.olostep_api_key).strip()
        self.timeout_s = timeout_s if timeout_s is not None else settings.olostep_timeout_s
        self.transport = transport

    def scrape_markdown(self, url: str, source_id: str = "") -> ScrapeResult:
        if not self.api_key:
            return NullOlostep().scrape_markdown(url, source_id=source_id)

        try:
            src_cfg = validate_allowlisted_url(url)
            resolved_id = source_id or src_cfg.id
        except ValueError:
            return ScrapeResult(
                ok=False,
                scrape_id=None,
                title=None,
                status_code=None,
                markdown=None,
                credits=None,
                error_code="bad_request",
            )

        payload = {
            "url_to_scrape": url,
            "formats": ["markdown"],
            "metadata": {"app": "rehabtrack", "source_id": resolved_id},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        last_result: ScrapeResult | None = None
        for attempt in range(2):  # 1 initial + at most 1 retry on timeout, 502, or 504
            try:
                client_kwargs: dict = {"timeout": self.timeout_s}
                if self.transport is not None:
                    client_kwargs["transport"] = self.transport
                with httpx.Client(**client_kwargs) as client:
                    resp = client.post(OLOSTEP_SCRAPES_URL, headers=headers, json=payload)
            except httpx.TimeoutException:
                last_result = ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=None,
                    markdown=None,
                    credits=None,
                    error_code="timeout",
                )
                if attempt == 0:
                    continue
                return last_result
            except Exception:
                return ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=None,
                    markdown=None,
                    credits=None,
                    error_code="upstream",
                )

            if resp.status_code in RETRYABLE_STATUS_CODES:
                last_result = ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=resp.status_code,
                    markdown=None,
                    credits=None,
                    error_code="upstream",
                )
                if attempt == 0:
                    continue
                return last_result

            if resp.status_code == 402:
                return ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=402,
                    markdown=None,
                    credits=None,
                    error_code="payment_required",
                )

            if resp.status_code in (400, 404):
                return ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=resp.status_code,
                    markdown=None,
                    credits=None,
                    error_code="bad_request",
                )

            if resp.status_code >= 400:
                return ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=resp.status_code,
                    markdown=None,
                    credits=None,
                    error_code="upstream",
                )

            try:
                data = resp.json()
            except ValueError:
                return ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=resp.status_code,
                    markdown=None,
                    credits=None,
                    error_code="invalid_response",
                )

            if not isinstance(data, dict):
                return ScrapeResult(
                    ok=False,
                    scrape_id=None,
                    title=None,
                    status_code=resp.status_code,
                    markdown=None,
                    credits=None,
                    error_code="invalid_response",
                )

            scrape_id = data.get("id")
            credits_raw = data.get("credits_consumed")
            credits = int(credits_raw) if isinstance(credits_raw, (int, float)) else None
            result_obj = data.get("result") or {}
            if not isinstance(result_obj, dict):
                return ScrapeResult(
                    ok=False,
                    scrape_id=str(scrape_id) if scrape_id else None,
                    title=None,
                    status_code=resp.status_code,
                    markdown=None,
                    credits=credits,
                    error_code="invalid_response",
                )

            page_meta = result_obj.get("page_metadata") or {}
            if not isinstance(page_meta, dict):
                page_meta = {}
            title = page_meta.get("title")
            page_status = page_meta.get("status_code")
            if not isinstance(page_status, int):
                page_status = resp.status_code

            md = result_obj.get("markdown_content")
            if not isinstance(md, str) or not md.strip() or page_status >= 400:
                return ScrapeResult(
                    ok=False,
                    scrape_id=str(scrape_id) if scrape_id else None,
                    title=str(title) if isinstance(title, str) else None,
                    status_code=page_status,
                    markdown=None,
                    credits=credits,
                    error_code="invalid_response" if page_status < 400 else "upstream",
                )

            return ScrapeResult(
                ok=True,
                scrape_id=str(scrape_id) if scrape_id else None,
                title=str(title).strip() if isinstance(title, str) and title.strip() else None,
                status_code=page_status,
                markdown=md,
                credits=credits,
                error_code=None,
            )

        return last_result or ScrapeResult(
            ok=False,
            scrape_id=None,
            title=None,
            status_code=None,
            markdown=None,
            credits=None,
            error_code="upstream",
        )


def build_default_olostep_client() -> OlostepProtocol:
    if settings.olostep_api_key:
        return OlostepClient(api_key=settings.olostep_api_key, timeout_s=settings.olostep_timeout_s)
    return NullOlostep()
