import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { buildWsUrl, getGameInfo, getMyRatings, rateCandy } from "../api/http";
import { useCT, useCTActions, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";
import { MAX_RATING, MIN_RATING, type CTResults } from "../types/game";

const SCORES = Array.from({ length: MAX_RATING - MIN_RATING + 1 }, (_, i) => MIN_RATING + i);

export default function PlayPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useCT();
  const { candyChanged, setMyRating, setMyRatings, setResults, syncGameInfo, setError, clearError } =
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
        case "candy_changed":
          clearError();
          candyChanged(
            event.data.current_candy as number,
            event.data.candy_count as number,
            event.data.ratings_in as number
          );
          break;
        case "game_over":
          setResults(event.data.results as CTResults);
          navigate(`/result/${code}`);
          break;
      }
    },
    [candyChanged, clearError, code, navigate, setResults]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  async function handleRate(rating: number) {
    if (!code || !state.playerId || submitting) return;
    const candy = state.currentCandy;
    setSubmitting(true);
    clearError();
    try {
      await rateCandy(code, state.playerId, candy, rating);
      setMyRating(candy, rating);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  const current = state.myRatings[state.currentCandy];

  return (
    <div className="flex min-h-screen flex-col px-4 py-6">
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col space-y-6">
        <header className="text-center">
          <p className="text-sm uppercase tracking-[0.3em] text-mystery-300">
            Candy {state.currentCandy} of {state.candyCount}
          </p>
          <h1 className="mt-2 text-5xl font-bold text-white">candy{state.currentCandy || "…"}</h1>
          <p className="mt-2 text-mystery-200">
            {current ? `You rated it ${current}. Tap to change.` : "How was it?"}
          </p>
        </header>

        <div className="grid grid-cols-5 gap-3">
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
        <div className="flex justify-between px-1 text-xs text-mystery-300">
          <span>1 = yuck</span>
          <span>10 = amazing</span>
        </div>

        <p className="text-center text-sm text-mystery-300">
          {current ? "Locked in. Waiting for the host to move on…" : "Waiting for your rating…"}
        </p>

        {state.error && <p className="text-center text-sm text-red-300">{state.error}</p>}

        <p className="mt-auto text-center text-xs text-mystery-400">{state.playerName}</p>
      </div>
    </div>
  );
}
