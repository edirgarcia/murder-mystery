import { createGameApi } from "@shared/api/http";
import type {
  Difficulty,
  GameInfo,
  GuessResponse,
  PlayerCard,
  ResultsResponse,
} from "../types/game";

const BASE = "/murder-mystery/api/mm/games";

const api = createGameApi(BASE);
export const createGame = api.createGame;
export const joinGame = api.joinGame;

export async function getGameInfo(code: string): Promise<GameInfo> {
  return api.getGameInfo<GameInfo>(code);
}

export async function startGame(
  code: string,
  hostId: string,
  difficulty?: Difficulty,
  roundMinutes?: number,
  traitorMode?: boolean
): Promise<void> {
  await api.post(code, "start", hostId, {
    difficulty: difficulty ?? "medium",
    round_minutes: roundMinutes ?? 5,
    traitor_mode: traitorMode ?? false,
  });
}

export async function getCard(
  code: string,
  playerId: string
): Promise<PlayerCard> {
  return api.get(code, "card", playerId);
}

export async function makeGuess(
  code: string,
  playerId: string,
  suspectName: string
): Promise<GuessResponse> {
  return api.post(code, "guess", playerId, { suspect_name: suspectName });
}

export async function getResults(code: string): Promise<ResultsResponse> {
  return api.get(code, "results");
}

export async function advanceRound(
  code: string,
  hostId: string
): Promise<void> {
  await api.post(code, "advance", hostId);
}

export async function endGame(
  code: string,
  hostId: string
): Promise<void> {
  await api.post(code, "end", hostId);
}

export async function resetGame(
  code: string,
  hostId: string
): Promise<void> {
  await api.post(code, "reset", hostId);
}

export const buildWsUrl = api.wsUrl;
