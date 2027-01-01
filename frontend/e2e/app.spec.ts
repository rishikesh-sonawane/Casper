import { expect, test } from '@playwright/test'

test('app loads and typed message appears in chat', async ({ page }) => {
  await page.route('**/health', (route) =>
    route.fulfill({ json: { status: 'ok', greeting: 'Casper online.', user_name: 'there' } }),
  )
  await page.goto('/')
  await expect(page.getByText(/Casper online/i)).toBeVisible()

  const input = page.getByPlaceholder(/message/i)
  await input.fill('hello casper')
  await input.press('Enter')

  await expect(page.getByText('hello casper')).toBeVisible()
})
