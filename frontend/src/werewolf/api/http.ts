import { createGameApi } from "@shared/api/http";
import type { WWGameInfo, WWPrivateState } from "../types/game";

const BASE = "/werewolf/api/ww/games";

const api = createGameApi(BASE);
export const createGame = api.createGame;
export const joinGame = api.joinGame;

export async function getGameInfo(code: string): Promise<WWGameInfo> {
  return api.getGameInfo<WWGameInfo>(code);
}

export async function startGame(
  code: string,
  hostId: string,
  discussionSeconds: number
): Promise<void> {
  await api.post(code, "start", hostId, { discussion_seconds: discussionSeconds });
}

export async function submitNightAction(
  code: string,
  playerId: string,
  payload: { action: string; target?: string; target2?: string }
): Promise<void> {
  await api.post(code, "night-action", playerId, payload);
}

export async function sendWolfPreselection(
  code: string,
  playerId: string,
  target: string
): Promise<void> {
  await api.post(code, "wolf-preselect", playerId, { target });
}

export async function submitVote(
  code: string,
  playerId: string,
  target: string
): Promise<void> {
  await api.post(code, "vote", playerId, { target });
}

export async function getPlayerState(code: string, playerId: string): Promise<WWPrivateState> {
  return api.get(code, "state", playerId);
}

export const buildWsUrl = api.wsUrl;
