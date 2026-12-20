import { expect, test } from "@playwright/test";

test("home page loads and navigates to auth and privacy pages", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Campus Listings")).toBeVisible();

  await page.getByRole("link", { name: "Log in" }).click();
  await expect(page.getByRole("heading", { name: "Log in" })).toBeVisible();

  await page.getByRole("link", { name: "Privacy" }).click();
  await expect(page.getByRole("heading", { name: "Privacy Policy" })).toBeVisible();
});
