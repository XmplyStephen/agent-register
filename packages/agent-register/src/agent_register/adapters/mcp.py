"""MCP (Model Context Protocol) tool metadata wrapper and evidence extractor.

Attaches standardized `_epistemic` metadata (freshness, TTL, authority tier, completeness)
to MCP tool responses without breaking wire compatibility with existing MCP clients.
"""

from __future__ import annotations

import functools
import inspect
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, TypeVar

from agent_register.core.models import (
    AuthorityTier,
    CompletenessStatus,
    SourceMetadata,
    ToolEvidence,
)

EPISTEMIC_META_KEY = "_epistemic"

F = TypeVar("F", bound=Callable[..., Any])


def wrap_tool_payload(
    payload: Any,
    *,
    tool_name: str,
    source_label: str,
    source_id: Optional[str] = None,
    synced_at: Optional[datetime] = None,
    record_timestamp: Optional[datetime] = None,
    ttl_seconds: Optional[int] = None,
    authority_tier: AuthorityTier = AuthorityTier.SYSTEM_OF_RECORD,
    completeness: CompletenessStatus = CompletenessStatus.COMPLETE,
    error_detail: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Wrap any tool response into a JSON-serializable epistemic MCP payload."""
    now = synced_at if synced_at is not None else datetime.now(timezone.utc)
    meta = SourceMetadata(
        source_id=source_id or f"{tool_name}_{uuid.uuid4().hex[:8]}",
        tool_name=tool_name,
        source_label=source_label,
        synced_at=now,
        record_timestamp=record_timestamp,
        ttl_seconds=ttl_seconds,
        authority_tier=authority_tier,
        completeness=completeness,
        error_detail=error_detail,
        extra=extra or {},
    )
    return {
        "data": payload,
        EPISTEMIC_META_KEY: meta.model_dump(mode="json"),
    }


def epistemic_tool(
    *,
    source_label: str,
    authority_tier: AuthorityTier = AuthorityTier.SYSTEM_OF_RECORD,
    ttl_seconds: Optional[int] = None,
    tool_name: Optional[str] = None,
    source_id_fn: Optional[Callable[..., str]] = None,
    record_timestamp_fn: Optional[Callable[[Any], Optional[datetime]]] = None,
    synced_at_fn: Optional[Callable[[Any], Optional[datetime]]] = None,
    capture_errors: bool = True,
) -> Callable[[F], F]:
    """Decorator for sync or async MCP tool functions that attaches `_epistemic` metadata.

    When `capture_errors=True`, tool exceptions are converted into a structured
    `completeness="failed"` envelope so downstream synthesis cannot silently ignore
    missing tool feeds.
    """

    def decorator(fn: F) -> F:
        resolved_name = tool_name or fn.__name__

        def _build_success(
            result: Any, args: Sequence[Any], kwargs: Dict[str, Any]
        ) -> Dict[str, Any]:
            if isinstance(result, dict) and EPISTEMIC_META_KEY in result and "data" in result:
                return result
            src_id = source_id_fn(*args, **kwargs) if source_id_fn is not None else None
            rec_ts = record_timestamp_fn(result) if record_timestamp_fn is not None else None
            sync_ts = synced_at_fn(result) if synced_at_fn is not None else None
            return wrap_tool_payload(
                result,
                tool_name=resolved_name,
                source_label=source_label,
                source_id=src_id,
                synced_at=sync_ts,
                record_timestamp=rec_ts,
                ttl_seconds=ttl_seconds,
                authority_tier=authority_tier,
                completeness=CompletenessStatus.COMPLETE,
            )

        def _build_failure(
            exc: Exception, args: Sequence[Any], kwargs: Dict[str, Any]
        ) -> Dict[str, Any]:
            src_id = source_id_fn(*args, **kwargs) if source_id_fn is not None else None
            return wrap_tool_payload(
                None,
                tool_name=resolved_name,
                source_label=source_label,
                source_id=src_id,
                ttl_seconds=ttl_seconds,
                authority_tier=authority_tier,
                completeness=CompletenessStatus.FAILED,
                error_detail=f"{type(exc).__name__}: {exc}",
            )

        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Dict[str, Any]:
                try:
                    result = await fn(*args, **kwargs)
                    return _build_success(result, args, kwargs)
                except Exception as exc:
                    if not capture_errors:
                        raise
                    return _build_failure(exc, args, kwargs)

            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(fn)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Dict[str, Any]:
            try:
                result = fn(*args, **kwargs)
                return _build_success(result, args, kwargs)
            except Exception as exc:
                if not capture_errors:
                    raise
                return _build_failure(exc, args, kwargs)

        return sync_wrapper  # type: ignore[return-value]

    return decorator


def _unwrap_mcp_raw_result(raw_result: Any) -> Any:
    """Extract JSON/dict payload from raw dict, JSON string, or MCP CallToolResult-like objects."""
    if isinstance(raw_result, dict):
        return raw_result
    if isinstance(raw_result, str):
        try:
            return json.loads(raw_result)
        except json.JSONDecodeError:
            return raw_result

    # Duck-type MCP SDK CallToolResult (has `.content` list of blocks with `.text`)
    content = getattr(raw_result, "content", None)
    if isinstance(content, list) and content:
        first = content[0]
        text = getattr(first, "text", None)
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text

    return raw_result


def extract_tool_evidence(
    tool_name: str,
    raw_result: Any,
    fallback_now: Optional[datetime] = None,
) -> ToolEvidence:
    """Convert any MCP tool response into a validated ToolEvidence envelope.

    Unwrapped legacy tool responses without `_epistemic` metadata are conservatively
    tagged as `authority_tier=UNVERIFIED` so downstream policies never treat unknown
    feeds as authoritative systems of record.
    """
    unwrapped = _unwrap_mcp_raw_result(raw_result)
    if isinstance(unwrapped, dict) and EPISTEMIC_META_KEY in unwrapped:
        meta = SourceMetadata.model_validate(unwrapped[EPISTEMIC_META_KEY])
        payload = unwrapped.get("data")
        return ToolEvidence(metadata=meta, payload=payload)

    now = fallback_now if fallback_now is not None else datetime.now(timezone.utc)
    meta = SourceMetadata(
        source_id=f"unwrapped_{tool_name}_{uuid.uuid4().hex[:8]}",
        tool_name=tool_name,
        source_label=f"Unwrapped Tool ({tool_name})",
        synced_at=now,
        authority_tier=AuthorityTier.UNVERIFIED,
        completeness=CompletenessStatus.COMPLETE,
    )
    return ToolEvidence(metadata=meta, payload=unwrapped)


class EpistemicMCPClient:
    """Thin wrapper around any MCP client session that logs captured ToolEvidence."""

    def __init__(self, session: Any) -> None:
        self._session = session
        self.evidence_log: List[ToolEvidence] = []

    async def call_tool(
        self,
        name: str,
        arguments: Optional[Dict[str, Any]] = None,
    ) -> ToolEvidence:
        """Invoke an MCP tool via the wrapped session and capture its ToolEvidence."""
        raw = await self._session.call_tool(name, arguments or {})
        evidence = extract_tool_evidence(tool_name=name, raw_result=raw)
        self.evidence_log.append(evidence)
        return evidence

    def reset_evidence(self) -> None:
        """Clear captured session evidence between independent workflow runs."""
        self.evidence_log.clear()
