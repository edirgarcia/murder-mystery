"""Tests for the Vote game."""

from fastapi.testclient import TestClient

from app.vote.game_state import store
from app.vote.scoring import item_averages, closest_matches, player_moods
from app.main import app

BASE = "/api/vt/games"


def setup_function() -> None:
    store._rooms.clear()


def _create(client: TestClient, players: int = 3) -> tuple[str, str, list[str]]:
    data = client.post(BASE, json={"host_name": "Host"}).json()
    code, host_id = data["code"], data["host_id"]
    ids = []
    for name in ["Ann", "Bob", "Cy", "Di"][:players]:
        ids.append(client.post(f"{BASE}/{code}/join", json={"player_name": name}).json()["player_id"])
    return code, host_id, ids


def test_averages_and_matches() -> None:
    ratings = {"a": {1: 10, 2: 2}, "b": {1: 9, 2: 3}, "c": {1: 1, 2: 10}}
    avgs = item_averages(ratings, 3)
    assert avgs[0]["average"] == round(20 / 3, 2)
    assert avgs[2]["average"] is None  # nobody rated item 3
    matches = closest_matches(ratings, {"a": "Ann", "b": "Bob", "c": "Cy"})
    assert matches["a"]["player_name"] == "Bob"
    assert matches["b"]["player_name"] == "Ann"
    assert matches["c"]["similarity"] < matches["a"]["similarity"]


def test_moods() -> None:
    names = {"a": "Ann", "b": "Bob", "c": "Cy", "d": "Di"}
    m = player_moods({"a": {1: 9, 2: 9}, "b": {1: 5}, "c": {1: 1, 2: 3}, "d": {}}, names)
    assert m["positive"] == {"player_names": ["Ann"], "average": 9.0}
    assert m["negative"] == {"player_names": ["Cy"], "average": 2.0}
    assert "d" not in m["averages"]
    tie = player_moods({"a": {1: 9}, "b": {1: 9}, "c": {1: 2}}, names)
    assert tie["positive"]["player_names"] == ["Ann", "Bob"]
    same = player_moods({"a": {1: 5}, "b": {1: 5}}, names)
    assert same["positive"] is None and same["negative"] is None
    assert player_moods({"a": {1: 5}}, names)["positive"] is None


def test_no_overlap_gives_no_match() -> None:
    assert closest_matches({"a": {1: 5}, "b": {2: 5}}, {"a": "A", "b": "B"})["a"] is None


def test_full_flow() -> None:
    client = TestClient(app)
    code, host, (ann, bob, cy) = _create(client)
    h = lambda pid: {"X-Player-Id": pid}

    # only 5 allowed
    assert client.post(f"{BASE}/{code}/start", json={"item_count": 10}, headers=h(host)).status_code == 422
    assert client.post(f"{BASE}/{code}/start", json={"item_count": 5}, headers=h(ann)).status_code == 403
    assert client.post(f"{BASE}/{code}/start", json={"item_count": 5}, headers=h(host)).status_code == 200

    info = client.get(f"{BASE}/{code}").json()
    assert info["item_count"] == 5 and info["current_item"] == 1

    # can only rate the current item; ratings are 1-10; host cannot rate
    assert client.post(f"{BASE}/{code}/rate", json={"item": 2, "rating": 5}, headers=h(ann)).status_code == 400
    assert client.post(f"{BASE}/{code}/rate", json={"item": 1, "rating": 11}, headers=h(ann)).status_code == 422
    assert client.post(f"{BASE}/{code}/rate", json={"item": 1, "rating": 5}, headers=h(host)).status_code == 403

    # voting is closed while the host presents the item
    assert client.post(f"{BASE}/{code}/rate", json={"item": 1, "rating": 5}, headers=h(ann)).status_code == 400
    assert client.post(f"{BASE}/{code}/open", headers=h(ann)).status_code == 403

    for item in range(1, 6):
        assert client.post(f"{BASE}/{code}/open", headers=h(host)).status_code == 200
        for pid, score in ((ann, 8), (bob, 7), (cy, 2)):
            assert client.post(f"{BASE}/{code}/rate", json={"item": item, "rating": score}, headers=h(pid)).status_code == 200
        assert client.get(f"{BASE}/{code}").json()["ratings_in"] == 3
        assert client.post(f"{BASE}/{code}/next", headers=h(host)).status_code == 200

    info = client.get(f"{BASE}/{code}").json()
    assert info["phase"] == "finished"
    res = info["results"]
    assert len(res["averages"]) == 5 and res["averages"][0]["average"] == round(17 / 3, 2)
    assert res["matches"][ann]["player_name"] == "Bob"
    assert res["moods"]["positive"]["player_names"] == ["Ann"]
    assert res["moods"]["negative"]["player_names"] == ["Cy"]
    assert client.get(f"{BASE}/{code}/me", headers=h(ann)).json()["ratings"]["1"] == 8


def test_rejoin_in_progress_game_by_name() -> None:
    client = TestClient(app)
    code, host, (ann, bob, cy) = _create(client)
    join = lambda name: client.post(f"{BASE}/{code}/join", json={"player_name": name})

    # In the lobby, a duplicate name is still rejected.
    assert join("ann").status_code == 400

    assert client.post(f"{BASE}/{code}/start", json={"item_count": 5}, headers={"X-Player-Id": host}).status_code == 200

    # After the game starts, the same name (any case) gets the same player id back.
    res = join("ann")
    assert res.status_code == 200 and res.json()["player_id"] == ann
    assert join("Bob").json()["player_id"] == bob

    # A brand-new name still cannot join mid-game; the host name is not claimable.
    assert join("Zed").status_code == 400
    assert join("Host").status_code == 400
