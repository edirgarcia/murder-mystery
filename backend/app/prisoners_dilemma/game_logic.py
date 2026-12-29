"""Prisoner's Dilemma rules: team assignment, round and accusation resolution."""

from __future__ import annotations

import random
from collections import Counter

from ..shared.game_state import Player
from .config import SPY_SABOTAGE_CHARGES
from .game_state import PDPlayer, PDRoom
from .models import Decision, TeamColor


def assign_teams_and_spies(players: list[Player]) -> dict[str, PDPlayer]:
    shuffled = players[:]
    random.shuffle(shuffled)

    assignments: dict[str, PDPlayer] = {}
    team_members: dict[TeamColor, list[Player]] = {
        TeamColor.RED: [],
        TeamColor.BLUE: [],
    }

    for index, player in enumerate(shuffled):
        team = TeamColor.RED if index % 2 == 0 else TeamColor.BLUE
        team_members[team].append(player)
        assignments[player.id] = PDPlayer(id=player.id, name=player.name, team=team)

    for team, members in team_members.items():
        spy = random.choice(members)
        assignments[spy.id].is_spy = True
        assignments[spy.id].sabotage_charges = SPY_SABOTAGE_CHARGES

    return assignments


def player_ids_for_team(game_players: dict[str, PDPlayer], team: TeamColor) -> list[str]:
    return [pid for pid, player in game_players.items() if player.team == team]


def majority_choice(choices: list[Decision]) -> tuple[Decision, dict[Decision, int]]:
    counts = Counter(choices)
    trust_count = counts.get(Decision.TRUST, 0)
    betray_count = counts.get(Decision.BETRAY, 0)
    if trust_count > betray_count:
        return Decision.TRUST, {
            Decision.TRUST: trust_count,
            Decision.BETRAY: betray_count,
        }
    return Decision.BETRAY, {
        Decision.TRUST: trust_count,
        Decision.BETRAY: betray_count,
    }


def score_choices(
    red_choice: Decision,
    blue_choice: Decision,
    multiplier: int = 1,
) -> dict[TeamColor, int]:
    if red_choice == Decision.TRUST and blue_choice == Decision.TRUST:
        return {
            TeamColor.RED: 3 * multiplier,
            TeamColor.BLUE: 3 * multiplier,
        }
    if red_choice == Decision.TRUST and blue_choice == Decision.BETRAY:
        return {
            TeamColor.RED: -6 * multiplier,
            TeamColor.BLUE: 6 * multiplier,
        }
    if red_choice == Decision.BETRAY and blue_choice == Decision.TRUST:
        return {
            TeamColor.RED: 6 * multiplier,
            TeamColor.BLUE: -6 * multiplier,
        }
    return {
        TeamColor.RED: -3 * multiplier,
        TeamColor.BLUE: -3 * multiplier,
    }


def resolve_team_accusation(
    team_player_ids: list[str],
    accusations: dict[str, str | None],
    active_spy_id: str | None,
) -> dict:
    accusers = [target_id for target_id in accusations.values() if target_id]
    majority_threshold = len(team_player_ids) / 2

    if len(accusers) <= majority_threshold:
        return {
            "accusation_triggered": False,
            "accused_player_id": None,
            "correct": None,
            "score_delta": 0,
            "spy_neutralized": False,
        }

    counts = Counter(accusers)
    top_count = max(counts.values())
    top_targets = [target_id for target_id, count in counts.items() if count == top_count]
    if len(top_targets) != 1:
        return {
            "accusation_triggered": False,
            "accused_player_id": None,
            "correct": None,
            "score_delta": 0,
            "spy_neutralized": False,
        }

    accused_player_id = top_targets[0]
    correct = active_spy_id is not None and accused_player_id == active_spy_id
    return {
        "accusation_triggered": True,
        "accused_player_id": accused_player_id,
        "correct": correct,
        "score_delta": 0 if correct else -1,
        "spy_neutralized": correct,
    }


def winner_for_scores(team_scores: dict[TeamColor, int]) -> str:
    red_score = team_scores.get(TeamColor.RED, 0)
    blue_score = team_scores.get(TeamColor.BLUE, 0)
    if red_score <= 0 and blue_score <= 0:
        return "nobody"
    if red_score > blue_score:
        return TeamColor.RED.value
    if blue_score > red_score:
        return TeamColor.BLUE.value
    return "draw"


