interface PanelProps {
  title?: string;
  toolbar?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}

export function Panel({ title, toolbar, children, className = "", bodyClassName = "" }: PanelProps) {
  return (
    <section
      className={`flex flex-col rounded-[var(--radius-md)] border border-console-line bg-console-panel ${className}`}
    >
      {title && (
        <header className="flex items-center justify-between gap-2 border-b border-console-line px-3 py-2">
          <h2 className="font-mono-tabular text-[11px] font-medium tracking-wide text-console-ink-2 uppercase">
            {title}
          </h2>
          {toolbar}
        </header>
      )}
      <div className={`flex-1 min-h-0 ${bodyClassName}`}>{children}</div>
    </section>
  );
}
