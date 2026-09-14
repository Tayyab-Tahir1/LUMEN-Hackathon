interface SparklineProps {
  values: number[];
  color: string;
  width?: number;
  height?: number;
}

/** Cheap inline SVG sparkline for per-source capacity-runway rows — no chart-lib overhead for a 1-line trend. */
export function Sparkline({ values, color, width = 64, height = 18 }: SparklineProps) {
  if (values.length < 2) return <svg width={width} height={height} />;
  const max = Math.max(...values, 1e-6);
  const min = Math.min(...values, 0);
  const range = max - min || 1;
  const step = width / (values.length - 1);
  const points = values
    .map((v, i) => `${(i * step).toFixed(1)},${(height - ((v - min) / range) * height).toFixed(1)}`)
    .join(" ");

  return (
    <svg width={width} height={height} role="img" aria-label="trend">
      <polyline points={points} fill="none" stroke={color} strokeWidth={1.5} strokeLinejoin="round" />
    </svg>
  );
}
