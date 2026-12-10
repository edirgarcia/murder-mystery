import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { buildWsUrl, getGameInfo, getMyBallot, submitBallot } from "../api/http";
import { useAW, useAWActions, useMyNumber, useRestoreSession } from "../context/GameContext";
import { useWebSocket } from "@shared/hooks/useWebSocket";
import type { WSEvent } from "@shared/types/game";

export default function PlayPage() {
  const { code } = useParams<{ code: string }>();
  const navigate = useNavigate();
  const { state } = useAW();
  const myNumber = useMyNumber();
  const { gameOver, syncGameInfo, setError, clearError } = useAWActions();
  const [votes, setVotes] = useState<Record<string, string>>({});
  const [submitted, setSubmitted] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useRestoreSession(code);

  useEffect(() => {
    if (!code) return;
    getGameInfo(code).then((info) => {
      syncGameInfo(info);
      if (info.phase === "finished") navigate(`/result/${code}`, { replace: true });
    });
  }, [code, navigate, syncGameInfo]);

  // Restore an earlier ballot after a refresh.
  useEffect(() => {
    if (!code || !state.playerId || state.isHost) return;
    getMyBallot(code, state.playerId)
      .then((b) => {
        setSubmitted(b.submitted);
        setVotes(Object.fromEntries(Object.entries(b.votes).map(([k, v]) => [k, String(v)])));
      })
      .catch(() => undefined);
  }, [code, state.playerId, state.isHost]);

  useEffect(() => {
    if (state.isHost && code) navigate(`/dashboard/${code}`, { replace: true });
  }, [code, navigate, state.isHost]);

  const handleWSEvent = useCallback(
    (event: WSEvent) => {
      if (event.event === "game_over") {
        gameOver(event.data.total as number);
        navigate(`/result/${code}`);
      }
    },
    [code, navigate, gameOver]
  );

  const wsUrl = code && state.playerId ? buildWsUrl(code, state.playerId) : null;
  useWebSocket(wsUrl, handleWSEvent);

  const others = state.players.filter((p) => p.number !== myNumber);

  function choose(category: string, value: string) {
    setVotes((v) => ({ ...v, [category]: value }));
    setDirty(true);
  }

  async function handleSubmit() {
    if (!code || !state.playerId || submitting) return;
    setSubmitting(true);
    clearError();
    try {
      const payload = Object.fromEntries(
        state.categories.map((c) => [c.id, votes[c.id] ? Number(votes[c.id]) : null])
      );
      await submitBallot(code, state.playerId, payload);
      setSubmitted(true);
      setDirty(false);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col px-4 py-6">
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col space-y-5">
        <header className="text-center">
          <p className="text-sm uppercase tracking-[0.3em] text-mystery-300">Mario Kart Awards</p>
          <h1 className="mt-2 text-3xl font-bold text-white">You are Player {myNumber ?? "…"}</h1>
          <p className="mt-2 text-mystery-200">Vote for another player. Leave blank if unsure.</p>
        </header>

        {state.categories.map((c) => (
          <label key={c.id} className="block rounded-2xl border border-white/10 bg-mystery-800/80 p-4">
            <span className="text-lg font-semibold text-white">
              {c.emoji} {c.label}
            </span>
            <span className="mt-1 block text-sm text-mystery-300">{c.description}</span>
            <select
              value={votes[c.id] ?? ""}
              onChange={(e) => choose(c.id, e.target.value)}
              className="mt-3 w-full rounded-xl border border-white/10 bg-mystery-900/80 px-4 py-3 text-lg text-white outline-none focus:border-mystery-400"
            >
              <option value="">— blank —</option>
              {others.map((p) => (
                <option key={p.id} value={p.number}>
                  Player {p.number}
                </option>
              ))}
            </select>
          </label>
        ))}

        <button
          onClick={handleSubmit}
          disabled={submitting || (submitted && !dirty)}
          className="w-full rounded-2xl bg-gradient-to-r from-red-500 to-amber-400 px-6 py-4 text-lg font-semibold text-white shadow-xl transition hover:opacity-95 disabled:opacity-50"
        >
          {submitting ? "..." : submitted ? (dirty ? "Update my votes" : "Votes locked in ✓") : "Submit votes"}
        </button>
        {submitted && (
          <p className="text-center text-sm text-mystery-300">
            Waiting for the host to reveal the results. You can still change your votes.
          </p>
        )}

        {state.error && <p className="text-center text-sm text-red-300">{state.error}</p>}
      </div>
    </div>
  );
}
