import { createGameApi } from "@shared/api/http";
import type { VTGameInfo } from "../types/game";

const BASE = "/vote/api/vt/games";

const api = createGameApi(BASE);
export const createGame = api.createGame;
export const joinGame = api.joinGame;

export function getGameInfo(code: string): Promise<VTGameInfo> {
  return api.getGameInfo<VTGameInfo>(code);
}

export async function startGame(code: string, hostId: string, itemCount: number): Promise<void> {
  await api.post(code, "start", hostId, { item_count: itemCount });
}

export async function openVoting(code: string, hostId: string): Promise<void> {
  await api.post(code, "open", hostId);
}

export async function nextItem(code: string, hostId: string): Promise<void> {
  await api.post(code, "next", hostId);
}

export async function rateItem(
  code: string,
  playerId: string,
  item: number,
  rating: number
): Promise<void> {
  await api.post(code, "rate", playerId, { item, rating });
}

export async function getMyRatings(
  code: string,
  playerId: string
): Promise<Record<string, number>> {
  const res = await api.get<{ ratings: Record<string, number> }>(code, "me", playerId);
  return res.ratings;
}

export const buildWsUrl = api.wsUrl;
