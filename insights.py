"""AI answers, insights and WhatsApp summaries via Groq."""

import base64
import json
import os

import groq
from groq import Groq

from prompts import (
    get_chart_explain_prompt,
    get_entry_parse_prompt,
    get_photo_prompt,
    get_translate_prompt,
    get_document_prompt,
    get_glance_prompt,
    get_period_summary_prompt,
    get_system_prompt,
    get_insights_prompt,
    get_whatsapp_prompt
)

DEFAULT_MODEL = "openai/gpt-oss-120b"
VALID_INSIGHT_TYPES = {"positive", "warning", "tip"}
HISTORY_MESSAGES = 6
# gpt-oss models "think" before answering; low effort keeps answers fast
REASONING_MODELS_PREFIX = "openai/gpt-oss"


class IRaayaError(Exception):
    """A problem worth showing to the user, in plain words."""


def get_model() -> str:
    return os.getenv("GROQ_MODEL") or DEFAULT_MODEL


def _chat(
    api_key: str,
    messages: list,
    temperature: float,
    max_tokens: int,
    reasoning_effort: str = "low"
) -> str:
    if not api_key:
        raise IRaayaError(
            "Groq API key is missing. Add GROQ_API_KEY to your .env file."
        )
    client = Groq(api_key=api_key)
    model = get_model()
    extra = {}
    if model.startswith(REASONING_MODELS_PREFIX):
        extra["reasoning_effort"] = reasoning_effort
        # Thinking uses tokens too, so allow room for it plus the answer.
        # Kept small: Groq's free tier allows 8,000 tokens per minute.
        max_tokens += 400 if reasoning_effort == "low" else 800
    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **extra
        )
    except groq.AuthenticationError as e:
        raise IRaayaError("Groq rejected the API key. Please check GROQ_API_KEY.") from e
    except groq.RateLimitError as e:
        raise IRaayaError("Groq's free limit was reached. Please wait a minute and try again.") from e
    except (groq.NotFoundError, groq.PermissionDeniedError, groq.BadRequestError) as e:
        raise IRaayaError(
            f"Groq could not use the model '{get_model()}'. "
            "Check GROQ_MODEL in .env. "
            f"Details: {e}"
        ) from e
    except groq.APIConnectionError as e:
        raise IRaayaError("Could not reach Groq. Please check your internet connection.") from e
    except groq.APIStatusError as e:
        raise IRaayaError(f"Groq returned an error: {e}") from e

    text = response.choices[0].message.content or ""
    # Drop broken characters (e.g. a half-generated emoji)
    return text.replace("\ufffd", "").strip()


def list_available_models(api_key: str) -> list:
    """Model IDs this Groq account can use."""
    client = Groq(api_key=api_key)
    return sorted(m.id for m in client.models.list().data)


def ask_iraaya(
    question: str,
    data_context: str,
    language: str,
    mode: str,
    api_key: str,
    chat_history: list = None
) -> str:

    messages = [
        {
            "role": "system",
            "content": get_system_prompt(
                data_context,
                language,
                mode
            )
        }
    ]

    for msg in (chat_history or [])[-HISTORY_MESSAGES:]:
        messages.append(msg)

    messages.append({
        "role": "user",
        "content": question
    })

    # Short answers (read aloud); the prompt asks for 2 to 5 sentences
    return _chat(api_key, messages, temperature=0.3, max_tokens=500)


def ask_document(
    question: str,
    document_text: str,
    document_name: str,
    language: str,
    mode: str,
    api_key: str,
    chat_history: list = None
) -> str:
    """Answer a question about an uploaded PDF or Word document."""
    messages = [{
        "role": "system",
        "content": get_document_prompt(document_text, document_name, language, mode),
    }]
    messages += (chat_history or [])[-HISTORY_MESSAGES:]
    messages.append({"role": "user", "content": question})
    return _chat(api_key, messages, temperature=0.2, max_tokens=500)


def _parse_insights(raw: str) -> list:
    """Pull the insights list out of the model's reply, tolerating extra text."""
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found")
    parsed = json.loads(raw[start:end + 1])

    insights = []
    for item in parsed.get("insights", []):
        if not isinstance(item, dict) or not item.get("title"):
            continue
        kind = str(item.get("type", "tip")).lower().strip()
        insights.append({
            "title": str(item["title"]),
            "detail": str(item.get("detail", "")),
            "type": kind if kind in VALID_INSIGHT_TYPES else "tip",
        })
    return insights


def generate_insights(
    data_context: str,
    api_key: str,
    language: str = "English"
) -> list:

    raw = _chat(
        api_key,
        [{"role": "user", "content": get_insights_prompt(data_context, language)}],
        temperature=0.3,
        max_tokens=1000,
        reasoning_effort="medium",
    )

    try:
        return _parse_insights(raw)
    except Exception as e:
        print(f"JSON parse error: {e}")
        print(f"Raw response: {raw}")
        return []


