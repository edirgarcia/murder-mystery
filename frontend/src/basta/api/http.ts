import { createGameApi } from "@shared/api/http";
import type { BastaGameInfo } from "../types/game";

const BASE = "/basta/api/ba/games";

const api = createGameApi(BASE);
export const createGame = api.createGame;
export const joinGame = api.joinGame;

export async function getGameInfo(code: string): Promise<BastaGameInfo> {
  return api.getGameInfo<BastaGameInfo>(code);
}

export async function startGame(
  code: string,
  hostId: string,
  options: {
    categories?: string[];
    rounds_to_play?: number;
    round_seconds?: number;
    host_paced?: boolean;
  }
): Promise<void> {
  await api.post(code, "start", hostId, options);
}

export async function submitAnswers(
  code: string,
  playerId: string,
  answers: Record<string, string>,
  autoSubmit = false
): Promise<void> {
  await api.post(code, "answers", playerId, { answers, auto_submit: autoSubmit });
}

export async function saveDraft(
  code: string,
  playerId: string,
  answers: Record<string, string>
): Promise<void> {
  await api.post(code, "draft", playerId, { answers });
}

export async function vetoAnswer(
  code: string,
  playerId: string,
  category: string,
  targetPlayerId: string
): Promise<void> {
  await api.post(code, "veto", playerId, {
    category,
    target_player_id: targetPlayerId,
  });
}

export async function unvetoAnswer(
  code: string,
  playerId: string,
  category: string,
  targetPlayerId: string
): Promise<void> {
  await api.post(code, "unveto", playerId, {
    category,
    target_player_id: targetPlayerId,
  });
}

export async function nextRound(code: string, hostId: string): Promise<void> {
  await api.post(code, "next", hostId);
}

export async function resetGame(code: string, hostId: string): Promise<void> {
  await api.post(code, "reset", hostId);
}

export const buildWsUrl = api.wsUrl;
