"""HTTP request and response handling shared by the model providers."""

import httpx

from .types import LIMIT_CODES, LLMError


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


def limit_error(data: dict, status: int | None = None) -> LLMError | None:
    error = data.get("error")
    if not isinstance(error, dict):
        return None
    for field in ("code", "type"):
        value = error.get(field)
        if isinstance(value, str) and (code := LIMIT_CODES.get(value)):
            if code == "context_limit":
                return LLMError(
                    "The request exceeded the model context window.", code=code, usage=data.get("usage"),
                    diagnostics={"gateway_code": value, "http_status": status},
                )
    param = error.get("param")
    if status in (400, 422) and param in ("max_tokens", "max_output_tokens", "max_completion_tokens"):
        return LLMError(
            "The gateway rejected the configured output token limit. Set LLM_MAX_TOKENS to a value the model supports.",
            code="output_limit_rejected", usage=data.get("usage"),
            diagnostics={"gateway_parameter": param, "http_status": status},
        )
    return None


def post_json(client: httpx.Client, endpoint: httpx.URL, api_key: str, payload: dict) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        response = client.post(endpoint, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError
        if error := limit_error(data):
            raise error
        return data
    except httpx.TimeoutException as exc:
        raise LLMError(f"The model request timed out ({type(exc).__name__}).", code="call_timeout") from None
    except httpx.HTTPStatusError as exc:
        # Gateway bodies can echo the request, so only expose a status and a fixed reason.
        status = exc.response.status_code
        try:
            data = exc.response.json()
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict) and (error := limit_error(data, status)):
            raise error from None
        message = f"The model gateway returned HTTP {status}."
        detail = _HTTP_REASONS.get(status)
        raise LLMError(
            f"{message} {detail}" if detail else message, code="gateway_http",
            usage=data.get("usage") if isinstance(data, dict) else None, diagnostics={"http_status": status},
        ) from None
    except httpx.HTTPError as exc:
        reason = type(exc).__name__
        if isinstance(exc, httpx.ConnectError) and "refused" in str(exc).lower():
            reason += ": connection refused"
        raise LLMError(f"Unable to connect to the model gateway ({reason}).", code="gateway_connection") from None
    except ValueError:
        raise LLMError("The model gateway returned an invalid JSON response.", code="gateway_protocol") from None
