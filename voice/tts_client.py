"""Modular Fish Audio Text-to-Speech client (locked to s3-pro-free)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import os
import time
from typing import Any, Callable, Optional

import httpx

logger = logging.getLogger("cropadvisor.voice.tts")

FISH_TTS_ENDPOINT = "https://api.fish.audio/v1/tts"
FISH_TTS_MODEL = "s3-pro-free"
FISH_TTS_OUTPUT_FORMAT = "mp3"
SUPPORTED_TTS_LANGUAGES = ("en", "ta", "kn")

VOICE_ID_ENV_BY_LANGUAGE = {
    "en": "FISH_VOICE_ID_EN",
    "ta": "FISH_VOICE_ID_TA",
    "kn": "FISH_VOICE_ID_KN",
}

NON_AUDIO_CONTENT_TYPES = (
    "text/",
    "application/json",
    "application/problem+json",
    "application/xml",
)


class TTSValidationError(ValueError):
    """Raised when client TTS input fails validation (not an offline fallback error)."""


class TTSFallbackError(RuntimeError):
    """Raised when online TTS is unavailable and offline TTS fallback is required."""

    def __init__(self, status_code: int, reason: str, detail: Optional[str] = None) -> None:
        self.status_code = status_code
        self.reason = reason
        self.detail = detail or "Online TTS provider is unavailable; offline TTS fallback is required."
        super().__init__(self.detail)

    def to_payload(self) -> dict[str, Any]:
        return {
            "detail": self.detail,
            "error_code": "tts_offline_fallback_required",
            "fallback_required": True,
            "provider": "fish-audio",
            "model": FISH_TTS_MODEL,
            "reason": self.reason,
        }


def _env_float(name: str, default: float, minimum: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return min(maximum, max(minimum, int(raw)))
    except ValueError:
        return default


def _parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    """Parse HTTP Retry-After header (seconds or HTTP-date) into non-negative seconds."""
    if not header_value:
        return None
    raw = header_value.strip()
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        target = parsedate_to_datetime(raw)
        if target.tzinfo is None:
            target = target.replace(tzinfo=timezone.utc)
        delta = (target - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, delta)
    except Exception:
        return None


def _is_valid_mp3_response(content_type: Optional[str], data: bytes) -> bool:
    """Validate that upstream returned non-empty MP3 audio rather than an error payload."""
    if not data or len(data) < 4:
        return False
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype and any(ctype.startswith(bad) for bad in NON_AUDIO_CONTENT_TYPES):
        return False
    # Check ID3 tag header ("ID3") or MPEG audio frame sync (11 set bits: 0xFF 0xE0..0xFF).
    if data[:3] == b"ID3":
        return True
    if data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
        return True
    return False


class FishAudioTTSClient:
    """Async Fish Audio client locked to s3-pro-free with bounded retries and fallback signaling."""

    def __init__(
        self,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        sleep_fn: Optional[Callable[[float], Any]] = None,
    ) -> None:
        self._transport = transport
        self._sleep_fn = sleep_fn or asyncio.sleep
        max_concurrency = _env_int("FISH_TTS_MAX_CONCURRENCY", 2, 1, 10)
        self._semaphore = asyncio.Semaphore(max_concurrency)

    @property
    def max_text_chars(self) -> int:
        return _env_int("FISH_TTS_MAX_TEXT_CHARS", 1000, 1, 5000)

    @property
    def attempt_timeout_s(self) -> float:
        return _env_float("FISH_TTS_TIMEOUT_S", 15.0, 0.1)

    @property
    def total_timeout_s(self) -> float:
        return _env_float("FISH_TTS_TOTAL_TIMEOUT_S", 25.0, 0.1)

    @property
    def max_retries(self) -> int:
        return _env_int("FISH_TTS_MAX_RETRIES", 2, 0, 3)

    @staticmethod
    def _get_api_key() -> str:
        # Read exclusively from FISH_API_KEY; never log, print, or return this value.
        return os.getenv("FISH_API_KEY", "").strip()

    @staticmethod
    def get_voice_id(language: str) -> Optional[str]:
        env_name = VOICE_ID_ENV_BY_LANGUAGE.get(language)
        if env_name:
            lang_voice = os.getenv(env_name, "").strip()
            if lang_voice:
                return lang_voice
        default_voice = os.getenv("FISH_VOICE_ID_DEFAULT", "").strip()
        return default_voice or None

    def get_status(self) -> dict[str, Any]:
        """Return safe TTS readiness metadata without exposing credentials or voice IDs."""
        api_key_present = bool(self._get_api_key())
        return {
            "configured": api_key_present,
            "mode": "online",
            "provider": "fish-audio",
            "model": FISH_TTS_MODEL,
            "output_format": FISH_TTS_OUTPUT_FORMAT,
            "max_text_chars": self.max_text_chars,
            "offline_fallback_required": not api_key_present,
            "voice_ids_configured": {
                lang: bool(self.get_voice_id(lang)) for lang in SUPPORTED_TTS_LANGUAGES
            },
        }

    def validate_input(self, text: str, language: str) -> tuple[str, str]:
        """Validate synthesis text and language code without logging private query text."""
        norm_lang = (language or "").strip().lower()
        if norm_lang not in SUPPORTED_TTS_LANGUAGES:
            raise TTSValidationError(
                f"Unsupported language '{language}'. Supported languages: {', '.join(SUPPORTED_TTS_LANGUAGES)}."
            )

        cleaned_text = (text or "").strip()
        if not cleaned_text:
            raise TTSValidationError("Text must not be empty.")

        limit = self.max_text_chars
        if len(cleaned_text) > limit:
            raise TTSValidationError(
                f"Text length ({len(cleaned_text)} chars) exceeds maximum allowed {limit} chars."
            )

        return cleaned_text, norm_lang

    async def synthesize(
        self,
        text: str,
        language: str,
        max_retries_override: Optional[int] = None,
    ) -> bytes:
        """Synthesize speech to MP3 bytes via Fish Audio s3-pro-free."""
        cleaned_text, norm_lang = self.validate_input(text, language)

        api_key = self._get_api_key()
        if not api_key:
            raise TTSFallbackError(
                status_code=503,
                reason="missing_api_key",
                detail="Online TTS is not configured; offline TTS fallback is required.",
            )

        payload: dict[str, Any] = {
            "text": cleaned_text,
            "format": FISH_TTS_OUTPUT_FORMAT,
        }
        voice_id = self.get_voice_id(norm_lang)
        if voice_id:
            payload["reference_id"] = voice_id

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "model": FISH_TTS_MODEL,
        }

        retries = self.max_retries if max_retries_override is None else max(0, max_retries_override)
        async with self._semaphore:
            return await self._send_with_bounded_retries(
                payload=payload,
                headers=headers,
                language=norm_lang,
                text_len=len(cleaned_text),
                max_retries=retries,
            )

    async def _send_with_bounded_retries(
        self,
        payload: dict[str, Any],
        headers: dict[str, str],
        language: str,
        text_len: int,
        max_retries: Optional[int] = None,
    ) -> bytes:
        deadline = time.monotonic() + self.total_timeout_s
        retries = self.max_retries if max_retries is None else max(0, max_retries)
        max_attempts = 1 + retries

        client_kwargs: dict[str, Any] = {}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        async with httpx.AsyncClient(**client_kwargs) as client:
            for attempt in range(max_attempts):
                remaining = deadline - time.monotonic()
                if remaining <= 0.05:
                    raise TTSFallbackError(status_code=504, reason="timeout")

                per_attempt = min(self.attempt_timeout_s, remaining)
                timeout = httpx.Timeout(
                    timeout=per_attempt,
                    connect=min(5.0, per_attempt),
                )

                try:
                    response = await client.post(
                        FISH_TTS_ENDPOINT,
                        headers=headers,
                        json=payload,
                        timeout=timeout,
                    )
                except httpx.ConnectTimeout as exc:
                    # Pre-request connect timeout: request body was not transmitted; safe to retry.
                    logger.warning(
                        "Fish Audio connect timeout (lang=%s len=%d attempt=%d/%d)",
                        language,
                        text_len,
                        attempt + 1,
                        max_attempts,
                    )
                    if not await self._wait_before_retry(attempt, max_attempts, deadline):
                        raise TTSFallbackError(status_code=504, reason="timeout") from exc
                    continue
                except httpx.ConnectError as exc:
                    # DNS/connection failure before sending request: safe to retry.
                    logger.warning(
                        "Fish Audio unreachable (lang=%s len=%d attempt=%d/%d)",
                        language,
                        text_len,
                        attempt + 1,
                        max_attempts,
                    )
                    if not await self._wait_before_retry(attempt, max_attempts, deadline):
                        raise TTSFallbackError(status_code=503, reason="network_unavailable") from exc
                    continue
                except (
                    httpx.ReadTimeout,
                    httpx.WriteTimeout,
                    httpx.PoolTimeout,
                    httpx.RemoteProtocolError,
                ) as exc:
                    # Ambiguous post-connect timeout/disconnect: do NOT retry to avoid duplicate synthesis.
                    logger.warning(
                        "Fish Audio ambiguous timeout/disconnect (lang=%s len=%d attempt=%d)",
                        language,
                        text_len,
                        attempt + 1,
                    )
                    raise TTSFallbackError(status_code=504, reason="timeout") from exc
                except httpx.HTTPError as exc:
                    logger.warning(
                        "Fish Audio transport error (lang=%s len=%d type=%s)",
                        language,
                        text_len,
                        type(exc).__name__,
                    )
                    raise TTSFallbackError(status_code=503, reason="network_unavailable") from exc

                status = response.status_code
                if status == 200:
                    audio_bytes = response.content
                    if not _is_valid_mp3_response(response.headers.get("content-type"), audio_bytes):
                        logger.warning(
                            "Fish Audio returned invalid MP3 payload (lang=%s len=%d bytes=%d)",
                            language,
                            text_len,
                            len(audio_bytes),
                        )
                        raise TTSFallbackError(status_code=502, reason="provider_error")
                    logger.info(
                        "Fish Audio TTS succeeded (lang=%s len=%d audio_bytes=%d)",
                        language,
                        text_len,
                        len(audio_bytes),
                    )
                    return audio_bytes

                logger.warning(
                    "Fish Audio returned HTTP %d (lang=%s len=%d attempt=%d/%d)",
                    status,
                    language,
                    text_len,
                    attempt + 1,
                    max_attempts,
                )

                if status in (401, 403):
                    raise TTSFallbackError(status_code=503, reason="auth_failed")
                if status == 402:
                    # Never switch away from s3-pro-free on billing/quota error.
                    raise TTSFallbackError(status_code=503, reason="billing_or_quota")
                if status in (429, 503):
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    if await self._wait_before_retry(
                        attempt,
                        max_attempts,
                        deadline,
                        retry_after=retry_after,
                    ):
                        continue
                    if status == 429:
                        raise TTSFallbackError(status_code=429, reason="rate_limited")
                    raise TTSFallbackError(status_code=503, reason="provider_error")

                raise TTSFallbackError(status_code=502, reason="provider_error")

        raise TTSFallbackError(status_code=503, reason="provider_error")

    async def _wait_before_retry(
        self,
        attempt: int,
        max_attempts: int,
        deadline: float,
        retry_after: Optional[float] = None,
    ) -> bool:
        """Sleep before next retry if retries and time budget remain; return False otherwise."""
        if attempt + 1 >= max_attempts:
            return False

        remaining = deadline - time.monotonic()
        if remaining <= 0.15:
            return False

        delay = retry_after if retry_after is not None else min(2.0, 0.5 * (2**attempt))
        if delay <= 0:
            delay = 0.1
        # Enforce bounded total request duration: do not sleep if Retry-After exceeds budget.
        if delay >= remaining - 0.1:
            return False

        await self._sleep_fn(delay)
        return True
