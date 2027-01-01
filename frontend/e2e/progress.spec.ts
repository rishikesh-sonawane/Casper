import { expect, test } from '@playwright/test'

test('a long reply says what it is doing and can be stopped', async ({ page }) => {
  const sent: { type: string }[] = []
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      sent.push(frame)
      const say = (data: object) => ws.send(JSON.stringify(data))
      if (frame.type === 'interrupt') say({ type: 'status', state: 'idle' })
      if (frame.type !== 'user_text') return
      say({ type: 'status', state: 'processing' })
      say({ type: 'progress', text: 'Reading source 3 of 6: example.org' })
    })
  })
  await page.goto('/')
  await page.getByPlaceholder(/message/i).fill('research tides')
  await page.getByPlaceholder(/message/i).press('Enter')
  await expect(page.getByRole('status')).toContainText('Reading source 3 of 6: example.org…')

  await page.getByRole('button', { name: 'Stop reply' }).click()
  await expect(page.getByText('Reading source')).toBeHidden()
  expect(sent.at(-1)).toEqual({ type: 'interrupt' })
})
