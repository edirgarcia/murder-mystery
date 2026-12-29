import { createGameApi } from "@shared/api/http";
import type { FQGameInfo, PlayerScoreEntry } from "../types/game";

const BASE = "/funny-questions/api/fq/games";

const api = createGameApi(BASE);
export const createGame = api.createGame;
export const joinGame = api.joinGame;

export async function getGameInfo(code: string): Promise<FQGameInfo> {
  return api.getGameInfo<FQGameInfo>(code);
}

export async function startGame(
  code: string,
  hostId: string,
  options?: { categories?: string[]; max_spice?: number; points_to_win?: number; host_paced?: boolean }
): Promise<void> {
  await api.post(code, "start", hostId, options ?? {});
}

export async function vote(
  code: string,
  playerId: string,
  votedFor: string
): Promise<void> {
  await api.post(code, "vote", playerId, { voted_for: votedFor });
}

export async function nextQuestion(
  code: string,
  hostId: string
): Promise<void> {
  await api.post(code, "next", hostId);
}

export async function resetGame(
  code: string,
  hostId: string
): Promise<void> {
  await api.post(code, "reset", hostId);
}

export async function getScores(code: string): Promise<PlayerScoreEntry[]> {
  return api.get(code, "scores");
}

export const buildWsUrl = api.wsUrl;
