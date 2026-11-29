"""Pure rules engine for Ludo Cricket Monopoly (ruleset 9).

Every manager races four real-cricketer keys (two bowlers and two batsmen)
around a 15 x 15 Ludo cross. Track squares are buyable blocks or special
squares; rival landings charge wickets or FC/runs. The board, keys and all
pending decisions are plain JSON-serialisable dicts so the API can persist and
broadcast them without mutating the authoritative game.

No network, database or socket code lives here.
"""

from __future__ import annotations

import random
from copy import deepcopy
from typing import Any

from . import data52

RULES_VERSION = 9

DEFAULT_SETTINGS: dict[str, Any] = {
    "max_players": 6,
    "start_fc": 1200,
    "difficulty": "medium",
}

STARTING_FC = 1200
STARTING_WICKETS = 3
MAX_WICKETS = 3
GATE_BONUS_FC = 100
GATE_BONUS_RUNS = 50
CASH_BONUS = 150
RUN_BONUS = 50
TAX_AMOUNT = 50
BOWLER_PRICE = 300
BATSMAN_PRICE = 120
BOWLER_RUNS = 40
BATSMAN_CAP = 60
MAX_EXTRA_ROLLS = 3
MAX_SHORTCUT_CHAINS = 2

# Exact authoritative state contract. No other top-level keys are added.
STATE_KEYS = (
    "ruleset", "started", "finished", "phase", "turn", "order", "turn_index",
    "current_player_id", "dice", "rolled", "extra_rolls", "board", "blocks",
    "managers", "keys", "pending", "specials", "last_event", "last_landing",
    "settings", "data_overrides", "log", "events", "winner_id", "host_id",
)

MANAGER_KEYS = (
    "id", "name", "avatar", "color", "is_bot", "fc", "runs", "wickets",
    "max_wickets", "broke", "out", "keys", "finished_keys", "extra_rolls",
)

KEY_KEYS = ("id", "owner", "kind", "name", "rating", "distance")

STANDING_KEYS = (
    "id", "name", "avatar", "color", "keys_home", "runs", "fc", "wickets", "rank",
)

# Authoritative Ludo cross from docs/LUDO_CRICKET_RULES.md.
TRACK_COORDS: tuple[tuple[int, int], ...] = (
    (6, 1), (6, 2), (6, 3), (6, 4), (6, 5), (5, 6), (4, 6), (3, 6),
    (2, 6), (1, 6), (0, 6), (0, 7), (0, 8), (1, 8), (2, 8), (3, 8),
    (4, 8), (5, 8), (6, 9), (6, 10), (6, 11), (6, 12), (6, 13), (6, 14),
    (7, 14), (8, 14), (8, 13), (8, 12), (8, 11), (8, 10), (8, 9), (9, 8),
    (10, 8), (11, 8), (12, 8), (13, 8), (14, 8), (14, 7), (14, 6), (13, 6),
    (12, 6), (11, 6), (10, 6), (9, 6), (8, 5), (8, 4), (8, 3), (8, 2),
    (8, 1), (8, 0), (7, 0), (6, 0),
)

HOME_LANES: dict[str, tuple[tuple[int, int], ...]] = {
    "0": ((6, 7), (5, 7), (4, 7), (3, 7), (2, 7), (1, 7)),
    "1": ((7, 8), (7, 9), (7, 10), (7, 11), (7, 12), (7, 13)),
    "2": ((8, 7), (9, 7), (10, 7), (11, 7), (12, 7), (13, 7)),
    "3": ((7, 6), (7, 5), (7, 4), (7, 3), (7, 2), (7, 1)),
}

STARTS = (0, 13, 26, 39, 6, 32)
CENTER = {"row": 7, "col": 7}

SPECIAL_ORDER = (
    "cash", "runs", "free_hit", "shortcut",
    "wicket_trap", "recovery", "tax", "ghost",
)
SPECIAL_POSITIONS = dict(zip((4, 7, 17, 20, 30, 33, 43, 46), SPECIAL_ORDER))

