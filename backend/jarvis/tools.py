"""Safe local tool runtime for JARVIS.

Every tool is named, described, assigned a risk level and executed through one registry.
Low-risk read-only tools can run automatically; medium/high-risk tools wait for explicit user
approval in the cockpit. Network tools validate every URL and redirect against private address
ranges (SSRF protection); Python execution is isolated in a temporary directory with a timeout.
"""

from __future__ import annotations

import ast
import asyncio
import html
import ipaddress
import math
import operator
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, quote_plus, urljoin, urlsplit

import httpx

from .knowledge import rank_items
from .storage import SqliteStore
from .urls import validate_base_url

Risk = Literal["low", "medium", "high"]
ToolHandler = Callable[[dict[str, Any], "ToolContext"], Awaitable[str]]

MAX_FETCH_BYTES = 300_000
MAX_FETCH_CHARS = 8_000
MAX_SEARCH_BYTES = 500_000
_BLOCKED_HOST_SUFFIXES = (
    ".local",
    ".localhost",
    ".internal",
    ".lan",
    ".home.arpa",
    ".localdomain",
    ".intranet",
)
_TEXT_TYPES = frozenset(
    {
        "text/html",
        "application/xhtml+xml",
        "text/plain",
        "text/markdown",
        "application/json",
        "application/xml",
        "text/xml",
        "text/csv",
    }
)


class ToolError(RuntimeError):
    """A tool refused or failed. The message is safe to show to the user and the model."""


