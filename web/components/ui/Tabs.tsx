"use client";

interface TabsProps {
  tabs: string[];
  active: string;
  onChange: (tab: string) => void;
  trailing?: React.ReactNode;
}

/** 30px tab bar per docs/design/README.md. */
export function Tabs({ tabs, active, onChange, trailing }: TabsProps) {
  return (
    <div className="flex h-[var(--tab-bar-height)] items-center justify-between border-b border-console-line px-1">
      <div role="tablist" className="flex h-full items-stretch gap-1">
        {tabs.map((tab) => {
          const isActive = tab === active;
          return (
            <button
              key={tab}
              role="tab"
              aria-selected={isActive}
              onClick={() => onChange(tab)}
              className={`px-2.5 text-[11.5px] transition-colors ${
                isActive
                  ? "border-b-2 text-console-ink"
                  : "border-b-2 border-transparent text-console-ink-3 hover:text-console-ink-2"
              }`}
              style={isActive ? { borderColor: "var(--map-feeder-flow)" } : undefined}
            >
              {tab}
            </button>
          );
        })}
      </div>
      {trailing}
    </div>
  );
}
