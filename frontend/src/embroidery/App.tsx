import { useCallback, useEffect, useRef, useState } from "react";
import { exportDesign, getFormats, preview } from "./api";
import ImageStudio from "./ImageStudio";
import { I18nProvider, LanguageSelect, useI18n, type Dict } from "./i18n";
import StitchCanvas from "./StitchCanvas";
import { DEFAULT_DIGITIZE, type DesignPreview, type DigitizeOptions, type EditOp, type ExportFormat } from "./types";
import { APP_NAME, Button, ErrorBar, Section, errorText, toAppError, type AppError } from "./ui";

const ACCEPT = ".pes,.pec,.dst,.jef,.exp,.vp3,.xxx,.u01,.tbf,.pmv,.sew,.vip,.hus,.jpx,.10o,.100,.bro,.dat,.dsb,.dsz,.emd,.exy,.fxy,.gt,.inb,.ksm,.max,.mit,.new,.pcd,.pcm,.pcq,.pcs,.phb,.phc,.shv,.stc,.stx,.tap,.zhs,.zxy";
const ACCEPT_IMAGE = "image/png,image/jpeg,image/webp,image/gif,image/bmp";

type StartMode = "file" | "image";

function DropTarget({
  accept,
  icon,
  label,
  hint,
  onFile,
}: {
  accept: string;
  icon: string;
  label: string;
  hint: string;
  onFile: (f: File) => void;
}) {
  const [over, setOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
      onClick={() => inputRef.current?.click()}
      className={`w-full cursor-pointer rounded-2xl border-2 border-dashed p-12 transition ${
        over ? "border-rose-500 bg-rose-50" : "border-stone-300 bg-white hover:border-stone-400"
      }`}
    >
      <div className="text-5xl">{icon}</div>
      <div className="mt-3 font-medium text-stone-700">{label}</div>
      <div className="mt-1 text-sm text-stone-500">{hint}</div>
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFile(f);
          e.target.value = "";
        }}
      />
    </div>
  );
}

