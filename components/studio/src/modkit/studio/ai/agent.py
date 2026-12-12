"""The tool loop: the model reads, checks and ends with a reply or one proposal. Nothing here writes the document."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from . import tools
from .prompt import SYSTEM
from .providers import Provider, ToolCall, ToolResult, Turn, complete
from .tools import PROPOSE, TOOLS, Toolbox

MAX_STEPS = 12  # model turns per chat


@dataclass(frozen=True)
class ChatResult:
    reply: str
    patch: list[dict] | None = None
    summary: str = ""
    checks: list[dict] = field(default_factory=list)  # of the document with the patch; failing ones included


def chat(doc: Any, provider: Provider, messages: list[dict], toolbox: Toolbox, *, max_steps: int = MAX_STEPS,
         client: httpx.Client | None = None) -> ChatResult:
    """Answer the last of ``messages`` (``{"role", "content"}``, as the HTTP API takes them) about ``doc``.

    A proposal that does not apply, or that makes a check fail, goes back to the model once; whatever it then settles
    on is returned with its checks. Raises ``ProviderError`` when the provider fails.
    """
    convo = _history(messages)
    pending: ChatResult | None = None  # the proposal sent back for repair
    for _ in range(max_steps):
        turn = complete(provider, SYSTEM, convo, TOOLS, client=client)
        if turn.stop == "refusal":
            return _settle(turn.text or "The model declined to answer this request.", pending)
        if not turn.tool_calls:
            cut = "\n\n(The reply was cut off at the model's length limit.)" if turn.stop == "length" else ""
            return _settle((turn.text + cut).strip() or "The model gave no answer.", pending)
        proposal, results, proposed_by = _run(turn, doc, toolbox)
        if proposal is not None:
            problems = _problems(proposal, toolbox)
            if not problems or pending is not None:
                return proposal
            pending = proposal
            results = [_repair(r, problems) if r.id == proposed_by else r for r in results]
        convo += [{"role": "assistant", "turn": turn}, {"role": "tool", "results": results}]
    return _settle(f"I stopped after {max_steps} steps without finishing. Try a smaller request.", pending)


def _history(messages: list[dict]) -> list[dict]:
    out = [{"role": m["role"], "content": m["content"]} for m in messages
           if m["role"] in ("user", "assistant") and m["content"].strip()]
    while out and out[0]["role"] != "user":
        out.pop(0)
    if not out or out[-1]["role"] != "user":
        raise ValueError("the last message must be the modder's")
    return out


def _settle(reply: str, pending: ChatResult | None) -> ChatResult:
    """The end of a chat without a (new) proposal: one that was sent back and not replaced is still shown."""
    if pending is None:
        return ChatResult(reply)
    return ChatResult(reply, pending.patch, pending.summary, pending.checks)


def _run(turn: Turn, doc: Any, toolbox: Toolbox) -> tuple[ChatResult | None, list[ToolResult], str]:
    """Run every call of a turn (each must be answered): the turn's first proposal with its checks, the results, and
    the id of the call that proposed."""
    proposal, results, proposed_by = None, [], ""
    for call in turn.tool_calls:
        if turn.stop == "length":
            results.append(ToolResult(call.id, "your reply was cut off at the length limit, so this call was not run; "
                                               "send a smaller one", True))
            continue
        try:
            args = _arguments(call)
            if call.name != PROPOSE:
                results.append(ToolResult(call.id, _dump(_answer(call.name, args, doc, toolbox))))
            elif proposal is not None:
                results.append(ToolResult(call.id, "only one proposal per turn; put everything in one patch", True))
            else:
                proposal = ChatResult(turn.text or args["summary"], args["patch"], args["summary"],
                                      _checks(args["patch"], toolbox))
                proposed_by = call.id
                results.append(ToolResult(call.id, "proposed"))
        except Exception as exc:  # a tool's failure is the model's to handle, not the end of the chat
            results.append(ToolResult(call.id, _reason(exc), True))
    return proposal, results, proposed_by


def _arguments(call: ToolCall) -> dict:
    if call.error:
        raise ValueError(call.error)
    return tools.read_arguments(call.name, call.arguments)


def _answer(name: str, args: dict, doc: Any, toolbox: Toolbox) -> Any:
    if name == "get_operation":
        if isinstance(doc, dict):
            return doc
        from modkit.studio import opdoc
        return opdoc.to_json(doc)
    if name == "run_checks":
        return [tools.as_check(c) for c in toolbox.run_checks(args["patch"])]
    return getattr(toolbox, name)(**args)


def _checks(patch: list[dict], toolbox: Toolbox) -> list[dict]:
    """The checks with ``patch``; a patch that does not apply is one failing ``patch`` check."""
    try:
        return [tools.as_check(c) for c in toolbox.run_checks(patch)]
    except Exception as exc:
        return [{"id": "patch", "ok": False, "message": f"the patch cannot be applied or checked: {_reason(exc)}",
                 "where": None}]


def _problems(proposal: ChatResult, toolbox: Toolbox) -> list[dict]:
    """The failing checks the proposal answers for: not those the document fails without it (such as ``setup`` with
    no game data configured), which the model may have no way to fix."""
    failing = [c for c in proposal.checks if not c["ok"]]
    if not failing:
        return []
    before = [c for c in _checks([], toolbox) if not c["ok"]]
    return [c for c in failing if c not in before]


def _repair(result: ToolResult, problems: list[dict]) -> ToolResult:
    return ToolResult(result.id, "The modder has not seen this proposal yet: it has problems. Fix them and call "
                      "propose_change again with the whole corrected patch, against the unchanged document. "
                      "Problems: " + _dump(problems), True)


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _reason(exc: Exception) -> str:
    """An error for the model, which may run on another company's server: a file error's text holds a local path."""
    if isinstance(exc, OSError):
        return f"{type(exc).__name__}: {exc.strerror or 'failed'}"
    return str(exc) or type(exc).__name__
