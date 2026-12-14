import { createLobbyApi, request } from "@shared/api/http";
import type { VTGameInfo } from "../types/game";

const BASE = "/vote/api/vt/games";

const lobby = createLobbyApi(BASE);
export const createGame = lobby.createGame;
export const joinGame = lobby.joinGame;

export function getGameInfo(code: string): Promise<VTGameInfo> {
  return lobby.getGameInfo<VTGameInfo>(code);
}

export async function startGame(code: string, hostId: string, itemCount: number): Promise<void> {
  await request(`${BASE}/${code}/start`, {
    method: "POST",
    headers: { "X-Player-Id": hostId },
    body: JSON.stringify({ item_count: itemCount }),
  });
}

export async function openVoting(code: string, hostId: string): Promise<void> {
  await request(`${BASE}/${code}/open`, {
    method: "POST",
    headers: { "X-Player-Id": hostId },
  });
}

export async function nextItem(code: string, hostId: string): Promise<void> {
  await request(`${BASE}/${code}/next`, {
    method: "POST",
    headers: { "X-Player-Id": hostId },
  });
}

export async function rateItem(
  code: string,
  playerId: string,
  item: number,
  rating: number
): Promise<void> {
  await request(`${BASE}/${code}/rate`, {
    method: "POST",
    headers: { "X-Player-Id": playerId },
    body: JSON.stringify({ item, rating }),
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
  return `${protocol}//${window.location.host}/vote/api/vt/games/${code}/ws?player_id=${playerId}`;
}
