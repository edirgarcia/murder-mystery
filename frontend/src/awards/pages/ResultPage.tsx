import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { buildWsUrl, getGameInfo, revealNext } from "../api/http";
import { useAW, useAWActions, useMyNumber, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";
import type { AWCategoryResult } from "../types/game";

export default function ResultPage() {
  const { code } = useParams<{ code: string }>();
  const { state } = useAW();
  const myNumber = useMyNumber();
  const { syncGameInfo, awardRevealed, setError } = useAWActions();
  const [revealing, setRevealing] = useState(false);

  useRestoreSession(code);

  useEffect(() => {
    if (!code) return;
    getGameInfo(code).then(syncGameInfo);
  }, [code, syncGameInfo]);

  const handleWSEvent = useCallback(
    (event: WSEvent) => {
      if (event.event === "award_revealed") {
        awardRevealed(event.data.result as AWCategoryResult);
        setRevealing(false);
      }
    },
    [awardRevealed]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  async function handleReveal() {
    if (!code || !state.playerId) return;
    setRevealing(true);
    try {
      await revealNext(code, state.playerId);
    } catch (err: any) {
      setError(err.message);
      setRevealing(false);
    }
  }

  const revealed = state.results.length;
  const total = state.totalAwards;
  const done = revealed >= total;
  const nextLabel = state.categories[revealed];
  // Newest award first so it's always at the top of the screen
  const shown = [...state.results].reverse();

  return (
    <div className="min-h-screen px-4 py-8">
      <div className="mx-auto max-w-3xl space-y-6">
        <section className="rounded-[36px] border border-white/10 bg-mystery-800/80 p-8 text-center shadow-xl">
          <p className="text-sm uppercase tracking-[0.35em] text-mystery-300">Mario Kart Awards</p>
          <h1 className="mt-3 text-4xl font-bold text-white">
            {done ? "🏆 That's a wrap!" : "🥁 And the winners are…"}
          </h1>
          <p className="mt-2 text-mystery-300">
            {revealed} of {total} revealed
          </p>
        </section>

        {!done &&
          (state.isHost ? (
            <button
              onClick={handleReveal}
              disabled={revealing}
              className="w-full rounded-[28px] bg-gradient-to-r from-red-500 to-amber-400 px-6 py-5 text-xl font-semibold text-white shadow-xl transition hover:opacity-95 disabled:opacity-40"
            >
              {revealing
                ? "..."
                : `Reveal next: ${nextLabel ? `${nextLabel.emoji} ${nextLabel.label}` : "award"}`}
            </button>
          ) : (
            <p className="text-center text-mystery-300">
              Waiting for the host to reveal the next award…
            </p>
          ))}

        {state.error && <p className="text-center text-sm text-red-300">{state.error}</p>}

        {shown.map((r) => {
          const iWon = myNumber !== null && r.winners.includes(myNumber);
          return (
            <section
              key={r.id}
              className={`animate-fade-in rounded-[28px] border p-6 text-center shadow-xl ${
                iWon ? "border-amber-300/60 bg-amber-300/10" : "border-white/10 bg-mystery-800/80"
              }`}
            >
              <p className="text-sm uppercase tracking-[0.25em] text-mystery-300">
                {r.emoji} {r.label}
              </p>
              {r.winners.length ? (
                <>
                  <h2 className="mt-3 text-5xl font-bold text-white">
                    {r.winners.map((n) => `Player ${n}`).join(" & ")}
                  </h2>
                  <p className="mt-2 text-mystery-200">
                    {r.votes} vote{r.votes === 1 ? "" : "s"}
                    {r.winners.length > 1 && " each (tie)"}
                    {iWon && " · that's you! 🎉"}
                  </p>
                </>
              ) : (
                <p className="mt-3 text-mystery-200">Nobody voted for this one.</p>
              )}
              {r.tally.length > 1 && (
                <p className="mt-3 text-sm text-mystery-300">
                  {r.tally.map((t) => `#${t.number}: ${t.votes}`).join(" · ")}
                </p>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
