"use client";

import { useMemo } from "react";
import { useWeatherQuery } from "@/lib/api/queries";
import { Slider } from "@/components/ui/Slider";
import { formatTemp } from "@/lib/format";

interface WeatherTabProps {
  cityId: string;
  hourIndex: number;
  onHourChange: (hour: number) => void;
}

/** Normal-mode "Weather" tab: the 72 h scrubber that also drives the map's IDW raster layer (state
 * lives in the console page so both this tab and `MapPanel` read the same hour), plus the blue→red
 * legend (docs/briefs/S6-lumen-web.md item 3). */
export function WeatherTab({ cityId, hourIndex, onHourChange }: WeatherTabProps) {
  const { data: weather } = useWeatherQuery(cityId);
  const times = weather?.points[0]?.time ?? [];
  const hourLabel = times[hourIndex] ? new Date(times[hourIndex]).toISOString().slice(0, 16).replace("T", " ") : "—";

  const rangeC = useMemo(() => {
    const temps = (weather?.points ?? []).flatMap((p) => p.temperature_2m);
    if (temps.length === 0) return null;
    return { min: Math.min(...temps), max: Math.max(...temps) };
  }, [weather]);

  const stationsAtHour = (weather?.points ?? []).map((p) => ({ lat: p.lat, lon: p.lon, temp: p.temperature_2m[hourIndex] }));

  if (!weather) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">Loading weather snapshot…</p>;
  }

  return (
    <div className="flex flex-col gap-3 p-3">
      <div className="flex items-center gap-3">
        <span className="w-[140px] shrink-0 font-mono-tabular text-console-ink">{hourLabel}</span>
        <Slider label="Hour" min={0} max={Math.max(0, times.length - 1)} value={hourIndex} onChange={onHourChange} />
        <span className="shrink-0 text-console-ink-3">72 h forecast</span>
      </div>

      {rangeC && (
        <div className="flex items-center gap-2 text-[10.5px] text-console-ink-3">
          <span>{formatTemp(rangeC.min)}</span>
          <span className="h-2 w-40 rounded-full" style={{ background: "linear-gradient(90deg, #3987e5, #e0474a)" }} />
          <span>{formatTemp(rangeC.max)}</span>
          <span className="ml-2">blue = cold · red = warm</span>
        </div>
      )}

      <table className="w-full border-collapse text-[11px]">
        <thead>
          <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
            <th className="py-1.5 font-medium">Station</th>
            <th className="py-1.5 font-medium">Temperature</th>
          </tr>
        </thead>
        <tbody>
          {stationsAtHour.map((s, i) => (
            <tr key={i} className="border-b border-console-line/60">
              <td className="py-1.5 font-mono-tabular text-console-ink-2">
                {s.lat.toFixed(3)}, {s.lon.toFixed(3)}
              </td>
              <td className="py-1.5 font-mono-tabular text-console-ink">{formatTemp(s.temp)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
