import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { buildWsUrl, getGameInfo, nextItem, openVoting } from "../api/http";
import { sakeFor } from "../sakes";
import { useVT, useCTActions, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";
import type { VTResults } from "../types/game";

export default function DashboardPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useVT();
  const { addPlayer, itemChanged, votingOpened, setRatingsIn, setResults, syncGameInfo, setError } = useCTActions();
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
            event.data.ratings_in as number,
            event.data.voting_open as boolean
          );
          setAdvancing(false);
          break;
        case "voting_open":
          votingOpened();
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
    [addPlayer, itemChanged, votingOpened, code, navigate, setRatingsIn, setResults]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  async function handleOpen() {
    if (!code || !state.playerId) return;
    setAdvancing(true);
    try {
      await openVoting(code, state.playerId);
    } catch (err: any) {
      setError(err.message);
      setAdvancing(false);
    }
  }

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

  const sake = sakeFor(state.currentItem);
  const total = state.players.length;
  const isLast = state.currentItem >= state.itemCount;
  const pct = total > 0 ? Math.min(100, (state.ratingsIn / total) * 100) : 0;
  const allIn = total > 0 && state.ratingsIn >= total;

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-8">
      <div className="w-full max-w-3xl space-y-8 text-center">
        <p className="text-sm uppercase tracking-[0.35em] text-mystery-300">
          Sake {state.currentItem} of {state.itemCount}
        </p>

        <div className="rounded-[40px] border border-white/10 bg-mystery-800/80 px-6 py-10 shadow-2xl">
          <p className="text-6xl">🍶</p>
          <h1 className="mt-4 text-5xl font-bold text-white md:text-7xl">
            {sake ? sake.name : `Sake ${state.currentItem || "…"}`}
          </h1>
          {sake?.native && <p className="mt-2 text-3xl text-pink-200">{sake.native}</p>}
          {sake && (
            <div className="mt-6 space-y-1 text-xl text-mystery-100">
              <p>{sake.maker}</p>
              <p className="text-mystery-300">{sake.region}</p>
              <p className="text-amber-200">{sake.style}</p>
            </div>
          )}
          {sake && !state.votingOpen && (
            <ul className="mx-auto mt-6 max-w-2xl space-y-2 text-left text-lg text-mystery-200">
              {sake.facts.map((fact) => (
                <li key={fact} className="flex gap-3">
                  <span>•</span>
                  <span>{fact}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-6 text-xl text-mystery-200">
            {state.votingOpen ? "Rate it 1–10 on your phone." : "Presentation: taste it, then open voting."}
          </p>
        </div>

        {state.votingOpen && (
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
        )}

        <div className="mx-auto h-2 max-w-xl overflow-hidden rounded-full bg-mystery-900/60">
          <div
            className="h-full bg-amber-300/70"
            style={{ width: `${(state.currentItem / state.itemCount) * 100}%` }}
          />
        </div>

        <button
          onClick={state.votingOpen ? handleNext : handleOpen}
          disabled={advancing || !state.currentItem}
          className="w-full max-w-xl rounded-[28px] bg-gradient-to-r from-pink-500 to-amber-400 px-6 py-5 text-xl font-semibold text-white shadow-xl transition hover:opacity-95 disabled:opacity-40"
        >
          {advancing
            ? "..."
            : !state.votingOpen
              ? "Open voting 🗳️"
              : isLast
                ? "Finish & Show Results 🏆"
                : `Next: Sake ${state.currentItem + 1} →`}
        </button>

        {state.error && <p className="text-sm text-red-300">{state.error}</p>}
      </div>
    </div>
  );
}
