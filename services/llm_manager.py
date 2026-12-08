
import os
from contextvars import ContextVar
from contextlib import contextmanager

from dotenv import load_dotenv
from google import genai
from google.genai import errors


_active_usage = ContextVar("gemini_token_usage", default=None)


INPUT_USD_PER_MILLION = 0.30
OUTPUT_USD_PER_MILLION = 2.50


def _add_usage(response):
    usage = _active_usage.get()
    metadata = getattr(response, "usage_metadata", None)
    if usage is None:
        return
    if metadata is None:
        usage["unreported_responses"] = int(usage.get("unreported_responses", 0)) + 1
        return

    prompt = int(getattr(metadata, "prompt_token_count", 0) or 0)
    candidates = int(getattr(metadata, "candidates_token_count", 0) or 0)
    thinking = int(getattr(metadata, "thoughts_token_count", 0) or 0)
    # Gemini reports thinking separately on supported models. Thinking tokens
    # are output-billed, so include them in the output-token cost.
    output = candidates + thinking
    total_reported = int(getattr(metadata, "total_token_count", 0) or 0)
    total = total_reported or (prompt + output)

    usage["input_tokens"] += prompt
    usage["output_tokens"] += output
    usage["thinking_tokens"] += thinking
    usage["total_tokens"] += total
    usage["input_cost_usd"] += prompt * INPUT_USD_PER_MILLION / 1_000_000
    usage["output_cost_usd"] += output * OUTPUT_USD_PER_MILLION / 1_000_000
    usage["total_cost_usd"] = usage["input_cost_usd"] + usage["output_cost_usd"]
    usage["usage_records"] += 1


def calculate_usage_cost(usage):
    usage = dict(usage or {})
    input_tokens = int(usage.get("input_tokens", 0) or 0)
    output_tokens = int(usage.get("output_tokens", 0) or 0)
    input_cost = input_tokens * INPUT_USD_PER_MILLION / 1_000_000
    output_cost = output_tokens * OUTPUT_USD_PER_MILLION / 1_000_000
    usage.update({
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "thinking_tokens": int(usage.get("thinking_tokens", 0) or 0),
        "total_tokens": int(usage.get("total_tokens", input_tokens + output_tokens) or 0),
        "input_cost_usd": round(input_cost, 10),
        "output_cost_usd": round(output_cost, 10),
        "total_cost_usd": round(input_cost + output_cost, 10),
        "model": MODEL_NAME,
        "pricing_tier": "standard_paid",
        "input_rate_usd_per_million": INPUT_USD_PER_MILLION,
        "output_rate_usd_per_million": OUTPUT_USD_PER_MILLION,
        "usage_records": int(usage.get("usage_records", 0) or 0),
        "unreported_responses": int(usage.get("unreported_responses", 0) or 0),
    })
    return usage


@contextmanager
def track_token_usage(initial=None):
    seed = calculate_usage_cost(initial or {})
    usage = {
        "input_tokens": seed["input_tokens"],
        "output_tokens": seed["output_tokens"],
        "thinking_tokens": seed["thinking_tokens"],
        "total_tokens": seed["total_tokens"],
        "input_cost_usd": seed["input_cost_usd"],
        "output_cost_usd": seed["output_cost_usd"],
        "total_cost_usd": seed["total_cost_usd"],
        "usage_records": seed["usage_records"],
        "unreported_responses": seed["unreported_responses"],
        "model": seed["model"],
        "pricing_tier": seed["pricing_tier"],
        "input_rate_usd_per_million": seed["input_rate_usd_per_million"],
        "output_rate_usd_per_million": seed["output_rate_usd_per_million"],
    }
    token = _active_usage.set(usage)
    try:
        yield usage
    finally:
        _active_usage.reset(token)


# Load environment variables from .env
load_dotenv()


# Collect all configured Gemini API keys
API_KEYS = [
    os.getenv("GEMINI_API_KEY_1"),
    os.getenv("GEMINI_API_KEY_2"),
    os.getenv("GEMINI_API_KEY_3")
]

# Remove empty keys
API_KEYS = [
    key.strip()
    for key in API_KEYS
    if key and key.strip()
]


# Gemini model configuration
# This project is priced and configured for Gemini 3.5 Flash-Lite Standard.
# Deliberately do not let an old GEMINI_MODEL value silently select another model.
MODEL_NAME = "gemini-3.5-flash-lite"


def generate_content(prompt, response_mime_type=None):
    """
    Send a prompt to Gemini.

    If an API key fails due to quota, rate limits,
    authentication or temporary server errors,
    try the next configured key.
    """

    if not API_KEYS:
        raise ValueError(
            "No Gemini API keys found. Check your .env file."
        )

    failed_keys = []

    for index, api_key in enumerate(API_KEYS, start=1):

        try:
            print(f"Trying Gemini API key {index}...")

            client = genai.Client(api_key=api_key)

            config = None

            if response_mime_type:
                config = {
                    "response_mime_type": response_mime_type
                }

            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=config
            )

            _add_usage(response)

            if not response.text:
                raise RuntimeError(
                    "Gemini returned an empty response."
                )

            print(f"Gemini API key {index} succeeded.")

            return response.text

        except errors.APIError as error:

            status_code = error.code
            error_message = str(error).lower()

            print(
                f"Gemini API key {index} failed "
                f"with status {status_code}:{error}"
            )

            # Invalid or blocked API key
            invalid_key = (
                status_code in (401, 403)
                or "api_key_invalid" in error_message
                or "api key not valid" in error_message
                or "api_key_service_blocked" in error_message
            )

            # Temporary errors or quota/rate-limit errors
            retryable_error = status_code in (
                408, 429, 500, 502, 503, 504
            )

            if invalid_key or retryable_error:
                failed_keys.append(index)
                continue

            # Do not retry unrelated errors such as
            # malformed requests or unsupported models.
            raise RuntimeError(
                f"Gemini request failed: {error}"
            ) from error

        except (TimeoutError, ConnectionError) as error:

            print(
                f"Network error with API key {index}: {error}"
            )

            failed_keys.append(index)
            continue

    raise RuntimeError(
        "All configured Gemini API keys failed. "
        f"Failed key numbers: {failed_keys}. "
        "Check your API quotas, billing, keys and network."
    )