def public_players(room: PDRoom) -> list[dict]:
    public_players = []
    for player in room.players:
        game_player = room.game_players.get(player.id)
        public_players.append(
            {
                "id": player.id,
                "name": player.name,
                "team": game_player.team.value if game_player else None,
                "spy_exposed": game_player.spy_exposed if game_player else False,
            }
        )
    return public_players


def _active_spy_id(room: PDRoom, team: TeamColor) -> str | None:
    for player in room.game_players.values():
        if player.team == team and player.is_spy and player.spy_active:
            return player.id
    return None


def resolve_round(room: PDRoom) -> dict:
    """Settle the trust/betray vote: apply sabotage, update scores, return the reveal payload."""
    round_number = room.current_round
    # The last two rounds count double.
    multiplier = 2 if round_number >= room.total_rounds - 1 else 1
    result: dict[str, dict] = {"round": round_number, "multiplier": multiplier, "teams": {}}

    final_choices: dict[TeamColor, Decision] = {}
    for team in (TeamColor.RED, TeamColor.BLUE):
        team_player_ids = player_ids_for_team(room.game_players, team)
        team_votes = [
            Decision(room.current_votes[pid])
            for pid in team_player_ids
            if pid in room.current_votes
        ]
        majority, counts = majority_choice(team_votes)
        tampered = False
        sabotage_player_id = next(
            (
                pid
                for pid in team_player_ids
                if room.sabotage_requests.get(pid)
                and room.game_players[pid].is_spy
                and room.game_players[pid].spy_active
                and room.game_players[pid].sabotage_charges > 0
            ),
            None,
        )

        final_choice = majority
        if sabotage_player_id:
            final_choice = Decision.BETRAY if majority == Decision.TRUST else Decision.TRUST
            room.game_players[sabotage_player_id].sabotage_charges -= 1
            tampered = True

        final_choices[team] = final_choice
        result["teams"][team.value] = {
            "team": team.value,
            "majority_choice": majority.value,
            "final_choice": final_choice.value,
            "tampered": tampered,
            "trust_votes": counts[Decision.TRUST],
            "betray_votes": counts[Decision.BETRAY],
            "submitted_votes": len(team_votes),
            "team_size": len(team_player_ids),
        }

    deltas = score_choices(final_choices[TeamColor.RED], final_choices[TeamColor.BLUE], multiplier)
    for team, delta in deltas.items():
        room.team_scores[team] += delta
        result["teams"][team.value]["score_delta"] = delta
        result["teams"][team.value]["total_score"] = room.team_scores[team]

    result["team_scores"] = {
        team.value: score for team, score in room.team_scores.items()
    }
    return result


def resolve_accusations(room: PDRoom) -> dict:
    """Settle spy accusations: expose caught spies, update scores, return the reveal payload."""
    result = {"round": room.current_round, "teams": {}, "team_scores": {}}

    # Group accusations by the TARGET's team, not the accuser's team.
    # This means spy accusations (targeting the opposite team) count
    # toward that team's accusation pool.
    for team in (TeamColor.RED, TeamColor.BLUE):
        team_player_ids = player_ids_for_team(room.game_players, team)
        # Collect accusations where the target is on this team
        team_accusations: dict[str, str | None] = {}
        for pid, target_id in room.current_accusations.items():
            if target_id and target_id in room.game_players:
                if room.game_players[target_id].team == team:
                    team_accusations[pid] = target_id
            elif pid in team_player_ids:
                # Player passed (no accusation) — count toward their own team
                team_accusations[pid] = None

        active_spy_id = _active_spy_id(room, team)
        team_result = resolve_team_accusation(team_player_ids, team_accusations, active_spy_id)

        accused_player_name = None
        accused_player_id = team_result["accused_player_id"]
        if accused_player_id and accused_player_id in room.game_players:
            accused_player = room.game_players[accused_player_id]
            accused_player_name = accused_player.name
            if team_result["spy_neutralized"]:
                accused_player.spy_active = False
                accused_player.spy_exposed = True

        # Build voter details for dashboard display
        voters = []
        for pid, target_id in team_accusations.items():
            accuser = room.game_players.get(pid)
            if accuser and target_id:
                target = room.game_players.get(target_id)
                voters.append({
                    "accuser_name": accuser.name,
                    "target_name": target.name if target else "Unknown",
                })

        room.team_scores[team] += team_result["score_delta"]
        team_result["accused_player_name"] = accused_player_name
        team_result["total_score"] = room.team_scores[team]
        team_result["voters"] = voters
        result["teams"][team.value] = team_result

    result["team_scores"] = {
        team.value: score for team, score in room.team_scores.items()
    }
    result["players"] = public_players(room)
    return result
