import asyncio
import random
from dataclasses import dataclass
from typing import Awaitable, Callable, Generic, Optional, TypeVar

import httpx

T = TypeVar("T")

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class ProviderError(RuntimeError):
    def __init__(
        self,
        message: str,
        http_status: Optional[int] = None,
        retry_after: Optional[float] = None,
    ):
        super().__init__(message)
        self.http_status = http_status
        self.retry_after = retry_after


class RetryableProviderError(ProviderError):
    """Transient failure (429, 5xx, timeout, network drop) safe to retry."""


class PermanentProviderError(ProviderError):
    """Non-retryable failure (400, 401, 403, 404, 422, bad config)."""


@dataclass
class RetryResult(Generic[T]):
    value: T
    attempts: int


def parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    if not header_value:
        return None
    try:
        return max(0.0, min(60.0, float(header_value.strip())))
    except ValueError:
        return None


def classify_http_error(provider: str, response: httpx.Response) -> ProviderError:
    status = response.status_code
    retry_after = parse_retry_after(response.headers.get("Retry-After"))
    try:
        payload = response.json()
        detail = payload.get("message") or payload.get("errorMessages") or payload
    except Exception:
        detail = response.text[:400]

    msg = f"{provider} API error (HTTP {status}): {detail}"
    if status in RETRYABLE_STATUS_CODES:
        return RetryableProviderError(msg, http_status=status, retry_after=retry_after)
    return PermanentProviderError(msg, http_status=status)


async def execute_with_retry(
    operation: Callable[[], Awaitable[T]],
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 16.0,
    on_attempt: Optional[Callable[[int, Optional[Exception], Optional[float]], None]] = None,
) -> RetryResult[T]:
    """
    Execute an async operation with exponential backoff + jitter.

    Retries ONLY `RetryableProviderError` and transient `httpx` network/timeout errors.
    Immediately raises `PermanentProviderError` without wasting retries.
    """
    last_error: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        try:
            value = await operation()
            if on_attempt:
                on_attempt(attempt, None, None)
            return RetryResult(value=value, attempts=attempt)
        except PermanentProviderError as exc:
            if on_attempt:
                on_attempt(attempt, exc, None)
            raise
        except (RetryableProviderError, httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = exc
            if attempt >= max_attempts:
                if on_attempt:
                    on_attempt(attempt, exc, None)
                raise
            retry_after = exc.retry_after if isinstance(exc, RetryableProviderError) else None
            if retry_after is not None:
                delay = retry_after
            else:
                delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
                delay += random.uniform(0.0, delay * 0.25)
            if on_attempt:
                on_attempt(attempt, exc, delay)
            await asyncio.sleep(delay)

    raise last_error or RuntimeError("Operation failed after retries")
