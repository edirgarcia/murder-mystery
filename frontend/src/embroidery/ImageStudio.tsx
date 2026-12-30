import { useEffect, useRef, useState } from "react";
import { analyzeImage, digitizeImage } from "./api";
import { LanguageSelect, useI18n } from "./i18n";
import type { BackgroundMode, DigitizeOptions, ImageAnalysis, OutlineStyle } from "./types";
import { APP_NAME, Button, ErrorBar, Section, errorText, toAppError, type AppError } from "./ui";

interface Props {
  file: File;
  options: DigitizeOptions;
  onOptions: (o: DigitizeOptions) => void;
  onStartOver: () => void;
  onCreated: (pes: File) => void;
}

const DENSITIES = [
  { spacing: 0.5, key: "densityLight" },
  { spacing: 0.4, key: "densityNormal" },
  { spacing: 0.33, key: "densityDense" },
] as const;

const ANGLES = [0, 45, 90, 135];

const OUTLINES = [
  { value: "bold", key: "outlinesBold" },
  { value: "fine", key: "outlinesFine" },
  { value: "off", key: "outlinesOff" },
] as const satisfies readonly { value: OutlineStyle; key: string }[];

const VERDICT_STYLE = {
  good: "bg-emerald-50 border-emerald-200 text-emerald-800",
  fair: "bg-amber-50 border-amber-200 text-amber-800",
  poor: "bg-red-50 border-red-200 text-red-800",
};
const VERDICT_ICON = { good: "✓", fair: "!", poor: "✕" };

/** Checkerboard so transparent areas read as "no stitches". */
const CHECKER = {
  backgroundImage:
    "linear-gradient(45deg,#e7e5e4 25%,transparent 25%),linear-gradient(-45deg,#e7e5e4 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#e7e5e4 75%),linear-gradient(-45deg,transparent 75%,#e7e5e4 75%)",
  backgroundSize: "16px 16px",
  backgroundPosition: "0 0,0 8px,8px -8px,-8px 0",
};

