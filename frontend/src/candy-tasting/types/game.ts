export type { GamePhase, WSEvent } from "@shared/types/game";

export const MIN_RATING = 1;
export const MAX_RATING = 10;

export interface CTPlayerInfo {
  id: string;
  name: string;
}

export interface CandyAverage {
  candy: number;
  average: number | null;
  count: number;
}

export interface TasteMatch {
  player_id: string;
  player_name: string;
  similarity: number; // 0-100
  shared: number;
}

export interface Mood {
  player_names: string[];
  average: number;
}

export interface CTMoods {
  averages: Record<string, number>;
  positive: Mood | null;
  negative: Mood | null;
}

export interface CTResults {
  candy_count: number;
  averages: CandyAverage[];
  matches: Record<string, TasteMatch | null>;
  moods: CTMoods;
}

export interface CTGameInfo {
  code: string;
  phase: import("@shared/types/game").GamePhase;
  players: CTPlayerInfo[];
  min_players: number;
  max_players: number;
  host_name: string;
  candy_count: number;
  candy_options: number[];
  current_candy: number;
  ratings_in: number;
  results: CTResults | null;
}
