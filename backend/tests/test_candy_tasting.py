"""Tests for the Candy Tasting game."""

from fastapi.testclient import TestClient

from app.candy_tasting.game_state import store
from app.candy_tasting.scoring import candy_averages, closest_matches, player_moods
from app.main import app

BASE = "/api/ct/games"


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
    avgs = candy_averages(ratings, 3)
    assert avgs[0]["average"] == round(20 / 3, 2)
    assert avgs[2]["average"] is None  # nobody rated candy 3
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

    # only 12/15/20 allowed
    assert client.post(f"{BASE}/{code}/start", json={"candy_count": 13}, headers=h(host)).status_code == 422
    assert client.post(f"{BASE}/{code}/start", json={"candy_count": 12}, headers=h(ann)).status_code == 403
    assert client.post(f"{BASE}/{code}/start", json={"candy_count": 12}, headers=h(host)).status_code == 200

    info = client.get(f"{BASE}/{code}").json()
    assert info["candy_count"] == 12 and info["current_candy"] == 1

    # can only rate the current candy; ratings are 1-10; host cannot rate
    assert client.post(f"{BASE}/{code}/rate", json={"candy": 2, "rating": 5}, headers=h(ann)).status_code == 400
    assert client.post(f"{BASE}/{code}/rate", json={"candy": 1, "rating": 11}, headers=h(ann)).status_code == 422
    assert client.post(f"{BASE}/{code}/rate", json={"candy": 1, "rating": 5}, headers=h(host)).status_code == 403

    for candy in range(1, 13):
        for pid, score in ((ann, 8), (bob, 7), (cy, 2)):
            assert client.post(f"{BASE}/{code}/rate", json={"candy": candy, "rating": score}, headers=h(pid)).status_code == 200
        assert client.get(f"{BASE}/{code}").json()["ratings_in"] == 3
        assert client.post(f"{BASE}/{code}/next", headers=h(host)).status_code == 200

    info = client.get(f"{BASE}/{code}").json()
    assert info["phase"] == "finished"
    res = info["results"]
    assert len(res["averages"]) == 12 and res["averages"][0]["average"] == round(17 / 3, 2)
    assert res["matches"][ann]["player_name"] == "Bob"
    assert res["moods"]["positive"]["player_names"] == ["Ann"]
    assert res["moods"]["negative"]["player_names"] == ["Cy"]
    assert client.get(f"{BASE}/{code}/me", headers=h(ann)).json()["ratings"]["1"] == 8
