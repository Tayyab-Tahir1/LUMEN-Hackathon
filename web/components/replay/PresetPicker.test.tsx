import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PresetPicker } from "./PresetPicker";
import type { ReplayListEntry } from "@/lib/api/fixtures/s8/replays";

// This project's vitest setup doesn't register RTL's auto-cleanup (no `globals: true`), so each
// `render` here would otherwise leave its DOM behind for the next test in this file -- several
// tests below render a preset list containing the same "More scenarios" summary text, which
// `getByText` (a single-match query) then finds duplicated across renders.
afterEach(cleanup);

function preset(overrides: Partial<ReplayListEntry> & Pick<ReplayListEntry, "preset_id" | "event_name">): ReplayListEntry {
  return { cached: true, demo: true, limitation: null, proxy: false, ...overrides };
}

const PRESETS: ReplayListEntry[] = [
  preset({ preset_id: "tallinn_coldsnap", event_name: "Tallinn cold snap" }),
  preset({
    preset_id: "estlink_import_cap",
    event_name: "Estlink 2 interconnector trip",
    demo: false,
    limitation: "DER dispatch never engages for a non-islanded deficit.",
  }),
  preset({ preset_id: "chp_loss", event_name: "District-heating/CHP loss", proxy: true, limitation: null }),
];

describe("PresetPicker", () => {
  it("keeps demo presets in the main tablist and moves demo:false/proxy presets behind the disclosure", () => {
    render(<PresetPicker presets={PRESETS} selected="tallinn_coldsnap" onSelect={vi.fn()} />);
    expect(screen.getByRole("tablist")).toHaveTextContent("Tallinn cold snap");
    expect(screen.getByRole("tablist")).not.toHaveTextContent("Estlink");
    expect(screen.getByRole("tablist")).not.toHaveTextContent("CHP");
    expect(screen.getByText(/More scenarios \(2\)/)).toBeInTheDocument();
  });

  it("shows the server's own limitation text for a demo:false preset", () => {
    render(<PresetPicker presets={PRESETS} selected="tallinn_coldsnap" onSelect={vi.fn()} />);
    expect(screen.getByText(/DER dispatch never engages for a non-islanded deficit\./)).toBeInTheDocument();
  });

  it("falls back to a client-authored proxy note when a proxy:true preset has no server limitation text (chp_loss)", () => {
    render(<PresetPicker presets={PRESETS} selected="tallinn_coldsnap" onSelect={vi.fn()} />);
    expect(screen.getByText(/Uses the same underlying scenario as another preset/)).toBeInTheDocument();
  });

  it("opens the disclosure by default when the currently-selected preset is one of the limited ones", () => {
    render(<PresetPicker presets={PRESETS} selected="chp_loss" onSelect={vi.fn()} />);
    const details = screen.getByText(/More scenarios/).closest("details");
    expect(details).toHaveAttribute("open");
  });
});
