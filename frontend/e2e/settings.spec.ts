import { expect, test } from '@playwright/test'

test('choices are saved, and a failed save is not shown as saved', async ({ page }) => {
  let choices = {
    address: '', city: '', voice: 'Aiden', chat: 'gemini', coding: 'gemini', research: 'gemini', local_only: false,
    voices: ['Aiden', 'Vivian'],
    defaults: { chat: 'gemini', coding: 'gemini', research: 'gemini' },
    providers: [{ name: 'gemini', ready: true }, { name: 'groq', ready: false }, { name: 'ollama', ready: true }],
  }
  let broken = false
  await page.route('**/settings', async (route) => {
    const request = route.request()
    if (request.method() === 'GET') return route.fulfill({ json: choices })
    if (broken) return route.fulfill({ status: 422, json: {} })
    choices = { ...choices, ...request.postDataJSON() }
    return route.fulfill({ json: choices })
  })
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.routeWebSocket('**/ws', () => {})
  await page.goto('/')
  await page.getByRole('button', { name: 'Settings' }).click()

  await page.getByLabel('What Casper calls you').fill('boss')
  await page.getByLabel('Your city, for weather').fill('Pune')
  await page.getByLabel('Voice').selectOption('Vivian')
  await page.getByLabel('Use only models on this Mac').check()
  await expect(page.getByLabel('Research')).toBeDisabled()
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Restart Casper' })).toBeVisible()
  expect(choices).toMatchObject({ address: 'boss', city: 'Pune', voice: 'Vivian', local_only: true })

  await page.getByLabel('Use only models on this Mac').uncheck()
  await expect(page.getByLabel('Research')).toHaveValue('gemini')

  broken = true
  await page.getByLabel('What Casper calls you').fill('chief')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('alert')).toContainText('could not save')
})
