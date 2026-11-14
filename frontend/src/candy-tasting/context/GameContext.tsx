import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";
import type { GamePhase } from "@shared/types/game";
import { useSessionRestore } from "@shared/hooks/useRestoreSession";
import type { CTGameInfo, CTPlayerInfo, CTResults } from "../types/game";

interface CTState {
  code: string | null;
  playerId: string | null;
  playerName: string | null;
  isHost: boolean;
  phase: GamePhase | null;
  players: CTPlayerInfo[];
  candyCount: number;
  currentCandy: number;
  ratingsIn: number;
  myRatings: Record<number, number>;
  results: CTResults | null;
  error: string | null;
}

type CTAction =
  | { type: "SET_GAME"; code: string; playerId: string; playerName: string; isHost: boolean }
  | { type: "SET_PHASE"; phase: GamePhase }
  | { type: "SET_PLAYERS"; players: CTPlayerInfo[] }
  | { type: "ADD_PLAYER"; player: CTPlayerInfo }
  | { type: "SYNC_GAME_INFO"; info: CTGameInfo }
  | { type: "CANDY_CHANGED"; currentCandy: number; candyCount: number; ratingsIn: number }
  | { type: "SET_RATINGS_IN"; ratingsIn: number }
  | { type: "SET_MY_RATING"; candy: number; rating: number }
  | { type: "SET_MY_RATINGS"; ratings: Record<number, number> }
  | { type: "SET_RESULTS"; results: CTResults }
  | { type: "SET_ERROR"; error: string }
  | { type: "CLEAR_ERROR" };

const initialState: CTState = {
  code: null,
  playerId: null,
  playerName: null,
  isHost: false,
  phase: null,
  players: [],
  candyCount: 15,
  currentCandy: 0,
  ratingsIn: 0,
  myRatings: {},
  results: null,
  error: null,
};

function reducer(state: CTState, action: CTAction): CTState {
  switch (action.type) {
    case "SET_GAME":
      return {
        ...state,
        code: action.code,
        playerId: action.playerId,
        playerName: action.playerName,
        isHost: action.isHost,
        phase: "lobby",
      };
    case "SET_PHASE":
      return { ...state, phase: action.phase };
    case "SET_PLAYERS":
      return { ...state, players: action.players };
    case "ADD_PLAYER":
      if (state.players.some((p) => p.id === action.player.id)) return state;
      return { ...state, players: [...state.players, action.player] };
    case "SYNC_GAME_INFO":
      return {
        ...state,
        phase: action.info.phase,
        players: action.info.players,
        candyCount: action.info.candy_count,
        currentCandy: action.info.current_candy,
        ratingsIn: action.info.ratings_in,
        results: action.info.results,
      };
    case "CANDY_CHANGED":
      return {
        ...state,
        phase: "playing",
        currentCandy: action.currentCandy,
        candyCount: action.candyCount,
        ratingsIn: action.ratingsIn,
      };
    case "SET_RATINGS_IN":
      return { ...state, ratingsIn: action.ratingsIn };
    case "SET_MY_RATING":
      return { ...state, myRatings: { ...state.myRatings, [action.candy]: action.rating } };
    case "SET_MY_RATINGS":
      return { ...state, myRatings: action.ratings };
    case "SET_RESULTS":
      return { ...state, phase: "finished", results: action.results };
    case "SET_ERROR":
      return { ...state, error: action.error };
    case "CLEAR_ERROR":
      return { ...state, error: null };
    default:
      return state;
  }
}

const CTContext = createContext<{ state: CTState; dispatch: Dispatch<CTAction> } | null>(null);

export function CTProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const value = useMemo(() => ({ state, dispatch }), [state]);
  return <CTContext.Provider value={value}>{children}</CTContext.Provider>;
}

export function useCT() {
  const ctx = useContext(CTContext);
  if (!ctx) throw new Error("useCT must be used within CTProvider");
  return ctx;
}

export function useRestoreSession(code: string | undefined) {
  const { state } = useCT();
  const { setGame } = useCTActions();
  useSessionRestore("ct", code, state.playerId, setGame);
}

export function useCTActions() {
  const { dispatch } = useCT();
  return useMemo(
    () => ({
      setGame: (code: string, playerId: string, playerName: string, isHost: boolean) =>
        dispatch({ type: "SET_GAME", code, playerId, playerName, isHost }),
      setPhase: (phase: GamePhase) => dispatch({ type: "SET_PHASE", phase }),
      setPlayers: (players: CTPlayerInfo[]) => dispatch({ type: "SET_PLAYERS", players }),
      addPlayer: (player: CTPlayerInfo) => dispatch({ type: "ADD_PLAYER", player }),
      syncGameInfo: (info: CTGameInfo) => dispatch({ type: "SYNC_GAME_INFO", info }),
      candyChanged: (currentCandy: number, candyCount: number, ratingsIn: number) =>
        dispatch({ type: "CANDY_CHANGED", currentCandy, candyCount, ratingsIn }),
      setRatingsIn: (ratingsIn: number) => dispatch({ type: "SET_RATINGS_IN", ratingsIn }),
      setMyRating: (candy: number, rating: number) =>
        dispatch({ type: "SET_MY_RATING", candy, rating }),
      setMyRatings: (ratings: Record<number, number>) =>
        dispatch({ type: "SET_MY_RATINGS", ratings }),
      setResults: (results: CTResults) => dispatch({ type: "SET_RESULTS", results }),
      setError: (error: string) => dispatch({ type: "SET_ERROR", error }),
      clearError: () => dispatch({ type: "CLEAR_ERROR" }),
    }),
    [dispatch]
  );
}
