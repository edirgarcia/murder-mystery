import { useEffect, useRef } from "react";
import { JUMP, STITCH, type DesignPreview } from "./types";

interface Props {
  design: DesignPreview;
  hidden: Set<number>;
  /** Draw only the first N stitches overall (sew-out simulation). */
  limit: number;
  showJumps: boolean;
  dark: boolean;
}

const THREAD_MM = 0.4;

export default function StitchCanvas({ design, hidden, limit, showJumps, dark }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const wrap = wrapRef.current;
    if (!canvas || !wrap) return;

    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const cssW = wrap.clientWidth;
      const cssH = wrap.clientHeight;
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
      canvas.style.width = `${cssW}px`;
      canvas.style.height = `${cssH}px`;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = dark ? "#1c1917" : "#fafaf9";
      ctx.fillRect(0, 0, cssW, cssH);

      const [minX, minY, maxX, maxY] = design.bounds;
      const w = Math.max(maxX - minX, 1);
      const h = Math.max(maxY - minY, 1);
      const pad = 24;
      const scale = Math.min((cssW - pad * 2) / w, (cssH - pad * 2) / h);
      const offX = (cssW - w * scale) / 2 - minX * scale;
      const offY = (cssH - h * scale) / 2 - minY * scale;
      const tx = (x: number) => x * scale + offX;
      const ty = (y: number) => y * scale + offY;

      // 10 mm grid for a sense of scale.
      ctx.strokeStyle = dark ? "rgba(255,255,255,0.06)" : "rgba(0,0,0,0.06)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let gx = Math.ceil(minX / 100) * 100; gx <= maxX; gx += 100) {
        ctx.moveTo(tx(gx), ty(minY));
        ctx.lineTo(tx(gx), ty(maxY));
      }
      for (let gy = Math.ceil(minY / 100) * 100; gy <= maxY; gy += 100) {
        ctx.moveTo(tx(minX), ty(gy));
        ctx.lineTo(tx(maxX), ty(gy));
      }
      ctx.stroke();

      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      const threadWidth = Math.max(THREAD_MM * 10 * scale, 0.75);
      let remaining = limit;

      design.blocks.forEach((block, bi) => {
        if (remaining <= 0) return;
        const s = block.stitches;
        const stitchPath = new Path2D();
        const jumpPath = new Path2D();
        let px = NaN;
        let py = NaN;
        for (let i = 0; i < s.length && remaining > 0; i += 3) {
          const x = tx(s[i]);
          const y = ty(s[i + 1]);
          const cmd = s[i + 2];
          if (cmd === STITCH && !Number.isNaN(px)) {
            stitchPath.moveTo(px, py);
            stitchPath.lineTo(x, y);
            remaining--;
          } else if (cmd === JUMP && !Number.isNaN(px)) {
            jumpPath.moveTo(px, py);
            jumpPath.lineTo(x, y);
          }
          px = x;
          py = y;
        }
        if (hidden.has(bi)) return;
        // A darker underlay gives the thread a little depth.
        ctx.strokeStyle = "rgba(0,0,0,0.25)";
        ctx.lineWidth = threadWidth + 0.6;
        ctx.stroke(stitchPath);
        ctx.strokeStyle = block.color;
        ctx.lineWidth = threadWidth;
        ctx.stroke(stitchPath);
        if (showJumps) {
          ctx.save();
          ctx.setLineDash([3, 3]);
          ctx.strokeStyle = dark ? "rgba(255,255,255,0.5)" : "rgba(0,0,0,0.45)";
          ctx.lineWidth = 0.75;
          ctx.stroke(jumpPath);
          ctx.restore();
        }
      });
    };

    draw();
    const ro = new ResizeObserver(draw);
    ro.observe(wrap);
    return () => ro.disconnect();
  }, [design, hidden, limit, showJumps, dark]);

  return (
    <div ref={wrapRef} className="relative h-full w-full">
      <canvas ref={canvasRef} className="absolute inset-0" />
    </div>
  );
}
