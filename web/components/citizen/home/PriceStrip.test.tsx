import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PriceStrip } from "./PriceStrip";

describe("PriceStrip", () => {
  it("renders a fallback instead of NaN when the price series is empty (item 16)", () => {
    render(<PriceStrip priceEurPerMwhByHour={[]} currentHour={8} />);
    expect(screen.getByText("No price data available.")).toBeInTheDocument();
    expect(screen.queryByText(/NaN/)).not.toBeInTheDocument();
  });

  it("wraps an out-of-range currentHour into the array instead of indexing undefined", () => {
    const prices = Array.from({ length: 24 }, (_, h) => 50 + h);
    render(<PriceStrip priceEurPerMwhByHour={prices} currentHour={30} />);
    expect(screen.queryByText(/NaN/)).not.toBeInTheDocument();
  });
});
