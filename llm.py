"""Gemini (or any OpenAI-compatible) chat completions with a Python calculator tool and retries."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re

import httpx

from calc import CalculationError, calculate

log = logging.getLogger("notewise.llm")

MAX_TOOL_ROUNDS = 5
MAX_CALCULATIONS = 25
RETRY_STATUSES = {429, 500, 502, 503, 504}

CALCULATOR = {
    "type": "function",
    "function": {
        "name": "calculate",
        "description": ("Evaluate one arithmetic expression exactly with Python decimal arithmetic. Use + - * / ** ( ), "
                        "sqrt, abs, round(x, places), min, max, sum, mean, ln, log10, exp, factorial, pi, e, and "
                        "trigonometry in radians. Plain numbers only: no units, currency symbols or thousands separators."),
        "parameters": {
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "For example (118.00 - 105.20) / 105.20 * 100"}},
            "required": ["expression"],
        },
    },
}


class ModelError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _failure(response: httpx.Response) -> ModelError:
    log.warning("model request failed: %s %s", response.status_code, response.text[:500])
    code = response.status_code
    if code in (401, 403):
        return ModelError("The language model rejected the API key. Check the server’s API key.")
    if code == 404:
        return ModelError("The configured language model was not found. Check the model name and base URL.")
    if code == 429:
        return ModelError("The AI quota is used up or the service is busy. Please wait a minute and try again.", 429)
    if code in (500, 502, 503, 504):
        return ModelError("The AI service is very busy right now. Please try again in a minute.", 503)
    return ModelError("The language model could not respond. Please try again.")


async def _post(client: httpx.AsyncClient, url: str, key: str, payload: dict) -> httpx.Response:
    """Retry brief outages and rate limits with a short backoff."""
    for attempt in range(3):
        try:
            response = await client.post(url, headers={"Authorization": f"Bearer {key}"}, json=payload)
        except httpx.TimeoutException as exc:
            raise ModelError("The language model took too long to respond. Please try again.", 504) from exc
        except httpx.HTTPError as exc:
            if attempt == 2:
                raise ModelError("The language model could not be reached. Check the network connection.") from exc
            response = None
        if response is not None and (response.status_code not in RETRY_STATUSES or attempt == 2):
            return response
        retry_after = response.headers.get("retry-after", "") if response is not None else ""
        delay = float(retry_after) if retry_after.isdigit() else 1.5 * 2 ** attempt
        if delay > 10:
            return response
        await asyncio.sleep(delay)


# Google sometimes overloads one model ("high demand"); another model usually still answers.
FALLBACK_STATUSES = {404, 429, 500, 502, 503, 504}


def models(primary: str) -> list[str]:
    """The configured model, then backups to use while it is overloaded or unavailable."""
    default = "gemini-3.5-flash,gemini-2.5-flash" if "gemini" in primary else ""
    backups = [m.strip() for m in os.getenv("NOTEWISE_FALLBACK_MODELS", default).split(",") if m.strip()]
    return list(dict.fromkeys([primary, *backups]))


async def _send(client: httpx.AsyncClient, url: str, key: str, payload: dict) -> httpx.Response:
    """Post to the current model, moving on to the next one while a model is overloaded.
    payload["model"] is left on the model that answered, so a conversation stays on one model."""
    choices = models(payload["model"])
    for number, model in enumerate(choices):
        payload["model"] = model
        response = await _post(client, url, key, payload)
        if response.status_code not in FALLBACK_STATUSES or number == len(choices) - 1:
            return response
        log.warning("model %s unavailable (%s), trying %s", model, response.status_code, choices[number + 1])
    return response


async def complete(client: httpx.AsyncClient, messages: list[dict], numeric: bool) -> dict:
    """Return {"answer", "calculations", "truncated"}. Arithmetic requested by the model runs in Python."""
    key = os.getenv("OPENAI_API_KEY")
    url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    payload = {"model": model, "messages": list(messages), "tools": [CALCULATOR]}
    if "gemini" in model:
        # Gemini 3.5+ ignores sampling settings; deeper thinking helps it plan calculations.
        if numeric:
            payload["reasoning_effort"] = os.getenv("NOTEWISE_REASONING_EFFORT", "medium")
    else:
        payload["temperature"] = 0.2
    calculations: list[dict] = []
    used = rounds = 0
    while True:
        response = await _send(client, url, key, payload)
        if response.status_code == 400 and ("tools" in payload or "reasoning_effort" in payload) and not rounds:
            log.warning("retrying without optional parameters: %s", response.text[:500])
            payload.pop("tools", None)
            payload.pop("reasoning_effort", None)
            response = await _send(client, url, key, payload)
        if response.is_error:
            raise _failure(response)
        try:
            choice = response.json()["choices"][0]
            message = choice["message"]
            calls = message.get("tool_calls") or []
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ModelError("The language model returned an unreadable response. Please try again.") from exc
        if not calls:
            answer = message.get("content")
            if not isinstance(answer, str) or not answer.strip():
                raise ModelError("The language model returned an empty response. Please try again.")
            return {"answer": answer.strip(), "calculations": calculations,
                    "truncated": choice.get("finish_reason") == "length"}
        rounds += 1
        if rounds > MAX_TOOL_ROUNDS:
            raise ModelError("The calculation did not finish. Try asking for one result at a time.")
        # Echo the message unchanged: Gemini requires its thought signatures back.
        payload["messages"].append(message)
        for call in calls:
            used += 1
            try:
                if used > MAX_CALCULATIONS:
                    raise CalculationError("too many calculations; answer with the results you have")
                function = call["function"]
                if function["name"] != "calculate":
                    raise CalculationError("unknown tool")
                outcome = calculate(json.loads(function["arguments"])["expression"])
                calculations.append(outcome)
            except (CalculationError, ValueError, KeyError, TypeError) as exc:
                outcome = {"error": str(exc)}
            payload["messages"].append({"role": "tool", "tool_call_id": call.get("id"), "name": "calculate",
                                        "content": json.dumps(outcome)})


# A backslash that was not doubled turns "\frac" into a form feed followed by "rac".
LOST_BACKSLASH = {"\x08": "\\b", "\x0c": "\\f", "\t": "\\t", "\r": "\\r"}


def _repair(value):
    if isinstance(value, str):
        return re.sub(r"[\x08\x0c\t\r](?=[a-zA-Z])", lambda m: LOST_BACKSLASH[m.group()], value)
    if isinstance(value, list):
        return [_repair(v) for v in value]
    if isinstance(value, dict):
        return {k: _repair(v) for k, v in value.items()}
    return value


async def complete_json(client: httpx.AsyncClient, messages: list[dict]) -> dict:
    """One structured request that must return a JSON object."""
    key = os.getenv("OPENAI_API_KEY")
    url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    payload = {"model": model, "messages": messages, "response_format": {"type": "json_object"}}
    if "gemini" in model:
        payload["reasoning_effort"] = os.getenv("NOTEWISE_REASONING_EFFORT", "medium")
    else:
        payload["temperature"] = 0.4
    response = await _send(client, url, key, payload)
    if response.status_code == 400:
        payload.pop("response_format")
        payload.pop("reasoning_effort", None)
        response = await _send(client, url, key, payload)
    if response.is_error:
        raise _failure(response)
    try:
        choice = response.json()["choices"][0]
        text = choice["message"]["content"].strip()
        data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text))
        if not isinstance(data, dict):
            raise ValueError
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ModelError("The language model returned an unreadable response. Try again, or ask for fewer questions.") from exc
    return _repair(data)
