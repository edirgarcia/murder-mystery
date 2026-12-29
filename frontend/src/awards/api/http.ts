import { createGameApi } from "@shared/api/http";
import type { AWGameInfo } from "../types/game";

const BASE = "/awards/api/aw/games";

const api = createGameApi(BASE);
export const createGame = api.createGame;

// Players join anonymously as "Player N"; the unique name enforces unique numbers.
export function joinGame(code: string, number: number): Promise<{ player_id: string }> {
  return api.joinGame(code, `Player ${number}`);
}

export function getGameInfo(code: string): Promise<AWGameInfo> {
  return api.getGameInfo<AWGameInfo>(code);
}

export async function startGame(code: string, hostId: string): Promise<void> {
  await api.post(code, "start", hostId);
}

export async function finishGame(code: string, hostId: string): Promise<void> {
  await api.post(code, "finish", hostId);
}

export async function revealNext(code: string, hostId: string): Promise<void> {
  await api.post(code, "reveal", hostId);
}

export async function submitBallot(
  code: string,
  playerId: string,
  votes: Record<string, number | null>
): Promise<void> {
  await api.post(code, "ballot", playerId, { votes });
}

export async function getMyBallot(
  code: string,
  playerId: string
): Promise<{ submitted: boolean; votes: Record<string, number> }> {
  return api.get(code, "me", playerId);
}

export const buildWsUrl = api.wsUrl;