def generate_whatsapp_summary(
    data_context: str,
    api_key: str,
    language: str = "English"
) -> str:

    text = _chat(
        api_key,
        [{"role": "user", "content": get_whatsapp_prompt(data_context, language)}],
        temperature=0.5,
        max_tokens=400,
    )
    # WhatsApp bold is *text*, not **text**
    return text.replace("**", "*")


def _normalise(text: str) -> str:
    import re
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def document_glance(document_text: str, document_name: str, api_key: str,
                    language: str = "English") -> dict:
    """Short summary + key numbers. Every number's quote is checked against
    the document; numbers that can't be found there are dropped."""
    raw = _chat(api_key, [{"role": "user", "content": get_glance_prompt(
        document_text, document_name, language)}], temperature=0.1, max_tokens=900,
        reasoning_effort="medium")
    start, end = raw.find("{"), raw.rfind("}")
    try:
        data = json.loads(raw[start:end + 1])
    except Exception:
        return {"summary": raw.strip()[:600], "key_numbers": []}
    text = _normalise(document_text)
    checked = []
    for item in data.get("key_numbers", [])[:6]:
        value, quote = str(item.get("value", "")), str(item.get("quote", ""))
        if value and quote and _normalise(value) in _normalise(quote) and _normalise(quote) in text:
            checked.append({"label": str(item.get("label", "")), "value": value,
                            "page": item.get("page"), "quote": quote})
    return {"summary": str(data.get("summary", "")), "key_numbers": checked}


def summarise_period(data_context: str, period: str, api_key: str,
                     language: str = "English", mode: str = "Simple") -> str:
    """A short spoken-friendly summary of one period (a day, week, month...)."""
    return _chat(api_key, [{"role": "user", "content": get_period_summary_prompt(
        data_context, period, language, mode)}], temperature=0.3, max_tokens=500)


def explain_chart(chart_title: str, chart_data: str, currency_note: str, api_key: str,
                  language: str = "English", mode: str = "Simple") -> str:
    """What a chart shows, in a few plain sentences."""
    return _chat(api_key, [{"role": "user", "content": get_chart_explain_prompt(
        chart_title, chart_data, currency_note, language, mode)}], temperature=0.3, max_tokens=350)


VISION_MODEL = "qwen/qwen3.8-27b"


def _json_rows(raw: str) -> dict:
    """The JSON object in a model reply (it may be wrapped in ``` or text)."""
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise IRaayaError("iRaaya couldn't understand that. Please try again, a bit more clearly.")
    try:
        data = json.loads(raw[start:end + 1])
    except json.JSONDecodeError:
        raise IRaayaError("iRaaya couldn't understand that. Please try again, a bit more clearly.")
    return data if isinstance(data, dict) else {"rows": []}


def parse_entries(text: str, products: list, today: str, api_key: str, kind: str = "sales") -> list:
    """Spoken or typed words -> list of sale (or expense) dicts, for the owner to check."""
    raw = _chat(api_key, [{"role": "user", "content": get_entry_parse_prompt(text, products, today, kind)}],
                temperature=0, max_tokens=900)
    rows = _json_rows(raw).get("rows") or []
    return [r for r in rows if isinstance(r, dict)]


def read_sales_photo(image_bytes: bytes, mime: str, products: list, today: str, api_key: str) -> dict:
    """A photo of a notebook page or bill -> {"rows": [...], "unclear": str}."""
    if not api_key:
        raise IRaayaError("Groq API key is missing. Add GROQ_API_KEY to your .env file.")
    b64 = base64.b64encode(image_bytes).decode()
    try:
        response = Groq(api_key=api_key).chat.completions.create(
            model=VISION_MODEL, temperature=0, max_tokens=2000,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": get_photo_prompt(products, today)},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ]}],
        )
    except groq.RateLimitError:
        raise IRaayaError("iRaaya is busy right now. Please wait a minute and try again.")
    except Exception as e:
        raise IRaayaError(f"iRaaya couldn't read this photo right now ({type(e).__name__}). Please try again.")
    data = _json_rows(response.choices[0].message.content or "")
    rows = [r for r in data.get("rows") or [] if isinstance(r, dict)]
    return {"rows": rows, "unclear": str(data.get("unclear") or "").strip()}


def translate(text: str, language: str, api_key: str) -> str:
    if language == "English":
        return text
    return _chat(api_key, [{"role": "user", "content": get_translate_prompt(text, language)}],
                 temperature=0.2, max_tokens=600)
