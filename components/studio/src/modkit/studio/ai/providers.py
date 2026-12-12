"""AI providers: the user's records and one normalised call over ``httpx``.

A provider's ``kind`` is the wire format: ``anthropic`` (Messages API) or ``openai`` (chat completions, which DeepSeek,
Ollama, LM Studio and others also serve). ``complete`` sends a conversation in this module's own form and returns a
``Turn``. The conversation is a list of:

- ``{"role": "user" | "assistant", "content": str}``
- ``{"role": "assistant", "turn": Turn}``: a turn of this exchange, replayed as the provider sent it (both kinds may
  attach reasoning that must come back unchanged)
- ``{"role": "tool", "results": [ToolResult, ...]}``: the answers to every call of the turn before it

Records are saved in the user's config folder, never in a repository. A key comes from the record, else from
``MODKIT_STUDIO_KEY_<ID>``, else (for the vendor's own address only) from the vendor's usual variable.
"""
from __future__ import annotations

import ipaddress
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

ANTHROPIC_VERSION = "2026-10-21"
MAX_TOKENS = 16000  # the Messages API requires a limit; chat completions servers use their own default
TIMEOUT = httpx.Timeout(600.0, connect=15.0)  # a local model can take minutes to answer
RETRIES = 2
RETRY_STATUS = {408, 429, 500, 502, 503, 504, 529}
MAX_WAIT_S = 20.0

BASE_URLS = {"anthropic": "https://api.anthropic.com", "openai": "https://api.openai.com/v1"}
VENDOR_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}

Stop = Literal["end", "tools", "length", "refusal"]


class ProviderError(RuntimeError):
    """A provider is misconfigured, unreachable or answered with an error. The message never holds a key."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Provider(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    kind: Literal["anthropic", "openai"]
    model: str = Field(min_length=1)
    base_url: str = ""  # empty: the vendor's own address
    api_key: str = Field("", repr=False)

    @field_validator("base_url")
    @classmethod
    def _base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if value and (urlsplit(value).scheme not in ("http", "https") or not urlsplit(value).hostname):
            raise ValueError("base_url must be an http or https address")
        return value

    @property
    def address(self) -> str:
        return self.base_url or BASE_URLS[self.kind]

    @property
    def key(self) -> str:
        """The key to send, or ``""``."""
        own = self.api_key or os.environ.get("MODKIT_STUDIO_KEY_" + self.id.upper().replace("-", "_"), "")
        if own:
            return own
        # A vendor's key must not go to another server that happens to speak the same format.
        vendor = urlsplit(BASE_URLS[self.kind])
        here = urlsplit(self.address)
        if (here.scheme, here.netloc) == (vendor.scheme, vendor.netloc):
            return os.environ.get(VENDOR_KEYS[self.kind], "")
        return ""

    @property
    def configured(self) -> bool:
        """Whether a call can be tried: there is a key, or the server is on this machine or network."""
        return bool(self.key) or _is_local(urlsplit(self.address).hostname or "")

    def public(self) -> dict:
        """The record as the UI may see it: never the key."""
        return {"id": self.id, "kind": self.kind, "model": self.model, "base_url": self.base_url,
                "configured": self.configured, "has_key": bool(self.api_key)}


def _is_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


# ---- the user's records ----

def config_path() -> Path:
    """``providers.json`` in ``MODKIT_STUDIO_HOME``, else in the platform's user config folder."""
    home = os.environ.get("MODKIT_STUDIO_HOME")
    if home:
        return Path(home) / "providers.json"
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "modkit-studio" / "providers.json"


def load() -> list[Provider]:
    """The saved providers; none when nothing was saved yet."""
    path = config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except ValueError:
        raise ProviderError(f"{path.name} is not valid JSON") from None
    if not isinstance(raw, list):
        raise ProviderError(f"{path.name} must hold a list of providers")
    providers = []
    for i, record in enumerate(raw):
        try:
            providers.append(Provider.model_validate(record))
        except ValidationError as exc:  # its own text would quote the record, key included
            fields = sorted({".".join(str(p) for p in e["loc"]) or "record" for e in exc.errors()})
            raise ProviderError(f"{path.name}: provider {i} has an invalid {', '.join(fields)}") from None
    return providers


