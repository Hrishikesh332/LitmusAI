import { expect, test, type Locator, type Page } from "@playwright/test";

const runId = process.env.E2E_RUN_ID;
const examples = ["postfix.org", "keepass.info", "bendingspoons.com", "cadkas.com", "nettoeinkommen.de", "builder.ai"];

async function interfaceText(page: Page): Promise<string> {
  return page.evaluate(() => {
    const clone = document.body.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("[data-verbatim], script, style, nextjs-portal").forEach((node) => node.remove());
    return clone.textContent ?? "";
  });
}

async function expectCleanText(page: Page) {
  const text = await interfaceText(page);
  expect(text, "no middle dots in the interface").not.toContain("·");
  expect(text, "no emoji in the interface").not.toMatch(/\p{Emoji_Presentation}|️/u);
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

function counter(page: Page): Locator {
  return page.getByTestId("walkthrough-counter");
}

test.describe("start screen", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/");
  });

  test("renders the headline, a focused input and the bottom nav", async ({ page }) => {
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Is this vendor real?");
    await expect(page.locator("#vendor-url")).toBeFocused();
    const nav = page.getByRole("navigation", { name: "Vetted" });
    await expect(nav.getByRole("link", { name: "Vetted" })).toBeVisible();
    await expect(nav.getByRole("button", { name: "New check" })).toBeVisible();
    await expect(page.locator("header")).toHaveCount(0);
  });

  test("rejects an empty and an invalid address with a message", async ({ page }) => {
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await expect(page.locator("#url-error")).toContainText("Enter a vendor");
    await page.locator("#vendor-url").fill("not a website");
    await page.locator("#vendor-url").press("Enter");
    await expect(page.locator("#url-error")).toContainText("look like a website address");
    expect(page.url()).not.toContain("/r/");
  });

  test("offers the example vendors as buttons", async ({ page }) => {
    for (const domain of examples) {
      await expect(
        page.getByRole("button", {
          name: new RegExp(domain.replace(".", "\\.")),
        }),
      ).toBeVisible();
    }
  });

  test("New check focuses the input on the start screen", async ({ page }) => {
    await page.getByRole("heading", { level: 1 }).click();
    await expect(page.locator("#vendor-url")).not.toBeFocused();
    await page.getByRole("button", { name: "New check" }).click();
    await expect(page.locator("#vendor-url")).toBeFocused();
  });

  test("has no middle dots or emoji", async ({ page }) => {
    await expectCleanText(page);
  });

  test("has no horizontal scroll at 375px", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/");
    await expectNoHorizontalScroll(page);
  });
});

