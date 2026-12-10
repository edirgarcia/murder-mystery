export type { GamePhase, WSEvent } from "@shared/types/game";

export interface AWPlayerInfo {
  id: string;
  number: number;
}

export interface AWCategory {
  id: string;
  label: string;
  emoji: string;
  description: string;
}

export interface TallyRow {
  number: number;
  votes: number;
}

export interface AWCategoryResult extends AWCategory {
  winners: number[];
  votes: number;
  total_votes: number;
  tally: TallyRow[];
}

export interface AWGameInfo {
  code: string;
  phase: import("@shared/types/game").GamePhase;
  players: AWPlayerInfo[];
  min_players: number;
  max_players: number;
  host_name: string;
  categories: AWCategory[];
  ballots_in: number;
  total_awards: number;
  revealed: number;
  results: AWCategoryResult[] | null;
}