SPECIALS: dict[str, dict[str, str]] = {
    "cash": {"name": "Cash Bonus", "icon": "💵", "text": "+150 FC from the bank."},
    "runs": {"name": "Run Bonus", "icon": "🏏", "text": "+50 runs from the bank."},
    "free_hit": {"name": "Free Hit", "icon": "🎁", "text": "Roll again."},
    "shortcut": {"name": "Shortcut", "icon": "⏩", "text": "Advance 5 more squares."},
    "wicket_trap": {"name": "Wicket Trap", "icon": "🕳️", "text": "Lose 1 wicket."},
    "recovery": {"name": "Recovery", "icon": "🩹", "text": "Gain 1 wicket, up to 3."},
    "tax": {"name": "Tax", "icon": "🧾", "text": "Pay up to 50 FC to the bank."},
    "ghost": {"name": "Ghost Key", "icon": "👻", "text": "Bring a key from your base onto its gate."},
}

BLOCK_ICONS = {"bowler": "🎯", "batsman": "🏏"}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def add_log(state: dict, text: str, kind: str = "info") -> None:
    """Append one entry to both the public log and the socket event stream."""
    entry = {
        "text": str(text),
        "kind": kind,
        "turn": int(state.get("turn", 1) or 1),
    }
    state.setdefault("log", []).append(entry)
    state.setdefault("events", []).append(deepcopy(entry))
    state["log"] = state["log"][-100:]
    state["events"] = state["events"][-50:]


