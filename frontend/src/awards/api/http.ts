import { createLobbyApi, request } from "@shared/api/http";
import type { AWGameInfo } from "../types/game";

const BASE = "/awards/api/aw/games";

const lobby = createLobbyApi(BASE);
export const createGame = lobby.createGame;

// Players join anonymously as "Player N"; the unique name enforces unique numbers.
export function joinGame(code: string, number: number): Promise<{ player_id: string }> {
  return lobby.joinGame(code, `Player ${number}`);
}

export function getGameInfo(code: string): Promise<AWGameInfo> {
  return lobby.getGameInfo<AWGameInfo>(code);
}

export async function startGame(code: string, hostId: string): Promise<void> {
  await request(`${BASE}/${code}/start`, { method: "POST", headers: { "X-Player-Id": hostId } });
}

export async function finishGame(code: string, hostId: string): Promise<void> {
  await request(`${BASE}/${code}/finish`, { method: "POST", headers: { "X-Player-Id": hostId } });
}

export async function revealNext(code: string, hostId: string): Promise<void> {
  await request(`${BASE}/${code}/reveal`, { method: "POST", headers: { "X-Player-Id": hostId } });
}

export async function submitBallot(
  code: string,
  playerId: string,
  votes: Record<string, number | null>
): Promise<void> {
  await request(`${BASE}/${code}/ballot`, {
    method: "POST",
    headers: { "X-Player-Id": playerId },
    body: JSON.stringify({ votes }),
  });
}

export async function getMyBallot(
  code: string,
  playerId: string
): Promise<{ submitted: boolean; votes: Record<string, number> }> {
  return request(`${BASE}/${code}/me`, { headers: { "X-Player-Id": playerId } });
}

export function buildWsUrl(code: string, playerId: string): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/awards/api/aw/games/${code}/ws?player_id=${playerId}`;
}
