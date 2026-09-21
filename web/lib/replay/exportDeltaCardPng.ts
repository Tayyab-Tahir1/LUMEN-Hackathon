import type { DeltaCardText } from "./replayView";

const WIDTH = 640;
const HEADER_Y = 78;
const LINE_HEIGHT = 44;
const MUTED_LINE_HEIGHT = 26;
const FOOTER_PADDING = 40;
const STATUS_GOOD = "#2fa84f";
const STATUS_CRIT = "#e0474a";
const SHELTERED_COLOR = "#8ad6ea";
const MUTED_COLOR = "#7c8797";

interface CardLine {
  text: string;
  color: string;
  muted?: boolean;
}

/**
 * Renders the headline delta card to a canvas and triggers a PNG download -- per
 * docs/briefs/S8-lumen-web.md item 1 ("export the delta card as PNG (for the slide)"). No
 * `html-to-image`/`html2canvas` dependency is installed (checked package.json, brief says no new
 * installs without asking), so this redraws the card's lines on a `<canvas>` rather than rasterising
 * the live DOM node -- matches the design tokens but is not a literal screenshot of whatever CSS is
 * on screen. If a pixel-perfect DOM capture is wanted later, add `html-to-image` and swap this for
 * `toPng(node)`.
 *
 * Second-round layout (supervisor correction): only `essentialServed` is the big hero line now --
 * survival hours is a step function on a materiality threshold (`storm_multiday`'s T0-D figure
 * jumping 5.75h -> 84h from a re-tiering that barely moved the physical shortfall) and can't lead a
 * slide. Every other line (survival, comfort trade, avoided essential value, sheltered) renders
 * smaller/muted as supporting detail, matching `ReplayDeltaCard.tsx`. The line list is built
 * dynamically (not a fixed tuple) because the sheltered line is omitted on a data-gap preset and
 * the comfort line is omitted when its delta is exactly zero -- the canvas must never leave a blank
 * gap where an omitted line would have been.
 */
export function exportDeltaCardPng(eventName: string, text: DeltaCardText, filename = "lumen-delta-card.png"): void {
  const lines: CardLine[] = [
    { text: text.essentialServed.text, color: text.essentialServed.isNegative ? STATUS_CRIT : STATUS_GOOD },
    { text: text.survival, color: MUTED_COLOR, muted: true },
  ];
  if (text.comfortUnserved != null) lines.push({ text: text.comfortUnserved, color: MUTED_COLOR, muted: true });
  lines.push({ text: text.avoidedEssentialValue.text, color: text.avoidedEssentialValue.isNegative ? STATUS_CRIT : STATUS_GOOD, muted: true });
  if (text.sheltered != null) lines.push({ text: text.sheltered, color: SHELTERED_COLOR, muted: true });

  // Subtract the LAST line's own height, not a hardcoded constant -- unlike the first round, the
  // last line here is always muted (small), so a fixed `LINE_HEIGHT` subtraction would under-count
  // and clip it.
  const lastLineHeight = lines[lines.length - 1].muted ? MUTED_LINE_HEIGHT : LINE_HEIGHT;
  const bodyHeight = lines.reduce((sum, line) => sum + (line.muted ? MUTED_LINE_HEIGHT : LINE_HEIGHT), 0) - lastLineHeight;
  const height = HEADER_Y + bodyHeight + FOOTER_PADDING;
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  ctx.fillStyle = "#151a21";
  ctx.fillRect(0, 0, WIDTH, height);
  ctx.strokeStyle = "#273040";
  ctx.lineWidth = 1;
  ctx.strokeRect(0.5, 0.5, WIDTH - 1, height - 1);

  ctx.fillStyle = "#9aa6b6";
  ctx.font = "600 13px 'IBM Plex Sans', sans-serif";
  ctx.fillText(eventName.toUpperCase(), 24, 34);

  let y = HEADER_Y;
  lines.forEach((line) => {
    ctx.font = line.muted ? "500 14px 'IBM Plex Mono', monospace" : "600 26px 'IBM Plex Mono', monospace";
    ctx.fillStyle = line.color;
    ctx.fillText(line.text, 24, y);
    y += line.muted ? MUTED_LINE_HEIGHT : LINE_HEIGHT;
  });

  ctx.fillStyle = "#7c8797";
  ctx.font = "400 10px 'IBM Plex Mono', monospace";
  ctx.fillText("Lumen · current practice vs coordinated dispatch", 24, height - 16);

  const url = canvas.toDataURL("image/png");
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
}
