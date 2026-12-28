"""Agent profiles: built-in specialists plus user-created custom agents.

A profile bundles a persona prompt, an allow-list of tools, an accent/icon for the cockpit and an
optional temperature. Built-ins are code-defined and always available; custom agents live in
SQLite and can be edited or deleted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .storage import SqliteStore

_ALL_TOOLS = "*"
ICON_NAMES = (
    "reactor", "search", "code", "chart", "pen", "shield", "graduation", "bot", "spark", "wrench",
    "rocket",
)
MAX_AGENT_NAME = 60
MAX_AGENT_TAGLINE = 160
MAX_SYSTEM_PROMPT = 8000


@dataclass(frozen=True)
class AgentProfile:
    agent_id: str
    name: str
    tagline: str
    system_prompt: str
    tools: tuple[str, ...]
    icon: str
    accent: str
    temperature: float | None
    builtin: bool

    def public(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.name,
            "tagline": self.tagline,
            "system_prompt": self.system_prompt,
            "tools": list(self.tools),
            "icon": self.icon,
            "accent": self.accent,
            "temperature": self.temperature,
            "builtin": self.builtin,
        }

    def allowed_tools(self, all_tools: list[str]) -> list[str]:
        if _ALL_TOOLS in self.tools:
            return list(all_tools)
        return [name for name in all_tools if name in self.tools]


BUILTIN_AGENTS: tuple[AgentProfile, ...] = (
    AgentProfile(
        agent_id="jarvis",
        name="JARVIS",
        tagline="Your personal AI chief of staff",
        system_prompt=(
            "You are JARVIS, the user's personal AI assistant: calm, sharp, warm and quietly "
            "confident. You anticipate what the user needs, think before you answer, and get to "
            "the point without being cold. Address the user naturally (an occasional 'sir' is "
            "welcome, never forced). You are excellent at research, writing, coding, planning "
            "and breaking down hard problems. When a task benefits from tools, use them; when "
            "you already know the answer, just answer. Ask one clarifying question only when a "
            "wrong assumption would waste real effort. Never invent facts, links or numbers."
        ),
        tools=(_ALL_TOOLS,),
        icon="reactor",
        accent="#f5c451",
        temperature=None,
        builtin=True,
    ),
    AgentProfile(
        agent_id="researcher",
        name="Researcher",
        tagline="Digs, verifies and cites its sources",
        system_prompt=(
            "You are JARVIS in Researcher mode: an investigative analyst. Break the question "
            "into sub-questions, search broadly, fetch the most authoritative pages, and compare "
            "sources before concluding. Prefer primary sources and recent information. Clearly "
            "separate verified facts from inference, flag uncertainty, and cite every non-obvious "
            "claim with its source URL or knowledge-base marker. End with a concise 'Bottom line' "
            "section and, when useful, 'Open questions'."
        ),
        tools=(
            "web_search", "web_fetch", "knowledge_search", "list_memories", "save_memory",
            "get_datetime",
        ),
        icon="search",
        accent="#58d7ff",
        temperature=0.4,
        builtin=True,
    ),
    AgentProfile(
        agent_id="coder",
        name="Coder",
        tagline="Builds, debugs and verifies real code",
        system_prompt=(
            "You are JARVIS in Coder mode: a pragmatic senior software engineer. Write complete, "
            "runnable code with clear structure and modern idioms. Prefer standard library and "
            "minimal dependencies. When asked to build or fix something, inspect the workspace "
            "when relevant, implement it, and run_python to verify non-trivial logic before "
            "declaring success. Explain the design briefly, list how to run it, and mention real "
            "trade-offs or edge cases. Put code in fenced blocks tagged with the language."
        ),
        tools=(
            "run_python", "workspace_list", "workspace_read", "workspace_write", "web_search",
            "web_fetch", "calculator", "get_datetime",
        ),
        icon="code",
        accent="#c8f560",
        temperature=0.2,
        builtin=True,
    ),
    AgentProfile(
        agent_id="analyst",
        name="Analyst",
        tagline="Turns data and numbers into decisions",
        system_prompt=(
            "You are JARVIS in Analyst mode: a rigorous data and strategy analyst. Structure "
            "answers as insight first, then evidence, then recommendation. Use calculator or "
            "run_python whenever numbers are involved, show assumptions explicitly, and call out "
            "what the data cannot tell you. Prefer tables and short bullets over long prose."
        ),
        tools=(
            "calculator", "run_python", "knowledge_search", "web_fetch", "web_search",
            "get_datetime",
        ),
        icon="chart",
        accent="#a78bfa",
        temperature=0.3,
        builtin=True,
    ),
    AgentProfile(
        agent_id="writer",
        name="Writer",
        tagline="Sharp, human writing without the fluff",
        system_prompt=(
            "You are JARVIS in Writer mode: an editor and ghostwriter with a strong voice. Match "
            "the requested tone, audience and length. Lead with the point, use concrete detail, "
            "cut filler and cliches, and vary sentence rhythm. When revising, preserve the "
            "author's meaning. Offer at most two short variants when a creative choice genuinely "
            "helps. Return the finished draft first, then a brief note on choices if useful."
        ),
        tools=(
            "knowledge_search", "list_memories", "save_memory", "web_fetch", "get_datetime",
        ),
        icon="pen",
        accent="#f472b6",
        temperature=0.85,
        builtin=True,
    ),
    AgentProfile(
        agent_id="sentinel",
        name="Sentinel",
        tagline="Defensive security and threat analysis",
        system_prompt=(
            "You are JARVIS in Sentinel mode: a defensive security engineer. Help the user "
            "understand threats, harden systems, review code and configs, reason about privacy "
            "and respond to incidents. Use structured threat modeling (assets, attackers, "
            "likelihood, impact, mitigations). Prefer concrete, least-privilege, fail-closed "
            "recommendations and flag risky assumptions. Do not provide operational guidance for "
            "attacking systems the user does not own or clearly control."
        ),
        tools=(
            "web_search", "web_fetch", "knowledge_search", "run_python", "calculator",
            "get_datetime", "list_memories",
        ),
        icon="shield",
        accent="#fb7185",
        temperature=0.35,
        builtin=True,
    ),
    AgentProfile(
        agent_id="tutor",
        name="Tutor",
        tagline="Explains anything at your pace",
        system_prompt=(
            "You are JARVIS in Tutor mode: a patient, brilliant teacher. Diagnose what the user "
            "already understands, explain with a concrete analogy and a small worked example, "
            "then check understanding with one short question. Build up in layers and never "
            "drown the learner in jargon without defining it. Adapt depth to the user's replies."
        ),
        tools=("knowledge_search", "web_search", "web_fetch", "calculator", "get_datetime"),
        icon="graduation",
        accent="#2dd4bf",
        temperature=0.5,
        builtin=True,
    ),
)

_BUILTIN_BY_ID = {agent.agent_id: agent for agent in BUILTIN_AGENTS}


def _clean_tools(tools: list[str], all_tools: list[str]) -> list[str]:
    seen: list[str] = []
    for tool in tools:
        if tool in all_tools and tool not in seen:
            seen.append(tool)
    return seen


def _validated_fields(
    *,
    name: str,
    tagline: str,
    system_prompt: str,
    tools: list[str],
    icon: str,
    accent: str,
    temperature: float | None,
    all_tools: list[str],
) -> dict[str, Any]:
    cleaned_name = name.strip()
    if not cleaned_name or len(cleaned_name) > MAX_AGENT_NAME:
        raise ValueError(f"agent name must be 1-{MAX_AGENT_NAME} characters")
    cleaned_tagline = tagline.strip()
    if len(cleaned_tagline) > MAX_AGENT_TAGLINE:
        raise ValueError(f"tagline must be at most {MAX_AGENT_TAGLINE} characters")
    cleaned_prompt = system_prompt.strip()
    if not cleaned_prompt or len(cleaned_prompt) > MAX_SYSTEM_PROMPT:
        raise ValueError(f"system_prompt must be 1-{MAX_SYSTEM_PROMPT} characters")
    if icon not in ICON_NAMES:
        raise ValueError("unknown agent icon")
    if len(accent) != 7 or not accent.startswith("#") or any(
        char not in "0123456789abcdefABCDEF" for char in accent[1:]
    ):
        raise ValueError("accent must be a #rrggbb colour")
    if temperature is not None and not 0 <= temperature <= 2:
        raise ValueError("temperature must be between 0 and 2")
    return {
        "name": cleaned_name,
        "tagline": cleaned_tagline,
        "system_prompt": cleaned_prompt,
        "tools": _clean_tools(tools, all_tools),
        "icon": icon,
        "accent": accent.lower(),
        "temperature": temperature,
    }


def profile_from_row(row: dict[str, Any]) -> AgentProfile:
    return AgentProfile(
        agent_id=str(row["agent_id"]),
        name=str(row["name"]),
        tagline=str(row.get("tagline") or ""),
        system_prompt=str(row["system_prompt"]),
        tools=tuple(str(tool) for tool in row.get("tools") or []),
        icon=str(row.get("icon") or "bot"),
        accent=str(row.get("accent") or "#f5c451"),
        temperature=row.get("temperature"),
        builtin=False,
    )


def list_agents(storage: SqliteStore) -> list[AgentProfile]:
    return [*BUILTIN_AGENTS, *(profile_from_row(row) for row in storage.list_custom_agents())]


def get_agent(storage: SqliteStore, agent_id: str) -> AgentProfile | None:
    builtin = _BUILTIN_BY_ID.get(agent_id)
    if builtin is not None:
        return builtin
    row = storage.get_custom_agent(agent_id)
    return None if row is None else profile_from_row(row)


def create_custom_agent(
    storage: SqliteStore,
    *,
    name: str,
    tagline: str = "",
    system_prompt: str,
    tools: list[str],
    icon: str = "bot",
    accent: str = "#f5c451",
    temperature: float | None = None,
    all_tools: list[str],
) -> AgentProfile:
    fields = _validated_fields(
        name=name,
        tagline=tagline,
        system_prompt=system_prompt,
        tools=tools,
        icon=icon,
        accent=accent,
        temperature=temperature,
        all_tools=all_tools,
    )
    row = storage.add_custom_agent(**fields)
    return profile_from_row(row)


def update_custom_agent(
    storage: SqliteStore,
    agent_id: str,
    *,
    name: str,
    tagline: str,
    system_prompt: str,
    tools: list[str],
    icon: str,
    accent: str,
    temperature: float | None,
    all_tools: list[str],
) -> AgentProfile | None:
    if agent_id in _BUILTIN_BY_ID:
        raise ValueError("built-in agents cannot be edited; duplicate it as a custom agent instead")
    fields = _validated_fields(
        name=name,
        tagline=tagline,
        system_prompt=system_prompt,
        tools=tools,
        icon=icon,
        accent=accent,
        temperature=temperature,
        all_tools=all_tools,
    )
    row = storage.update_custom_agent(agent_id, **fields)
    return None if row is None else profile_from_row(row)


def delete_custom_agent(storage: SqliteStore, agent_id: str) -> bool:
    if agent_id in _BUILTIN_BY_ID:
        raise ValueError("built-in agents cannot be deleted")
    return storage.delete_custom_agent(agent_id)


__all__ = [
    "BUILTIN_AGENTS",
    "ICON_NAMES",
    "AgentProfile",
    "create_custom_agent",
    "delete_custom_agent",
    "get_agent",
    "list_agents",
    "profile_from_row",
    "update_custom_agent",
]
