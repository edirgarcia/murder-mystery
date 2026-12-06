import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { buildWsUrl, finishGame, getGameInfo } from "../api/http";
import { useAW, useAWActions, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";

export default function DashboardPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useAW();
  const { setBallotsIn, gameOver, syncGameInfo, setError } = useAWActions();
  const [finishing, setFinishing] = useState(false);

  useRestoreSession(code);

  useEffect(() => {
    if (!code) return;
    getGameInfo(code).then((info) => {
      syncGameInfo(info);
      if (info.phase === "finished") navigate(`/result/${code}`, { replace: true });
    });
  }, [code, navigate, syncGameInfo]);

  const handleWSEvent = useCallback(
    (event: WSEvent) => {
      switch (event.event) {
        case "ballot_cast":
          setBallotsIn(event.data.ballots_in as number);
          break;
        case "game_over":
          gameOver(event.data.total as number);
          navigate(`/result/${code}`);
          break;
      }
    },
    [code, navigate, setBallotsIn, gameOver]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  async function handleFinish() {
    if (!code || !state.playerId) return;
    setFinishing(true);
    try {
      await finishGame(code, state.playerId);
    } catch (err: any) {
      setError(err.message);
      setFinishing(false);
    }
  }

  const total = state.players.length;
  const pct = total > 0 ? Math.min(100, (state.ballotsIn / total) * 100) : 0;
  const allIn = total > 0 && state.ballotsIn >= total;

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-8">
      <div className="w-full max-w-3xl space-y-8 text-center">
        <div className="rounded-[40px] border border-white/10 bg-mystery-800/80 px-6 py-14 shadow-2xl">
          <p className="text-7xl">🏁</p>
          <h1 className="mt-4 text-5xl font-bold text-white md:text-6xl">Voting is open</h1>
          <p className="mt-4 text-xl text-mystery-200">Everyone is voting on their phones.</p>
        </div>

        <div className="mx-auto max-w-xl space-y-2">
          <div className="flex justify-between text-sm text-mystery-200">
            <span>Ballots in</span>
            <span className={allIn ? "font-semibold text-emerald-300" : ""}>
              {state.ballotsIn} / {total}
            </span>
          </div>
          <div className="h-3 overflow-hidden rounded-full bg-mystery-700">
            <div
              className={`h-full transition-all ${allIn ? "bg-emerald-400" : "bg-red-400"}`}
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>

        <button
          onClick={handleFinish}
          disabled={finishing}
          className="w-full max-w-xl rounded-[28px] bg-gradient-to-r from-red-500 to-amber-400 px-6 py-5 text-xl font-semibold text-white shadow-xl transition hover:opacity-95 disabled:opacity-40"
        >
          {finishing ? "..." : "Reveal the Winners 🏆"}
        </button>

        {state.error && <p className="text-sm text-red-300">{state.error}</p>}
      </div>
    </div>
  );
}
