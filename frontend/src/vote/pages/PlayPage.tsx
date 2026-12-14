import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { buildWsUrl, getGameInfo, getMyRatings, rateItem } from "../api/http";
import { useVT, useCTActions, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";
import { sakeFor } from "../sakes";
import { MAX_RATING, MIN_RATING, type VTResults } from "../types/game";

const SCORES = Array.from({ length: MAX_RATING - MIN_RATING + 1 }, (_, i) => MIN_RATING + i);

export default function PlayPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useVT();
  const { itemChanged, votingOpened, setMyRating, setMyRatings, setResults, syncGameInfo, setError, clearError } =
    useCTActions();
  const [submitting, setSubmitting] = useState(false);

  useRestoreSession(code);

  useEffect(() => {
    if (!code) return;
    getGameInfo(code).then((info) => {
      syncGameInfo(info);
      if (info.phase === "finished") navigate(`/result/${code}`, { replace: true });
    });
  }, [code, navigate, syncGameInfo]);

  useEffect(() => {
    if (!code || !state.playerId || state.isHost) return;
    getMyRatings(code, state.playerId)
      .then((r) =>
        setMyRatings(Object.fromEntries(Object.entries(r).map(([k, v]) => [Number(k), v])))
      )
      .catch(() => undefined);
  }, [code, state.playerId, state.isHost, setMyRatings]);

  useEffect(() => {
    if (state.isHost && code) navigate(`/dashboard/${code}`, { replace: true });
  }, [code, navigate, state.isHost]);

  const handleWSEvent = useCallback(
    (event: WSEvent) => {
      switch (event.event) {
        case "item_changed":
          clearError();
          itemChanged(
            event.data.current_item as number,
            event.data.item_count as number,
            event.data.ratings_in as number,
            event.data.voting_open as boolean
          );
          break;
        case "voting_open":
          votingOpened();
          break;
        case "game_over":
          setResults(event.data.results as VTResults);
          navigate(`/result/${code}`);
          break;
      }
    },
    [itemChanged, votingOpened, clearError, code, navigate, setResults]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  async function handleRate(rating: number) {
    if (!code || !state.playerId || submitting) return;
    const item = state.currentItem;
    setSubmitting(true);
    clearError();
    try {
      await rateItem(code, state.playerId, item, rating);
      setMyRating(item, rating);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  const current = state.myRatings[state.currentItem];
  const sake = sakeFor(state.currentItem);

  return (
    <div className="flex min-h-screen flex-col px-4 py-6">
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col space-y-6">
        <header className="text-center">
          <p className="text-sm uppercase tracking-[0.3em] text-mystery-300">
            Sake {state.currentItem} of {state.itemCount}
          </p>
          <h1 className="mt-2 text-4xl font-bold text-white">
            {sake ? sake.name : `Sake ${state.currentItem || "…"}`}
          </h1>
          {sake?.native && <p className="mt-1 text-xl text-pink-200">{sake.native}</p>}
          {sake && (
            <p className="mt-2 text-sm text-mystery-300">
              {sake.maker} · {sake.region}
            </p>
          )}
          <p className="mt-2 text-mystery-200">
            {!state.votingOpen
              ? "The host is presenting this sake…"
              : current
                ? `You rated it ${current}. Tap to change.`
                : "How was it?"}
          </p>
        </header>

        {!state.votingOpen && sake && (
          <ul className="space-y-2 rounded-2xl bg-mystery-800/80 p-4 text-sm text-mystery-100">
            <li className="text-amber-200">{sake.style}</li>
            {sake.facts.map((fact) => (
              <li key={fact}>• {fact}</li>
            ))}
          </ul>
        )}

        <div className={`grid grid-cols-5 gap-3 ${state.votingOpen ? "" : "hidden"}`}>
          {SCORES.map((score) => (
            <button
              key={score}
              onClick={() => handleRate(score)}
              disabled={submitting}
              className={`aspect-square rounded-2xl text-2xl font-bold transition active:scale-95 ${
                current === score
                  ? "bg-pink-500 text-white ring-4 ring-pink-300/50"
                  : "bg-mystery-700 text-mystery-100 hover:bg-mystery-600"
              }`}
            >
              {score}
            </button>
          ))}
        </div>
        <div className={`flex justify-between px-1 text-xs text-mystery-300 ${state.votingOpen ? "" : "hidden"}`}>
          <span>1 = lowest</span>
          <span>10 = best</span>
        </div>

        <p className="text-center text-sm text-mystery-300">
          {!state.votingOpen
            ? "Voting opens when the host is ready."
            : current
              ? "Locked in. Waiting for the host to move on…"
              : "Waiting for your rating…"}
        </p>

        {state.error && <p className="text-center text-sm text-red-300">{state.error}</p>}

        <p className="mt-auto text-center text-xs text-mystery-400">{state.playerName}</p>
      </div>
    </div>
  );
}
