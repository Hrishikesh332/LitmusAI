import asyncio
import base64
import re
import threading
from collections.abc import AsyncIterator, Callable
from functools import cache
from pathlib import Path
from typing import Any, TypeVar

import claude_agent_sdk
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ResultMessage,
    create_sdk_mcp_server,
    query,
    tool,
)
from pydantic import BaseModel, ValidationError

from config import settings
from runs import Budget, Cancelled, Tally

Schema = TypeVar("Schema", bound=BaseModel)
ToolHandler = Callable[[dict[str, Any]], str]
Content = list[dict[str, Any]] | str

SERVER_NAME = "taste"
CANCEL_POLL_SECONDS = 0.5
WORKSPACE = settings.data_dir / "claude"
CLI_PATH = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
SIGN_IN_HINT = (
    "Claude is not signed in, or the key was rejected. In backend/.env set ANTHROPIC_API_KEY to an Anthropic API key, "
    f'or run `"{CLI_PATH}" setup-token` and set CLAUDE_CODE_OAUTH_TOKEN to the token it prints. Then restart the backend.'
)

gate = threading.Semaphore(settings.model_concurrency)


class ModelUnavailable(Exception):
    pass


class OutOfTime(ModelUnavailable):
    pass


class NotSignedIn(Exception):
    pass


@cache
def prompt(name: str) -> str:
    return (settings.prompts_dir / f"{name}.md").read_text()


def image_block(data: bytes, media_type: str = "image/png") -> dict[str, Any]:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": media_type, "data": base64.standard_b64encode(data).decode()},
    }


def text_block(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


async def user_turn(content: Content) -> AsyncIterator[dict[str, Any]]:
    yield {
        "type": "user",
        "message": {"role": "user", "content": content},
        "parent_tool_use_id": None,
        "session_id": "default",
    }


def failure(text: str) -> Exception:
    lowered = text.lower()
    if re.search(r"(rate|usage|hour|weekly)[ -]limit", lowered):
        return ModelUnavailable(f"Claude Code hit its usage limit: {text[:200]}")
    if any(sign in lowered for sign in ("authenticate", "login", "sign in", "api key")):
        return NotSignedIn(SIGN_IN_HINT)
    return ModelUnavailable(f"Claude Code failed: {text[:300]}")


class ClaudeService:
    def __init__(self, tally: Tally, budget: Budget, cancelled: threading.Event | None = None) -> None:
        self.tally = tally
        self.budget = budget
        self.cancelled = cancelled or threading.Event()

    def checkpoint(self) -> None:
        if self.cancelled.is_set():
            raise Cancelled

    def options(
        self,
        step: str,
        schema: type[BaseModel],
        system: str,
        max_turns: int,
        servers: dict[str, Any] | None = None,
        allowed: list[str] | None = None,
    ) -> ClaudeAgentOptions:
        WORKSPACE.mkdir(parents=True, exist_ok=True)
        return ClaudeAgentOptions(
            model=settings.model,
            effort=settings.effort[step],
            system_prompt=system,
            tools=[],
            allowed_tools=allowed or [],
            mcp_servers=servers or {},
            strict_mcp_config=True,
            setting_sources=[],
            permission_mode="dontAsk",
            max_turns=max_turns,
            cwd=str(WORKSPACE),
            output_format={"type": "json_schema", "schema": schema.model_json_schema()},
        )

    def run(self, step: str, schema: type[Schema], options: ClaudeAgentOptions, content: Content) -> Schema:
        async def collect() -> ResultMessage | None:
            final = None
            async for message in query(prompt=user_turn(content), options=options):
                if isinstance(message, ResultMessage):
                    final = message
            return final

        async def watch() -> ResultMessage | None:
            task = asyncio.ensure_future(collect())
            try:
                while not task.done() and not self.cancelled.is_set():
                    await asyncio.wait({task}, timeout=CANCEL_POLL_SECONDS)
                return task.result() if task.done() else None
            finally:
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        self.checkpoint()
        left = self.budget.left(step)
        if left <= 0 or not gate.acquire(timeout=left):
            raise OutOfTime(f"No time was left for the {step} step.")
        seconds = min(max(self.budget.left(step), 1), settings.model_call_timeout)
        try:
            self.checkpoint()
            result = asyncio.run(asyncio.wait_for(watch(), seconds))
        except TimeoutError as error:
            raise OutOfTime(f"The {step} step ran out of time after {seconds:.0f}s.") from error
        except Exception as error:
            raise failure(str(error)) from error
        finally:
            gate.release()
        self.checkpoint()
        self.tally.add("model_calls")
        if result is None:
            raise ModelUnavailable(f"Claude Code returned nothing for the {step} step.")
        if result.is_error or result.structured_output is None:
            raise failure(result.result or " ".join(result.errors or []) or result.subtype)
        try:
            return schema.model_validate(result.structured_output)
        except ValidationError as error:
            raise ModelUnavailable(f"Claude Code's {step} answer did not match the expected shape: {error}") from error

    def structured(self, step: str, schema: type[Schema], system: str, content: Content) -> Schema:
        return self.run(step, schema, self.options(step, schema, system, max_turns=4), content)

    def tool_loop(
        self,
        step: str,
        schema: type[Schema],
        system: str,
        content: Content,
        tools: list[dict[str, Any]],
        handlers: dict[str, ToolHandler],
        max_calls: int,
    ) -> Schema:
        lock = threading.Lock()
        used = {"calls": 0}

        def wrap(spec: dict[str, Any]) -> Any:
            handler = handlers[spec["name"]]

            @tool(spec["name"], spec["description"], spec["input_schema"])
            async def run_tool(arguments: dict[str, Any]) -> dict[str, Any]:
                with lock:
                    used["calls"] += 1
                    exhausted = used["calls"] > max_calls
                if exhausted:
                    text = "Tool budget used up. Give your final answer now with what you have."
                else:
                    try:
                        text = await asyncio.to_thread(handler, arguments)
                    except Cancelled:
                        text = "The run was cancelled."
                    except Exception as error:
                        text = f"Error: {error}"
                return {"content": [{"type": "text", "text": text or "No results."}]}

            return run_tool

        server = create_sdk_mcp_server(SERVER_NAME, tools=[wrap(spec) for spec in tools])
        allowed = [f"mcp__{SERVER_NAME}__{spec['name']}" for spec in tools]
        options = self.options(step, schema, system, max_calls + 6, {SERVER_NAME: server}, allowed)
        return self.run(step, schema, options, content)
