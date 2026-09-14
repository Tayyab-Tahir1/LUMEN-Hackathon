"use client";

interface SliderProps {
  label: string;
  min: number;
  max: number;
  step?: number;
  value: number;
  onChange: (value: number) => void;
  formatValue?: (value: number) => string;
}

export function Slider({ label, min, max, step = 1, value, onChange, formatValue }: SliderProps) {
  return (
    <label className="flex flex-col gap-1 text-[11px] text-console-ink-2">
      <span className="flex items-center justify-between">
        <span className="uppercase tracking-wide">{label}</span>
        <span className="font-mono-tabular text-console-ink">{formatValue ? formatValue(value) : value}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-1 w-full appearance-none rounded-full bg-console-line-2 accent-[#8ad6ea]"
      />
    </label>
  );
}
