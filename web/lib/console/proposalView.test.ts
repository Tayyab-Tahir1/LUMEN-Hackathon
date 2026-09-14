import { describe, expect, it } from "vitest";
import { kpiDeltaRows, setpointRows, isPendingVeto, isPending, alertDraftsFromProposal, vetoSecondsRemaining, statusLabel, type ProposalCard } from "./proposalView";

function card(overrides: Partial<ProposalCard> = {}): ProposalCard {
  return {
    run_id: "run-1",
    tick: 10,
    autonomy: "L1",
    title: "Shift EVs to V2G",
    why_now: "shortfall projected",
    status: "pending_approval",
    tool_name: "",
    ...overrides,
  } as ProposalCard;
}

describe("kpiDeltaRows", () => {
  it("renders each {label, before, after, unit} entry as a before → after tile (landed S6 fix round item 10)", () => {
    const rows = kpiDeltaRows(
      card({ kpi_deltas: [{ label: "T1 survival · I4", before: 2.5, after: 6, unit: "h" }] }),
    );
    expect(rows).toEqual([{ label: "T1 survival · I4", value: "2.5 → 6 h" }]);
  });

  it("returns [] when kpi_deltas is absent", () => {
    expect(kpiDeltaRows(card())).toEqual([]);
  });
});

describe("setpointRows", () => {
  it("renders each setpoint object's keys generically", () => {
    const rows = setpointRows(card({ setpoints: [{ asset_id: "ev-1", after_kw: 500 }] }));
    expect(rows[0].value).toContain("asset_id=ev-1");
    expect(rows[0].value).toContain("after_kw=500");
  });
});

describe("isPendingVeto / isPending", () => {
  it("distinguishes pending_veto (L2) from pending_approval (L0/L1)", () => {
    expect(isPendingVeto(card({ status: "pending_veto" }))).toBe(true);
    expect(isPendingVeto(card({ status: "pending_approval" }))).toBe(false);
  });

  it("treats both pending statuses as pending, and approved/rejected as not", () => {
    expect(isPending(card({ status: "pending_approval" }))).toBe(true);
    expect(isPending(card({ status: "pending_veto" }))).toBe(true);
    expect(isPending(card({ status: "approved" }))).toBe(false);
    expect(isPending(card({ status: "rejected" }))).toBe(false);
  });
});

describe("vetoSecondsRemaining", () => {
  it("returns null when the card carries no veto_deadline", () => {
    expect(vetoSecondsRemaining(card())).toBeNull();
  });

  it("computes seconds until an ISO veto_deadline", () => {
    const deadline = new Date(Date.now() + 30_000).toISOString();
    const seconds = vetoSecondsRemaining(card({ veto_deadline: deadline }));
    expect(seconds).not.toBeNull();
    expect(seconds!).toBeGreaterThan(25);
    expect(seconds!).toBeLessThanOrEqual(30);
  });
});

describe("statusLabel", () => {
  it("maps each status to an operator-facing label", () => {
    expect(statusLabel(card({ status: "pending_approval" }))).toBe("awaiting approval");
    expect(statusLabel(card({ status: "pending_veto" }))).toBe("acting unless rejected");
    expect(statusLabel(card({ status: "approved" }))).toBe("approved");
    expect(statusLabel(card({ status: "rejected" }))).toBe("rejected");
  });
});

describe("alertDraftsFromProposal", () => {
  it("extracts {language: text} pairs from a draft_alert proposal's setpoints", () => {
    const drafts = alertDraftsFromProposal(
      card({
        tool_name: "draft_alert",
        setpoints: [
          { segment: "tier:T0D", channel: "pwa_push", language: "et", text: "Katkestus..." },
          { segment: "tier:T0D", channel: "pwa_push", language: "en", text: "Outage..." },
        ],
      }),
    );
    expect(drafts).toEqual({ et: "Katkestus...", en: "Outage..." });
  });

  it("returns null for a proposal that isn't a draft_alert result", () => {
    expect(alertDraftsFromProposal(card({ tool_name: "raise_state" }))).toBeNull();
  });
});
