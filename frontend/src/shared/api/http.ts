export async function request<T>(
  url: string,
  options?: RequestInit
): Promise<T> {
  const { headers, ...rest } = options ?? {};
  const res = await fetch(url, {
    ...rest,
    headers: { "Content-Type": "application/json", ...headers },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

/**
 * API client for one game, rooted at its base URL (e.g. "/basta/api/ba/games").
 * Covers the shared lobby endpoints plus helpers for the game's own routes.
 */
export function createGameApi(baseUrl: string) {
  const auth = (playerId?: string): HeadersInit | undefined =>
    playerId ? { "X-Player-Id": playerId } : undefined;

  return {
    createGame(hostName: string): Promise<{ code: string; host_id: string }> {
      return request(`${baseUrl}`, {
        method: "POST",
        body: JSON.stringify({ host_name: hostName }),
      });
    },

    joinGame(code: string, playerName: string): Promise<{ player_id: string }> {
      return request(`${baseUrl}/${code}/join`, {
        method: "POST",
        body: JSON.stringify({ player_name: playerName }),
      });
    },

    getGameInfo<T>(code: string): Promise<T> {
      return request<T>(`${baseUrl}/${code}`);
    },

    /** GET a game route, identifying the caller when `playerId` is given. */
    get<T = unknown>(code: string, path: string, playerId?: string): Promise<T> {
      return request<T>(`${baseUrl}/${code}/${path}`, { headers: auth(playerId) });
    },

    /** POST to a game route as `playerId` (host or player), with an optional JSON body. */
    post<T = unknown>(code: string, path: string, playerId: string, body?: unknown): Promise<T> {
      return request<T>(`${baseUrl}/${code}/${path}`, {
        method: "POST",
        headers: auth(playerId),
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    },

    /** WebSocket URL for this room, on the same host as the page. */
    wsUrl(code: string, playerId: string): string {
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      return `${protocol}//${window.location.host}${baseUrl}/${code}/ws?player_id=${playerId}`;
    },
  };
}
