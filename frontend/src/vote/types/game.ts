export type { GamePhase, WSEvent } from "@shared/types/game";

export const MIN_RATING = 1;
export const MAX_RATING = 10;

export interface VTPlayerInfo {
  id: string;
  name: string;
}

export interface ItemAverage {
  item: number;
  average: number | null;
  count: number;
}

export interface RaterMatch {
  player_id: string;
  player_name: string;
  similarity: number; // 0-100
  shared: number;
}

export interface Mood {
  player_names: string[];
  average: number;
}

export interface VTMoods {
  averages: Record<string, number>;
  positive: Mood | null;
  negative: Mood | null;
}

export interface VTResults {
  item_count: number;
  averages: ItemAverage[];
  matches: Record<string, RaterMatch | null>;
  moods: VTMoods;
}

export interface VTGameInfo {
  code: string;
  phase: import("@shared/types/game").GamePhase;
  players: VTPlayerInfo[];
  min_players: number;
  max_players: number;
  host_name: string;
  item_count: number;
  item_options: number[];
  current_item: number;
  voting_open: boolean;
  ratings_in: number;
  results: VTResults | null;
}
