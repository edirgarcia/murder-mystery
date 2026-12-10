import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { createGame, getGameInfo, joinGame } from "../api/http";
import { useAWActions } from "../context/GameContext";
import { saveSession } from "@shared/session";
import HostLeftBanner from "@shared/components/HostLeftBanner";

const MAX_PLAYERS = 15;
const NUMBERS = Array.from({ length: MAX_PLAYERS }, (_, i) => i + 1);

export default function HomePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { setGame, syncGameInfo } = useAWActions();
  const [joinCode, setJoinCode] = useState(searchParams.get("join")?.toUpperCase() ?? "");
  const [number, setNumber] = useState("");
  const [taken, setTaken] = useState<number[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // Once a full code is entered, look up which numbers are already claimed.
  async function refreshTaken(code: string) {
    try {
      const info = await getGameInfo(code);
      setTaken(info.players.map((p) => p.number));
      return info;
    } catch {
      setTaken([]);
      return null;
    }
  }

  useEffect(() => {
    if (joinCode.length === 4) refreshTaken(joinCode);
    else setTaken([]);
  }, [joinCode]);

  async function handleCreate() {
    setLoading(true);
    setError("");
    try {
      const { code, host_id } = await createGame("Host");
      saveSession("aw", { playerId: host_id, code, isHost: true });
      setGame(code, host_id, null, true);
      navigate(`/lobby/${code}`);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleJoin() {
    if (joinCode.length !== 4) return setError("Enter a game code");
    if (!number) return setError("Pick your player number");
    setLoading(true);
    setError("");
    try {
      const code = joinCode.toUpperCase();
      const n = Number(number);
      const { player_id } = await joinGame(code, n);
      saveSession("aw", { playerId: player_id, code, isHost: false });
      setGame(code, player_id, n, false);
      const info = await getGameInfo(code);
      syncGameInfo(info);
      navigate(`/lobby/${code}`);
    } catch (err: any) {
      setError(err.message === "Name already taken" ? "That number was just taken. Pick another." : err.message);
      refreshTaken(joinCode);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-[radial-gradient(circle_at_top,_rgba(239,68,68,0.25),_transparent_40%),radial-gradient(circle_at_bottom,_rgba(250,204,21,0.15),_transparent_40%)] px-4 py-10">
      <HostLeftBanner />
      <div className="mx-auto flex min-h-[calc(100vh-5rem)] max-w-4xl items-center">
        <div className="grid w-full gap-8 lg:grid-cols-[1.1fr_0.9fr]">
          <section className="space-y-5">
            <p className="text-sm uppercase tracking-[0.35em] text-mystery-300">Group Awards</p>
            <h1 className="max-w-xl text-5xl font-bold leading-tight text-white md:text-6xl">
              Mario Kart Awards 🏁
            </h1>
            <p className="max-w-xl text-lg leading-8 text-mystery-200">
              Pick your player number, then vote for another player in each award. No names, just
              numbers. The host reveals the winners at the end.
            </p>
            <div className="flex flex-wrap gap-3 text-sm text-mystery-200">
              <span className="rounded-full border border-red-400/30 bg-red-500/10 px-4 py-2">5 awards</span>
              <span className="rounded-full border border-amber-300/30 bg-amber-300/10 px-4 py-2">No voting for yourself</span>
              <span className="rounded-full border border-emerald-300/30 bg-emerald-300/10 px-4 py-2">Blank is fine</span>
            </div>
          </section>

          <section className="rounded-[28px] border border-white/10 bg-mystery-800/80 p-6 shadow-2xl backdrop-blur">
            <div className="space-y-4">
              {!joinCode && (
                <>
                  <button
                    onClick={handleCreate}
                    disabled={loading}
                    className="w-full rounded-2xl bg-mystery-500 px-5 py-4 text-lg font-semibold text-white transition hover:bg-mystery-400 disabled:opacity-50"
                  >
                    {loading ? "..." : "Create Lobby"}
                  </button>
                  <div className="flex items-center gap-3">
                    <hr className="flex-1 border-white/10" />
                    <span className="text-sm text-mystery-400">or join</span>
                    <hr className="flex-1 border-white/10" />
                  </div>
                </>
              )}

              <input
                type="text"
                placeholder="CODE"
                maxLength={4}
                value={joinCode}
                onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                className="w-full rounded-2xl border border-white/10 bg-mystery-900/80 px-4 py-3 text-center text-lg tracking-[0.4em] text-white outline-none focus:border-mystery-400"
              />

              <select
                value={number}
                onChange={(e) => setNumber(e.target.value)}
                className="w-full rounded-2xl border border-white/10 bg-mystery-900/80 px-4 py-3 text-lg text-white outline-none focus:border-mystery-400"
              >
                <option value="">Which player are you?</option>
                {NUMBERS.map((n) => (
                  <option key={n} value={n} disabled={taken.includes(n)}>
                    Player {n}
                    {taken.includes(n) ? " (taken)" : ""}
                  </option>
                ))}
              </select>

              <button
                onClick={handleJoin}
                disabled={loading}
                className="w-full rounded-2xl bg-amber-500 px-6 py-3 text-lg font-semibold text-mystery-900 transition hover:bg-amber-400 disabled:opacity-50"
              >
                Join
              </button>

              {error && <p className="text-sm text-red-300">{error}</p>}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
