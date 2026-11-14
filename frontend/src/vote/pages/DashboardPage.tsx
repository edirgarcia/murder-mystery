import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { buildWsUrl, getGameInfo, nextItem } from "../api/http";
import { useVT, useCTActions, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";
import type { VTResults } from "../types/game";

export default function DashboardPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useVT();
  const { addPlayer, itemChanged, setRatingsIn, setResults, syncGameInfo, setError } = useCTActions();
  const [advancing, setAdvancing] = useState(false);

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
        case "item_changed":
          itemChanged(
            event.data.current_item as number,
            event.data.item_count as number,
            event.data.ratings_in as number
          );
          setAdvancing(false);
          break;
        case "rating_cast":
          setRatingsIn(event.data.ratings_in as number);
          break;
        case "player_joined":
          addPlayer({
            id: event.data.player_id as string,
            name: event.data.player_name as string,
          });
          break;
        case "game_over":
          setResults(event.data.results as VTResults);
          navigate(`/result/${code}`);
          break;
      }
    },
    [addPlayer, itemChanged, code, navigate, setRatingsIn, setResults]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  async function handleNext() {
    if (!code || !state.playerId) return;
    setAdvancing(true);
    try {
      await nextItem(code, state.playerId);
    } catch (err: any) {
      setError(err.message);
      setAdvancing(false);
    }
  }

  const total = state.players.length;
  const isLast = state.currentItem >= state.itemCount;
  const pct = total > 0 ? Math.min(100, (state.ratingsIn / total) * 100) : 0;
  const allIn = total > 0 && state.ratingsIn >= total;

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-8">
      <div className="w-full max-w-3xl space-y-8 text-center">
        <p className="text-sm uppercase tracking-[0.35em] text-mystery-300">
          Item {state.currentItem} of {state.itemCount}
        </p>

        <div className="rounded-[40px] border border-white/10 bg-mystery-800/80 px-6 py-14 shadow-2xl">
          <p className="text-7xl">🗳️</p>
          <h1 className="mt-4 text-7xl font-bold text-white md:text-8xl">
            item{state.currentItem || "…"}
          </h1>
          <p className="mt-4 text-xl text-mystery-200">Check it out, then rate it 1–10 on your phone.</p>
        </div>

        <div className="mx-auto max-w-xl space-y-2">
          <div className="flex justify-between text-sm text-mystery-200">
            <span>Ratings in</span>
            <span className={allIn ? "font-semibold text-emerald-300" : ""}>
              {state.ratingsIn} / {total}
            </span>
          </div>
          <div className="h-3 overflow-hidden rounded-full bg-mystery-700">
            <div
              className={`h-full transition-all ${allIn ? "bg-emerald-400" : "bg-pink-400"}`}
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>

        <div className="mx-auto h-2 max-w-xl overflow-hidden rounded-full bg-mystery-900/60">
          <div
            className="h-full bg-amber-300/70"
            style={{ width: `${(state.currentItem / state.itemCount) * 100}%` }}
          />
        </div>

        <button
          onClick={handleNext}
          disabled={advancing || !state.currentItem}
          className="w-full max-w-xl rounded-[28px] bg-gradient-to-r from-pink-500 to-amber-400 px-6 py-5 text-xl font-semibold text-white shadow-xl transition hover:opacity-95 disabled:opacity-40"
        >
          {advancing ? "..." : isLast ? "Finish & Show Results 🏆" : `Next: item${state.currentItem + 1} →`}
        </button>

        {state.error && <p className="text-sm text-red-300">{state.error}</p>}
      </div>
    </div>
  );
}
