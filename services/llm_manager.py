
import os
from contextvars import ContextVar
from contextlib import contextmanager

from dotenv import load_dotenv
from google import genai
from google.genai import errors


_active_usage = ContextVar("gemini_token_usage", default=None)


def _add_usage(response):
    usage = _active_usage.get()
    metadata = getattr(response, "usage_metadata", None)
    if usage is None or metadata is None:
        return
    prompt = int(getattr(metadata, "prompt_token_count", 0) or 0)
    output = int(getattr(metadata, "candidates_token_count", 0) or 0)
    total = int(getattr(metadata, "total_token_count", 0) or (prompt + output))
    usage["input_tokens"] += prompt
    usage["output_tokens"] += output
    usage["total_tokens"] += total
    usage["api_calls"] += 1


@contextmanager
def track_token_usage(initial=None):
    usage = {
        "input_tokens": int((initial or {}).get("input_tokens", 0)),
        "output_tokens": int((initial or {}).get("output_tokens", 0)),
        "total_tokens": int((initial or {}).get("total_tokens", 0)),
        "api_calls": int((initial or {}).get("api_calls", 0)),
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
MODEL_NAME = os.getenv(
    "GEMINI_MODEL",
    "gemini-2.5-flash"
)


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