def save(providers: list[Provider | dict]) -> None:
    """Replace the saved providers (records, or dicts of their fields). Refuses a folder inside a modkit repository:
    the file holds keys."""
    providers = [p if isinstance(p, Provider) else _record(p) for p in providers]
    ids = [p.id for p in providers]
    if len(set(ids)) != len(ids):
        raise ProviderError("two providers have the same id")
    path = config_path().resolve()
    if any((p / "modkit.repo.toml").exists() for p in path.parents):
        raise ProviderError("the provider file holds keys and may not be inside a repository; "
                            "point MODKIT_STUDIO_HOME at a folder outside it")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump([p.model_dump() for p in providers], f, indent=2)
    os.replace(tmp, path)


def _record(fields: dict) -> Provider:
    return Provider.model_validate({k: v for k, v in fields.items() if v is not None})


def merge(saved: list[Provider], incoming: list[dict]) -> list[Provider]:
    """The records an edit without keys means: one that leaves ``api_key`` out keeps the saved key, unless its address
    or kind changed (a key never follows to another server). An empty ``api_key`` clears it."""
    old = {p.id: p for p in saved}
    out = []
    for record in incoming:
        new = _record(record)
        was = old.get(new.id)
        if record.get("api_key") is None and was and (was.kind, was.address) == (new.kind, new.address):
            new = new.model_copy(update={"api_key": was.api_key})
        out.append(new)
    return out


# ---- one normalised call ----

@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict
    error: str = ""  # why the arguments could not be read


@dataclass(frozen=True)
class ToolResult:
    id: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class Turn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop: Stop = "end"
    raw: Any = None  # the assistant message in the provider's own form, for replay


def complete(provider: Provider, system: str, messages: list[dict], tools: list[dict], *,
             client: httpx.Client | None = None) -> Turn:
    """One model turn. ``tools`` are ``{"name", "description", "schema"}`` (see ``tools.TOOLS``)."""
    if provider.kind == "anthropic":
        url, headers, body = _anthropic_request(provider, system, messages, tools)
        parse = _anthropic_turn
    else:
        url, headers, body = _openai_request(provider, system, messages, tools)
        parse = _openai_turn
    if client is None:
        with httpx.Client(timeout=TIMEOUT) as own:
            data = _post(provider, own, url, headers, body)
    else:
        data = _post(provider, client, url, headers, body)
    try:
        return parse(data)
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError(f"{provider.id} answered in a form that is not {provider.kind}'s") from None


def _post(provider: Provider, client: httpx.Client, url: str, headers: dict, body: dict) -> Any:
    for attempt in range(RETRIES + 1):
        last = attempt == RETRIES
        try:
            response = client.post(url, headers=headers, json=body)
        except httpx.ConnectError:
            if last:
                raise ProviderError(f"cannot reach {provider.id} at {provider.address}") from None
            time.sleep(2.0 ** attempt)
            continue
        except httpx.TimeoutException:
            raise ProviderError(f"{provider.id} did not answer in time") from None
        except (httpx.HTTPError, ValueError) as exc:  # ValueError: a key that cannot be a header
            raise ProviderError(f"the request to {provider.id} failed ({type(exc).__name__})") from None
        if response.status_code in RETRY_STATUS and not last:
            time.sleep(_wait(response, attempt))
            continue
        if not response.is_success:
            raise ProviderError(_error_text(provider, response), response.status_code)
        try:
            return response.json()
        except ValueError:
            raise ProviderError(f"{provider.id} did not answer with JSON; check its base_url") from None
    raise AssertionError("unreachable")


def _wait(response: httpx.Response, attempt: int) -> float:
    try:
        asked = float(response.headers.get("retry-after", ""))
    except ValueError:
        asked = 2.0 ** attempt
    return min(max(asked, 0.0), MAX_WAIT_S)


