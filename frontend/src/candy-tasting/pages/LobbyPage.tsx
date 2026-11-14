import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { buildWsUrl, getGameInfo, startGame } from "../api/http";
import { useCT, useCTActions, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";
import PlayerList from "@shared/components/PlayerList";

const CANDY_OPTIONS = [12, 15, 20];
const MIN_PLAYERS = 2;

export default function LobbyPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useCT();
  const { addPlayer, syncGameInfo, setError } = useCTActions();
  const [candyCount, setCandyCount] = useState(15);
  const [starting, setStarting] = useState(false);

  useRestoreSession(code);

  useEffect(() => {
    if (!code) return;
    getGameInfo(code).then((info) => {
      syncGameInfo(info);
      if (info.phase === "playing") {
        navigate(state.isHost ? `/dashboard/${code}` : `/play/${code}`, { replace: true });
      }
      if (info.phase === "finished") {
        navigate(`/result/${code}`, { replace: true });
      }
    });
  }, [code, navigate, syncGameInfo, state.isHost]);

  const handleWSEvent = useCallback(
    (event: WSEvent) => {
      switch (event.event) {
        case "player_joined":
          addPlayer({
            id: event.data.player_id as string,
            name: event.data.player_name as string,
          });
          break;
        case "game_started":
          navigate(state.isHost ? `/dashboard/${code}` : `/play/${code}`);
          break;
      }
    },
    [addPlayer, code, navigate, state.isHost]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  async function handleStart() {
    if (!code || !state.playerId) return;
    setStarting(true);
    try {
      await startGame(code, state.playerId, candyCount);
    } catch (err: any) {
      setError(err.message);
      setStarting(false);
    }
  }

  const canStart = state.players.length >= MIN_PLAYERS && !starting;

  return (
    <div className="min-h-screen px-4 py-8">
      <div className="mx-auto max-w-5xl space-y-6">
        <header className="rounded-[28px] border border-white/10 bg-mystery-800/80 p-6 shadow-xl">
          <div className="grid gap-6 md:grid-cols-[1fr_auto] md:items-center">
            <div>
              <p className="text-sm uppercase tracking-[0.35em] text-mystery-300">Lobby Code</p>
              <h1 className="mt-2 text-6xl font-bold tracking-[0.35em] text-white">{code}</h1>
              <p className="mt-3 max-w-xl text-mystery-200">
                Scan the QR code or enter the room code. Once everyone is in, the host steps
                through the candies from the main screen.
              </p>
            </div>
            {state.isHost && (
              <div className="rounded-3xl bg-white p-4">
                <QRCodeSVG value={`${window.location.origin}/candy-tasting/?join=${code}`} size={256} />
              </div>
            )}
          </div>
        </header>

        <section className="grid gap-6 lg:grid-cols-[1fr_0.9fr]">
          <div className="rounded-[28px] border border-white/10 bg-mystery-800/80 p-6 shadow-xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-2xl font-semibold text-white">Tasters</h2>
              <span className="rounded-full bg-mystery-700 px-3 py-1 text-sm text-mystery-200">
                {state.players.length} joined
              </span>
            </div>
            <PlayerList players={state.players} />
            {state.players.length < MIN_PLAYERS && (
              <p className="mt-4 text-sm text-amber-200">
                At least {MIN_PLAYERS} players are needed (a taste match needs someone to match with).
              </p>
            )}
            {!state.isHost && state.players.length > 0 && (
              <p className="mt-4 text-sm text-mystery-300">Waiting for the host to start…</p>
            )}
          </div>

          {state.isHost && (
            <div className="space-y-6">
              <div className="rounded-[28px] border border-white/10 bg-mystery-800/80 p-6 shadow-xl">
                <h3 className="text-lg font-semibold text-white">How many candies?</h3>
                <div className="mt-4 flex gap-2">
                  {CANDY_OPTIONS.map((value) => (
                    <button
                      key={value}
                      onClick={() => setCandyCount(value)}
                      className={`flex-1 rounded-xl px-4 py-4 text-xl font-semibold transition ${
                        candyCount === value
                          ? "bg-pink-500 text-white"
                          : "bg-mystery-700 text-mystery-200 hover:bg-mystery-600"
                      }`}
                    >
                      {value}
                    </button>
                  ))}
                </div>
              </div>

              <button
                onClick={handleStart}
                disabled={!canStart}
                className="w-full rounded-[28px] bg-gradient-to-r from-pink-500 to-amber-400 px-6 py-4 text-lg font-semibold text-white shadow-xl transition hover:opacity-95 disabled:opacity-40"
              >
                {starting ? "Starting..." : "Start Tasting"}
              </button>
            </div>
          )}
        </section>

        {state.error && <p className="text-center text-sm text-red-300">{state.error}</p>}
      </div>
    </div>
  );
}
