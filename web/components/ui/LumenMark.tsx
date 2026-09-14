interface LumenMarkProps {
  size?: number;
  ink?: string;
  accent?: string;
  className?: string;
}

/**
 * The "Cell" mark, ported verbatim from `logo(size, ink, accent)` in docs/design/canvas/boards_common.py.
 * Never fill the hexagon, never rotate, never use tier colours on the mark — outline never changes,
 * only the core colour (= city state).
 */
export function LumenMark({ size = 24, ink = "#e6eaf0", accent, className }: LumenMarkProps) {
  const core = accent ?? ink;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-label="Lumen" className={className}>
      <path
        d="M12 2.5 20.2 7.25v9.5L12 21.5 3.8 16.75v-9.5L12 2.5Z"
        fill="none"
        stroke={ink}
        strokeWidth={1.8}
        strokeLinejoin="round"
      />
      <circle cx={12} cy={12} r={3.6} fill={core} />
    </svg>
  );
}
