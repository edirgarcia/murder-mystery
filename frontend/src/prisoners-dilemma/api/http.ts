import { createGameApi } from "@shared/api/http";
import type {
  AccusationResult,
  GameOverData,
  PDGameInfo,
  PDPrivateState,
  RoundResult,
} from "../types/game";

const BASE = "/prisoners-dilemma/api/pd/games";

const api = createGameApi(BASE);
export const createGame = api.createGame;
export const joinGame = api.joinGame;

export async function getGameInfo(code: string): Promise<PDGameInfo> {
  return api.getGameInfo<PDGameInfo>(code);
}

export async function startGame(
  code: string,
  hostId: string,
  options?: { voting_seconds?: number; accusation_seconds?: number }
): Promise<void> {
  await api.post(code, "start", hostId, options ?? {});
}

export async function getPrivateState(code: string, playerId: string): Promise<PDPrivateState> {
  return api.get(code, "me", playerId);
}

export async function submitVote(
  code: string,
  playerId: string,
  choice: "trust" | "betray",
  sabotage: boolean
): Promise<void> {
  await api.post(code, "vote", playerId, { choice, sabotage });
}

export async function submitAccusation(
  code: string,
  playerId: string,
  accuse: boolean,
  targetId: string | null
): Promise<void> {
  await api.post(code, "accuse", playerId, { accuse, target_id: targetId });
}

export const buildWsUrl = api.wsUrl;

export type { RoundResult, AccusationResult, GameOverData };