@dataclass
class ToolContext:
    storage: SqliteStore
    workspace: Path
    settings: Any = None
    http_transport: httpx.AsyncBaseTransport | None = None
    resolver: Callable[[str, int], Awaitable[list[str]]] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def ensure_workspace(self) -> Path:
        self.workspace.mkdir(parents=True, exist_ok=True)
        return self.workspace


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: Mapping[str, str]
    risk: Risk
    handler: ToolHandler
    icon: str = "wrench"

    def prompt_line(self) -> str:
        args = ", ".join(self.parameters) or "no arguments"
        return f"- {self.name}({args}) [{self.risk}] — {self.description}"

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": dict(self.parameters),
            "risk": self.risk,
            "icon": self.icon,
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"duplicate tool: {spec.name}")
        self._specs[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def names(self) -> list[str]:
        return list(self._specs)

    def specs(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def describe_for_prompt(self, allowed: list[str] | None = None) -> str:
        lines = [
            spec.prompt_line()
            for spec in self._specs.values()
            if allowed is None or spec.name in allowed
        ]
        return "\n".join(lines)

    async def execute(
        self, name: str, arguments: Mapping[str, Any], ctx: ToolContext
    ) -> tuple[bool, str]:
        spec = self._specs.get(name)
        if spec is None:
            return False, f"unknown tool: {name}"
        if not isinstance(arguments, Mapping):
            return False, "tool arguments must be a JSON object"
        try:
            result = await asyncio.wait_for(spec.handler(dict(arguments), ctx), timeout=30.0)
        except TimeoutError:
            return False, f"tool {name} timed out"
        except ToolError as exc:
            return False, safe_error(str(exc))
        except Exception as exc:  # noqa: BLE001 - tool bugs must not crash a conversation
            return False, f"tool {name} failed ({type(exc).__name__})"
        text = result.strip() if isinstance(result, str) else str(result)
        if not text:
            return True, "Tool completed with no output."
        return True, text[:MAX_FETCH_CHARS]


def safe_error(message: str) -> str:
    """Keep error text short and free of newlines or control characters."""
    cleaned = " ".join(part for part in message.replace("\x00", "").splitlines() if part.strip())
    return cleaned[:400]


# --------------------------------------------------------------------------- URL safety
def _parse_url(url: str) -> tuple[str, str, int]:
    raw = (url or "").strip()
    if not raw or len(raw) > 2048:
        raise ToolError("invalid URL")
    try:
        parts = urlsplit(raw)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise ToolError("invalid URL") from exc
    if parts.scheme not in {"http", "https"}:
        raise ToolError("only http:// and https:// URLs are allowed")
    if parts.username or parts.password:
        raise ToolError("URLs with embedded credentials are not allowed")
    if not parts.hostname:
        raise ToolError("invalid URL")
    host = parts.hostname.rstrip(".").lower()
    if host == "localhost" or any(host.endswith(suffix) for suffix in _BLOCKED_HOST_SUFFIXES):
        raise ToolError("blocked URL: local hostnames are not allowed")
    return raw, host, port


def _ip_is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0].strip("[]"))
    except ValueError:
        return False
    return bool(
        ip.is_global
        and not (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    )


async def ensure_public_url(url: str, ctx: ToolContext) -> str:
    """Validate scheme, host and every resolved IP; rejects private/loopback targets."""
    raw, host, port = _parse_url(url)
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        if not _ip_is_public(str(literal)):
            raise ToolError("blocked URL: local or private addresses are not allowed")
        return raw

    if ctx.resolver is not None:
        resolve = ctx.resolver
    else:

        async def resolve(name: str, service: int) -> list[str]:
            loop = asyncio.get_running_loop()
            infos = await loop.getaddrinfo(name, service, type=socket.SOCK_STREAM)
            return sorted({str(info[4][0]) for info in infos})

    try:
        addresses = await resolve(host, port)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ToolError("could not resolve host") from exc
    if not addresses:
        raise ToolError("could not resolve host")
    for address in addresses:
        if not _ip_is_public(address):
            raise ToolError("blocked URL: local or private addresses are not allowed")
    return raw


class _TextExtractor(HTMLParser):
    _SKIP = frozenset({"script", "style", "noscript", "svg", "canvas", "template", "iframe"})
    _BLOCK = frozenset(
        {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
         "header", "footer", "pre", "blockquote", "table", "ul", "ol"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.parts.append(data)

    def text(self) -> str:
        joined = "".join(self.parts)
        html_text = html.unescape(joined) if "&" in joined else joined
        lines = [" ".join(line.split()) for line in html_text.splitlines()]
        return "\n".join(line for line in lines if line).strip()

    def title(self) -> str:
        return " ".join("".join(self.title_parts).split())[:200]


def extract_html_text(raw_html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    try:
        parser.feed(raw_html)
        parser.close()
    except Exception:  # noqa: BLE001, S110 - malformed HTML should still yield what parsed
        pass
    return parser.title(), parser.text()


async def fetch_url_text(
    url: str,
    ctx: ToolContext,
    *,
    max_bytes: int = MAX_FETCH_BYTES,
    max_chars: int = MAX_FETCH_CHARS,
    timeout: float = 15.0,
    extract: bool = True,
) -> tuple[str, str, str, str]:
    """Fetch a public URL with SSRF checks and size limits.

    Returns (final_url, content_type, title, text). Redirects are re-validated at every hop.
    """
    current = (url or "").strip()
    headers = {
        "User-Agent": "JARVIS/2.0 (+local assistant; read-only fetch)",
        "Accept": "text/html,application/xhtml+xml,text/plain,text/markdown,application/json,"
        "application/xml;q=0.9,*/*;q=0.5",
    }
    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            transport=ctx.http_transport,
            headers=headers,
        ) as client:
            for hop in range(4):
                await ensure_public_url(current, ctx)
                try:
                    async with client.stream("GET", current) as response:
                        status = response.status_code
                        if status in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise ToolError("redirect without a location")
                            if hop == 3:
                                raise ToolError("too many redirects")
                            current = urljoin(current, location)
                            continue
                        if status >= 400:
                            raise ToolError(f"upstream returned HTTP {status}")
                        content_type = (
                            response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                        )
                        if content_type and content_type not in _TEXT_TYPES and not (
                            content_type.endswith(("+json", "+xml"))
                        ):
                            raise ToolError(f"unsupported content type: {content_type[:60]}")
                        collected: list[bytes] = []
                        total = 0
                        async for piece in response.aiter_bytes():
                            if total + len(piece) > max_bytes:
                                collected.append(piece[: max_bytes - total])
                                break
                            collected.append(piece)
                            total += len(piece)
                        raw = b"".join(collected)
                        charset = response.charset_encoding or "utf-8"
                        try:
                            decoded = raw.decode(charset, errors="replace")
                        except LookupError:
                            decoded = raw.decode("utf-8", errors="replace")
                        if extract and (
                            content_type in {"text/html", "application/xhtml+xml"}
                            or decoded.lstrip().lower().startswith(("<!doctype html", "<html"))
                        ):
                            title, text = extract_html_text(decoded)
                            return current, content_type or "text/html", title, text[:max_chars]
                        title = ""
                        if extract:
                            lines = [" ".join(line.split()) for line in decoded.splitlines()]
                            text = "\n".join(line for line in lines if line).strip()
                        else:
                            text = decoded
                        return current, content_type or "text/plain", title, text[:max_chars]
                except ToolError:
                    raise
                except httpx.TimeoutException as exc:
                    raise ToolError("request timed out") from exc
                except httpx.HTTPError as exc:
                    raise ToolError(f"request failed ({type(exc).__name__})") from exc
    except httpx.HTTPError as exc:  # client construction / connection errors
        raise ToolError(f"request failed ({type(exc).__name__})") from exc
    raise ToolError("too many redirects")


# --------------------------------------------------------------------------- web search
class _DuckDuckGoParser(HTMLParser):
    """Collects result__a title links and result__snippet text from DuckDuckGo HTML results."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._target: str | None = None
        self._buffer: list[str] = []
        self._current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {key: (value or "") for key, value in attrs}
        classes = set(attributes.get("class", "").split())
        if tag == "a" and "result__a" in classes:
            self._current = {"title": "", "url": _unwrap_ddg_url(attributes.get("href", "")), "snippet": ""}
            self.results.append(self._current)
            self._target = "title"
            self._buffer = []
        elif "result__snippet" in classes and self._current is not None:
            self._target = "snippet"
            self._buffer = []

    def handle_data(self, data: str) -> None:
        if self._target is not None:
            self._buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._target is None:
            return
        if self._target == "title" and tag == "a" and self._current is not None:
            self._current["title"] = " ".join("".join(self._buffer).split())
            self._target = None
        elif self._target == "snippet" and tag in {"a", "div", "span", "td"} and self._current is not None:
            self._current["snippet"] = " ".join("".join(self._buffer).split())
            self._target = None


def _unwrap_ddg_url(href: str) -> str:
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    try:
        parts = urlsplit(href)
    except ValueError:
        return ""
    if parts.hostname and parts.hostname.endswith("duckduckgo.com"):
        target = parse_qs(parts.query).get("uddg")
        if target:
            return str(target[0])
    return href if href.startswith(("http://", "https://")) else ""


def parse_duckduckgo_html(raw_html: str, limit: int) -> list[dict[str, str]]:
    parser = _DuckDuckGoParser()
    try:
        parser.feed(raw_html)
        parser.close()
    except Exception:  # noqa: BLE001, S110
        pass
    results: list[dict[str, str]] = []
    for item in parser.results:
        url = item.get("url", "")
        title = item.get("title", "")
        if not title or not url.startswith(("http://", "https://")):
            continue
        host = (urlsplit(url).hostname or "").lower()
        if host.endswith("duckduckgo.com"):
            continue
        results.append({"title": title, "url": url, "snippet": item.get("snippet", "")})
        if len(results) >= limit:
            break
    return results


async def _searxng_search(query: str, limit: int, ctx: ToolContext) -> list[dict[str, str]]:
    raw_url = getattr(ctx.settings, "searxng_url", None) if ctx.settings is not None else None
    if not raw_url:
        return []
    base = validate_base_url(str(raw_url))
    try:
        async with httpx.AsyncClient(
            timeout=15.0, transport=ctx.http_transport, follow_redirects=False
        ) as client:
            response = await client.get(
                f"{base}/search",
                params={"q": query, "format": "json", "language": "en", "safesearch": 1},
                headers={"User-Agent": "JARVIS/2.0 local assistant", "Accept": "application/json"},
            )
    except httpx.TimeoutException as exc:
        raise ToolError("SearxNG request timed out") from exc
    except httpx.HTTPError as exc:
        raise ToolError(f"SearxNG request failed ({type(exc).__name__})") from exc
    if response.status_code >= 400:
        raise ToolError(f"SearxNG returned HTTP {response.status_code}; JSON output must be enabled")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ToolError("SearxNG returned invalid JSON") from exc
    results: list[dict[str, str]] = []
    for item in (payload.get("results") or []) if isinstance(payload, dict) else []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        title = str(item.get("title") or "")
        if not title or not url.startswith(("http://", "https://")):
            continue
        results.append({"title": title, "url": url, "snippet": str(item.get("content") or "")})
        if len(results) >= limit:
            break
    return results


def _format_results(query: str, results: list[dict[str, str]]) -> str:
    if not results:
        return f"No search results found for: {query}"
    lines = [f"Search results for: {query}"]
    for index, item in enumerate(results, start=1):
        lines.append(f"{index}. {item['title']}\n   {item['url']}\n   {item['snippet'][:300]}")
    return "\n".join(lines)


async def tool_web_search(args: dict[str, Any], ctx: ToolContext) -> str:
    query = _required_string(args, "query", max_len=300)
    count = _optional_int(args, "count", default=5, minimum=1, maximum=10)
    results = await _searxng_search(query, count, ctx)
    if not results:
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
        _final_url, _ctype, _title, raw_html = await fetch_url_text(
            url,
            ctx,
            max_bytes=MAX_SEARCH_BYTES,
            max_chars=MAX_SEARCH_BYTES,
            extract=False,
        )
        results = parse_duckduckgo_html(raw_html, count)
    return _format_results(query, results)


# --------------------------------------------------------------------------- argument helpers
def _required_string(args: Mapping[str, Any], key: str, *, max_len: int = 4000) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"missing required argument: {key}")
    text = value.strip()
    if len(text) > max_len:
        raise ToolError(f"argument {key} is too long (max {max_len} characters)")
    return text


def _optional_string(
    args: Mapping[str, Any], key: str, *, default: str = "", max_len: int = 4000
) -> str:
    value = args.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ToolError(f"argument {key} must be a string")
    text = value.strip()
    if len(text) > max_len:
        raise ToolError(f"argument {key} is too long (max {max_len} characters)")
    return text


def _optional_int(
    args: Mapping[str, Any], key: str, *, default: int, minimum: int, maximum: int
) -> int:
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError(f"argument {key} must be a number")
    number = int(value)
    if number < minimum or number > maximum:
        raise ToolError(f"argument {key} must be between {minimum} and {maximum}")
    return number


# --------------------------------------------------------------------------- tool implementations
async def tool_get_datetime(args: dict[str, Any], ctx: ToolContext) -> str:
    del args, ctx
    from datetime import datetime

    local = datetime.now().astimezone()
    return (
        f"Local time: {local.strftime('%Y-%m-%d %H:%M:%S %Z (%A)')}\n"
        f"UTC time: {local.astimezone().astimezone(__import__('datetime').UTC).isoformat()}"
    )


_BIN_OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_CALC_FUNCS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "floor": math.floor,
    "ceil": math.ceil,
    "pow": pow,
}
_CALC_CONSTS: dict[str, float] = {"pi": math.pi, "e": math.e, "tau": math.tau}


def safe_calculate(expression: str) -> int | float:
    """Evaluate a small arithmetic expression with an AST whitelist (no eval)."""
    if len(expression) > 240:
        raise ToolError("expression is too long")
    source = expression.strip().replace("^", "**")
    if not source:
        raise ToolError("expression is empty")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ToolError("invalid expression") from exc
    if sum(1 for _ in ast.walk(tree)) > 160:
        raise ToolError("expression is too complex")

    def evaluate(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ToolError("only numbers are allowed")
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = evaluate(node.left)
            right = evaluate(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 512 or abs(left) > 1e100):
                raise ToolError("exponent is too large")
            return _BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](evaluate(node.operand))
        if isinstance(node, ast.Name) and node.id in _CALC_CONSTS:
            return _CALC_CONSTS[node.id]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            function = _CALC_FUNCS.get(node.func.id)
            if function is None or node.keywords:
                raise ToolError(f"unknown function: {getattr(node.func, 'id', '?')}")
            values = [evaluate(arg) for arg in node.args]
            if len(values) > 8:
                raise ToolError("too many arguments")
            return function(*values)
        raise ToolError("unsupported expression")

    try:
        result = evaluate(tree)
    except ToolError:
        raise
    except (ArithmeticError, ValueError, TypeError) as exc:
        raise ToolError(f"calculation failed ({type(exc).__name__})") from exc
    if isinstance(result, complex):
        raise ToolError("result is not a real number")
    if isinstance(result, float):
        if math.isnan(result) or math.isinf(result):
            raise ToolError("result is not finite")
        if result.is_integer() and abs(result) < 1e15:
            return int(result)
        return round(result, 10)
    return int(result)


async def tool_calculator(args: dict[str, Any], ctx: ToolContext) -> str:
    del ctx
    expression = _required_string(args, "expression", max_len=240)
    result = safe_calculate(expression)
    return f"{expression} = {result}"


async def tool_web_fetch(args: dict[str, Any], ctx: ToolContext) -> str:
    url = _required_string(args, "url", max_len=2048)
    final_url, content_type, title, text = await fetch_url_text(url, ctx)
    if not text.strip():
        return f"Fetched {final_url} ({content_type}) but no readable text was found."
    header = f"Title: {title}\n" if title else ""
    return f"URL: {final_url}\n{header}Content-Type: {content_type}\n\n{text}"


async def tool_knowledge_search(args: dict[str, Any], ctx: ToolContext) -> str:
    query = _required_string(args, "query", max_len=500)
    count = _optional_int(args, "count", default=4, minimum=1, maximum=8)
    chunks = ctx.storage.list_chunks()
    ranked = rank_items(query, chunks, limit=count, min_score=0)
    if not ranked:
        return "No matching passages in the local knowledge base."
    lines: list[str] = []
    for position, hit in enumerate(ranked, start=1):
        item = hit.item
        lines.append(
            f"[K{position}] {item.get('title', 'Untitled')} (chunk {item.get('seq', '?')}, "
            f"score {hit.score})\n{str(item.get('content', ''))[:1200]}"
        )
    return "\n\n".join(lines)


def _memory_line(item: Mapping[str, Any]) -> str:
    pinned = "pinned" if item.get("pinned") else "auto"
    return f"- [{item.get('memory_id')}] ({item.get('category', 'fact')}, {pinned}) {item.get('content')}"


async def tool_list_memories(args: dict[str, Any], ctx: ToolContext) -> str:
    query = _optional_string(args, "query", default="", max_len=400)
    count = _optional_int(args, "count", default=12, minimum=1, maximum=50)
    memories = ctx.storage.list_memories()
    selected: list[Mapping[str, Any]]
    if query:
        selected = [hit.item for hit in rank_items(query, memories, limit=count)]
    else:
        selected = list(memories[:count])
    if not selected:
        return "No memories stored yet."
    return "Memories:\n" + "\n".join(_memory_line(item) for item in selected)


async def tool_save_memory(args: dict[str, Any], ctx: ToolContext) -> str:
    content = _required_string(args, "content", max_len=1000)
    category = _optional_string(args, "category", default="fact", max_len=30).lower()
    if category not in {"fact", "preference", "note", "profile", "project"}:
        category = "fact"
    for existing in ctx.storage.list_memories(limit=5000):
        if str(existing.get("content", "")).strip().lower() == content.lower():
            return f"Already in memory: {content}"
    memory = ctx.storage.add_memory(content, category=category, source="tool")
    return f"Saved to long-term memory: {content} (id {memory['memory_id']})"


def _workspace_path(ctx: ToolContext, raw_path: str) -> Path:
    root = ctx.ensure_workspace().resolve()
    cleaned = raw_path.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned):
        raise ToolError("path must be relative to the JARVIS workspace")
    candidate = (root / cleaned).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ToolError("path escapes the JARVIS workspace") from exc
    return candidate


async def tool_workspace_list(args: dict[str, Any], ctx: ToolContext) -> str:
    del args
    root = ctx.ensure_workspace().resolve()
    files: list[str] = []
    for path in sorted(root.rglob("*")):
        if len(files) >= 200:
            files.append("... (truncated)")
            break
        if path.is_file():
            relative = path.relative_to(root).as_posix()
            files.append(f"{relative} ({path.stat().st_size} bytes)")
    return "Workspace files:\n" + "\n".join(files) if files else "The JARVIS workspace is empty."


async def tool_workspace_read(args: dict[str, Any], ctx: ToolContext) -> str:
    path = _workspace_path(ctx, _required_string(args, "path", max_len=300))
    if not path.is_file():
        raise ToolError("file not found in workspace")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ToolError("cannot read the file") from exc
    return text[:20_000] + ("\n... (truncated)" if len(text) > 20_000 else "")


async def tool_workspace_write(args: dict[str, Any], ctx: ToolContext) -> str:
    path = _workspace_path(ctx, _required_string(args, "path", max_len=300))
    content = args.get("content")
    if not isinstance(content, str):
        raise ToolError("argument content must be a string")
    if len(content) > 200_000:
        raise ToolError("content is too large (max 200,000 characters)")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise ToolError("cannot write the file") from exc
    return f"Wrote {len(content)} characters to {path.relative_to(ctx.workspace.resolve()).as_posix()}"


async def tool_run_python(args: dict[str, Any], ctx: ToolContext) -> str:
    del ctx
    if getattr(sys, "frozen", False):
        raise ToolError("Python execution is unavailable in the packaged desktop build")
    code = _required_string(args, "code", max_len=8000)
    interpreter = sys.executable
    if not interpreter:
        raise ToolError("Python interpreter is unavailable")
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "HOME", "TEMP", "TMP"}
    }
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    def run() -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory(prefix="jarvis-python-") as directory:
            script = Path(directory) / "main.py"
            script.write_text(code, encoding="utf-8")
            try:
                completed = subprocess.run(
                    [interpreter, "-I", str(script)],
                    cwd=directory,
                    check=False,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    encoding="utf-8",
                    errors="replace",
                )
                return completed.returncode, completed.stdout or "", completed.stderr or ""
            except subprocess.TimeoutExpired as exc:
                stdout = exc.stdout if isinstance(exc.stdout, str) else ""
                return 124, stdout, "execution timed out after 10 seconds"
            except OSError as exc:
                raise ToolError(f"cannot start Python ({type(exc).__name__})") from exc

    started = time.monotonic()
    code_used, stdout, stderr = await asyncio.to_thread(run)
    elapsed = time.monotonic() - started
    output = [f"exit code: {code_used} ({elapsed:.2f}s)"]
    if stdout.strip():
        output.append("stdout:\n" + stdout.strip()[:6000])
    if stderr.strip():
        output.append("stderr:\n" + stderr.strip()[:3000])
    if not stdout.strip() and not stderr.strip():
        output.append("(no output)")
    return "\n".join(output)


# --------------------------------------------------------------------------- registry
def build_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="get_datetime",
            description="Get the current local date, time and timezone.",
            parameters={},
            risk="low",
            handler=tool_get_datetime,
            icon="clock",
        )
    )
    registry.register(
        ToolSpec(
            name="calculator",
            description="Evaluate arithmetic safely, e.g. 'sqrt(2)*3 + 10' or '15% of 240 via 0.15*240'.",
            parameters={"expression": "string — arithmetic expression using + - * / ** ^ % and sqrt, sin, cos, log, abs, round, min, max, pi, e"},
            risk="low",
            handler=tool_calculator,
            icon="calculator",
        )
    )
    registry.register(
        ToolSpec(
            name="web_search",
            description="Search the web for current information. Returns titles, URLs and snippets; follow up with web_fetch to read a result.",
            parameters={
                "query": "string — search terms",
                "count": "number (optional, 1-10, default 5) — number of results",
            },
            risk="low",
            handler=tool_web_search,
            icon="search",
        )
    )
    registry.register(
        ToolSpec(
            name="web_fetch",
            description="Fetch a public http(s) web page and return readable text (private/local addresses are blocked).",
            parameters={"url": "string — public http(s) URL"},
            risk="low",
            handler=tool_web_fetch,
            icon="globe",
        )
    )
    registry.register(
        ToolSpec(
            name="knowledge_search",
            description="Search the user's uploaded local knowledge base for relevant passages with citations.",
            parameters={
                "query": "string — what to look for",
                "count": "number (optional, 1-8, default 4) — passages to return",
            },
            risk="low",
            handler=tool_knowledge_search,
            icon="book",
        )
    )
    registry.register(
        ToolSpec(
            name="list_memories",
            description="Recall things saved in long-term memory about the user, their preferences and projects.",
            parameters={
                "query": "string (optional) — relevance filter",
                "count": "number (optional, 1-50, default 12)",
            },
            risk="low",
            handler=tool_list_memories,
            icon="brain",
        )
    )
    registry.register(
        ToolSpec(
            name="save_memory",
            description="Save a durable fact about the user, their preferences or their projects to long-term memory. Only save information that will matter in future conversations.",
            parameters={
                "content": "string — concise fact to remember",
                "category": "string (optional) — fact, preference, note, profile or project",
            },
            risk="medium",
            handler=tool_save_memory,
            icon="brain",
        )
    )
    registry.register(
        ToolSpec(
            name="workspace_list",
            description="List files in the JARVIS local workspace.",
            parameters={},
            risk="low",
            handler=tool_workspace_list,
            icon="folder",
        )
    )
    registry.register(
        ToolSpec(
            name="workspace_read",
            description="Read a text file from the JARVIS local workspace.",
            parameters={"path": "string — path relative to the workspace"},
            risk="low",
            handler=tool_workspace_read,
            icon="file",
        )
    )
    registry.register(
        ToolSpec(
            name="workspace_write",
            description="Create or overwrite a text file inside the JARVIS local workspace.",
            parameters={
                "path": "string — path relative to the workspace",
                "content": "string — full file content",
            },
            risk="medium",
            handler=tool_workspace_write,
            icon="file",
        )
    )
    registry.register(
        ToolSpec(
            name="run_python",
            description="Run a short Python script in an isolated temporary directory (10 second timeout, no network sandbox). Use for calculations, data analysis or verifying code.",
            parameters={"code": "string — Python source code to execute"},
            risk="high",
            handler=tool_run_python,
            icon="terminal",
        )
    )
    return registry


__all__ = [
    "MAX_FETCH_BYTES",
    "MAX_FETCH_CHARS",
    "Risk",
    "ToolContext",
    "ToolError",
    "ToolRegistry",
    "ToolSpec",
    "build_tool_registry",
    "ensure_public_url",
    "extract_html_text",
    "fetch_url_text",
    "parse_duckduckgo_html",
    "safe_calculate",
    "safe_error",
]
