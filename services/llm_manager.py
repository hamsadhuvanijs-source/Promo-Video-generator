
import os

from dotenv import load_dotenv
from google import genai
from google.genai import errors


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


def generate_content(prompt: str, response_mime_type=None):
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
