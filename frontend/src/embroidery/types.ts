/** Stitch commands as sent by the backend (pyembroidery constants). */
export const STITCH = 0;
export const JUMP = 1;
export const TRIM = 2;

export interface ColorBlock {
  color: string;
  description: string | null;
  catalog_number: string | null;
  brand: string | null;
  stitch_count: number;
  /** Flat [x, y, cmd, x, y, cmd, ...] in 1/10 mm. */
  stitches: number[];
}

export interface DesignPreview {
  name: string;
  hoop: string | null;
  bounds: [number, number, number, number];
  width_mm: number;
  height_mm: number;
  stitch_count: number;
  jump_count: number;
  trim_count: number;
  blocks: ColorBlock[];
}

export type EditOp =
  | { op: "recolor"; block: number; color: string; description?: string }
  | { op: "delete_block"; block: number }
  | { op: "rotate"; degrees: number }
  | { op: "flip"; axis: "horizontal" | "vertical" }
  | { op: "scale"; factor: number }
  | { op: "rename"; name: string };

export interface ExportFormat {
  extension: string;
  label: string;
}

// --- Image → embroidery ---------------------------------------------------

export type BackgroundMode = "keep" | "outside" | "all";
export type OutlineStyle = "bold" | "fine" | "off";

export interface DigitizeOptions {
  /** null = let the server pick the number of thread colors. */
  colors: number | null;
  width_mm: number;
  spacing_mm: number;
  angle: number;
  /** auto = long shapes are filled along their length; `angle` is used for the rest. */
  direction: "auto" | "fixed";
  /** Sparse cross layer under every fill, for better coverage. */
  underlay: boolean;
  background: BackgroundMode;
  /** Thin strokes: bold = triple stitch, fine = single run, off = filled like areas. */
  outlines: OutlineStyle;
}

export const DEFAULT_DIGITIZE: DigitizeOptions = {
  colors: null,
  width_mm: 80,
  spacing_mm: 0.4,
  angle: 45,
  direction: "auto",
  underlay: true,
  background: "outside",
  outlines: "bold",
};

export interface ImageWarning {
  code: string;
  value?: number;
}

export interface ImageAnalysis {
  width_mm: number;
  height_mm: number;
  hoop: string | null;
  colors_used: number;
  suggested_colors: number;
  auto_colors: boolean;
  /** Largest first; `shades` are the image colors merged into this thread. */
  palette: { color: string; thread: string; area_pct: number; shades: string[]; line_mm: number }[];
  /** Perceptually distinct colors found before capping at 12. */
  distinct_colors: number;
  regions: number;
  thin_pct: number;
  lost_pct: number;
  specks_merged: number;
  color_error: number;
  photo_like: boolean;
  est_stitches: number;
  trims: number;
  /** Needle moves without sewing, and how much of that thread nothing later covers. */
  jumps: number;
  jump_mm: number;
  exposed_jump_mm: number;
  /** Thin strokes sewn as outline stitches, and their total length. */
  lines: number;
  line_mm: number;
  est_minutes: number;
  warnings: ImageWarning[];
  verdict: "good" | "fair" | "poor";
  /** PNG data URL of the color regions. */
  preview: string;
}
