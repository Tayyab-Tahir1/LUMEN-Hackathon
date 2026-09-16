import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { UsageChart } from "./UsageChart";

describe("UsageChart", () => {
  it("renders a fallback instead of an Infinity bar width when the series is empty (item 16)", () => {
    render(<UsageChart kwhByHour={[]} />);
    expect(screen.getByText("No usage data available.")).toBeInTheDocument();
  });

  it("renders bars for a normal 24h series without NaN", () => {
    const kwh = Array.from({ length: 24 }, () => 1.2);
    render(<UsageChart kwhByHour={kwh} />);
    expect(screen.getByText("Today")).toBeInTheDocument();
    expect(screen.queryByText(/NaN/)).not.toBeInTheDocument();
  });
});