def _error_text(provider: Provider, response: httpx.Response) -> str:
    detail = ""
    try:
        error = response.json()["error"]
        detail = error["message"] if isinstance(error, dict) else error
    except (ValueError, KeyError, TypeError):
        pass
    detail = str(detail)
    if provider.key:
        detail = detail.replace(provider.key, "[key]")
    return f"{provider.id} answered {response.status_code}" + (f": {detail[:300]}" if detail else "")


def _anthropic_request(p: Provider, system: str, messages: list[dict], tools: list[dict]):
    out = []
    for m in messages:
        if m["role"] == "tool":
            out.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": r.id, "content": r.content}
                | ({"is_error": True} if r.is_error else {}) for r in m["results"]]})
        elif "turn" in m:
            out.append({"role": "assistant", "content": m["turn"].raw})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    # cache_control: each step of the tool loop resends everything before it
    body = {"model": p.model, "max_tokens": MAX_TOKENS, "system": system, "messages": out,
            "cache_control": {"type": "ephemeral"}}
    if tools:
        body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]}
                         for t in tools]
    headers = {"anthropic-version": ANTHROPIC_VERSION}
    if p.key:
        headers["x-api-key"] = p.key
    return p.address.removesuffix("/v1") + "/v1/messages", headers, body


def _anthropic_turn(data: dict) -> Turn:
    blocks = data["content"]
    calls = [ToolCall(b["id"], b["name"], b["input"]) if isinstance(b["input"], dict)
             else ToolCall(b["id"], b["name"], {}, "the arguments must be a JSON object")
             for b in blocks if b["type"] == "tool_use"]
    reason = data.get("stop_reason")
    stop: Stop = ("refusal" if reason == "refusal"
                  else "length" if reason in ("max_tokens", "model_context_window_exceeded")
                  else "tools" if calls else "end")
    return Turn("".join(b["text"] for b in blocks if b["type"] == "text"), calls, stop, blocks)


def _openai_request(p: Provider, system: str, messages: list[dict], tools: list[dict]):
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "tool":
            # the format has no error flag, so the text says it
            out += [{"role": "tool", "tool_call_id": r.id, "content": ("ERROR: " if r.is_error else "") + r.content}
                    for r in m["results"]]
        elif "turn" in m:
            out.append(m["turn"].raw)
        else:
            out.append({"role": m["role"], "content": m["content"]})
    # No output limit: OpenAI wants max_completion_tokens, DeepSeek and Ollama document max_tokens.
    body: dict = {"model": p.model, "messages": out}
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["schema"]}} for t in tools]
    headers = {"authorization": f"Bearer {p.key}"} if p.key else {}
    return p.address + "/chat/completions", headers, body


def _openai_turn(data: dict) -> Turn:
    choice = data["choices"][0]
    message = choice["message"]
    calls, raw_calls = [], []
    for i, c in enumerate(message.get("tool_calls") or []):
        c = c | {"id": c.get("id") or f"call_{i}", "type": "function"}  # some local servers leave these out
        raw_calls.append(c)
        calls.append(_openai_call(c["id"], c["function"]["name"], c["function"].get("arguments")))
    # Replay what was said and any reasoning, not the fields a server only ever sends.
    raw = {"role": "assistant", "content": message.get("content")}
    if message.get("reasoning_content") is not None:
        raw["reasoning_content"] = message["reasoning_content"]
    if raw_calls:
        raw["tool_calls"] = raw_calls
    reason, refused = choice.get("finish_reason"), message.get("refusal")
    stop: Stop = ("refusal" if refused or reason == "content_filter" else "length" if reason == "length"
                  else "tools" if calls else "end")
    return Turn(message.get("content") or refused or "", calls, stop, raw)


def _openai_call(id_: str, name: str, arguments: Any) -> ToolCall:
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError as exc:
            return ToolCall(id_, name, {}, f"the arguments are not valid JSON ({exc})")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return ToolCall(id_, name, {}, "the arguments must be a JSON object")
    return ToolCall(id_, name, arguments)