export default function ImageStudio({ file, options, onOptions, onStartOver, onCreated }: Props) {
  const { t, num } = useI18n();
  const [analysis, setAnalysis] = useState<ImageAnalysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<AppError | null>(null);
  const [creating, setCreating] = useState(false);
  const [widthStr, setWidthStr] = useState(String(options.width_mm));
  const [originalUrl, setOriginalUrl] = useState<string | null>(null);
  const requestId = useRef(0);

  useEffect(() => {
    const url = URL.createObjectURL(file);
    setOriginalUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  // Re-analyze shortly after settings stop changing.
  useEffect(() => {
    const id = ++requestId.current;
    setAnalyzing(true);
    const timer = setTimeout(() => {
      analyzeImage(file, options)
        .then((a) => {
          if (id !== requestId.current) return;
          setAnalysis(a);
          setError(null);
        })
        .catch((e) => {
          if (id === requestId.current) setError(toAppError(e));
        })
        .finally(() => {
          if (id === requestId.current) setAnalyzing(false);
        });
    }, 350);
    return () => clearTimeout(timer);
  }, [file, options]);

  const set = (patch: Partial<DigitizeOptions>) => onOptions({ ...options, ...patch });

  const create = async () => {
    setCreating(true);
    try {
      onCreated(await digitizeImage(file, options));
    } catch (e) {
      setError(toAppError(e));
    } finally {
      setCreating(false);
    }
  };

  const widthNum = Number(widthStr);
  const widthValid = Number.isFinite(widthNum) && widthNum >= 10 && widthNum <= 300;
  const mm = (v: number) => num(Math.round(v * 10) / 10);

  return (
    <div className="flex min-h-screen flex-col font-sans lg:h-screen">
      <header className="flex flex-wrap items-center gap-3 border-b border-stone-200 bg-white px-4 py-3">
        <button
          onClick={onStartOver}
          className="text-stone-400 hover:text-stone-600"
          title={t.img.startOver}
          aria-label={t.img.startOver}
        >
          ←
        </button>
        <h1 className="text-lg font-bold">{APP_NAME} 🧵</h1>
        <span className="truncate text-sm text-stone-500">{file.name}</span>
        {analyzing && <span className="text-sm text-stone-400">{t.img.analyzing}</span>}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <LanguageSelect />
          <Button onClick={onStartOver}>{t.img.startOver}</Button>
        </div>
      </header>

      {error && <ErrorBar text={errorText(t, error)} onClose={() => setError(null)} closeLabel={t.dismiss} />}

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* Original vs. thread-color regions */}
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 p-4 sm:grid-cols-2">
          {[
            { label: t.img.original, src: originalUrl },
            { label: t.img.stitchColors, src: analysis?.preview ?? null },
          ].map(({ label, src }) => (
            <figure key={label} className="flex min-h-0 flex-col">
              <figcaption className="mb-2 text-xs font-semibold uppercase tracking-wider text-stone-500">
                {label}
              </figcaption>
              <div
                className="relative flex aspect-square flex-1 items-center justify-center overflow-hidden rounded-xl border border-stone-200 bg-white p-3 sm:aspect-auto sm:min-h-[300px]"
                style={CHECKER}
              >
                {src ? (
                  <img
                    src={src}
                    alt={label}
                    className="max-h-full max-w-full object-contain"
                    style={{ imageRendering: label === t.img.stitchColors ? "pixelated" : "auto" }}
                  />
                ) : (
                  <span className="text-stone-400">{t.loading}</span>
                )}
              </div>
            </figure>
          ))}
        </div>

        <aside className="flex w-full flex-col gap-4 overflow-y-auto border-stone-200 p-4 lg:w-96 lg:border-l">
          <Section title={t.img.settings}>
            <div className="flex flex-col gap-4 text-sm">
              <label className="flex flex-col gap-1">
                <span className="text-stone-500">{t.img.width}</span>
                <span className="flex items-center gap-2">
                  <input
                    type="number"
                    min={10}
                    max={300}
                    value={widthStr}
                    onChange={(e) => {
                      setWidthStr(e.target.value);
                      const v = Number(e.target.value);
                      if (Number.isFinite(v) && v >= 10 && v <= 300) set({ width_mm: v });
                    }}
                    className={`w-24 rounded-lg border px-2 py-1.5 ${widthValid ? "border-stone-300" : "border-red-400"}`}
                  />
                  <span className="text-stone-500">mm</span>
                </span>
                {analysis && (
                  <span className="text-xs text-stone-400">{t.img.heightFollows(mm(analysis.height_mm))}</span>
                )}
              </label>

              <div className="flex flex-col gap-1">
                <span className="flex items-center justify-between text-stone-500">
                  {t.img.colors}
                  <label className="flex items-center gap-1.5 text-stone-600">
                    <input
                      type="checkbox"
                      checked={options.colors === null}
                      onChange={(e) =>
                        set({ colors: e.target.checked ? null : analysis?.colors_used ?? 4 })
                      }
                    />
                    {t.img.auto}
                  </label>
                </span>
                <span className="flex items-center gap-2">
                  <input
                    type="range"
                    min={1}
                    max={12}
                    value={options.colors ?? analysis?.colors_used ?? 4}
                    disabled={options.colors === null}
                    onChange={(e) => set({ colors: Number(e.target.value) })}
                    aria-label={t.img.colors}
                    className="flex-1 accent-rose-700 disabled:opacity-40"
                  />
                  <span className="w-6 text-right tabular-nums">{options.colors ?? analysis?.colors_used ?? "–"}</span>
                </span>
              </div>

              <div className="flex flex-col gap-1">
                <span className="text-stone-500">{t.img.density}</span>
                <div className="grid grid-cols-3 gap-1 rounded-lg bg-stone-100 p-1">
                  {DENSITIES.map((d) => (
                    <button
                      key={d.spacing}
                      type="button"
                      onClick={() => set({ spacing_mm: d.spacing })}
                      className={`rounded-md px-2 py-1.5 ${
                        options.spacing_mm === d.spacing ? "bg-white font-medium shadow-sm" : "text-stone-500"
                      }`}
                    >
                      {t.img[d.key]}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex flex-col gap-1">
                <span className="text-stone-500">{t.img.angle}</span>
                <div className="grid grid-cols-4 gap-1 rounded-lg bg-stone-100 p-1">
                  {ANGLES.map((a) => (
                    <button
                      key={a}
                      type="button"
                      onClick={() => set({ angle: a })}
                      title={`${a}°`}
                      className={`flex items-center justify-center rounded-md py-1.5 ${
                        options.angle === a ? "bg-white shadow-sm" : "text-stone-400"
                      }`}
                    >
                      {/* Y points down in both stitch and screen space, so a positive angle is clockwise. */}
                      <span className="inline-block" style={{ transform: `rotate(${a}deg)` }}>
                        ⟷
                      </span>
                    </button>
                  ))}
                </div>
                <label className="mt-1 flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={options.direction === "auto"}
                    onChange={(e) => set({ direction: e.target.checked ? "auto" : "fixed" })}
                  />
                  <span>{t.img.followShape}</span>
                </label>
                <span className="text-xs text-stone-400">{t.img.followShapeHint}</span>
              </div>

              <div className="flex flex-col gap-1">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={options.underlay}
                    onChange={(e) => set({ underlay: e.target.checked })}
                  />
                  <span>{t.img.underlay}</span>
                </label>
                <span className="text-xs text-stone-400">{t.img.underlayHint}</span>
              </div>

              <label className="flex flex-col gap-1">
                <span className="text-stone-500">{t.img.background}</span>
                <select
                  value={options.background}
                  onChange={(e) => set({ background: e.target.value as BackgroundMode })}
                  className="rounded-lg border border-stone-300 bg-white px-2 py-1.5"
                >
                  <option value="outside">{t.img.bgOutside}</option>
                  <option value="all">{t.img.bgAll}</option>
                  <option value="keep">{t.img.bgKeep}</option>
                </select>
                <span className="text-xs text-stone-400">{t.img.bgHint}</span>
              </label>

              <div className="flex flex-col gap-1">
                <span className="text-stone-500">{t.img.outlines}</span>
                <div className="grid grid-cols-3 gap-1 rounded-lg bg-stone-100 p-1">
                  {OUTLINES.map((o) => (
                    <button
                      key={o.value}
                      type="button"
                      onClick={() => set({ outlines: o.value })}
                      className={`rounded-md px-2 py-1.5 ${
                        options.outlines === o.value ? "bg-white font-medium shadow-sm" : "text-stone-500"
                      }`}
                    >
                      {t.img[o.key]}
                    </button>
                  ))}
                </div>
                <span className="text-xs text-stone-400">{t.img.outlinesHint}</span>
              </div>
            </div>
          </Section>

          {analysis && <Report analysis={analysis} />}

          <div className="flex flex-col gap-2">
            <Button variant="primary" onClick={create} disabled={creating || !analysis || !widthValid} className="py-3">
              {creating ? t.img.creating : t.img.create}
            </Button>
            <p className="text-center text-xs text-stone-400">{t.img.createNote}</p>
          </div>
        </aside>
      </div>
    </div>
  );
}

function Report({ analysis: a }: { analysis: ImageAnalysis }) {
  const { t, num } = useI18n();
  const mm = (v: number) => num(Math.round(v * 10) / 10);
  const pct = (v: number) => `${num(Math.round(v))} %`;
  const rows: [string, string][] = [
    [t.img.size, `${mm(a.width_mm)} × ${mm(a.height_mm)} mm`],
    [t.img.hoop, a.hoop ? t.img.fitsHoop(a.hoop) : t.img.noHoop],
    [
      t.img.colorsUsed,
      a.colors_used < a.suggested_colors
        ? `${num(a.colors_used)} (${t.img.suggested(a.suggested_colors)})`
        : num(a.colors_used),
    ],
    [t.img.shapes, num(a.regions)],
    [t.img.fineDetail, pct(a.thin_pct)],
    [t.img.detailLost, pct(a.lost_pct)],
    [t.img.stitches, num(a.est_stitches)],
    [t.img.trims, num(a.trims)],
    [
      t.img.jumps,
      a.jumps === 0
        ? t.img.jumpsNone
        : a.exposed_jump_mm > 0
          ? t.img.jumpsToCut(num(a.jumps), num(a.exposed_jump_mm))
          : t.img.jumpsHidden(num(a.jumps)),
    ],
    ...(a.lines > 0 ? [[t.img.outlines, t.img.linesValue(a.lines, num(a.line_mm))] as [string, string]] : []),
    [t.img.time, t.img.minutes(num(a.est_minutes))],
  ];

  return (
    <Section title={t.img.report}>
      <div className={`flex gap-3 rounded-lg border p-3 ${VERDICT_STYLE[a.verdict]}`}>
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-white/70 text-sm font-bold">
          {VERDICT_ICON[a.verdict]}
        </span>
        <div>
          <div className="font-semibold">{t.img.verdict[a.verdict]}</div>
          <div className="text-sm opacity-80">{t.img.verdictHint[a.verdict]}</div>
        </div>
      </div>

      {a.warnings.length > 0 && (
        <ul className="mt-3 flex flex-col gap-2 text-sm text-stone-700">
          {a.warnings.map((w) => (
            <li key={w.code} className="flex gap-2">
              <span className="text-amber-600">•</span>
              <span>{t.img.warn[w.code]?.(w.value ?? 0) ?? w.code}</span>
            </li>
          ))}
        </ul>
      )}

      <dl className="mt-4 grid grid-cols-2 gap-y-1 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-stone-500">{k}</dt>
            <dd className="text-right tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>

      <h3 className="mb-2 mt-4 text-xs font-semibold uppercase tracking-wider text-stone-500">{t.img.palette}</h3>
      <ul className="flex flex-col gap-1.5">
        {a.palette.map((p) => (
          <li key={p.color} className="text-sm">
            <div className="flex items-center gap-2">
              <span className="h-5 w-5 shrink-0 rounded border border-stone-300" style={{ background: p.color }} />
              <span className="flex-1 truncate">{p.thread}</span>
              <span className="tabular-nums text-stone-400">{pct(p.area_pct)}</span>
            </div>
            {p.line_mm > 0 && (
              <div className="ml-7 mt-0.5 text-xs text-stone-400">{t.img.lineLength(num(p.line_mm))}</div>
            )}
            {p.shades.length > 1 && (
              <div className="ml-7 mt-1 flex items-center gap-1.5 text-xs text-stone-400">
                <span className="flex">
                  {p.shades.map((sh) => (
                    <span
                      key={sh}
                      title={sh}
                      className="-mr-1 h-3.5 w-3.5 rounded-full border border-white"
                      style={{ background: sh }}
                    />
                  ))}
                </span>
                <span className="ml-1.5">{t.img.shadesMerged(p.shades.length)}</span>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Section>
  );
}
