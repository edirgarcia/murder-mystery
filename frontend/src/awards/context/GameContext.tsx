import {
  createContext,
  useContext,
  useMemo,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";
import type { GamePhase } from "@shared/types/game";
import { useSessionRestore } from "@shared/hooks/useRestoreSession";
import type { AWCategory, AWCategoryResult, AWGameInfo, AWPlayerInfo } from "../types/game";

interface AWState {
  code: string | null;
  playerId: string | null;
  myNumber: number | null;
  isHost: boolean;
  phase: GamePhase | null;
  players: AWPlayerInfo[];
  categories: AWCategory[];
  ballotsIn: number;
  // Awards revealed so far, in reveal order
  results: AWCategoryResult[];
  totalAwards: number;
  error: string | null;
}

type AWAction =
  | { type: "SET_GAME"; code: string; playerId: string; myNumber: number | null; isHost: boolean }
  | { type: "ADD_PLAYER"; player: AWPlayerInfo }
  | { type: "SYNC_GAME_INFO"; info: AWGameInfo }
  | { type: "SET_BALLOTS_IN"; ballotsIn: number }
  | { type: "GAME_OVER"; total: number }
  | { type: "AWARD_REVEALED"; result: AWCategoryResult }
  | { type: "SET_ERROR"; error: string }
  | { type: "CLEAR_ERROR" };

const initialState: AWState = {
  code: null,
  playerId: null,
  myNumber: null,
  isHost: false,
  phase: null,
  players: [],
  categories: [],
  ballotsIn: 0,
  results: [],
  totalAwards: 5,
  error: null,
};

const byNumber = (a: AWPlayerInfo, b: AWPlayerInfo) => a.number - b.number;

function reducer(state: AWState, action: AWAction): AWState {
  switch (action.type) {
    case "SET_GAME":
      return {
        ...state,
        code: action.code,
        playerId: action.playerId,
        myNumber: action.myNumber,
        isHost: action.isHost,
        phase: "lobby",
      };
    case "ADD_PLAYER":
      if (state.players.some((p) => p.id === action.player.id)) return state;
      return { ...state, players: [...state.players, action.player].sort(byNumber) };
    case "SYNC_GAME_INFO": {
      return {
        ...state,
        phase: action.info.phase,
        players: action.info.players,
        categories: action.info.categories,
        ballotsIn: action.info.ballots_in,
        results: action.info.results ?? [],
        totalAwards: action.info.total_awards,
      };
    }
    case "SET_BALLOTS_IN":
      return { ...state, ballotsIn: action.ballotsIn };
    case "GAME_OVER":
      return { ...state, phase: "finished", totalAwards: action.total };
    case "AWARD_REVEALED":
      if (state.results.some((r) => r.id === action.result.id)) return state;
      return { ...state, phase: "finished", results: [...state.results, action.result] };
    case "SET_ERROR":
      return { ...state, error: action.error };
    case "CLEAR_ERROR":
      return { ...state, error: null };
    default:
      return state;
  }
}

const AWContext = createContext<{ state: AWState; dispatch: Dispatch<AWAction> } | null>(null);

export function AWProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const value = useMemo(() => ({ state, dispatch }), [state]);
  return <AWContext.Provider value={value}>{children}</AWContext.Provider>;
}

export function useAW() {
  const ctx = useContext(AWContext);
  if (!ctx) throw new Error("useAW must be used within AWProvider");
  return ctx;
}

/** Our own player number; falls back to the player list after a refresh (session stores only the id). */
export function useMyNumber(): number | null {
  const { state } = useAW();
  return state.myNumber ?? state.players.find((p) => p.id === state.playerId)?.number ?? null;
}

export function useAWActions() {
  const { dispatch } = useAW();
  return useMemo(
    () => ({
      setGame: (code: string, playerId: string, myNumber: number | null, isHost: boolean) =>
        dispatch({ type: "SET_GAME", code, playerId, myNumber, isHost }),
      addPlayer: (player: AWPlayerInfo) => dispatch({ type: "ADD_PLAYER", player }),
      syncGameInfo: (info: AWGameInfo) => dispatch({ type: "SYNC_GAME_INFO", info }),
      setBallotsIn: (ballotsIn: number) => dispatch({ type: "SET_BALLOTS_IN", ballotsIn }),
      gameOver: (total: number) => dispatch({ type: "GAME_OVER", total }),
      awardRevealed: (result: AWCategoryResult) => dispatch({ type: "AWARD_REVEALED", result }),
      setError: (error: string) => dispatch({ type: "SET_ERROR", error }),
      clearError: () => dispatch({ type: "CLEAR_ERROR" }),
    }),
    [dispatch]
  );
}

export function useRestoreSession(code: string | undefined) {
  const { state } = useAW();
  const { setGame } = useAWActions();
  // The shared hook passes a name; we don't use names, the number is recovered from game info.
  useSessionRestore("aw", code, state.playerId, (c, id, _name, isHost) =>
    setGame(c, id, null, isHost)
  );
}
