"""Natural-language voice commands -> structured Command objects."""

from __future__ import annotations

import re
from dataclasses import dataclass

SUMMON_ACTIONS = frozenset({"summon", "put", "place", "create", "spawn"})
REMOVE_ACTIONS = frozenset({"remove", "delete", "dismiss"})
CLEAR_PATTERNS = (
    re.compile(r"\bclear\s+all\b"),
    re.compile(r"\bremove\s+all\b"),
)

POSITION_KEYWORDS: dict[str, str] = {
    "top-left": "top-left",
    "top left": "top-left",
    "top-right": "top-right",
    "top right": "top-right",
    "bottom-left": "bottom-left",
    "bottom left": "bottom-left",
    "bot-left": "bottom-left",
    "bot left": "bottom-left",
    "bottom-right": "bottom-right",
    "bottom right": "bottom-right",
    "bot-right": "bottom-right",
    "bot right": "bottom-right",
    "top": "top",
    "bottom": "bottom",
    "left": "left",
    "right": "right",
    "center": "center",
    "centre": "center",
    "upper": "top",
    "lower": "bottom",
    "middle": "center",
}

POSITION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"\b(?:in|at|on)\s+the\s+{re.escape(key)}\b"), value)
    for key, value in sorted(POSITION_KEYWORDS.items(), key=lambda item: -len(item[0]))
) + tuple(
    (re.compile(rf"\b{re.escape(key)}\b"), value)
    for key, value in sorted(POSITION_KEYWORDS.items(), key=lambda item: -len(item[0]))
)

SIZE_KEYWORDS: dict[str, str] = {
    "tiny": "tiny",
    "small": "small",
    "big": "large",
    "large": "large",
    "huge": "huge",
}

PERSISTENT_PATTERNS = (
    re.compile(r"\bkeep\s+it\b"),
    re.compile(r"\blet\s+it\s+stay\b"),
    re.compile(r"\bstay\b"),
)

SUMMON_PREFIX = re.compile(
    r"^(?P<action>summon|put|place|create|spawn)\s+"
    r"(?:(?:a|an)\s+)?"
    r"(?P<rest>.+)$",
    re.IGNORECASE,
)

SUMMON_FUZZY = re.compile(
    r"^(?:some\s*(?:in|on|and|un|one)?|summone?r?|someone|seven|sermon|"
    r"zoom\s*(?:in|on)|it'?s?\s+\w+ing)\s+"
    r"(?:(?:a|an|the)\s+)?"
    r"(?P<rest>.+)$",
    re.IGNORECASE,
)

IMPLICIT_SUMMON = re.compile(
    r"^(?:(?:a|an|the)\s+)?(?P<rest>\w[\w\s]*)$",
    re.IGNORECASE,
)

REMOVE_PREFIX = re.compile(
    r"^(?P<action>remove|delete|dismiss)\s+(?:(?:the)\s+)?(?P<object>.+)$",
    re.IGNORECASE,
)


@dataclass
class Command:
    action: str  # "summon", "remove", "clear"
    object_name: str | None = None
    position: str = "center"
    size_override: str | None = None  # tiny/small/medium/large/huge or None
    duration: float = 5.0
    persistent: bool = False


class CommandParser:
    """Extract structured commands from raw transcription text."""

    def parse(self, text: str) -> Command | None:
        normalized = self._normalize(text)
        if not normalized:
            return None

        for pattern in CLEAR_PATTERNS:
            if pattern.search(normalized):
                return Command(action="clear")

        remove_match = REMOVE_PREFIX.match(normalized)
        if remove_match:
            object_name = remove_match.group("object").strip()
            if not object_name:
                return None
            return Command(action="remove", object_name=object_name)

        summon_match = SUMMON_PREFIX.match(normalized)
        if not summon_match:
            summon_match = SUMMON_FUZZY.match(normalized)
        if not summon_match:
            rest = self._try_implicit_summon(normalized)
            if rest is None:
                return None
        else:
            rest = summon_match.group("rest").strip()
        if not rest:
            return None

        persistent = self._extract_persistent(rest)
        position, rest = self._extract_position(rest)
        size_override, rest = self._extract_size(rest)
        object_name = self._extract_object_name(rest)

        if not object_name:
            return None

        duration = float("inf") if persistent else 5.0
        return Command(
            action="summon",
            object_name=object_name,
            position=position,
            size_override=size_override,
            duration=duration,
            persistent=persistent,
        )

    NOISE_WORDS = frozenset({
        "it", "its", "it's", "is", "the", "a", "an", "and", "in", "on",
        "at", "to", "of", "for", "with", "this", "that", "some", "just",
        "like", "filming", "zooming", "seven", "zoom", "please", "can",
        "you", "i", "me", "my", "do", "want", "need", "get", "give",
        "hello", "hi", "hey", "ok", "okay", "um", "uh", "well",
    })

    def _try_implicit_summon(self, normalized: str) -> str | None:
        """Last-resort: if text has a position keyword, assume summon intent."""
        has_position = any(
            re.search(rf"\b{re.escape(k)}\b", normalized)
            for k in POSITION_KEYWORDS
        )
        if not has_position:
            return None
        tokens = normalized.split()
        meaningful = [t for t in tokens if t not in self.NOISE_WORDS and len(t) > 1]
        position_words = set(POSITION_KEYWORDS.keys())
        object_tokens = [t for t in meaningful if t not in position_words]
        if object_tokens:
            return " ".join(meaningful)
        return None

    @staticmethod
    def _normalize(text: str) -> str:
        cleaned = text.strip().lower()
        cleaned = cleaned.replace("-", " ")
        cleaned = re.sub(r"[^\w\s']", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    @staticmethod
    def _extract_persistent(text: str) -> bool:
        for pattern in PERSISTENT_PATTERNS:
            if pattern.search(text):
                return True
        return False

    def _extract_position(self, text: str) -> tuple[str, str]:
        remaining = text
        for pattern, position in POSITION_PATTERNS:
            match = pattern.search(remaining)
            if not match:
                continue
            remaining = remaining[: match.start()] + remaining[match.end() :]
            remaining = re.sub(r"\s+", " ", remaining).strip()
            return position, remaining
        return "center", text

    @staticmethod
    def _extract_size(text: str) -> tuple[str | None, str]:
        tokens = text.split()
        if not tokens:
            return None, text

        first = tokens[0]
        if first in SIZE_KEYWORDS:
            remaining = " ".join(tokens[1:]).strip()
            return SIZE_KEYWORDS[first], remaining
        return None, text

    @staticmethod
    def _extract_object_name(text: str) -> str | None:
        cleaned = text
        for pattern in PERSISTENT_PATTERNS:
            cleaned = pattern.sub(" ", cleaned)
        cleaned = re.sub(r"\b(?:in|at|on|the|and|a|an)\b", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned or None
