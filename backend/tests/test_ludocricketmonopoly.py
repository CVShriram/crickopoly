"""Focused tests for Ludo Cricket Monopoly (ruleset 9)."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import persistence as db
from app.game import data52, ludocricketmonopoly as tycoon
from app.main import app
from app.tycoon_api import (TycoonRoom, _rows, clean_settings, hub, manager,
                            saved_summaries)


STATE_KEYS = {
    "ruleset", "started", "finished", "phase", "turn", "order", "turn_index",
    "current_player_id", "dice", "rolled", "extra_rolls", "board", "blocks",
    "managers", "keys", "pending", "specials", "last_event", "last_landing",
    "settings", "data_overrides", "log", "events", "winner_id", "host_id",
}

MANAGER_KEYS = {
    "id", "name", "avatar", "color", "is_bot", "fc", "runs", "wickets",
    "max_wickets", "broke", "out", "keys", "finished_keys", "extra_rolls",
}

KEY_KEYS = {"id", "owner", "kind", "name", "rating", "distance"}


def lobby(code: str, players: int = 2, settings: dict | None = None,
          bots: bool = False) -> dict:
    members = {}
    for index in range(players):
        pid = f"p{index}"
        members[pid] = {
            "id": pid, "name": f"Manager {index}", "avatar": "🏏",
            "color": "#c8a24b", "is_host": index == 0, "is_bot": bots,
            "difficulty": "medium", "ready": True,
        }
    return {
        "room_id": f"r-{code}", "code": code, "host_id": "p0",
        "created_at": 1.0, "settings": settings or {}, "members": members,
        "data_overrides": {},
    }


def force_die(monkeypatch: pytest.MonkeyPatch, value: int) -> None:
    monkeypatch.setattr(tycoon, "_die", lambda state, pid: value)


def client_without_ticks() -> TestClient:
    """A client whose bot loop is not running; bots are driven explicitly."""
    return TestClient(app)


# ---------------------------------------------------------------------------
# Engine: contract and board
# ---------------------------------------------------------------------------

def test_ruleset_constants_and_exact_state_contract():
    assert tycoon.RULES_VERSION == 9
    assert tycoon.DEFAULT_SETTINGS == {
        "max_players": 6, "start_fc": 1200, "difficulty": "medium",
    }
    assert set(tycoon.STATE_KEYS) == STATE_KEYS

    state = tycoon.new_state(lobby("SETUP", 4, {"note": "keep"}))
    assert set(state) == STATE_KEYS
    assert state["ruleset"] == 9
    assert state["started"] is True
    assert state["finished"] is False
    assert state["phase"] == "roll"
    assert state["turn"] == 1
    assert state["order"] == ["p0", "p1", "p2", "p3"]
    assert state["turn_index"] == 0
    assert state["current_player_id"] == "p0"
    assert state["dice"] is None and state["rolled"] is False
    assert state["extra_rolls"] == 0
    assert state["pending"] is None
    assert state["last_event"] is None and state["last_landing"] is None
    assert state["settings"] == {
        "max_players": 6, "start_fc": 1200, "difficulty": "medium", "note": "keep",
    }
    assert state["data_overrides"] == {}
    assert state["host_id"] == "p0" and state["winner_id"] is None
    assert state["log"] and state["events"]

    board = state["board"]
    assert set(board) == {"track", "homes", "starts", "center"}
    assert len(board["track"]) == 52
    assert [cell["pos"] for cell in board["track"]] == list(range(52))
    assert all(set(cell) == {"pos", "row", "col"} for cell in board["track"])
    assert [(cell["row"], cell["col"]) for cell in board["track"]][:3] == [
        (6, 1), (6, 2), (6, 3)]
    assert [(cell["row"], cell["col"]) for cell in board["track"]][-1] == (6, 0)
    assert board["starts"] == [0, 13, 26, 39, 6, 32]
    assert board["center"] == {"row": 7, "col": 7}
    assert set(board["homes"]) == {"0", "1", "2", "3"}
    assert [[(cell["row"], cell["col"]) for cell in board["homes"][seat]]
            for seat in ("0", "1", "2", "3")] == [
        [(6, 7), (5, 7), (4, 7), (3, 7), (2, 7), (1, 7)],
        [(7, 8), (7, 9), (7, 10), (7, 11), (7, 12), (7, 13)],
        [(8, 7), (9, 7), (10, 7), (11, 7), (12, 7), (13, 7)],
        [(7, 6), (7, 5), (7, 4), (7, 3), (7, 2), (7, 1)],
    ]

    blocks = state["blocks"]
    assert list(blocks) == [str(pos) for pos in range(52)]
    special_positions = {
        "4": "cash", "7": "runs", "17": "free_hit", "20": "shortcut",
        "30": "wicket_trap", "33": "recovery", "43": "tax", "46": "ghost",
    }
    for pos, block in blocks.items():
        assert set(block) == {
            "pos", "kind", "special", "price", "owner", "name", "icon",
        }
        assert block["pos"] == int(pos) and block["owner"] is None
        if pos in special_positions:
            assert block["kind"] == "special"
            assert block["special"] == special_positions[pos]
            assert block["price"] == 0
        else:
            expected = "bowler" if int(pos) % 2 == 0 else "batsman"
            assert block["kind"] == expected
            assert block["special"] is None
            assert block["price"] == (300 if expected == "bowler" else 120)
    assert set(state["specials"]) == {
        "cash", "runs", "free_hit", "shortcut",
        "wicket_trap", "recovery", "tax", "ghost",
    }
    assert all(set(info) == {"name", "icon", "text"} for info in state["specials"].values())

    for pid, m in state["managers"].items():
        assert set(m) == MANAGER_KEYS
        assert m == {
            "id": pid, "name": f"Manager {pid[1:]}", "avatar": "🏏",
            "color": "#c8a24b", "is_bot": False, "fc": 1200, "runs": 0,
            "wickets": 3, "max_wickets": 3, "broke": False, "out": False,
            "keys": m["keys"], "finished_keys": 0, "extra_rolls": 0,
        }
        assert len(m["keys"]) == 4
        owned = [state["keys"][key_id] for key_id in m["keys"]]
        assert sorted(key["kind"] for key in owned) == ["batsman", "batsman", "bowler", "bowler"]
        assert all(key["distance"] == -1 for key in owned)
        assert len({key["id"] for key in state["keys"].values()}) == 16
    for key in state["keys"].values():
        assert set(key) == KEY_KEYS
        assert key["name"] and 1 <= key["rating"] <= 100

    # Board copies are deep, so mutating a snapshot cannot corrupt the module.
    state["board"]["track"][0]["row"] = 99
    assert tycoon.TRACK_COORDS[0] == (6, 1)


def test_standings_sort_keys_home_then_runs_then_fc():
    state = tycoon.new_state(lobby("TABLE", 3))
    state["keys"][state["managers"]["p0"]["keys"][0]]["distance"] = 58
    state["managers"]["p0"].update(runs=100, fc=250)
    state["managers"]["p1"].update(runs=100, fc=500)
    state["managers"]["p2"].update(runs=140, fc=10)
    state["keys"][state["managers"]["p2"]["keys"][0]]["distance"] = 58
    state["managers"]["p2"]["finished_keys"] = 1

    table = tycoon.standings(state)
    assert [row["id"] for row in table] == ["p2", "p0", "p1"]
    assert [row["rank"] for row in table] == [1, 2, 3]
    assert all(set(row) == set(tycoon.STANDING_KEYS) for row in table)
    assert table[0]["keys_home"] == 1 and table[0]["fc"] == 10


# ---------------------------------------------------------------------------
# Engine: movement, charges and finishing
# ---------------------------------------------------------------------------

def test_die_six_activates_base_key_and_grants_extra_roll(monkeypatch):
    state = tycoon.new_state(lobby("GATE6"))
    force_die(monkeypatch, 6)
    assert tycoon.roll(state, "p0") == "ok"

    key_id = state["managers"]["p0"]["keys"][0]
    assert state["keys"][key_id]["distance"] == 0
    assert state["dice"] is None  # extra rolls clear the die
    assert state["rolled"] is False
    assert state["extra_rolls"] == 1
    assert state["managers"]["p0"]["extra_rolls"] == 1
    assert state["current_player_id"] == "p0"
    assert set(state["last_landing"]) == {
        "pid", "key_id", "pos", "block_kind", "special", "effect", "capture",
    }
    assert state["last_landing"]["pos"] == 0

    force_die(monkeypatch, 2)
    base_key = state["managers"]["p0"]["keys"][1]
    with pytest.raises(ValueError, match="Roll a 6 to bring a key out"):
        tycoon.roll(state, "p0", base_key)
    assert state["keys"][base_key]["distance"] == -1
    assert state["rolled"] is False


def test_non_six_with_all_keys_in_base_passes_turn(monkeypatch):
    state = tycoon.new_state(lobby("PASS"))
    force_die(monkeypatch, 2)
    assert tycoon.roll(state, "p0") == "ok"
    assert state["current_player_id"] == "p1"
    assert state["rolled"] is False
    assert "turn passes" in state["last_event"]["text"]


def test_key_on_gate_moves_on_the_next_roll(monkeypatch):
    """Distance 0 is a real square, not a falsey 'still in base' value."""
    state = tycoon.new_state(lobby("GATE0"))
    force_die(monkeypatch, 6)
    tycoon.roll(state, "p0")
    key_id = state["managers"]["p0"]["keys"][0]
    assert state["keys"][key_id]["distance"] == 0

    force_die(monkeypatch, 4)
    tycoon.roll(state, "p0", key_id)
    assert state["keys"][key_id]["distance"] == 4
    assert state["current_player_id"] == "p1"
    assert state["rolled"] is False


def test_movement_gate_bonus_home_lane_and_four_keys_home_wins(monkeypatch):
    state = tycoon.new_state(lobby("HOME"))
    key_id = state["managers"]["p0"]["keys"][0]
    state["keys"][key_id]["distance"] = 50
    force_die(monkeypatch, 5)

    tycoon.roll(state, "p0")
    assert state["keys"][key_id]["distance"] == 55
    assert state["managers"]["p0"]["fc"] == 1300
    assert state["managers"]["p0"]["runs"] == 50
    assert state["last_landing"]["block_kind"] == "home_lane"
    assert state["current_player_id"] == "p1"

    state["current_player_id"] = "p0"
    state["turn_index"] = 0
    state["rolled"] = False
    state["dice"] = None
    for other in state["managers"]["p0"]["keys"][1:]:
        state["keys"][other]["distance"] = 58
    state["managers"]["p0"]["finished_keys"] = 3
    state["keys"][key_id]["distance"] = 57
    force_die(monkeypatch, 1)

    tycoon.roll(state, "p0")
    assert state["keys"][key_id]["distance"] == 58
    assert state["managers"]["p0"]["finished_keys"] == 4
    assert state["finished"] is True
    assert state["phase"] == "over"
    assert state["winner_id"] == "p0"
    assert state["last_event"]["type"] == "finish"


def test_bowler_block_wicket_and_batsman_block_transfer(monkeypatch):
    state = tycoon.new_state(lobby("CHARGE"))
    state["blocks"]["2"]["owner"] = "p1"
    state["keys"][state["managers"]["p0"]["keys"][0]]["distance"] = 1
    force_die(monkeypatch, 1)

    tycoon.roll(state, "p0")
    assert state["managers"]["p0"]["wickets"] == 2
    assert state["managers"]["p0"]["out"] is False
    assert state["managers"]["p1"]["runs"] == 40
    assert state["managers"]["p0"]["fc"] == 1200
    assert state["last_landing"]["block_kind"] == "bowler"
    assert "wicket" in state["last_landing"]["effect"]

    state["current_player_id"] = "p0"
    state["turn_index"] = 0
    state["rolled"] = False
    state["blocks"]["3"]["owner"] = "p1"
    state["keys"][state["managers"]["p0"]["keys"][0]]["distance"] = 2
    tycoon.roll(state, "p0")
    assert state["managers"]["p0"]["fc"] == 1140
    assert state["managers"]["p1"]["fc"] == 1260
    assert state["managers"]["p1"]["runs"] == 100
    assert state["managers"]["p0"]["wickets"] == 2
    assert state["last_landing"]["effect"] == "paid 60 FC; owner +60 runs"

    state["current_player_id"] = "p0"
    state["turn_index"] = 0
    state["rolled"] = False
    state["managers"]["p0"]["fc"] = 40
    state["keys"][state["managers"]["p0"]["keys"][0]]["distance"] = 2
    tycoon.roll(state, "p0")
    assert state["managers"]["p0"]["fc"] == 0
    assert state["managers"]["p0"]["broke"] is True
    assert state["managers"]["p0"]["wickets"] == 1
    assert state["managers"]["p1"]["fc"] == 1300


def test_wicket_reaching_zero_sends_all_keys_to_base(monkeypatch):
    state = tycoon.new_state(lobby("OUT", 3))
    state["managers"]["p0"]["wickets"] = 1
    state["blocks"]["2"]["owner"] = "p1"
    state["keys"][state["managers"]["p0"]["keys"][0]]["distance"] = 1
    force_die(monkeypatch, 1)

    tycoon.roll(state, "p0")
    assert state["managers"]["p0"]["out"] is True
    assert state["managers"]["p0"]["wickets"] == 0
    assert all(key["distance"] == -1 for key in state["keys"].values()
               if key["owner"] == "p0")
    assert state["managers"]["p1"]["runs"] == 40
    assert state["finished"] is False  # two managers remain active

    state["current_player_id"] = "p0"
    state["turn_index"] = 0
    tycoon.roll(state, "p0")
    assert state["current_player_id"] == "p1"  # out turn consumed
    assert state["dice"] is None and state["rolled"] is False


def test_broke_manager_with_four_keys_home_cannot_win(monkeypatch):
    state = tycoon.new_state(lobby("BROKE"))
    manager_p0 = state["managers"]["p0"]
    for key_id in manager_p0["keys"][:3]:
        state["keys"][key_id]["distance"] = 58
    manager_p0["finished_keys"] = 3
    manager_p0["broke"] = True
    state["keys"][manager_p0["keys"][3]]["distance"] = 57
    force_die(monkeypatch, 1)

    tycoon.roll(state, "p0")
    assert manager_p0["finished_keys"] == 4
    assert state["finished"] is False
    assert state["winner_id"] is None
    assert state["phase"] == "roll"


# ---------------------------------------------------------------------------
# Engine: specials and capture
# ---------------------------------------------------------------------------

def _land_on(monkeypatch, state: dict, pos: int, steps: int) -> None:
    key = state["keys"][state["managers"]["p0"]["keys"][0]]
    key["distance"] = pos - steps
    force_die(monkeypatch, steps)
    tycoon.roll(state, "p0")


def test_special_effects_cash_wicket_trap_shortcut_and_free_hit(monkeypatch):
    cash = tycoon.new_state(lobby("CASH"))
    _land_on(monkeypatch, cash, 4, 2)
    assert cash["managers"]["p0"]["fc"] == 1350
    assert cash["last_landing"]["special"] == "cash"
    assert cash["last_landing"]["effect"] == "+150 FC"

    trap = tycoon.new_state(lobby("TRAP"))
    _land_on(monkeypatch, trap, 30, 2)
    assert trap["managers"]["p0"]["wickets"] == 2
    assert trap["last_landing"]["special"] == "wicket_trap"

    shortcut = tycoon.new_state(lobby("SHORT"))
    shortcut["blocks"]["25"]["owner"] = "p0"  # no pending decision after the hop
    _land_on(monkeypatch, shortcut, 20, 2)
    assert shortcut["keys"][shortcut["managers"]["p0"]["keys"][0]]["distance"] == 25
    assert shortcut["last_landing"]["special"] == "shortcut"
    assert "shortcut" in shortcut["last_landing"]["effect"]
    assert shortcut["pending"] is None

    free = tycoon.new_state(lobby("FREE"))
    _land_on(monkeypatch, free, 17, 2)
    assert free["last_landing"]["special"] == "free_hit"
    assert free["extra_rolls"] == 1
    assert free["rolled"] is False
    assert free["current_player_id"] == "p0"


def test_shortcut_chain_is_capped_at_two(monkeypatch):
    state = tycoon.new_state(lobby("CHAIN"))
    for pos in (25, 30):
        state["blocks"][str(pos)].update({
            "kind": "special", "special": "shortcut", "price": 0,
        })
    state["blocks"]["35"]["owner"] = "p0"
    key = state["keys"][state["managers"]["p0"]["keys"][0]]
    key["distance"] = 18
    force_die(monkeypatch, 2)

    tycoon.roll(state, "p0")
    # 20 -> 25 -> 30 are two chained shortcuts; the third hop is refused.
    assert key["distance"] == 30
    assert state["pending"] is None


def test_ludo_capture_sends_rival_key_on_same_square_to_base(monkeypatch):
    state = tycoon.new_state(lobby("CAPTURE"))
    state["keys"][state["managers"]["p0"]["keys"][0]]["distance"] = 1
    rival_key = state["managers"]["p1"]["keys"][0]
    # p1's gate is 13, so distance 41 puts it on track square 2.
    state["keys"][rival_key]["distance"] = 41
    force_die(monkeypatch, 1)

    tycoon.roll(state, "p0")
    assert state["keys"][rival_key]["distance"] == -1
    assert rival_key in state["last_landing"]["capture"]
    assert state["last_landing"]["pos"] == 2


def test_host_override_changes_key_ratings_via_recompute(monkeypatch):
    state = tycoon.new_state(lobby("OVERRIDE"))
    key_id = state["managers"]["p0"]["keys"][0]
    base_rating = state["keys"][key_id]["rating"]
    overrides = {"players": {key_id: {"overall": 99, "name": "Edited Star"}}}
    assert tycoon.new_state(lobby("OVERRIDE2"), overrides)["keys"][key_id]["rating"] == 99

    state["data_overrides"] = overrides
    tycoon.recompute_keys(state)
    assert state["keys"][key_id]["rating"] == 99
    assert state["keys"][key_id]["name"] == "Edited Star"
    assert base_rating != 99
    assert state["keys"][key_id]["owner"] == "p0"
    assert state["keys"][key_id]["distance"] == -1


# ---------------------------------------------------------------------------
# API integration
# ---------------------------------------------------------------------------

def test_rules_settings_dispatch_buy_and_snapshot_ruleset(monkeypatch):
    client = client_without_ticks()
    rules = client.get("/api/fg/gamedata").json()["rules"]
    assert rules["ruleset"] == 9
    assert rules["min_players"] == 2 and rules["max_players"] == 6
    assert rules["start_fc"] == 1200
    assert rules["prices"] == {"bowler": 300, "batsman": 120}
    assert len(rules["specials"]) == 8
    assert {item["type"] for item in rules["specials"]} == set(tycoon.SPECIALS)

    created = client.post("/api/fg/rooms", json={
        "name": "Host",
        "settings": {"max_players": 99, "start_fc": 900, "difficulty": "hard", "note": "keep"},
    }).json()
    code, host = created["code"], created["player_id"]
    assert created["state"]["settings"]["max_players"] == 6
    assert created["state"]["settings"]["start_fc"] == 900
    guest = client.post("/api/fg/rooms/join", json={"code": code, "name": "Guest"}).json()["player_id"]
    client.post(f"/api/fg/rooms/{code}/start", json={"player_id": host})
    room = manager.by_code(code)
    state = room.state

    snap = room.snapshot(host)
    assert set(snap) == STATE_KEYS | {"gamedata", "standings", "you"}
    assert snap["ruleset"] == 9 and snap["you"] == host
    assert snap["standings"] == tycoon.standings(state)
    assert snap["gamedata"]["rules"]["ruleset"] == 9
    assert len(snap["gamedata"]["players"]) == 96
    assert len(snap["board"]["track"]) == 52

    force_die(monkeypatch, 6)
    assert hub.dispatch(room, host, "roll", {}) == "ok"
    assert state["current_player_id"] == host  # extra roll after a six
    assert state["extra_rolls"] == 1

    force_die(monkeypatch, 1)
    state["keys"][state["managers"][host]["keys"][0]]["distance"] = 1
    assert hub.dispatch(room, host, "roll", {}) == "ok"
    assert state["pending"] == {
        "type": "buy", "pid": host, "pos": 2, "price": 300, "kind": "bowler",
    }
    assert state["rolled"] is True
    state["managers"][host]["fc"] = 100
    with pytest.raises(ValueError, match="Not enough FC"):
        hub.dispatch(room, host, "buy", {})
    assert state["pending"]["type"] == "buy"  # a refused buy keeps the decision open
    state["managers"][host]["fc"] = 900
    assert hub.dispatch(room, host, "buy", {}) == "ok"
    assert state["blocks"]["2"]["owner"] == host
    assert state["managers"][host]["fc"] == 900 - 300
    assert state["pending"] is None
    force_die(monkeypatch, 6)
    assert hub.dispatch(room, guest, "roll", {}) == "ok"
    assert hub.dispatch(room, host, "ping", {}) == "pong"
    with pytest.raises(ValueError, match="Unknown action"):
        hub.dispatch(room, host, "shot", {"shot": "attack"})
    with pytest.raises(HTTPException) as exc:
        manager.by_token(code, "not-a-member")
    assert exc.value.status_code == 403


def test_signature_tracks_keys_blocks_managers_and_auto_room_skips_humans(monkeypatch):
    room = TycoonRoom("sig-room", "SIG01", "p0")
    room.state = tycoon.new_state(lobby("SIG", 2))
    state = room.state

    signature = hub._signature(room)
    state["keys"][state["managers"]["p0"]["keys"][0]]["distance"] = 3
    assert hub._signature(room) != signature
    signature = hub._signature(room)
    state["blocks"]["2"]["owner"] = "p0"
    assert hub._signature(room) != signature
    signature = hub._signature(room)
    state["managers"]["p1"]["fc"] -= 5
    assert hub._signature(room) != signature
    signature = hub._signature(room)
    state["pending"] = {"type": "buy", "pid": "p0", "pos": 3,
                        "price": 120, "kind": "batsman"}
    state["rolled"] = True
    assert hub._signature(room) != signature

    before = json.loads(hub._signature(room))
    asyncio.run(hub.auto_room(room))
    assert room.state["pending"] == before[5]
    assert room.state["current_player_id"] == "p0"

    room.state["pending"] = None
    room.state["rolled"] = False
    for pid in state["order"]:
        state["managers"][pid]["is_bot"] = True
    force_die(monkeypatch, 6)
    before = hub._signature(room)
    asyncio.run(hub.auto_room(room))
    assert hub._signature(room) != before
    assert any(key["distance"] >= 0 for key in state["keys"].values()
               if key["owner"] == state["order"][0])
    assert state["current_player_id"] in state["order"]


def test_reconnect_does_not_lose_the_live_socket():
    """A late close from an old socket must not evict the reconnected one."""
    token = "reconnect-token"
    previous = hub.connections.get(token)
    old_socket = object()
    new_socket = object()
    try:
        hub.connections[token] = old_socket
        # The client reconnects: the fresh socket replaces the half-open one.
        hub.connections[token] = new_socket
        # Only now does the old socket notice it is gone.
        hub._drop(token, old_socket)
        assert hub.connections.get(token) is new_socket
        hub._drop(token, new_socket)
        assert token not in hub.connections
    finally:
        if previous is None:
            hub.connections.pop(token, None)
        else:
            hub.connections[token] = previous


def test_connect_race_keeps_the_newest_socket_registered():
    class BlockingSocket:
        def __init__(self) -> None:
            self.gate = asyncio.Event()
            self.sent: list[dict] = []

        async def accept(self) -> None:
            pass

        async def send_json(self, message: dict) -> None:
            self.sent.append(message)

        async def receive_json(self) -> dict:
            await self.gate.wait()
            raise WebSocketDisconnect()

        async def close(self, code: int = 1000) -> None:
            pass

    code = f"RACE{uuid.uuid4().hex[:4].upper()}"
    room_id = f"race-{uuid.uuid4().hex[:8]}"
    room = TycoonRoom(room_id, code, "p0")
    room.state = tycoon.new_state(lobby(code, 2))
    room.lobby["members"] = dict(room.state["managers"])
    manager.rooms[room_id] = room
    manager.codes[code] = room_id
    old = BlockingSocket()
    new = BlockingSocket()

    async def scenario() -> None:
        old_task = asyncio.create_task(hub.connect(old, code, "p0"))
        for _ in range(50):
            if hub.connections.get("p0") is old:
                break
            await asyncio.sleep(0)
        new_task = asyncio.create_task(hub.connect(new, code, "p0"))
        for _ in range(50):
            if hub.connections.get("p0") is new:
                break
            await asyncio.sleep(0)
        # The original socket finally times out *after* the reconnect.
        old.gate.set()
        await asyncio.wait_for(old_task, timeout=2)
        assert hub.connections.get("p0") is new
        assert new.sent and new.sent[0]["type"] == "update"
        new.gate.set()
        await asyncio.wait_for(new_task, timeout=2)
        assert "p0" not in hub.connections

    try:
        asyncio.run(scenario())
    finally:
        manager.rooms.pop(room_id, None)
        manager.codes.pop(code, None)
        hub.connections.pop("p0", None)


def test_broadcast_drops_only_the_socket_that_failed():
    class FakeSocket:
        def __init__(self, fail: bool = False) -> None:
            self.fail = fail
            self.sent: list[dict] = []

        async def send_json(self, message: dict) -> None:
            if self.fail:
                raise RuntimeError("socket is gone")
            self.sent.append(message)

    room = TycoonRoom("drop-room", "DROP1", "p0")
    room.state = tycoon.new_state(lobby("DROP", 2))
    good = FakeSocket()
    bad = FakeSocket(fail=True)
    hub.connections["p0"] = good
    hub.connections["p1"] = bad
    try:
        asyncio.run(hub.broadcast(room))
        assert hub.connections.get("p0") is good
        assert "p1" not in hub.connections
        assert good.sent and good.sent[0]["type"] == "update"
        assert good.sent[0]["you"] == "p0"
    finally:
        hub.connections.pop("p0", None)
        hub.connections.pop("p1", None)


def test_saved_summaries_hide_old_rulesets_and_host_overrides_are_room_local():
    stale = []
    for ruleset in (2, 6, 8):
        room_id = f"old-{ruleset}-{uuid.uuid4().hex[:6]}"
        code = f"OLD{ruleset}{uuid.uuid4().hex[:4].upper()}"
        payload = {
            "ruleset": ruleset, "room_id": room_id, "code": code,
            "host_id": "old", "created_at": 1.0,
            "state": {"ruleset": ruleset, "managers": {}},
        }
        with db._lock:
            with db._connection() as conn:
                conn.execute(db._sql("""
                    INSERT INTO franchise_rooms(room_id, code, host_id, created_at, updated_at, state_json)
                    VALUES(?,?,?,?,?,?)
                    ON CONFLICT(room_id) DO UPDATE SET state_json=excluded.state_json
                """), (room_id, code, "old", 1.0, 1.0, json.dumps(payload)))
        stale.append(room_id)
    assert all(row.get("room_id") not in stale for row in _rows())
    assert all(row["room_id"] not in stale for row in saved_summaries())

    client = client_without_ticks()
    created = client.post("/api/fg/rooms", json={"name": "Host"}).json()
    code, host = created["code"], created["player_id"]
    guest = client.post("/api/fg/rooms/join", json={"code": code, "name": "Guest"}).json()["player_id"]
    client.post(f"/api/fg/rooms/{code}/start", json={"player_id": host})
    room = manager.by_code(code)
    key_id = room.state["managers"][host]["keys"][0]

    response = client.post(f"/api/fg/rooms/{code}/data", json={
        "player_id": host,
        "overrides": {"players": {key_id: {"overall": 99, "name": "Edited Name"}}},
    })
    assert response.status_code == 200
    assert room.state["keys"][key_id]["rating"] == 99
    assert room.state["keys"][key_id]["name"] == "Edited Name"
    edited = next(p for p in response.json()["gamedata"]["players"] if p["id"] == key_id)
    assert edited["overall"] == 99 and edited["name"] == "Edited Name"
    pristine = next(p for p in client.get("/api/fg/gamedata").json()["players"]
                    if p["id"] == key_id)
    assert pristine["name"] != "Edited Name"
    assert client.post(f"/api/fg/rooms/{code}/data", json={
        "player_id": guest, "overrides": {},
    }).status_code == 403

    summary = next(row for row in saved_summaries() if row["code"] == code)
    assert summary["turn"] == room.state["turn"]
    assert summary["finished"] is False

    restarted = client.post(f"/api/fg/rooms/{code}/start", json={"player_id": host})
    assert restarted.status_code == 200
    assert manager.by_code(code).state["ruleset"] == 9


def test_clean_settings_clamps_only_published_fields():
    assert clean_settings(None) == {
        "max_players": 6, "start_fc": 1200, "difficulty": "medium",
    }
    assert clean_settings({
        "max_players": 99, "start_fc": 500, "difficulty": "hard", "note": "keep",
    }) == {
        "max_players": 6, "start_fc": 500, "difficulty": "hard", "note": "keep",
    }
    assert clean_settings({"max_players": "x"}) == {
        "max_players": 6, "start_fc": 1200, "difficulty": "medium",
    }