def _clamp_int(value: Any, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return fallback


def _settings(raw: dict | None) -> dict[str, Any]:
    """Clamp lobby size while preserving host-edited start FC/difficulty."""
    settings = dict(DEFAULT_SETTINGS)
    settings.update(raw or {})
    settings["max_players"] = _clamp_int(
        settings.get("max_players"), 2, 6, DEFAULT_SETTINGS["max_players"])
    return settings


def _rng(state: dict, pid: str) -> random.Random:
    """Room-local, reproducible randomness from turn, seat order and player."""
    order = tuple(str(item) for item in (state.get("order") or []))
    seat = order.index(str(pid)) if str(pid) in order else -1
    seed = (
        _clamp_int(state.get("turn"), 0, 10**9, 1),
        seat,
        order,
        str(pid),
        # A refused roll (all keys still in base) leaves the turn marker in
        # place. The log length advances the seed so the next attempt is a
        # fresh die instead of trapping the manager on the same unplayable 1-5.
        len(state.get("log") or []),
    )
    return random.Random(repr(seed))


def _die(state: dict, pid: str) -> int:
    """Roll one six-sided die for the current turn."""
    return _rng(state, pid).randint(1, 6)


# Kept as a private alias so tests can pre-compute a landing square.
_roll_die = _die


def _manager(state: dict, pid: str) -> dict:
    return (state.get("managers") or {}).get(pid) or {}


def _name(manager: dict, pid: str) -> str:
    return str(manager.get("name", pid) or pid)


def _keys(state: dict, pid: str) -> list[dict]:
    manager = _manager(state, pid)
    keys = state.get("keys") or {}
    return [keys[key_id] for key_id in (manager.get("keys") or []) if key_id in keys]


def _seat(state: dict, pid: str) -> int:
    order = list(state.get("order") or [])
    return order.index(pid) if pid in order else 0


def _track_pos(state: dict, pid: str, distance: int) -> int:
    gate = STARTS[_seat(state, pid) % len(STARTS)]
    return (gate + int(distance)) % 52


def _key_pos(state: dict, key: dict) -> int | None:
    distance = _clamp_int(key.get("distance"), -1, 58, -1)
    if 0 <= distance < 52:
        return _track_pos(state, str(key.get("owner", "")), distance)
    return None


def _block_at(state: dict, pos: int) -> dict:
    return (state.get("blocks") or {}).get(str(pos)) or {}


def _home_cell(state: dict, pid: str, distance: int) -> dict:
    lane = HOME_LANES[str(_seat(state, pid) % len(HOME_LANES))]
    row, col = lane[max(0, min(5, distance - 52))]
    return {"row": row, "col": col}


def _require_started(state: dict) -> None:
    if not state.get("started"):
        raise ValueError("Ludo Cricket Monopoly has not started.")


def _require_active(state: dict) -> None:
    if state.get("finished") or state.get("phase") == "over":
        raise ValueError("Ludo Cricket Monopoly is complete.")


def _require_member(state: dict, pid: str) -> None:
    if pid not in (state.get("managers") or {}) or pid not in (state.get("order") or []):
        raise ValueError("You are not in this game.")


def _require_turn(state: dict, pid: str) -> None:
    if state.get("current_player_id") != pid:
        raise ValueError("Wait for your turn.")


def _lose_wicket(state: dict, pid: str, reason: str) -> bool:
    """Deduct one wicket; at zero the manager is out and all keys go home."""
    manager = _manager(state, pid)
    if not manager or manager.get("out"):
        return False
    manager["wickets"] = max(0, int(manager.get("wickets", 0) or 0) - 1)
    if manager["wickets"] > 0:
        return False
    manager["out"] = True
    for key in _keys(state, pid):
        key["distance"] = -1
    manager["finished_keys"] = 0
    text = f"{_name(manager, pid)} is out ({reason}) — all keys return to base."
    state["last_event"] = {"type": "out", "text": text}
    add_log(state, text, "out")
    return True


def _active_ids(state: dict) -> list[str]:
    return [
        pid for pid in (state.get("order") or [])
        if not _manager(state, pid).get("out")
        and int(_manager(state, pid).get("wickets", 0) or 0) > 0
    ]


def _keys_home(state: dict, pid: str) -> int:
    return sum(1 for key in _keys(state, pid) if int(key.get("distance", -1)) == 58)


# ---------------------------------------------------------------------------
# State construction and standings
# ---------------------------------------------------------------------------

def _build_board() -> dict:
    return {
        "track": [
            {"pos": pos, "row": row, "col": col}
            for pos, (row, col) in enumerate(TRACK_COORDS)
        ],
        "homes": {
            seat: [
                {"row": row, "col": col} for row, col in HOME_LANES[seat]
            ]
            for seat in sorted(HOME_LANES)
        },
        "starts": list(STARTS),
        "center": dict(CENTER),
    }


def _build_blocks() -> dict[str, dict]:
    blocks: dict[str, dict] = {}
    for pos in range(52):
        special = SPECIAL_POSITIONS.get(pos)
        if special:
            info = SPECIALS[special]
            blocks[str(pos)] = {
                "pos": pos,
                "kind": "special",
                "special": special,
                "price": 0,
                "owner": None,
                "name": info["name"],
                "icon": info["icon"],
            }
        else:
            kind = "bowler" if pos % 2 == 0 else "batsman"
            blocks[str(pos)] = {
                "pos": pos,
                "kind": kind,
                "special": None,
                "price": BOWLER_PRICE if kind == "bowler" else BATSMAN_PRICE,
                "owner": None,
                "name": f"{kind.title()} Block {pos}",
                "icon": BLOCK_ICONS[kind],
            }
    return blocks


def _assign_keys(order: list[str], overrides: dict | None) -> dict[str, dict]:
    """Give each seat the next two top-rated unused bowlers and batsmen."""
    players = data52.merged_players(overrides)
    keys: dict[str, dict] = {}
    used: set[str] = set()
    for role in ("bowler", "batsman"):
        pool = sorted(
            (p for p in players if p.get("role") == role and p.get("id")),
            key=lambda p: (-int(p.get("overall", 0) or 0), str(p.get("id"))),
        )
        for seat, pid in enumerate(order):
            chosen: list[dict] = []
            cursor = (seat * 2) % len(pool) if pool else 0
            for step in range(len(pool)):
                candidate = pool[(cursor + step) % len(pool)]
                if candidate["id"] not in used:
                    chosen.append(candidate)
                    if len(chosen) == 2:
                        break
            for player in chosen:
                used.add(player["id"])
                key_id = str(player["id"])
                keys[key_id] = {
                    "id": key_id,
                    "owner": pid,
                    "kind": role,
                    "name": str(player.get("name", key_id)),
                    "rating": _clamp_int(player.get("overall"), 1, 100, 50),
                    "distance": -1,
                }
    return keys


def new_state(lobby: dict, overrides: dict | None = None) -> dict:
    """Create a fresh Ludo Cricket Monopoly game from a lobby payload."""
    config = lobby or {}
    settings = _settings(config.get("settings"))
    members = list((config.get("members") or {}).values())
    order = [str(member["id"]) for member in members if member.get("id")]
    host_id = str(config.get("host_id") or (order[0] if order else ""))
    data_overrides = deepcopy(overrides if overrides is not None else config.get("data_overrides") or {})
    start_fc = max(0, _clamp_int(settings.get("start_fc"), 0, 1000000, STARTING_FC))

    keys = _assign_keys(order, data_overrides)
    managers: dict[str, dict] = {}
    for pid in order:
        member = next((m for m in members if str(m.get("id")) == pid), {})
        managers[pid] = {
            "id": pid,
            "name": member.get("name", "Manager"),
            "avatar": member.get("avatar", "🏏"),
            "color": member.get("color", "#c8a24b"),
            "is_bot": bool(member.get("is_bot")),
            "fc": start_fc,
            "runs": 0,
            "wickets": STARTING_WICKETS,
            "max_wickets": MAX_WICKETS,
            "broke": False,
            "out": False,
            "keys": [key_id for key_id, key in keys.items() if key["owner"] == pid],
            "finished_keys": 0,
            "extra_rolls": 0,
        }

    state: dict[str, Any] = {
        "ruleset": RULES_VERSION,
        "started": True,
        "finished": False,
        "phase": "roll",
        "turn": 1,
        "order": order,
        "turn_index": 0,
        "current_player_id": order[0] if order else None,
        "dice": None,
        "rolled": False,
        "extra_rolls": 0,
        "board": _build_board(),
        "blocks": _build_blocks(),
        "managers": managers,
        "keys": keys,
        "pending": None,
        "specials": deepcopy(SPECIALS),
        "last_event": None,
        "last_landing": None,
        "settings": settings,
        "data_overrides": data_overrides,
        "log": [],
        "events": [],
        "winner_id": None,
        "host_id": host_id,
    }
    add_log(state, "Ludo Cricket Monopoly begins — bring all four keys home!", "game")
    return state


def standings(state: dict) -> list[dict]:
    """League table ordered by keys home, runs and FC."""
    rows: list[dict] = []
    for pid, manager in (state.get("managers") or {}).items():
        rows.append({
            "id": pid,
            "name": manager.get("name", "Manager"),
            "avatar": manager.get("avatar", "🏏"),
            "color": manager.get("color", "#c8a24b"),
            "keys_home": _keys_home(state, pid),
            "runs": _clamp_int(manager.get("runs"), -1000000, 1000000, 0),
            "fc": _clamp_int(manager.get("fc"), -1000000, 1000000, 0),
            "wickets": _clamp_int(manager.get("wickets"), 0, 99, 0),
            "rank": 0,
        })
    rows.sort(key=lambda row: (
        -row["keys_home"], -row["runs"], -row["fc"], str(row["name"]), str(row["id"]),
    ))
    for index, row in enumerate(rows, 1):
        row["rank"] = index
    return rows


def recompute_keys(state: dict) -> None:
    """Refresh key names/ratings after the host edits real-player data.

    Ownership, role and board position are game history and stay untouched;
    only the factual cricketer name and overall rating are re-read from data52.
    """
    by_id = {
        str(player.get("id")): player
        for player in data52.merged_players(state.get("data_overrides"))
        if player.get("id")
    }
    for key in (state.get("keys") or {}).values():
        player = by_id.get(str(key.get("id")))
        if not player:
            continue
        key["name"] = str(player.get("name", key.get("id", "")))
        key["rating"] = _clamp_int(player.get("overall"), 1, 100, 50)


# ---------------------------------------------------------------------------
# Turn flow
# ---------------------------------------------------------------------------

def advance_turn(state: dict) -> dict:
    """Clear the roll and hand the marker to the next seat."""
    order = list(state.get("order") or [])
    state["dice"] = None
    state["rolled"] = False
    state["extra_rolls"] = 0
    state["pending"] = None
    if not order:
        state["turn_index"] = 0
        state["current_player_id"] = None
        state["turn"] = int(state.get("turn", 0) or 0) + 1
        return state
    state["turn_index"] = (int(state.get("turn_index", 0) or 0) + 1) % len(order)
    state["current_player_id"] = order[state["turn_index"]]
    state["turn"] = int(state.get("turn", 0) or 0) + 1
    return state


def _start_status(state: dict, pid: str) -> bool:
    """Consume the turn of an out manager. Broke managers still play."""
    manager = _manager(state, pid)
    if manager.get("out") or int(manager.get("wickets", 0) or 0) <= 0:
        manager["out"] = True
        manager["wickets"] = 0
        text = f"{_name(manager, pid)} is out and misses a turn."
        state["last_event"] = {"type": "skip", "text": text}
        add_log(state, text, "skip")
        advance_turn(state)
        return True
    return False


def _grant_extra_roll(state: dict, pid: str) -> bool:
    """Keep the same player for one more roll, up to three extra rolls."""
    if int(state.get("extra_rolls", 0) or 0) >= MAX_EXTRA_ROLLS:
        return False
    state["extra_rolls"] = int(state.get("extra_rolls", 0) or 0) + 1
    manager = _manager(state, pid)
    manager["extra_rolls"] = int(manager.get("extra_rolls", 0) or 0) + 1
    state["dice"] = None
    state["rolled"] = False
    return True


def _finish_turn(state: dict, pid: str, extra: bool) -> None:
    if state.get("finished") or state.get("phase") == "over":
        return
    if extra and _grant_extra_roll(state, pid):
        return
    advance_turn(state)


def _maybe_finish(state: dict) -> bool:
    """Finish on four keys home or when only one manager is still alive."""
    if state.get("finished"):
        return True
    winner_id: str | None = None
    reason = ""

    for pid in (state.get("order") or []):
        manager = _manager(state, pid)
        if (not manager.get("broke")
                and int(manager.get("fc", 0) or 0) >= 0
                and int(manager.get("finished_keys", 0) or 0) >= 4
                and all(int(key.get("distance", -1)) == 58 for key in _keys(state, pid))):
            winner_id = pid
            reason = "brought all four keys home"
            break

    if winner_id is None and len(_active_ids(state)) <= 1:
        table = standings(state)
        if table:
            survivor = _active_ids(state)
            if survivor and not _manager(state, survivor[0]).get("broke"):
                winner_id = survivor[0]
                reason = "is the last manager still in the game"
            else:
                winner_id = table[0]["id"]
                reason = "leads the table"

    if winner_id is None:
        return False

    manager = _manager(state, winner_id)
    text = f"{_name(manager, winner_id)} wins Ludo Cricket Monopoly — {reason}!"
    state["finished"] = True
    state["phase"] = "over"
    state["winner_id"] = winner_id
    state["pending"] = None
    state["rolled"] = False
    state["dice"] = None
    state["last_event"] = {"type": "finish", "text": text}
    add_log(state, text, "final")
    return True


# ---------------------------------------------------------------------------
# Movement and landings
# ---------------------------------------------------------------------------

def _choose_key(state: dict, pid: str, die: int, key_id: Any) -> dict:
    owned = _keys(state, pid)
    if key_id is not None:
        key = (state.get("keys") or {}).get(str(key_id))
        if not key or key.get("owner") != pid or str(key["id"]) not in (
                _manager(state, pid).get("keys") or []):
            raise ValueError("That key does not belong to you.")
        return key

    if die == 6:
        base = next((key for key in owned if int(key.get("distance", -1)) == -1), None)
        if base is not None:
            return base
    active = [
        key for key in owned
        if -1 < int(key.get("distance", -1)) < 58
    ]
    if active:
        return max(active, key=lambda key: int(key.get("distance", -1)))
    raise ValueError("No key is available to move.")


def _apply_special(
    state: dict, pid: str, key: dict, pos: int, chain: int
) -> tuple[str | None, bool, int]:
    """Apply one special square. Returns (effect, free_hit, captures)."""
    special = str(_block_at(state, pos).get("special") or SPECIAL_POSITIONS.get(pos, "cash"))
    manager = _manager(state, pid)
    name = special.replace("_", " ")
    effect = SPECIALS[special]["text"]

    if special == "cash":
        manager["fc"] = int(manager.get("fc", 0)) + CASH_BONUS
        effect = f"+{CASH_BONUS} FC"
    elif special == "runs":
        manager["runs"] = int(manager.get("runs", 0)) + RUN_BONUS
        effect = f"+{RUN_BONUS} runs"
    elif special == "free_hit":
        effect = "free hit — roll again"
    elif special == "shortcut":
        if chain >= MAX_SHORTCUT_CHAINS:
            effect = "shortcut spent — no more chained shortcuts"
        else:
            effect = "shortcut — advance 5 squares"
    elif special == "wicket_trap":
        _lose_wicket(state, pid, "wicket trap")
        effect = "lost 1 wicket"
    elif special == "recovery":
        cap = int(manager.get("max_wickets", MAX_WICKETS) or MAX_WICKETS)
        manager["wickets"] = min(cap, int(manager.get("wickets", 0) or 0) + 1)
        if manager["wickets"] > 0:
            manager["out"] = False
        effect = f"recovered to {manager['wickets']} wickets"
    elif special == "tax":
        paid = min(TAX_AMOUNT, max(0, int(manager.get("fc", 0) or 0)))
        manager["fc"] = max(0, int(manager.get("fc", 0) or 0)) - paid
        if paid < TAX_AMOUNT:
            manager["broke"] = True
        effect = f"paid {paid} FC tax"
    elif special == "ghost":
        base = next((item for item in _keys(state, pid)
                     if int(item.get("distance", -1)) == -1 and item is not key), None)
        if base is None:
            base = next((item for item in _keys(state, pid)
                         if int(item.get("distance", -1)) == -1), None)
        if base is not None:
            base["distance"] = 0
            effect = f"ghost key {base.get('name', base['id'])} entered at gate"
        else:
            effect = "ghost found no key in base"

    add_log(state, f"{_name(manager, pid)} landed on {name}: {effect}.", "event")
    return effect, special == "free_hit", 0


def _resolve_landing(
    state: dict, pid: str, key: dict, distance: int, chain: int = 0
) -> tuple[dict, bool, list[str]]:
    """Move a key to a final distance and resolve its landing square.

    Returns the landing description, whether a free hit was granted, and the
    ids of all rival keys captured during this move (including shortcuts).
    """
    old = _clamp_int(key.get("distance"), -1, 58, -1)
    key["distance"] = int(distance)
    manager = _manager(state, pid)
    if old < 52 <= distance:
        manager["fc"] = int(manager.get("fc", 0)) + GATE_BONUS_FC
        manager["runs"] = int(manager.get("runs", 0)) + GATE_BONUS_RUNS
        bonus = (f"{_name(manager, pid)} passed their gate — "
                 f"+{GATE_BONUS_FC} FC and +{GATE_BONUS_RUNS} runs.")
        state["last_event"] = {"type": "gate_bonus", "text": bonus}
        add_log(state, bonus, "bonus")
    landing: dict[str, Any] = {
        "pid": pid,
        "key_id": key["id"],
        "pos": None,
        "block_kind": "home",
        "special": None,
        "effect": None,
        "capture": [],
    }

    if distance >= 58:
        key["distance"] = 58
        manager["finished_keys"] = _keys_home(state, pid)
        landing["block_kind"] = "home"
        landing["effect"] = "key home"
        add_log(state, f"{_name(manager, pid)} brought {key.get('name', key['id'])} home.", "home")
        state["last_landing"] = landing
        return landing, False, []

    if distance >= 52:
        landing["block_kind"] = "home_lane"
        landing["effect"] = "home column"
        cell = _home_cell(state, pid, distance)
        add_log(state, f"{_name(manager, pid)} entered the home column at "
                       f"({cell['row']}, {cell['col']}).", "move")
        state["last_landing"] = landing
        return landing, False, []

    pos = _track_pos(state, pid, distance)
    block = _block_at(state, pos)
    landing["pos"] = pos
    landing["block_kind"] = str(block.get("kind", "bowler"))

    # Ludo capture: every rival key occupying this track square goes to base.
    captured: list[str] = []
    for other_key in (state.get("keys") or {}).values():
        if str(other_key.get("owner")) == pid:
            continue
        if _key_pos(state, other_key) == pos:
            other_key["distance"] = -1
            captured.append(str(other_key["id"]))
    if captured:
        names = ", ".join(str((state["keys"].get(cid) or {}).get("name", cid)) for cid in captured)
        landing["capture"] = captured
        text = (f"{_name(manager, pid)} captured {names} on square {pos} — "
                "rival keys return to base.")
        state["last_event"] = {"type": "capture", "text": text}
        add_log(state, text, "capture")

    if block.get("kind") == "special":
        special = str(block.get("special") or "")
        landing["special"] = special
        effect, free_hit, _ = _apply_special(state, pid, key, pos, chain)
        landing["effect"] = effect
        state["last_event"] = {"type": "special", "text": f"{SPECIALS[special]['name']}: {effect}"}
        state["last_landing"] = landing
        if special == "shortcut" and chain < MAX_SHORTCUT_CHAINS:
            moved, chained_free_hit, chained_captures = _resolve_landing(
                state, pid, key, min(58, int(key["distance"]) + 5), chain + 1
            )
            captured.extend(chained_captures)
            landing = moved
            landing["special"] = special
            landing["effect"] = f"shortcut → {landing.get('effect') or 'advanced'}"
            landing["capture"] = captured
            free_hit = free_hit or chained_free_hit
        return landing, free_hit, captured

    owner = block.get("owner")
    label = str(block.get("name", f"block {pos}"))
    if owner is None:
        state["pending"] = {
            "type": "buy",
            "pid": pid,
            "pos": pos,
            "price": int(block.get("price", 0) or 0),
            "kind": str(block.get("kind", "bowler")),
        }
        landing["effect"] = f"buy offered for {block.get('price', 0)} FC"
        text = f"{label} is available for {block.get('price', 0)} FC."
        state["last_event"] = {"type": "buy", "text": text}
        add_log(state, text, "offer")
        state["last_landing"] = landing
        return landing, False, captured

    if owner == pid:
        landing["effect"] = "own block"
        text = f"{_name(manager, pid)} landed on their own {label}."
        state["last_event"] = {"type": "own", "text": text}
        add_log(state, text, "info")
        state["last_landing"] = landing
        return landing, False, captured

    owner_manager = _manager(state, str(owner))
    if block.get("kind") == "bowler":
        _lose_wicket(state, pid, f"{label} owned by {_name(owner_manager, str(owner))}")
        owner_manager["runs"] = int(owner_manager.get("runs", 0)) + BOWLER_RUNS
        landing["effect"] = "lost 1 wicket; owner +40 runs"
        text = (f"{_name(manager, pid)} landed on {label}: 1 wicket to "
                f"{_name(owner_manager, str(owner))} and +{BOWLER_RUNS} runs.")
    else:
        amount = min(BATSMAN_CAP, max(0, int(manager.get("fc", 0) or 0)))
        manager["fc"] = max(0, int(manager.get("fc", 0) or 0)) - amount
        owner_manager["fc"] = int(owner_manager.get("fc", 0) or 0) + amount
        owner_manager["runs"] = int(owner_manager.get("runs", 0)) + amount
        if amount < BATSMAN_CAP:
            manager["broke"] = True
            _lose_wicket(state, pid, f"short payment at {label}")
        landing["effect"] = f"paid {amount} FC; owner +{amount} runs"
        text = (f"{_name(manager, pid)} paid {amount} FC and {amount} runs to "
                f"{_name(owner_manager, str(owner))} at {label}.")
    state["last_event"] = {"type": "charge", "text": text}
    add_log(state, text, "charge")
    state["last_landing"] = landing
    return landing, False, captured


def _enter_gate(state: dict, pid: str, key: dict) -> dict:
    """Place a base key on its gate; no further movement or charge."""
    key["distance"] = 0
    pos = _track_pos(state, pid, 0)
    manager = _manager(state, pid)
    landing = {
        "pid": pid,
        "key_id": key["id"],
        "pos": pos,
        "block_kind": "gate",
        "special": None,
        "effect": "entered the track",
        "capture": [],
    }
    text = (f"{_name(manager, pid)} brought {key.get('name', key['id'])} "
            f"onto the track at square {pos}.")
    state["last_event"] = {"type": "gate", "text": text}
    state["last_landing"] = landing
    add_log(state, text, "move")
    return landing


# ---------------------------------------------------------------------------
# Public actions
# ---------------------------------------------------------------------------

def roll(state: dict, pid: str, key_id: Any = None) -> str:
    """Roll one die, move a key and resolve the square it lands on."""
    _require_active(state)
    _require_started(state)
    _require_member(state, pid)
    _require_turn(state, pid)
    if state.get("pending"):
        raise ValueError("Resolve the pending decision first.")
    if _start_status(state, pid):
        return "ok"

    die = _die(state, pid)
    try:
        key = _choose_key(state, pid, die, key_id)
    except ValueError:
        if key_id is not None:
            raise
        # Every key is in the base and this was not a six. Pass the marker on
        # instead of repeating the same refused roll forever.
        state["dice"] = die
        state["rolled"] = True
        text = (f"{_name(_manager(state, pid), pid)} rolled {die} — "
                "a 6 is needed to bring a key out, so the turn passes.")
        state["last_event"] = {"type": "pass", "text": text}
        add_log(state, text, "pass")
        _finish_turn(state, pid, False)
        return "ok"
    old = _clamp_int(key.get("distance"), -1, 58, -1)
    if old == -1 and die != 6:
        add_log(state, f"{_name(_manager(state, pid), pid)} rolled {die} — "
                       "a 6 is needed to bring a key out.", "pass")
        raise ValueError("Roll a 6 to bring a key out.")
    if old >= 58:
        raise ValueError("That key is already home.")

    state["dice"] = die
    state["rolled"] = True
    manager = _manager(state, pid)
    text = f"{_name(manager, pid)} rolled {die}."
    state["last_event"] = {"type": "roll", "text": text}
    add_log(state, text, "roll")

    free_hit = False
    if old == -1:
        _enter_gate(state, pid, key)
    else:
        new = min(58, old + die)
        _, free_hit, _ = _resolve_landing(state, pid, key, new)

    if _maybe_finish(state):
        return "ok"
    if not state.get("pending"):
        _finish_turn(state, pid, die == 6 or free_hit)
    return "ok"


def _resolve_purchase(state: dict, pid: str, buy_it: bool) -> str:
    _require_active(state)
    _require_started(state)
    _require_member(state, pid)
    _require_turn(state, pid)
    pending = state.get("pending") or {}
    if pending.get("type") != "buy" or pending.get("pid") != pid:
        raise ValueError("No block purchase is pending.")

    pos = int(pending.get("pos", -1))
    block = _block_at(state, pos)
    if not block or block.get("owner") is not None:
        raise ValueError("That block is no longer available.")
    manager = _manager(state, pid)
    price = int(pending.get("price", block.get("price", 0)) or 0)
    if buy_it and int(manager.get("fc", 0) or 0) < price:
        raise ValueError("Not enough FC to buy that block.")
    state["pending"] = None

    if buy_it:
        manager["fc"] = max(0, int(manager.get("fc", 0)) - price)
        block["owner"] = pid
        text = f"{_name(manager, pid)} bought {block.get('name', f'block {pos}')} for {price} FC."
        state["last_event"] = {"type": "buy", "text": text}
        add_log(state, text, "buy")
    else:
        text = f"{_name(manager, pid)} declined {block.get('name', f'block {pos}')}."
        state["last_event"] = {"type": "decline", "text": text}
        add_log(state, text, "pass")

    if _maybe_finish(state):
        return "ok"
    # A pending decision can only arise on a normal block, so a free hit can
    # never be pending here; a six is the only possible extra roll.
    _finish_turn(state, pid, state.get("dice") == 6)
    return "ok"


def buy(state: dict, pid: str) -> str:
    """Buy the block currently on offer."""
    return _resolve_purchase(state, pid, True)


def decline(state: dict, pid: str) -> str:
    """Pass on the block currently on offer."""
    return _resolve_purchase(state, pid, False)


def bot_action(state: dict, pid: str) -> None:
    """Take one deterministic decision for an automated manager."""
    manager = _manager(state, pid)
    if not manager or not manager.get("is_bot"):
        return
    if state.get("finished") or state.get("phase") == "over":
        return

    pending = state.get("pending") or {}
    if pending:
        if pending.get("pid") != pid:
            return
        price = int(pending.get("price", 0) or 0)
        kind = str(pending.get("kind", "bowler"))
        should_buy = int(manager.get("fc", 0) or 0) >= price and (
            kind == "batsman" or price <= BOWLER_PRICE)
        if should_buy:
            buy(state, pid)
        else:
            decline(state, pid)
        return

    if state.get("current_player_id") != pid or state.get("rolled"):
        return
    roll(state, pid)
