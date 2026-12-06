import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { buildWsUrl, getGameInfo, startGame } from "../api/http";
import { useAW, useAWActions, useMyNumber, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";

const MIN_PLAYERS = 2;

export default function LobbyPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useAW();
  const myNumber = useMyNumber();
  const { addPlayer, syncGameInfo, setError } = useAWActions();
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
        case "player_joined": {
          // Names are "Player N"; only the number is shown.
          const n = Number(String(event.data.player_name).split(" ").pop());
          addPlayer({ id: event.data.player_id as string, number: n });
          break;
        }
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
      await startGame(code, state.playerId);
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
                Scan the QR code, then pick your player number. Once everyone is in, the host
                starts the voting.
              </p>
            </div>
            {state.isHost && (
              <div className="rounded-3xl bg-white p-4">
                <QRCodeSVG value={`${window.location.origin}/awards/?join=${code}`} size={256} />
              </div>
            )}
          </div>
        </header>

        <section className="rounded-[28px] border border-white/10 bg-mystery-800/80 p-6 shadow-xl">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-2xl font-semibold text-white">Players</h2>
            <span className="rounded-full bg-mystery-700 px-3 py-1 text-sm text-mystery-200">
              {state.players.length} joined
            </span>
          </div>
          <ul className="grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-6">
            {state.players.map((p) => (
              <li
                key={p.id}
                className={`rounded-2xl px-4 py-4 text-center text-3xl font-bold ${
                  p.number === myNumber ? "bg-red-500 text-white" : "bg-mystery-700/60 text-mystery-100"
                }`}
              >
                {p.number}
              </li>
            ))}
          </ul>
          {state.players.length < MIN_PLAYERS && (
            <p className="mt-4 text-sm text-amber-200">At least {MIN_PLAYERS} players are needed.</p>
          )}
          {!state.isHost && state.players.length > 0 && (
            <p className="mt-4 text-sm text-mystery-300">
              You are Player {myNumber}. Waiting for the host to start…
            </p>
          )}
        </section>

        {state.isHost && (
          <button
            onClick={handleStart}
            disabled={!canStart}
            className="w-full rounded-[28px] bg-gradient-to-r from-red-500 to-amber-400 px-6 py-4 text-lg font-semibold text-white shadow-xl transition hover:opacity-95 disabled:opacity-40"
          >
            {starting ? "Starting..." : "Start Voting"}
          </button>
        )}

        {state.error && <p className="text-center text-sm text-red-300">{state.error}</p>}
      </div>
    </div>
  );
}
