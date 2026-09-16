interface PriceStripProps {
  priceEurPerMwhByHour: number[];
  currentHour: number;
}

/** Price now + next hours (citizen-everyday.png: "PRICE NOW · 8.4 c/kWh" then five hourly figures,
 * colour by cheap/mid/expensive). €/MWh -> c/kWh is ÷10. */
export function PriceStrip({ priceEurPerMwhByHour, currentHour }: PriceStripProps) {
  // Guard the empty/short-array case (item 16) -- a server persona with a truncated hour series, or
  // a still-loading query defaulting to `[]`, must render "no price data" rather than NaN.
  if (priceEurPerMwhByHour.length === 0) {
    return <p className="text-[13px] text-citizen-ink/50">No price data available.</p>;
  }

  const safeHour = ((currentHour % 24) + 24) % 24;
  const nowCentsPerKwh = (priceEurPerMwhByHour[safeHour] ?? 0) / 10;
  const nextHours = Array.from({ length: 5 }, (_, i) => (safeHour + i) % priceEurPerMwhByHour.length);
  const sorted = [...priceEurPerMwhByHour].sort((a, b) => a - b);
  const lowCut = sorted[Math.floor(sorted.length * 0.33)];
  const highCut = sorted[Math.floor(sorted.length * 0.66)];

  function colorFor(price: number): string {
    if (price <= lowCut) return "#2fa84f";
    if (price >= highCut) return "#c9622a";
    return "#1d1a17";
  }

  return (
    <div className="flex items-center justify-between">
      <div>
        <span className="block text-[11px] uppercase tracking-wide text-citizen-ink/45">Price now</span>
        <span className="font-mono-tabular text-[28px] font-semibold text-citizen-ink">
          {nowCentsPerKwh.toFixed(1)} <span className="text-[14px] font-normal text-citizen-ink/50">c/kWh</span>
        </span>
      </div>
      <div className="flex gap-3 font-mono-tabular text-[13px]">
        {nextHours.map((hour) => (
          <div key={hour} className="text-center">
            <div className="font-semibold" style={{ color: colorFor(priceEurPerMwhByHour[hour]) }}>
              {(priceEurPerMwhByHour[hour] / 10).toFixed(1)}
            </div>
            <div className="text-[10.5px] text-citizen-ink/40">{String(hour).padStart(2, "0")}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
