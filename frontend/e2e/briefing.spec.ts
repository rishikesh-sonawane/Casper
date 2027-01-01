import { expect, test } from '@playwright/test'

test('the opening screen shows the weather and what is left today', async ({ page }) => {
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.route('**/briefing', (route) =>
    route.fulfill({
      json: {
        weather: { city: 'Silvassa', temp: 29, sky: 'clear', high: 32, low: 18 },
        events: ['Offsite', 'Dentist', 'Call', 'Gym'].map((title, i) => ({ title, start: 1_800_000_000 + i, all_day: i === 0 })),
      },
    }),
  )
  await page.goto('/')
  const today = page.getByRole('group', { name: 'Today' })
  await expect(today).toContainText('29° and clear in Silvassa. High 32°, low 18°.')
  await expect(today).toContainText('All day Offsite')
  await expect(today).toContainText('and 1 more today.')
})
