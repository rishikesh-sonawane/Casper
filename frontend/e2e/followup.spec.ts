import { expect, test, type Page, type WebSocketRoute } from '@playwright/test'

type Frame = { type: string; mode?: string; enabled?: boolean; final?: boolean }

async function wake(page: Page, followUpS: number) {
  const sent: Frame[] = []
  let socket: WebSocketRoute
  let woken = false
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.routeWebSocket('**/ws', (ws) => {
    socket = ws
    ws.onMessage((message) => {
      const frame: Frame = JSON.parse(String(message))
      sent.push(frame)
      if (frame.mode === 'wake' && !woken) {
        woken = true
        ws.send(JSON.stringify({ type: 'wake', follow_up_s: followUpS }))
      }
    })
  })
  await page.goto('/')
  await expect(page.getByTestId('connection-state')).toContainText(/connected/i)
  await page.getByRole('button', { name: 'Enable always-on' }).click()
  await expect.poll(() => sent.some((f) => f.type === 'user_audio' && !f.mode)).toBe(true)
  return {
    sent,
    send: (frame: object) => socket.send(JSON.stringify(frame)),
    armed: () => sent.filter((f) => f.type === 'always_on' && f.enabled).length,
    audio: () => sent.filter((f) => f.type === 'user_audio' && f.final === false),
  }
}

test('after a wake and a quiet spell, waits for the wake word again', async ({ page }) => {
  const casper = await wake(page, 2)
  const armed = casper.armed() // dev mode sends the first one twice
  // A question being heard restarts the wait.
  for (let i = 0; i < 4; i++) {
    await page.waitForTimeout(800)
    casper.send({ type: 'agent_text', text: `what is ${i}`, is_final: false })
  }
  expect(casper.armed()).toBe(armed)
  await expect.poll(() => casper.armed()).toBeGreaterThan(armed)
  await expect.poll(() => casper.audio().at(-1)?.mode).toBe('wake')
  await expect(page.getByRole('button', { name: 'Start listening' })).toBeVisible()

  // The mic button still asks a question without the wake word.
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect.poll(() => casper.audio().at(-1)?.mode).toBeUndefined()
})

test('a goodbye goes straight back to waiting', async ({ page }) => {
  const casper = await wake(page, 20)
  const armed = casper.armed()
  casper.send({ type: 'farewell' })
  await expect.poll(() => casper.armed()).toBeGreaterThan(armed)
})

test('switching the wake word off while it waits closes the mic', async ({ page }) => {
  const casper = await wake(page, 1)
  await expect.poll(() => casper.audio().at(-1)?.mode).toBe('wake')
  await page.getByRole('button', { name: 'Disable always-on' }).click()
  await page.waitForTimeout(500)
  const count = casper.audio().length
  await page.waitForTimeout(1000)
  expect(casper.audio().length).toBe(count)
})