test.describe("finished run", () => {
  test.skip(!runId, "Set E2E_RUN_ID to a finished run to run these tests");

  test.beforeEach(async ({ page }) => {
    await page.goto(`/r/${runId}`);
    await expect(page.locator("#decision-word")).toBeVisible();
  });

  test("shows the decision, the score sheet, before you buy and the walkthrough", async ({ page }) => {
    await expect(page.locator("#decision-word")).toHaveText(/^(Buy|Buy with care|Don’t buy)$/);
    await expect(page.getByText("Inspection report")).toBeVisible();
    await expect(page.getByText("Before you buy", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "The evidence, point by point" })).toBeVisible();
    const total = await page.getByRole("list", { name: "Jump to a card" }).getByRole("button").count();
    expect(total).toBeGreaterThan(0);
    await expect(counter(page)).toHaveText(`01 / ${String(total).padStart(2, "0")}`);
  });

  test("moves through the walkthrough with buttons and arrow keys", async ({ page }) => {
    const carousel = page.getByRole("region", {
      name: "Walkthrough of the evidence",
    });
    await carousel.getByRole("button", { name: "Pause" }).click();
    const total = await page.getByRole("list", { name: "Jump to a card" }).getByRole("button").count();
    test.skip(total < 2, "Needs at least two cards");
    const of = ` / ${String(total).padStart(2, "0")}`;
    await carousel.getByRole("button", { name: "Next" }).click();
    await expect(counter(page)).toHaveText(`02${of}`);
    await carousel.getByRole("button", { name: "Previous" }).click();
    await expect(counter(page)).toHaveText(`01${of}`);
    await carousel.focus();
    await page.keyboard.press("ArrowRight");
    await expect(counter(page)).toHaveText(`02${of}`);
    await page.keyboard.press("ArrowLeft");
    await expect(counter(page)).toHaveText(`01${of}`);
  });

  test("pauses and plays the walkthrough", async ({ page }) => {
    const carousel = page.getByRole("region", {
      name: "Walkthrough of the evidence",
    });
    const toggle = carousel.getByRole("button", { name: /^(Pause|Play)$/ });
    await expect(toggle).toHaveText("Pause");
    await expect(toggle).toHaveAttribute("aria-pressed", "true");
    await toggle.click();
    await expect(toggle).toHaveText("Play");
    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    await toggle.click();
    await expect(toggle).toHaveText("Pause");
  });

  test("shows visual evidence on the cards", async ({ page }) => {
    const carousel = page.getByRole("region", {
      name: "Walkthrough of the evidence",
    });
    await carousel.getByRole("button", { name: "Pause" }).click();
    const total = await page.getByRole("list", { name: "Jump to a card" }).getByRole("button").count();
    let withImage = 0;
    for (let index = 0; index < total; index += 1) {
      const card = page.getByRole("group", {
        name: `${index + 1} of ${total}`,
      });
      await expect(card).toBeVisible();
      const image = card.locator("img").first();
      if ((await image.count()) > 0) {
        await expect(image).toBeVisible();
        await expect
          .poll(
            () =>
              image.evaluate(
                (node) => (node as HTMLImageElement).complete && (node as HTMLImageElement).naturalWidth > 0,
              ),
            {
              timeout: 15000,
            },
          )
          .toBe(true);
        withImage += 1;
      } else {
        await expect(card.locator("[data-verbatim]").first()).toBeVisible();
      }
      if (index < total - 1) await carousel.getByRole("button", { name: "Next" }).click();
    }
    expect(withImage).toBeGreaterThan(0);
  });

  test("opens the boxed area of the site when a pin is clicked", async ({ page }) => {
    const pin = page.locator("#full-page [data-pin]").first();
    test.skip((await pin.count()) === 0, "This run has no pinned findings");
    await pin.scrollIntoViewIfNeeded();
    await pin.click();
    const viewer = page.getByRole("dialog");
    await expect(viewer).toBeVisible();
    await expect(viewer.getByText(/^\d{2} \/ \d{2}$/)).toBeVisible();
    const image = viewer.locator("img").first();
    if ((await image.count()) > 0) {
      await expect(image).toBeVisible();
      expect(await image.evaluate((node) => (node as HTMLImageElement).naturalWidth > 0)).toBe(true);
    }
    await page.keyboard.press("Escape");
    await expect(viewer).toBeHidden();
  });

  test("downloads the report as a PDF", async ({ page }) => {
    const response = page.waitForResponse((candidate) => candidate.url().includes("/report.pdf"));
    const download = page.waitForEvent("download");
    await page
      .getByRole("navigation", { name: "Vetted" })
      .getByRole("button", { name: /report/i })
      .click();
    const answered = await response;
    expect(answered.status()).toBe(200);
    expect(answered.headers()["content-type"]).toContain("application/pdf");
    expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
  });

  test("New check returns to the start screen with the input focused", async ({ page }) => {
    await page.getByRole("navigation", { name: "Vetted" }).getByRole("button", { name: "New check" }).click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.locator("#vendor-url")).toBeFocused();
  });

  test("has no middle dots or emoji", async ({ page }) => {
    await page.getByRole("button", { name: "Show the trail" }).click();
    await expectCleanText(page);
  });

  test("has no horizontal scroll at 375px", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto(`/r/${runId}`);
    await expect(page.locator("#decision-word")).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
