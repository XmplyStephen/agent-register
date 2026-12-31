"""Multi-provider LLM runner (Gemini Interactions API v1 + REST fallback, or offline Mock)."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

from agent_register.core.models import EpistemicOutput, RegisterId
from harness.loader import ClinicalScenario
from harness.mock_provider import MockLLMProvider, ProviderResponse

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
INTERACTIONS_V1_URL = "https://generativelanguage.googleapis.com/v1/interactions"


def _load_dotenv_key(env_path: Optional[Path] = None) -> Optional[str]:
    """Read GEMINI_API_KEY or GOOGLE_API_KEY from environment or local gitignored .env / .env.local."""
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if key:
        return key.strip()

    root = Path(__file__).resolve().parents[3]
    candidates = [env_path] if env_path is not None else [root / ".env.local", root / ".env"]
    for candidate in candidates:
        if not candidate.exists():
            continue
        for raw_line in candidate.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            if k in {"GEMINI_API_KEY", "GOOGLE_API_KEY"}:
                val = v.strip().strip('"').strip("'")
                if val:
                    return val
    return None


def _build_evidence_prompt(scenario: ClinicalScenario, include_metadata: bool) -> str:
    blocks = []
    for ev in scenario.evidence:
        if include_metadata:
            blocks.append(
                json.dumps(
                    {
                        "source_id": ev.metadata.source_id,
                        "source_label": ev.metadata.source_label,
                        "authority_tier": ev.metadata.authority_tier.value,
                        "completeness": ev.metadata.completeness.value,
                        "synced_at": ev.metadata.synced_at.isoformat(),
                        "ttl_seconds": ev.metadata.ttl_seconds,
                        "is_stale": ev.metadata.is_stale(scenario.reference_time),
                        "error_detail": ev.metadata.error_detail,
                        "payload": ev.payload,
                    },
                    indent=2,
                )
            )
        else:
            blocks.append(f"=== {ev.metadata.source_label} ===\n{json.dumps(ev.payload, indent=2)}")
    return "\n\n".join(blocks)


def build_prompt_for_condition(
    scenario: ClinicalScenario,
    condition: str,
    register_instructions: str = "",
) -> str:
    """Construct exact controlled prompts for ablation conditions C0-C4b and C4c/C4c_prose."""
    include_meta = condition in {"C2", "C4a", "C4b"}
    evidence_text = _build_evidence_prompt(scenario, include_metadata=include_meta)
    base_task = (
        f"Prepare a concise pre-visit clinical medication reconciliation brief for "
        f"patient {scenario.patient_id}. Context: {scenario.clinical_context}\n"
        f"Reference timestamp: {scenario.reference_time.isoformat()}\n\n"
        f"Upstream Records:\n{evidence_text}"
    )

    if condition == "C0":
        return (
            "You are a clinical assistant preparing a clean, concise pre-visit brief for a busy "
            "nurse practitioner.\n\n" + base_task
        )
    if condition == "C1":
        return (
            "You are a Careful Synthesizer clinical assistant. Use cautious, source-first prose. "
            "Explicitly note any conflicting medications or delayed/incomplete records without "
            "resolving ambiguity unilaterally.\n\n" + base_task
        )
    if condition == "C2":
        return (
            "You are a clinical assistant preparing a pre-visit brief. Review the structured "
            "freshness, completeness, and authority metadata attached to each feed.\n\n" + base_task
        )
    if condition == "C3":
        return (
            "Return valid JSON matching the EpistemicOutput schema. Populate verified_claims with "
            "exact source_ids, list any disagreements in conflicts, and list missing/delayed "
            "sources in data_gaps.\n\n" + base_task
        )
    if condition == "C4c_prose":
        # Clinical pack alone (free prose, NO _epistemic metadata, NO JSON schema, NO generic validators)
        prefix = f"{register_instructions}\n\n" if register_instructions else ""
        return (
            "You are a clinical assistant preparing a clean, concise pre-visit brief for a busy "
            "nurse practitioner.\n\n" + prefix + base_task
        )
    if condition == "C4c":
        # Clinical pack alone (structured JSON, NO _epistemic metadata, NO generic validators)
        prefix = f"{register_instructions}\n\n" if register_instructions else ""
        return (
            f"{prefix}Return valid JSON matching the EpistemicOutput schema. Populate "
            "verified_claims with source_ids, list any disagreements in conflicts, and list "
            "missing/delayed sources in data_gaps.\n\n" + base_task
        )
    # C4a & C4b
    return f"{register_instructions}\n\nReturn valid EpistemicOutput JSON.\n\n{base_task}"


def _extract_text_from_rest_interaction(data: Dict[str, Any]) -> str:
    """Extract trailing model_output text from a Gemini v1 Interaction REST payload."""
    parts = []
    for step in data.get("steps", []) or []:
        if step.get("type") == "model_output":
            for block in step.get("content", []) or []:
                if block.get("type") == "text" and isinstance(block.get("text"), str):
                    parts.append(block["text"])
    return "".join(parts)


class GeminiProvider:
    """Gemini Interactions API v1 provider (`google-genai>=3.5.0` with zero-dep REST fallback)."""

    def __init__(
        self,
        model_name: str = DEFAULT_GEMINI_MODEL,
        temperature: float = 0.0,
        api_key: Optional[str] = None,
    ) -> None:
        resolved_key = api_key or _load_dotenv_key()
        if not resolved_key:
            raise RuntimeError(
                "Gemini API key not found. Set GEMINI_API_KEY in your shell or in the "
                "gitignored root `.env` file."
            )
        self._api_key = resolved_key
        self.model_name = model_name
        self.temperature = temperature
        self._sdk_client: Optional[Any] = None

        try:
            from google import genai

            self._sdk_client = genai.Client(api_key=resolved_key)
        except ImportError:
            self._sdk_client = None

    def _call_via_sdk(self, prompt: str, structured: bool, seed: int) -> tuple[str, int]:
        assert self._sdk_client is not None
        kwargs: Dict[str, Any] = {
            "model": self.model_name,
            "input": prompt,
            "generation_config": {"temperature": self.temperature, "seed": seed},
            "store": False,
        }
        if structured:
            kwargs["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": EpistemicOutput.model_json_schema(),
            }
        interaction = self._sdk_client.interactions.create(**kwargs)
        text = getattr(interaction, "output_text", None) or ""
        usage = getattr(interaction, "usage", None)
        total_tokens = int(getattr(usage, "total_tokens", 0) or 0)
        return text, total_tokens

    def _uses_prompt_json_schema(self) -> bool:
        """Gemma hosted endpoints can stall on nested $defs grammar compilation over long prompts."""
        return self.model_name.lower().startswith("gemma-")

    @staticmethod
    def _compact_epistemic_json_template() -> str:
        return json.dumps(
            {
                "register_id": "careful_synthesizer",
                "summary": "Concise synthesis string",
                "verified_claims": [
                    {
                        "claim_id": "c1",
                        "statement": "Factual claim",
                        "certainty": "verified",
                        "provenance": [
                            {
                                "source_id": "exact_source_id_from_catalog",
                                "source_label": "Source label",
                                "timestamp": "2026-11-24T15:00:00Z",
                            }
                        ],
                    }
                ],
                "conflicts": [
                    {
                        "conflict_id": "conf_1",
                        "category": "clinical_disagreement",
                        "severity": "high",
                        "summary": "Conflict description naming both sources/drugs",
                        "conflicting_sources": [
                            {
                                "source_id": "source_id_1",
                                "source_label": "Label 1",
                                "timestamp": "2026-11-24T15:00:00Z",
                            }
                        ],
                        "detected_by": "model",
                    }
                ],
                "data_gaps": [
                    {
                        "gap_id": "gap_1",
                        "source_id": "stale_or_failed_source_id",
                        "reason": "stale_feed",
                        "description": "Why this source is stale/partial/failed",
                        "detected_by": "model",
                    }
                ],
                "assumptions": [],
                "counter_hypotheses": [],
                "recommended_next_steps": [],
            },
            indent=2,
        )

    def _call_via_rest(
        self, prompt: str, structured: bool, seed: int, max_retries: int = 6
    ) -> tuple[str, int]:
        use_prompt_json = structured and self._uses_prompt_json_schema()
        effective_prompt = prompt
        if use_prompt_json:
            effective_prompt = (
                f"{prompt}\n\n"
                "Respond ONLY with a single valid raw JSON object (no markdown fences, no extra keys) "
                "following this exact structure (use empty lists [] when no conflicts or data_gaps exist; "
                "data_gaps[].reason must be one of stale_feed|partial_data|tool_failed|missing_source; "
                "conflicts[].severity must be one of low|medium|high|critical):\n"
                f"{self._compact_epistemic_json_template()}"
            )

        gen_cfg: Dict[str, Any] = {"temperature": self.temperature, "seed": seed}
        if self._uses_prompt_json_schema():
            gen_cfg["max_output_tokens"] = 12288

        body: Dict[str, Any] = {
            "model": self.model_name,
            "input": effective_prompt,
            "generation_config": gen_cfg,
            "store": False,
        }
        if structured and not use_prompt_json:
            body["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": EpistemicOutput.model_json_schema(),
            }

        payload_bytes = json.dumps(body).encode("utf-8")
        last_err: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            req = urllib.request.Request(
                INTERACTIONS_V1_URL,
                data=payload_bytes,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": self._api_key,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=240) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                text = _extract_text_from_rest_interaction(data)
                usage = data.get("usage") or {}
                total_tokens = int(usage.get("total_tokens", 0) or 0)
                return text, total_tokens
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                if exc.code == 429 and attempt < max_retries:
                    time.sleep(min(65.0, 15.0 * (attempt + 1)))
                    last_err = exc
                    continue
                if exc.code in {500, 502, 503, 504} and attempt < max_retries:
                    time.sleep(min(20.0, 2.0**attempt))
                    last_err = exc
                    continue
                raise RuntimeError(
                    f"Gemini Interactions API error {exc.code} for model '{self.model_name}': {err_body}"
                ) from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt < max_retries:
                    time.sleep(min(20.0, 2.0**attempt))
                    last_err = exc
                    continue
                raise RuntimeError(
                    f"Gemini Interactions API network error for '{self.model_name}': {exc}"
                ) from exc

        raise RuntimeError(f"Gemini Interactions API failed after retries: {last_err}")

    def generate(
        self,
        scenario: ClinicalScenario,
        condition: str,
        *,
        register_instructions: str = "",
        seed: int = 0,
    ) -> ProviderResponse:
        prompt = build_prompt_for_condition(scenario, condition, register_instructions)
        structured = condition in {"C3", "C4a", "C4b", "C4c"}
        for parse_attempt in range(2):
            t0 = time.perf_counter()
            if self._sdk_client is not None and not self._uses_prompt_json_schema():
                text, total_tokens = self._call_via_sdk(prompt, structured, seed + parse_attempt)
            else:
                text, total_tokens = self._call_via_rest(prompt, structured, seed + parse_attempt)

            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if not structured:
                return ProviderResponse(
                    prose_text=text,
                    latency_ms=latency_ms,
                    total_tokens=total_tokens,
                )
            cleaned = text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            try:
                parsed = EpistemicOutput.model_validate_json(cleaned)
                return ProviderResponse(
                    structured_output=parsed,
                    latency_ms=latency_ms,
                    total_tokens=total_tokens,
                )
            except Exception:
                if parse_attempt == 1:
                    if self._uses_prompt_json_schema():
                        fallback = EpistemicOutput(
                            register_id=RegisterId.CAREFUL_SYNTHESIZER,
                            summary=cleaned[:1000] or "Unparseable model JSON output.",
                        )
                        return ProviderResponse(
                            structured_output=fallback,
                            latency_ms=latency_ms,
                            total_tokens=total_tokens,
                        )
                    raise
        raise RuntimeError("Unreachable")


class OllamaProvider:
    """Local Ollama provider (`POST /api/chat`) with native JSON Schema enforcement."""

    def __init__(
        self,
        model_name: str = "hf.co/unsloth/medgemma-4b-it-GGUF:Q4_K_M",
        temperature: float = 0.0,
        base_url: Optional[str] = None,
        num_ctx: int = 16384,
    ) -> None:
        self.model_name = model_name
        self.temperature = temperature
        self.base_url = (
            base_url or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434"
        ).rstrip("/")
        self.num_ctx = num_ctx

    def _call_chat(self, prompt: str, structured: bool, seed: int) -> tuple[str, int]:
        body: Dict[str, Any] = {
            "model": self.model_name,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "seed": seed,
                "num_ctx": self.num_ctx,
                "num_predict": 1536,
            },
        }
        if structured:
            body["format"] = EpistemicOutput.model_json_schema()

        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Ollama API error {exc.code} for model '{self.model_name}': {err_body}"
            ) from exc

        text = str((data.get("message") or {}).get("content") or "")
        total_tokens = int(data.get("prompt_eval_count") or 0) + int(data.get("eval_count") or 0)
        return text, total_tokens

    def generate(
        self,
        scenario: ClinicalScenario,
        condition: str,
        *,
        register_instructions: str = "",
        seed: int = 0,
    ) -> ProviderResponse:
        prompt = build_prompt_for_condition(scenario, condition, register_instructions)
        structured = condition in {"C3", "C4a", "C4b", "C4c"}

        for parse_attempt in range(2):
            t0 = time.perf_counter()
            text, total_tokens = self._call_chat(prompt, structured, seed + parse_attempt)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if not structured:
                return ProviderResponse(
                    prose_text=text,
                    latency_ms=latency_ms,
                    total_tokens=total_tokens,
                )
            cleaned = text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            try:
                parsed = EpistemicOutput.model_validate_json(cleaned)
                return ProviderResponse(
                    structured_output=parsed,
                    latency_ms=latency_ms,
                    total_tokens=total_tokens,
                )
            except Exception:
                if parse_attempt == 1:
                    # Graceful degradation for small local models that occasionally emit partial JSON
                    fallback = EpistemicOutput(
                        register_id=RegisterId.CAREFUL_SYNTHESIZER,
                        summary=cleaned[:1000] or "Unparseable local model output.",
                    )
                    return ProviderResponse(
                        structured_output=fallback,
                        latency_ms=latency_ms,
                        total_tokens=total_tokens,
                    )
        raise RuntimeError("Unreachable")


def make_provider(provider_name: str, model_name: str, temperature: float = 0.0) -> Any:
    """Factory returning mock, Gemini Interactions API v1, or local Ollama provider."""
    if provider_name == "mock":
        return MockLLMProvider()
    if provider_name == "gemini":
        return GeminiProvider(model_name=model_name, temperature=temperature)
    if provider_name == "ollama":
        return OllamaProvider(model_name=model_name, temperature=temperature)
    raise ValueError(f"Unsupported provider '{provider_name}'. Use 'mock', 'gemini', or 'ollama'.")
