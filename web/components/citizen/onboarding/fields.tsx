/** Shared field primitives for the onboarding wizard steps — kept here so each step file stays
 * focused on its own questions (docs/briefs/S7-lumen-web.md: "components < 300 lines"). */

interface FieldShellProps {
  label: string;
  error?: string;
  children?: React.ReactNode;
  hint?: string;
}

function FieldShell({ label, error, hint, children }: FieldShellProps) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[13px] font-medium text-citizen-ink/75">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[12px] text-citizen-ink/45">{hint}</span>}
      {error && <span className="mt-1 block text-[12px] font-medium text-citizen-accent-2">{error}</span>}
    </label>
  );
}

const inputClass =
  "h-12 w-full rounded-xl border border-[#e7e1d6] bg-white px-3.5 text-[15px] text-citizen-ink outline-none focus:border-citizen-accent";

type InputFieldProps = Omit<FieldShellProps, "children"> & React.InputHTMLAttributes<HTMLInputElement>;

export function TextField(props: InputFieldProps) {
  const { label, error, hint, ...rest } = props;
  return (
    <FieldShell label={label} error={error} hint={hint}>
      <input className={inputClass} {...rest} />
    </FieldShell>
  );
}

export function NumberField(props: InputFieldProps) {
  const { label, error, hint, ...rest } = props;
  return (
    <FieldShell label={label} error={error} hint={hint}>
      <input type="number" className={inputClass} {...rest} />
    </FieldShell>
  );
}

export function SelectField(
  props: FieldShellProps & { value: string; onChange: (v: string) => void; options: { value: string; label: string }[] },
) {
  const { label, error, hint, value, onChange, options } = props;
  return (
    <FieldShell label={label} error={error} hint={hint}>
      <select value={value} onChange={(e) => onChange(e.target.value)} className={inputClass}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </FieldShell>
  );
}

export function SegmentedField(
  props: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[] },
) {
  const { label, value, onChange, options } = props;
  return (
    <div>
      <span className="mb-1.5 block text-[13px] font-medium text-citizen-ink/75">{label}</span>
      <div className="flex gap-2">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            onClick={() => onChange(o.value)}
            className={`h-11 flex-1 rounded-xl border text-[14px] font-medium ${
              value === o.value ? "border-citizen-accent bg-citizen-accent/10 text-citizen-accent" : "border-[#e7e1d6] text-citizen-ink/70"
            }`}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

export function ToggleField({ label, hint, checked, onChange }: { label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className="flex w-full items-center justify-between rounded-xl border border-[#e7e1d6] bg-white px-3.5 py-3 text-left"
    >
      <span>
        <span className="block text-[14.5px] font-medium text-citizen-ink">{label}</span>
        {hint && <span className="block text-[12px] text-citizen-ink/50">{hint}</span>}
      </span>
      <span
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${checked ? "bg-citizen-accent" : "bg-[#e7e1d6]"}`}
        aria-hidden
      >
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${checked ? "left-[22px]" : "left-0.5"}`} />
      </span>
    </button>
  );
}

export function StepShell({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="text-[20px] font-bold text-citizen-ink">{title}</h2>
        {subtitle && <p className="mt-1 text-[13.5px] text-citizen-ink/60">{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}
