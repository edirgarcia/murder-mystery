"""Tests for Mario Kart Awards."""

from fastapi.testclient import TestClient

from app.awards.game_state import store
from app.awards.scoring import build_results
from app.main import app

BASE = "/api/aw/games"


def setup_function() -> None:
    store._rooms.clear()


def _create(client: TestClient, numbers: list[int]) -> tuple[str, str, dict[int, str]]:
    data = client.post(BASE, json={"host_name": "Host"}).json()
    code, host_id = data["code"], data["host_id"]
    ids = {
        n: client.post(f"{BASE}/{code}/join", json={"player_name": f"Player {n}"}).json()["player_id"]
        for n in numbers
    }
    return code, host_id, ids


def test_results_ties_and_blanks() -> None:
    res = build_results({"a": {"stylish": 3, "chaos": 2}, "b": {"stylish": 3}, "c": {"stylish": 5, "chaos": 5}})
    by_id = {r["id"]: r for r in res}
    assert by_id["stylish"]["winners"] == [3] and by_id["stylish"]["votes"] == 2
    assert by_id["chaos"]["winners"] == [2, 5]
    assert by_id["crashout"]["winners"] == [] and by_id["crashout"]["tally"] == []


def test_duplicate_number_rejected_and_info_hides_names() -> None:
    client = TestClient(app)
    code, _, _ = _create(client, [1, 4])
    assert client.post(f"{BASE}/{code}/join", json={"player_name": "Player 4"}).status_code == 400
    info = client.get(f"{BASE}/{code}").json()
    assert [p["number"] for p in info["players"]] == [1, 4]
    assert all("name" not in p for p in info["players"])


def test_full_flow() -> None:
    client = TestClient(app)
    code, host, ids = _create(client, [1, 2, 3])
    assert client.post(f"{BASE}/{code}/start", headers={"X-Player-Id": ids[1]}).status_code == 403
    assert client.post(f"{BASE}/{code}/start", headers={"X-Player-Id": host}).status_code == 200

    h = {"X-Player-Id": ids[1]}
    # can't vote for yourself, unknown players or unknown awards
    assert client.post(f"{BASE}/{code}/ballot", headers=h, json={"votes": {"chaos": 1}}).status_code == 400
    assert client.post(f"{BASE}/{code}/ballot", headers=h, json={"votes": {"chaos": 9}}).status_code == 400
    assert client.post(f"{BASE}/{code}/ballot", headers=h, json={"votes": {"nope": 2}}).status_code == 400

    assert client.post(f"{BASE}/{code}/ballot", headers=h, json={"votes": {"chaos": 2, "stylish": None}}).status_code == 200
    # resubmitting replaces the ballot
    client.post(f"{BASE}/{code}/ballot", headers=h, json={"votes": {"chaos": 3}})
    client.post(f"{BASE}/{code}/ballot", headers={"X-Player-Id": ids[2]}, json={"votes": {"chaos": 3}})
    me = client.get(f"{BASE}/{code}/me", headers=h).json()
    assert me == {"submitted": True, "votes": {"chaos": 3}}
    assert client.get(f"{BASE}/{code}").json()["ballots_in"] == 2

    assert client.post(f"{BASE}/{code}/finish", headers=h).status_code == 403
    assert client.post(f"{BASE}/{code}/finish", headers={"X-Player-Id": host}).status_code == 200
    # nothing is revealed (or leaked) until the host reveals awards one by one
    info = client.get(f"{BASE}/{code}").json()
    assert info["results"] == [] and info["revealed"] == 0 and info["total_awards"] == 5
    assert client.post(f"{BASE}/{code}/reveal", headers=h).status_code == 403
    for i in range(5):
        assert client.post(f"{BASE}/{code}/reveal", headers={"X-Player-Id": host}).status_code == 200
        assert len(client.get(f"{BASE}/{code}").json()["results"]) == i + 1
    assert client.post(f"{BASE}/{code}/reveal", headers={"X-Player-Id": host}).status_code == 400
    chaos = next(r for r in client.get(f"{BASE}/{code}").json()["results"] if r["id"] == "chaos")
    assert chaos["winners"] == [3] and chaos["votes"] == 2
    assert client.post(f"{BASE}/{code}/ballot", headers=h, json={"votes": {}}).status_code == 400
