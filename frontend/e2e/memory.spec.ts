import { expect, test } from '@playwright/test'

test('facts can be corrected and deleted, and a failed change is not shown as done', async ({ page }) => {
  let facts = [
    { note: 'Casper Memory', fact: 'My cat is Miso.' },
    { note: 'Family note', fact: 'My sister lives in Pune.' },
  ]
  let broken = false
  await page.route('**/memory', async (route) => {
    const request = route.request()
    if (request.method() === 'GET') return route.fulfill({ json: { facts } })
    if (broken) return route.fulfill({ status: 404, json: {} })
    const { note, fact, text } = request.postDataJSON()
    facts = request.method() === 'DELETE'
      ? facts.filter((f) => f.fact !== fact)
      : facts.map((f) => (f.fact === fact ? { note, fact: text } : f))
    return route.fulfill({ json: {} })
  })
  await page.routeWebSocket('**/ws', () => {})
  await page.goto('/')
  await page.getByRole('button', { name: 'Memory' }).click()

  await page.getByRole('button', { name: 'Edit My cat is Miso.' }).click()
  await page.getByLabel('Edit "My cat is Miso."').fill('My cat is Mochi.')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('My cat is Mochi.')).toBeVisible()

  await page.getByRole('button', { name: 'Delete My sister' }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(page.getByText('My sister lives in Pune.')).toBeHidden()
  expect(facts).toEqual([{ note: 'Casper Memory', fact: 'My cat is Mochi.' }])

  broken = true
  await page.getByRole('button', { name: 'Delete My cat' }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('could not delete')
  await expect(page.getByText('My cat is Mochi.').first()).toBeVisible()
})
