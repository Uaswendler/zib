"""What Zib remembers. Everything lives in one readable JSON file."""
import json
import os
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

MAX_FACTS = 60
MAX_GRUDGES = 8
MAX_EPISODES = 40        # dated one-liners of what happened together; the oldest fall off
MAX_ITEM_CHARS = 120
EPISODE_SEP = " — "      # separates the date from the recap inside one episode string
BOND_DAYS = (2, 7, 30)   # days-known thresholds that raise the bond to level 1, 2, then 3


@dataclass(frozen=True)
class Memory:
    facts: tuple[str, ...] = ()
    grudges: tuple[str, ...] = ()
    episodes: tuple[str, ...] = ()
    mood: float = 0.0
    visits: int = 0
    last_seen: float = 0.0
    first_seen: float = 0.0  # when they first met; 0 until the first real exchange
    days_known: int = 0      # distinct days they have actually talked — the bond grows with this
    last_day: str = ""       # the last date counted, so a new day raises days_known only once


def _key(text: str) -> str:
    return text.strip().rstrip(".!").casefold()


def _merge(existing: tuple[str, ...], new: list[str], limit: int) -> tuple[str, ...]:
    merged = {_key(item): item for item in existing}
    for item in new:
        text = " ".join(item.split())[:MAX_ITEM_CHARS]
        if text and _key(text) not in merged:
            merged = {**merged, _key(text): text}
    return tuple(merged.values())[-limit:]


def add_facts(memory: Memory, facts: list[str]) -> Memory:
    return replace(memory, facts=_merge(memory.facts, facts, MAX_FACTS))


def add_grudge(memory: Memory, grudge: str) -> Memory:
    return replace(memory, grudges=_merge(memory.grudges, [grudge], MAX_GRUDGES))


def recap(episode: str) -> str:
    """The what-happened part of an episode, without its date prefix."""
    return episode.split(EPISODE_SEP, 1)[-1]


def add_episode(memory: Memory, episode: str, when: float) -> Memory:
    """Log one dated line about what happened. Blank or just-repeated lines are ignored."""
    text = " ".join(episode.split())[:MAX_ITEM_CHARS]
    if not text:
        return memory
    if memory.episodes and _key(recap(memory.episodes[-1])) == _key(text):
        return memory
    day = time.strftime("%Y-%m-%d", time.localtime(when))
    entry = f"{day}{EPISODE_SEP}{text}"
    return replace(memory, episodes=(*memory.episodes, entry)[-MAX_EPISODES:])


def forgive(memory: Memory) -> Memory:
    return replace(memory, grudges=memory.grudges[:-1])


def remove(memory: Memory, items: set[str]) -> Memory:
    """Delete exactly these facts, grudges and episodes."""
    return replace(memory, facts=tuple(f for f in memory.facts if f not in items),
                   grudges=tuple(g for g in memory.grudges if g not in items),
                   episodes=tuple(e for e in memory.episodes if e not in items))


def visit(memory: Memory, now: float) -> Memory:
    return replace(memory, visits=memory.visits + 1, last_seen=now)


def spend_day(memory: Memory, when: float) -> Memory:
    """Count a day actually spent together. The first ever sets first_seen; a new date deepens the bond."""
    day = time.strftime("%Y-%m-%d", time.localtime(when))
    if day == memory.last_day:
        return memory
    return replace(memory, first_seen=memory.first_seen or when,
                   days_known=memory.days_known + 1, last_day=day)


def bond_level(memory: Memory) -> int:
    """0 (just met) to 3 (long attached), from the number of days actually spent together."""
    return sum(memory.days_known >= threshold for threshold in BOND_DAYS)


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("expected a list of text")
    return tuple(value)


def _parse(raw: str) -> Memory:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("expected an object")
    return Memory(
        facts=_strings(data.get("facts", [])),
        grudges=_strings(data.get("grudges", [])),
        episodes=_strings(data.get("episodes", [])),
        mood=max(-1.0, min(1.0, float(data.get("mood", 0.0)))),
        visits=int(data.get("visits", 0)),
        last_seen=float(data.get("last_seen", 0.0)),
        first_seen=float(data.get("first_seen", 0.0)),
        days_known=int(data.get("days_known", 0)),
        last_day=str(data.get("last_day", "")),
    )


def load(path: Path) -> Memory:
    """Load memory. A damaged file is set aside, never overwritten."""
    if not path.exists():
        return Memory()
    try:
        return _parse(path.read_text(encoding="utf-8"))
    except (ValueError, TypeError):
        path.replace(path.with_name(f"{path.stem}.broken-{time.time_ns()}.json"))
        return Memory()


def save(path: Path, memory: Memory) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(memory), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