function StartPage({
  mode,
  onMode,
  onFile,
  onImage,
  error,
}: {
  mode: StartMode;
  onMode: (m: StartMode) => void;
  onFile: (f: File) => void;
  onImage: (f: File) => void;
  error: AppError | null;
}) {
  const { t } = useI18n();
  const tabs: [StartMode, string][] = [
    ["file", t.img.tabFile],
    ["image", t.img.tabImage],
  ];
  return (
    <div className="relative">
      <div className="absolute right-4 top-4">
        <LanguageSelect />
      </div>
      <div className="mx-auto flex max-w-xl flex-col items-center px-4 pt-20 text-center sm:pt-24">
        <h1 className="text-4xl font-bold text-stone-800">{APP_NAME} 🧵</h1>
        <div role="tablist" className="mt-6 grid w-full grid-cols-2 gap-1 rounded-xl bg-stone-200/70 p-1 text-sm">
          {tabs.map(([m, label]) => (
            <button
              key={m}
              role="tab"
              aria-selected={mode === m}
              onClick={() => onMode(m)}
              className={`rounded-lg px-3 py-2 font-medium transition ${
                mode === m ? "bg-white text-stone-800 shadow-sm" : "text-stone-500 hover:text-stone-700"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="mb-6 mt-4 text-stone-600">{mode === "file" ? t.tagline : t.img.imageTagline}</p>
        {mode === "file" ? (
          <DropTarget key="file" accept={ACCEPT} icon="🪡" label={t.dropHere} hint={t.maxSize} onFile={onFile} />
        ) : (
          <DropTarget
            key="image"
            accept={ACCEPT_IMAGE}
            icon="🖼️"
            label={t.img.dropImage}
            hint={t.img.imageTypes}
            onFile={onImage}
          />
        )}
        {error && <p className="mt-4 rounded-lg bg-red-50 px-4 py-2 text-sm text-red-700">{errorText(t, error)}</p>}
      </div>
    </div>
  );
}

export default function App() {
  return (
    <I18nProvider>
      <Studio />
    </I18nProvider>
  );
}

function Studio() {
  const { t, num } = useI18n();
  const [startMode, setStartMode] = useState<StartMode>("file");
  // Image → embroidery: kept after converting so the user can go back and tweak.
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imageOpts, setImageOpts] = useState<DigitizeOptions>(DEFAULT_DIGITIZE);
  const [file, setFile] = useState<File | null>(null);
  const [ops, setOps] = useState<EditOp[]>([]);
  const [design, setDesign] = useState<DesignPreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<AppError | null>(null);

  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const [progress, setProgress] = useState(1);
  const [showJumps, setShowJumps] = useState(false);
  const [dark, setDark] = useState(false);

  const [scalePct, setScalePct] = useState("100");
  const [formats, setFormats] = useState<ExportFormat[]>([]);
  const [format, setFormat] = useState("pes");
  const [downloading, setDownloading] = useState(false);

  const requestId = useRef(0);

  useEffect(() => {
    getFormats().then(setFormats).catch(() => setFormats([{ extension: "pes", label: "Brother PES" }]));
  }, []);

  // Recolored threads are named in the current language at send time, so the
  // label (and the name saved in the downloaded file) follows the selector.
  const withNames = useCallback(
    (list: EditOp[]): EditOp[] =>
      list.map((o) => (o.op === "recolor" ? { ...o, description: t.custom } : o)),
    [t.custom]
  );

  // Re-render the preview on the server whenever the file, edits or language change.
  useEffect(() => {
    if (!file) return;
    const id = ++requestId.current;
    setLoading(true);
    preview(file, withNames(ops))
      .then((d) => {
        if (id !== requestId.current) return;
        setDesign(d);
        setError(null);
      })
      .catch((e) => {
        if (id !== requestId.current) return;
        setError(toAppError(e));
        // An edit the server rejects is dropped so the design stays usable.
        if (ops.length) setOps((prev) => prev.slice(0, -1));
        else {
          setFile(null);
          setDesign(null);
        }
      })
      .finally(() => {
        if (id === requestId.current) setLoading(false);
      });
  }, [file, ops, withNames]);

  const openFile = (f: File) => {
    setError(null);
    setOps([]);
    setHidden(new Set());
    setProgress(1);
    setDesign(null);
    setFile(f);
    const ext = f.name.split(".").pop()?.toLowerCase();
    if (ext && formats.some((fm) => fm.extension === ext)) setFormat(ext);
  };

  const pushOp = useCallback((op: EditOp) => {
    setOps((prev) => {
      const last = prev[prev.length - 1];
      // Dragging a color picker fires many changes; keep one undo step per block.
      if (op.op === "recolor" && last?.op === "recolor" && last.block === op.block) {
        return [...prev.slice(0, -1), op];
      }
      return [...prev, op];
    });
    if (op.op === "delete_block") setHidden(new Set());
  }, []);

  const undo = () => {
    setOps((prev) => prev.slice(0, -1));
    setHidden(new Set());
  };

  const download = async () => {
    if (!file) return;
    setDownloading(true);
    try {
      const { blob, filename } = await exportDesign(file, withNames(ops), format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(toAppError(e));
    } finally {
      setDownloading(false);
    }
  };

  const formatLabel = (f: ExportFormat) =>
    f.extension === "svg" ? t.svgImage : f.extension === "png" ? t.pngImage : f.label;

  const startOver = () => {
    setFile(null);
    setDesign(null);
    setImageFile(null);
  };

  if (!file && imageFile) {
    return (
      <ImageStudio
        file={imageFile}
        options={imageOpts}
        onOptions={setImageOpts}
        onStartOver={startOver}
        onCreated={openFile}
      />
    );
  }

  if (!file) {
    return (
      <div className="min-h-screen font-sans">
        <StartPage
          mode={startMode}
          onMode={(m) => {
            setStartMode(m);
            setError(null);
          }}
          onFile={openFile}
          onImage={(f) => {
            setError(null);
            setImageOpts(DEFAULT_DIGITIZE);
            setImageFile(f);
          }}
          error={error}
        />
      </div>
    );
  }

  const total = design?.stitch_count ?? 0;
  const limit = progress >= 1 ? Infinity : Math.round(progress * total);
  const scaleNum = Number(scalePct) / 100;
  const scaleValid = Number.isFinite(scaleNum) && scaleNum > 0.1 && scaleNum <= 5 && scaleNum !== 1;
  const mm = (v: number) => num(Math.round(v * 10) / 10);

  return (
    <div className="flex min-h-screen flex-col font-sans lg:h-screen">
      <header className="flex flex-wrap items-center gap-3 border-b border-stone-200 bg-white px-4 py-3">
        <a href="/" className="text-stone-400 hover:text-stone-600" title={t.home} aria-label={t.home}>
          ←
        </a>
        <h1 className="text-lg font-bold">{APP_NAME} 🧵</h1>
        <span className="truncate text-sm text-stone-500">{file.name}</span>
        {loading && <span className="text-sm text-stone-400">{t.rendering}</span>}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <LanguageSelect />
          <Button onClick={() => openFile(file)} disabled={!ops.length} title={t.resetTitle}>
            {t.reset}
          </Button>
          {imageFile && (
            <Button
              onClick={() => {
                setFile(null);
                setDesign(null);
              }}
            >
              ← {t.img.backToImage}
            </Button>
          )}
          <Button onClick={startOver}>{t.openAnother}</Button>
        </div>
      </header>

      {error && <ErrorBar text={errorText(t, error)} onClose={() => setError(null)} closeLabel={t.dismiss} />}

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* Canvas */}
        <div className="flex min-h-0 flex-1 flex-col p-4">
          <div className="relative aspect-square max-h-[70vh] w-full overflow-hidden rounded-xl border border-stone-200 shadow-inner lg:aspect-auto lg:max-h-none lg:flex-1">
            {design ? (
              <StitchCanvas design={design} hidden={hidden} limit={limit} showJumps={showJumps} dark={dark} />
            ) : (
              <div className="flex h-full items-center justify-center text-stone-400">{t.loading}</div>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-stone-600">
            <label className="flex w-full min-w-0 items-center gap-2 sm:w-auto sm:flex-1">
              <span className="whitespace-nowrap">{t.sewOut}</span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.001}
                value={progress}
                onChange={(e) => setProgress(Number(e.target.value))}
                className="min-w-0 flex-1 accent-rose-700"
              />
              <span className="whitespace-nowrap text-right tabular-nums text-stone-500">
                {num(Math.min(Math.round(progress * total), total))} / {num(total)}
              </span>
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={showJumps} onChange={(e) => setShowJumps(e.target.checked)} />
              {t.showJumps}
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={dark} onChange={(e) => setDark(e.target.checked)} />
              {t.darkFabric}
            </label>
          </div>
        </div>

        {/* Side panel */}
        <aside className="flex w-full flex-col gap-4 overflow-y-auto border-stone-200 p-4 lg:w-96 lg:border-l">
          {design && (
            <Section title={t.design}>
              <dl className="grid grid-cols-2 gap-y-1 text-sm">
                <dt className="text-stone-500">{t.name}</dt>
                <dd>
                  <input
                    key={design.name}
                    defaultValue={design.name}
                    maxLength={64}
                    aria-label={t.name}
                    onBlur={(e) => {
                      const v = e.target.value.trim();
                      if (v && v !== design.name) pushOp({ op: "rename", name: v });
                    }}
                    className="w-full rounded border border-transparent px-1 hover:border-stone-300 focus:border-stone-400 focus:outline-none"
                  />
                </dd>
                <dt className="text-stone-500">{t.size}</dt>
                <dd className="px-1">
                  {mm(design.width_mm)} × {mm(design.height_mm)} mm
                </dd>
                <dt className="text-stone-500">{t.stitches}</dt>
                <dd className="px-1">{num(design.stitch_count)}</dd>
                <dt className="text-stone-500">{t.colors}</dt>
                <dd className="px-1">{num(design.blocks.length)}</dd>
                <dt className="text-stone-500">{t.trimsJumps}</dt>
                <dd className="px-1">
                  {num(design.trim_count)} / {num(design.jump_count)}
                </dd>
                {design.hoop && (
                  <>
                    <dt className="text-stone-500">{t.hoop}</dt>
                    <dd className="px-1">{design.hoop}</dd>
                  </>
                )}
              </dl>
            </Section>
          )}

          <Section title={t.transform}>
            <div className="grid grid-cols-4 gap-2">
              <Button onClick={() => pushOp({ op: "rotate", degrees: -90 })} title={t.rotateLeft}>
                ⟲ 90°
              </Button>
              <Button onClick={() => pushOp({ op: "rotate", degrees: 90 })} title={t.rotateRight}>
                ⟳ 90°
              </Button>
              <Button onClick={() => pushOp({ op: "flip", axis: "horizontal" })} title={t.mirrorH}>
                ⇆
              </Button>
              <Button onClick={() => pushOp({ op: "flip", axis: "vertical" })} title={t.mirrorV}>
                ⇅
              </Button>
            </div>
            <div className="mt-3 flex items-center gap-2 text-sm">
              <span className="text-stone-500">{t.resize}</span>
              <input
                type="number"
                min={20}
                max={500}
                value={scalePct}
                aria-label={t.resize}
                onChange={(e) => setScalePct(e.target.value)}
                className="w-20 rounded-lg border border-stone-300 px-2 py-1.5"
              />
              <span className="text-stone-500">%</span>
              <Button
                disabled={!scaleValid}
                onClick={() => {
                  pushOp({ op: "scale", factor: scaleNum });
                  setScalePct("100");
                }}
              >
                {t.apply}
              </Button>
            </div>
            {design && scaleValid && (
              <p className="mt-1 text-xs text-stone-500">
                → {mm(design.width_mm * scaleNum)} × {mm(design.height_mm * scaleNum)} mm
              </p>
            )}
            <p className="mt-2 text-xs text-stone-400">{t.resizeNote}</p>
          </Section>

          {design && (
            <Section
              title={t.threadColors}
              right={<span className="text-right text-xs text-stone-400">{t.inSewingOrder}</span>}
            >
              <ul className="flex flex-col gap-2">
                {design.blocks.map((b, i) => (
                  <li key={i} className={`flex items-center gap-3 ${hidden.has(i) ? "opacity-40" : ""}`}>
                    <span className="w-4 text-right text-xs text-stone-400">{i + 1}</span>
                    <label
                      className="relative h-8 w-8 shrink-0 cursor-pointer rounded-md border border-stone-300 shadow-sm"
                      style={{ background: b.color }}
                      title={t.changeColor}
                    >
                      <input
                        type="color"
                        value={b.color}
                        aria-label={t.changeColor}
                        onChange={(e) =>
                          pushOp({ op: "recolor", block: i, color: e.target.value })
                        }
                        className="absolute inset-0 cursor-pointer opacity-0"
                      />
                    </label>
                    <div className="min-w-0 flex-1 text-sm">
                      <div className="truncate">
                        {b.description || b.color}
                        {b.catalog_number && <span className="text-stone-400"> #{b.catalog_number}</span>}
                      </div>
                      <div className="truncate text-xs text-stone-400">
                        {t.stitchCount(num(b.stitch_count))}
                        {b.brand ? ` · ${b.brand}` : ""}
                      </div>
                    </div>
                    <button
                      type="button"
                      title={hidden.has(i) ? t.showInPreview : t.hideInPreview}
                      aria-label={hidden.has(i) ? t.showInPreview : t.hideInPreview}
                      onClick={() =>
                        setHidden((prev) => {
                          const next = new Set(prev);
                          if (next.has(i)) next.delete(i);
                          else next.add(i);
                          return next;
                        })
                      }
                      className="rounded px-1.5 py-1 text-stone-400 hover:bg-stone-100 hover:text-stone-700"
                    >
                      {hidden.has(i) ? "◌" : "◉"}
                    </button>
                    <button
                      type="button"
                      title={t.deleteBlock}
                      aria-label={t.deleteBlock}
                      disabled={design.blocks.length <= 1}
                      onClick={() => pushOp({ op: "delete_block", block: i })}
                      className="rounded px-1.5 py-1 text-stone-400 hover:bg-red-50 hover:text-red-700 disabled:opacity-30"
                    >
                      🗑
                    </button>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          <Section
            title={t.edits}
            right={
              <Button onClick={undo} disabled={!ops.length}>
                {t.undo}
              </Button>
            }
          >
            {ops.length ? (
              <ol className="list-inside list-decimal text-sm text-stone-600">
                {ops.map((op, i) => (
                  <li key={i}>{describeOp(t, op)}</li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-stone-400">{t.noEdits}</p>
            )}
          </Section>

          <Section title={t.download}>
            <div className="flex gap-2">
              <select
                value={format}
                aria-label={t.download}
                onChange={(e) => setFormat(e.target.value)}
                className="min-w-0 flex-1 rounded-lg border border-stone-300 bg-white px-2 py-2 text-sm"
              >
                {formats.map((f) => (
                  <option key={f.extension} value={f.extension}>
                    {formatLabel(f)} (.{f.extension})
                  </option>
                ))}
              </select>
              <Button variant="primary" onClick={download} disabled={downloading || !design}>
                {downloading ? t.saving : t.download}
              </Button>
            </div>
            {format === "dst" && <p className="mt-2 text-xs text-stone-400">{t.dstNote}</p>}
          </Section>
        </aside>
      </div>
    </div>
  );
}

function describeOp(t: Dict, op: EditOp): string {
  switch (op.op) {
    case "recolor":
      return t.opRecolor(op.block + 1, op.color);
    case "delete_block":
      return t.opDelete(op.block + 1);
    case "rotate":
      return op.degrees > 0 ? t.opRotateRight(op.degrees) : t.opRotateLeft(Math.abs(op.degrees));
    case "flip":
      return op.axis === "horizontal" ? t.opMirrorH : t.opMirrorV;
    case "scale":
      return t.opResize(Math.round(op.factor * 100));
    case "rename":
      return t.opRename(op.name);
  }
}
