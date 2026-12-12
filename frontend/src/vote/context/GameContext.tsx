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
import type { VTGameInfo, VTPlayerInfo, VTResults } from "../types/game";

interface VTState {
  code: string | null;
  playerId: string | null;
  playerName: string | null;
  isHost: boolean;
  phase: GamePhase | null;
  players: VTPlayerInfo[];
  itemCount: number;
  currentItem: number;
  votingOpen: boolean;
  ratingsIn: number;
  myRatings: Record<number, number>;
  results: VTResults | null;
  error: string | null;
}

type VTAction =
  | { type: "SET_GAME"; code: string; playerId: string; playerName: string; isHost: boolean }
  | { type: "SET_PHASE"; phase: GamePhase }
  | { type: "SET_PLAYERS"; players: VTPlayerInfo[] }
  | { type: "ADD_PLAYER"; player: VTPlayerInfo }
  | { type: "SYNC_GAME_INFO"; info: VTGameInfo }
  | { type: "ITEM_CHANGED"; currentItem: number; itemCount: number; ratingsIn: number; votingOpen: boolean }
  | { type: "VOTING_OPEN" }
  | { type: "SET_RATINGS_IN"; ratingsIn: number }
  | { type: "SET_MY_RATING"; item: number; rating: number }
  | { type: "SET_MY_RATINGS"; ratings: Record<number, number> }
  | { type: "SET_RESULTS"; results: VTResults }
  | { type: "SET_ERROR"; error: string }
  | { type: "CLEAR_ERROR" };

const initialState: VTState = {
  code: null,
  playerId: null,
  playerName: null,
  isHost: false,
  phase: null,
  players: [],
  itemCount: 5,
  currentItem: 0,
  votingOpen: false,
  ratingsIn: 0,
  myRatings: {},
  results: null,
  error: null,
};

function reducer(state: VTState, action: VTAction): VTState {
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
        itemCount: action.info.item_count,
        currentItem: action.info.current_item,
        votingOpen: action.info.voting_open,
        ratingsIn: action.info.ratings_in,
        results: action.info.results,
      };
    case "ITEM_CHANGED":
      return {
        ...state,
        phase: "playing",
        currentItem: action.currentItem,
        itemCount: action.itemCount,
        ratingsIn: action.ratingsIn,
        votingOpen: action.votingOpen,
      };
    case "VOTING_OPEN":
      return { ...state, votingOpen: true };
    case "SET_RATINGS_IN":
      return { ...state, ratingsIn: action.ratingsIn };
    case "SET_MY_RATING":
      return { ...state, myRatings: { ...state.myRatings, [action.item]: action.rating } };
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

const VTContext = createContext<{ state: VTState; dispatch: Dispatch<VTAction> } | null>(null);

export function VTProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const value = useMemo(() => ({ state, dispatch }), [state]);
  return <VTContext.Provider value={value}>{children}</VTContext.Provider>;
}

export function useVT() {
  const ctx = useContext(VTContext);
  if (!ctx) throw new Error("useVT must be used within VTProvider");
  return ctx;
}

export function useRestoreSession(code: string | undefined) {
  const { state } = useVT();
  const { setGame } = useCTActions();
  useSessionRestore("vt", code, state.playerId, setGame);
}

export function useCTActions() {
  const { dispatch } = useVT();
  return useMemo(
    () => ({
      setGame: (code: string, playerId: string, playerName: string, isHost: boolean) =>
        dispatch({ type: "SET_GAME", code, playerId, playerName, isHost }),
      setPhase: (phase: GamePhase) => dispatch({ type: "SET_PHASE", phase }),
      setPlayers: (players: VTPlayerInfo[]) => dispatch({ type: "SET_PLAYERS", players }),
      addPlayer: (player: VTPlayerInfo) => dispatch({ type: "ADD_PLAYER", player }),
      syncGameInfo: (info: VTGameInfo) => dispatch({ type: "SYNC_GAME_INFO", info }),
      itemChanged: (currentItem: number, itemCount: number, ratingsIn: number, votingOpen: boolean) =>
        dispatch({ type: "ITEM_CHANGED", currentItem, itemCount, ratingsIn, votingOpen }),
      votingOpened: () => dispatch({ type: "VOTING_OPEN" }),
      setRatingsIn: (ratingsIn: number) => dispatch({ type: "SET_RATINGS_IN", ratingsIn }),
      setMyRating: (item: number, rating: number) =>
        dispatch({ type: "SET_MY_RATING", item, rating }),
      setMyRatings: (ratings: Record<number, number>) =>
        dispatch({ type: "SET_MY_RATINGS", ratings }),
      setResults: (results: VTResults) => dispatch({ type: "SET_RESULTS", results }),
      setError: (error: string) => dispatch({ type: "SET_ERROR", error }),
      clearError: () => dispatch({ type: "CLEAR_ERROR" }),
    }),
    [dispatch]
  );
}
