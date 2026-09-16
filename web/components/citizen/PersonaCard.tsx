import Link from "next/link";
import { Card } from "./ui/Card";

interface PersonaCardProps {
  icon: React.ReactNode;
  title: string;
  detail: string;
  tag: string;
  href: string;
  onSelect?: (event: React.MouseEvent<HTMLAnchorElement>) => void;
}

/** One row on `/citizen/start` (persona-chooser.png): icon tile, title, one-line detail, a tag
 * link, and a chevron. Demo personas call `onSelect` (build + save a profile) before navigating;
 * the fleet-manager row is a plain link straight to `/depot`. */
export function PersonaCard({ icon, title, detail, tag, href, onSelect }: PersonaCardProps) {
  return (
    <Link href={href} onClick={onSelect} className="block">
      <Card className="flex items-center gap-4 transition-colors hover:border-citizen-accent/40">
        <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-citizen-accent/10 text-citizen-accent">
          {icon}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[16px] font-semibold text-citizen-ink">{title}</span>
          <span className="block text-[13.5px] leading-snug text-citizen-ink/65">{detail}</span>
          <span className="mt-1 block text-[13px] font-medium text-citizen-accent">{tag}</span>
        </span>
        <svg width={18} height={18} viewBox="0 0 24 24" className="shrink-0 text-citizen-ink/30" aria-hidden>
          <path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </Card>
    </Link>
  );
}
