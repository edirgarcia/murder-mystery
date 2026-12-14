import { sakeFor } from "../sakes";
import { useEffect } from "react";
import { useParams } from "react-router-dom";
import { getGameInfo } from "../api/http";
import { useVT, useCTActions, useRestoreSession } from "../context/GameContext";
import { MAX_RATING } from "../types/game";

export default function ResultPage() {
  const { code } = useParams<{ code: string }>();
  const { state } = useVT();
  const { syncGameInfo } = useCTActions();

  useRestoreSession(code);

  useEffect(() => {
    if (!code) return;
    getGameInfo(code).then(syncGameInfo);
  }, [code, syncGameInfo]);

  const results = state.results;
  if (!results) {
    return (
      <div className="flex min-h-screen items-center justify-center text-mystery-200">
        Loading results…
      </div>
    );
  }

  const rated = results.averages.filter((a) => a.average !== null);
  const best = rated.length ? Math.max(...rated.map((a) => a.average!)) : null;
  const worst = rated.length ? Math.min(...rated.map((a) => a.average!)) : null;

  const myMatch = state.playerId ? results.matches[state.playerId] : undefined;
  const nameOf = (id: string) => state.players.find((p) => p.id === id)?.name ?? id;

  return (
    <div className="min-h-screen px-4 py-8">
      <div className="mx-auto max-w-3xl space-y-6">
        <section className="rounded-[36px] border border-white/10 bg-mystery-800/80 p-8 text-center shadow-xl">
          <p className="text-sm uppercase tracking-[0.35em] text-mystery-300">Vote Results</p>
          <h1 className="mt-3 text-4xl font-bold text-white">🗳️ The Verdict</h1>
        </section>

        {!state.isHost && (
          <section className="rounded-[28px] border border-pink-400/30 bg-pink-500/10 p-6 text-center shadow-xl">
            <p className="text-sm uppercase tracking-[0.25em] text-pink-200">Your closest match</p>
            {myMatch ? (
              <>
                <h2 className="mt-2 text-4xl font-bold text-white">{myMatch.player_name}</h2>
                <p className="mt-2 text-mystery-200">
                  {myMatch.similarity}% match across {myMatch.shared} sakes
                </p>
              </>
            ) : (
              <p className="mt-2 text-mystery-200">Not enough shared ratings to find a match.</p>
            )}
          </section>
        )}

        {(results.moods.positive || results.moods.negative) && (
          <section className="grid gap-4 sm:grid-cols-2">
            {results.moods.positive && (
              <div className="rounded-[28px] border border-emerald-400/30 bg-emerald-500/10 p-6 text-center shadow-xl">
                <p className="text-sm uppercase tracking-[0.25em] text-emerald-200">Most positive 😍</p>
                <h2 className="mt-2 text-3xl font-bold text-white">
                  {results.moods.positive.player_names.join(" & ")}
                </h2>
                <p className="mt-2 text-mystery-200">
                  gave {results.moods.positive.average.toFixed(2)} on average
                </p>
              </div>
            )}
            {results.moods.negative && (
              <div className="rounded-[28px] border border-red-400/30 bg-red-500/10 p-6 text-center shadow-xl">
                <p className="text-sm uppercase tracking-[0.25em] text-red-200">Most negative 😒</p>
                <h2 className="mt-2 text-3xl font-bold text-white">
                  {results.moods.negative.player_names.join(" & ")}
                </h2>
                <p className="mt-2 text-mystery-200">
                  gave {results.moods.negative.average.toFixed(2)} on average
                </p>
              </div>
            )}
          </section>
        )}

        <section className="rounded-[28px] border border-white/10 bg-mystery-800/80 p-6 shadow-xl">
          <h2 className="mb-4 text-2xl font-semibold text-white">Average rating per sake</h2>
          <ul className="space-y-2">
            {results.averages.map((a) => (
              <li key={a.item} className="flex items-center gap-3">
                <span className="w-44 shrink-0 truncate text-sm text-mystery-200">{sakeFor(a.item)?.name ?? `Sake ${a.item}`}</span>
                <div className="h-6 flex-1 overflow-hidden rounded-full bg-mystery-700">
                  {a.average !== null && (
                    <div
                      className={`h-full rounded-full ${
                        a.average === best ? "bg-emerald-400" : a.average === worst ? "bg-red-400" : "bg-pink-400"
                      }`}
                      style={{ width: `${(a.average / MAX_RATING) * 100}%` }}
                    />
                  )}
                </div>
                <span className="w-24 shrink-0 text-right font-semibold text-white">
                  {a.average !== null ? a.average.toFixed(2) : "–"}
                  {a.average === best && " 👑"}
                  {a.average === worst && best !== worst && " 🤢"}
                </span>
              </li>
            ))}
          </ul>
        </section>

        {state.isHost && (
          <section className="rounded-[28px] border border-white/10 bg-mystery-800/80 p-6 shadow-xl">
            <h2 className="mb-4 text-2xl font-semibold text-white">Closest matches</h2>
            <ul className="space-y-2">
              {Object.entries(results.matches).map(([pid, m]) => (
                <li key={pid} className="flex items-center justify-between rounded-xl bg-mystery-700/50 px-4 py-3">
                  <span className="font-medium text-mystery-100">{nameOf(pid)}</span>
                  <span className="text-mystery-200">
                    {m ? `${m.player_name} · ${m.similarity}%` : "no match"}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
