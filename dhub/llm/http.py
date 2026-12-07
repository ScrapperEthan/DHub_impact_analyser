"""HTTP request and response handling shared by the model providers."""

import httpx

from .types import LLMError


def model_endpoint(configured_url: str, suffix: str, protocol: str) -> httpx.URL:
    error = f"LLM_BASE_URL must be an HTTP(S) API base URL or a full {protocol} URL."
    try:
        url = httpx.URL(configured_url)
    except httpx.InvalidURL:
        raise LLMError(error) from None
    if url.scheme not in {"http", "https"} or not url.host or url.username or url.password or url.query or url.fragment:
        raise LLMError(error)
    base = str(url).rstrip("/")
    return httpx.URL(base if base.endswith(suffix) else f"{base}{suffix}")


_HTTP_REASONS = {
    401: "Invalid API key [redacted] or missing credentials.",
    403: "The request was denied.",
    404: "Check the configured endpoint and model.",
    429: "The gateway is rate limiting requests.",
}


def post_json(client: httpx.Client, endpoint: httpx.URL, api_key: str, payload: dict) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        response = client.post(endpoint, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError
        return data
    except httpx.TimeoutException as exc:
        raise LLMError(f"The model request timed out ({type(exc).__name__}).", code="call_timeout") from None
    except httpx.HTTPStatusError as exc:
        # Gateway bodies can echo the request, so only expose a status and a fixed reason.
        status = exc.response.status_code
        message = f"The model gateway returned HTTP {status}."
        detail = _HTTP_REASONS.get(status)
        raise LLMError(f"{message} {detail}" if detail else message, code="gateway_http") from None
    except httpx.HTTPError as exc:
        reason = type(exc).__name__
        if isinstance(exc, httpx.ConnectError) and "refused" in str(exc).lower():
            reason += ": connection refused"
        raise LLMError(f"Unable to connect to the model gateway ({reason}).", code="gateway_connection") from None
    except ValueError:
        raise LLMError("The model gateway returned an invalid JSON response.", code="gateway_protocol") from None
