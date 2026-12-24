import type { DesignPreview, DigitizeOptions, EditOp, ExportFormat, ImageAnalysis } from "./types";

const BASE = "/embroidery/api/em";

function form(file: File, ops: EditOp[], extra: Record<string, string> = {}): FormData {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("ops", JSON.stringify({ ops }));
  for (const [k, v] of Object.entries(extra)) fd.append(k, v);
  return fd;
}

/** Error with a stable `code` the UI translates; `message` is the English fallback. */
export class ApiError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

async function send(url: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new ApiError("network", "Couldn't reach the server.");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = body.detail;
    if (detail && typeof detail === "object" && typeof detail.code === "string") {
      throw new ApiError(detail.code, detail.message ?? detail.code);
    }
    throw new ApiError("http", typeof detail === "string" ? detail : `HTTP ${res.status}`);
  }
  return res;
}

export async function getFormats(): Promise<ExportFormat[]> {
  return (await send(`${BASE}/formats`)).json();
}

export async function preview(file: File, ops: EditOp[]): Promise<DesignPreview> {
  return (await send(`${BASE}/preview`, { method: "POST", body: form(file, ops) })).json();
}

/** Returns the edited file as a Blob plus the server-suggested filename. */
export async function exportDesign(
  file: File,
  ops: EditOp[],
  format: string
): Promise<{ blob: Blob; filename: string }> {
  const res = await send(`${BASE}/export`, { method: "POST", body: form(file, ops, { format }) });
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? `design.${format}`;
  return { blob: await res.blob(), filename };
}

function imageForm(file: File, opts: DigitizeOptions): FormData {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("options", JSON.stringify(opts));
  return fd;
}

export async function analyzeImage(file: File, opts: DigitizeOptions): Promise<ImageAnalysis> {
  return (await send(`${BASE}/image/analyze`, { method: "POST", body: imageForm(file, opts) })).json();
}

/** Converts the image to a PES file, returned as a File the editor can open. */
export async function digitizeImage(file: File, opts: DigitizeOptions): Promise<File> {
  const res = await send(`${BASE}/image/digitize`, { method: "POST", body: imageForm(file, opts) });
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? "design.pes";
  return new File([await res.blob()], filename, { type: "application/octet-stream" });
}
