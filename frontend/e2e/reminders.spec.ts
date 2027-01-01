import { expect, test } from '@playwright/test'

test('a timer counts down, rings aloud once and can be dismissed', async ({ page }) => {
  const sent: unknown[] = []
  const spoken: string[] = []
  let send = (_: string) => {}
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.route('**/tts', (route) => {
    spoken.push(route.request().postDataJSON().text)
    return route.fulfill({ status: 503 })
  })
  await page.routeWebSocket('**/ws', (ws) => {
    send = (frame) => ws.send(frame)
    ws.onMessage((message) => sent.push(JSON.parse(String(message))))
  })
  await page.goto('/')
  await expect(page.getByTestId('connection-state')).toContainText(/connected/i)

  const due_at = Date.now() / 1000 + 300
  const timer = { id: 1, kind: 'timer', label: 'pasta', due_at, state: 'pending' }
  send(JSON.stringify({ type: 'reminders', items: [timer] }))
  const list = page.getByRole('list', { name: 'Timers and reminders' })
  await expect(list).toContainText(/pasta\s*(5:00|4:5\d)/)

  const ringing = { ...timer, state: 'ringing', say: "Time's up on your pasta timer." }
  await page.getByRole('button', { name: 'Reminders', exact: true }).click()
  const scheduled = page.getByTestId('nav-panel')
  await expect(scheduled.getByText(/Timer, .* left/)).toBeVisible()
  await expect(list).toBeHidden()
  await page.getByRole('button', { name: 'Chat', exact: true }).click()
  send(JSON.stringify({ type: 'reminders', items: [ringing] }))
  send(JSON.stringify({ type: 'reminders', items: [{ ...ringing }] }))
  await expect(page.getByRole('alert')).toContainText('Now')
  await expect.poll(() => spoken).toEqual(["Time's up on your pasta timer."])

  await page.getByRole('button', { name: 'Dismiss pasta' }).click()
  await expect.poll(() => sent).toContainEqual({ type: 'reminder_dismiss', id: 1 })
})
