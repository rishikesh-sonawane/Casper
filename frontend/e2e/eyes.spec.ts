import { expect, test } from '@playwright/test'

test("Casper's eyes follow the pointer", async ({ page }) => {
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.goto('/')
  await expect(page.locator('[data-testid=orb-avatar]')).toBeVisible()
  const eyes = page.locator('[data-testid=orb-avatar] .ghost-gaze')
  const look = () => eyes.evaluate((el: SVGGElement) => el.style.transform.match(/-?[\d.]+/g)!.map(Number))

  await page.mouse.move(5, 5)
  const [left, up] = await look()
  await page.mouse.move(1200, 700)
  const [right, down] = await look()
  expect(left).toBeLessThan(0)
  expect(up).toBeLessThan(0)
  expect(right).toBeGreaterThan(0)
  expect(down).toBeGreaterThan(0)
})
