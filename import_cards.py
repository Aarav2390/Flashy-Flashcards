import json
import os
import re
import time

from dotenv import load_dotenv
from google import genai  
from google.genai import errors, types

load_dotenv()

MAX_CHARS = 6000
MODEL = os.getenv("GEMINI_MODEL")
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
if not MODEL or not os.getenv("GEMINI_API_KEY"):
    print("WARNING: GEMINI_MODEL or GEMINI_API_KEY is not set", flush=True)

PROMPT = """You create study flashcards.
From the text below, write 10 flashcards (unless the text mentions a different number). 
Each flashcard tests exactly one fact or idea. Return ONLY a JSON array. 
Each item must be an object with exactly two keys:
"front" (a question) and "back" (a short answer).
Do not write anything outside the JSON array.

TEXT:
{text}
"""

def _parse_cards(raw):
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    data = json.loads(raw)
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [])
    cards = []
    for item in data:
        front = str(item.get("front", "")).strip()
        back = str(item.get("back", "")).strip()
        if front and back:
            cards.append({"front": front, "back": back})
    if not cards:
        raise ValueError("No valid cards in the response")
    return cards


RETRY_DELAYS = [2, 5]

class QuotaError(RuntimeError):
    """Raised when the Gemini free-tier limit has been reached."""

def generate_cards(text):
    last_error = None
    for attempt in range(2):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=PROMPT.format(text=text),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                ),
            )
            return _parse_cards(response.text)
        except errors.APIError as e:
            print(f"Gemini API error {e.code}: {e}", flush=True)
            if e.code == 429:
                raise QuotaError("Daily limit reached") from e
            raise RuntimeError(f"Gemini API error {e.code}") from e
        except Exception as e:
            print(
                f"Card parsing failed (attempt {attempt + 1}): "
                f"{type(e).__name__}: {e}",
                flush=True,
            )
            last_error = e
    raise RuntimeError(f"Card generation failed: {last_error}")


if __name__ == "__main__":
    sample = (
        "Photosynthesis is the process by which plants convert light energy into "
        "chemical energy. It takes place in the chloroplasts, which contain the "
        "pigment chlorophyll. The light-dependent reactions occur in the thylakoid "
        "membranes and produce ATP and NADPH. The Calvin cycle then uses these "
        "products to fix carbon dioxide into glucose in the stroma."
    )
    for card in generate_cards(sample):
        print(card)