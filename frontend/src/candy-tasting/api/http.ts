import { createLobbyApi, request } from "@shared/api/http";
import type { CTGameInfo } from "../types/game";

const BASE = "/candy-tasting/api/ct/games";

const lobby = createLobbyApi(BASE);
export const createGame = lobby.createGame;
export const joinGame = lobby.joinGame;

export function getGameInfo(code: string): Promise<CTGameInfo> {
  return lobby.getGameInfo<CTGameInfo>(code);
}

export async function startGame(code: string, hostId: string, candyCount: number): Promise<void> {
  await request(`${BASE}/${code}/start`, {
    method: "POST",
    headers: { "X-Player-Id": hostId },
    body: JSON.stringify({ candy_count: candyCount }),
  });
}

export async function nextCandy(code: string, hostId: string): Promise<void> {
  await request(`${BASE}/${code}/next`, {
    method: "POST",
    headers: { "X-Player-Id": hostId },
  });
}

export async function rateCandy(
  code: string,
  playerId: string,
  candy: number,
  rating: number
): Promise<void> {
  await request(`${BASE}/${code}/rate`, {
    method: "POST",
    headers: { "X-Player-Id": playerId },
    body: JSON.stringify({ candy, rating }),
  });
}

export async function getMyRatings(
  code: string,
  playerId: string
): Promise<Record<string, number>> {
  const res = await request<{ ratings: Record<string, number> }>(`${BASE}/${code}/me`, {
    headers: { "X-Player-Id": playerId },
  });
  return res.ratings;
}

export function buildWsUrl(code: string, playerId: string): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/candy-tasting/api/ct/games/${code}/ws?player_id=${playerId}`;
}
