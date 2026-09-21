import { test, expect } from "@playwright/test";

/**
 * TopBar one-row regression guard (S8 polish round: supervisor screenshot showed the bar wrapping
 * onto 2-3 lines at 1440px once the city picker, per-city feed chips, Refresh, baseline toggle and
 * overlay summary were all inline). The fix consolidated everything but the core controls behind a
 * single "Data" popover button (`DataPopoverButton.tsx`) and set `flex-nowrap` on the header. A
 * height-only assertion would pass even if `overflow-hidden` silently clipped content instead of
 * wrapping it, so this also checks that every control the supervisor named stays within the bar's
 * visible bounding box at both 1280 and 1440 -- the two widths named in the polish request.
 */
for (const width of [1280, 1440]) {
  test(`top bar stays one row and unclipped at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8");

    const header = page.locator("header").first();
    await expect(header).toBeVisible();

    const headerBox = await header.boundingBox();
    expect(headerBox).not.toBeNull();
    // h-[52px] fixed height -- more than a couple px taller means a second line rendered.
    expect(headerBox!.height).toBeLessThan(60);

    const mustBeInsideHeader = [
      page.getByRole("combobox", { name: "Scenario" }),
      page.getByRole("combobox", { name: "Controller" }),
      page.getByTestId("tick-counter"),
      page.getByLabel("Data feed status"),
      page.getByText(/^Agent ·/),
      page.getByRole("button", { name: "Publish alert" }),
      page.getByRole("link", { name: "Replay" }),
    ];

    for (const control of mustBeInsideHeader) {
      await expect(control).toBeVisible();
      const box = await control.boundingBox();
      expect(box).not.toBeNull();
      expect(box!.y).toBeGreaterThanOrEqual(headerBox!.y - 1);
      expect(box!.y + box!.height).toBeLessThanOrEqual(headerBox!.y + headerBox!.height + 1);
      expect(box!.x + box!.width).toBeLessThanOrEqual(headerBox!.x + headerBox!.width + 1);
    }
  });
}
