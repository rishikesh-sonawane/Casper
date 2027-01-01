import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

/** A server that answers every question and records the frames it was sent. */
async function mockCasper(page: Page) {
  const frames: { type: string; text?: string; turns?: string[][] }[] = []
  const sockets: { close: () => Promise<void> }[] = []
  await page.route('**/health', (r) => r.fulfill({ json: { greeting: 'Hello there.' } }))
  await page.route('**/artifacts/history', (r) => r.fulfill({ json: { artifacts: [] } }))
  await page.routeWebSocket('**/ws', (ws) => {
    sockets.push(ws)
    ws.onMessage((raw) => {
      const frame = JSON.parse(String(raw))
      frames.push(frame)
      if (frame.type === 'interrupt') ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
      if (frame.type !== 'user_text') return
      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      ws.send(JSON.stringify({ type: 'agent_text', text: `Answer to ${frame.text}.` }))
      ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })
  const ask = async (text: string) => {
    await page.getByPlaceholder(/message/i).fill(text)
    await page.getByPlaceholder(/message/i).press('Enter')
    await expect(page.getByText(`Answer to ${text}.`)).toBeVisible()
  }
  const conversations = () => frames.filter((f) => f.type === 'conversation').map((f) => f.turns)
  return { ask, conversations, sockets }
}

test('a new chat starts blank and an old one carries on where it left off', async ({ page }) => {
  const { ask, conversations } = await mockCasper(page)
  await page.goto('/')
  await ask('tallest mountain')
  await page.getByRole('button', { name: 'New chat' }).click()
  await expect(page.getByText('Answer to tallest mountain.')).toBeHidden()
  await expect(page.getByRole('heading', { name: 'Hello there.' })).toBeVisible()
  expect(conversations()).toEqual([[]])

  await ask('deepest lake')
  await page.getByRole('button', { name: 'History' }).click()
  await page.getByRole('button', { name: /^tallest mountain/ }).click()
  await expect(page.getByText('Answer to tallest mountain.')).toBeVisible()
  expect(conversations().at(-1)).toEqual([['tallest mountain', 'Answer to tallest mountain.']])

  await ask('how high')
  await page.getByRole('button', { name: 'History' }).click()
  await expect(page.getByRole('button', { name: /^Rename/ })).toHaveCount(2)
})

test('conversations can be searched, renamed, exported and deleted', async ({ page }) => {
  const { ask } = await mockCasper(page)
  await page.goto('/')
  await ask('tallest mountain')
  await page.getByRole('button', { name: 'New chat' }).click()
  await ask('deepest lake')
  await page.getByRole('button', { name: 'History' }).click()

  await page.getByLabel('Search conversations').fill('mountain')
  await expect(page.getByRole('button', { name: /^Rename/ })).toHaveCount(1)
  await page.getByRole('button', { name: 'Rename tallest mountain' }).click()
  const name = page.getByLabel('Rename "tallest mountain"')
  await name.fill('Mountains')
  await name.press('Enter')

  const exported = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export Mountains' }).click()
  expect((await exported).suggestedFilename()).toBe('Mountains.md')

  await page.getByRole('button', { name: 'Delete Mountains' }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await page.getByLabel('Search conversations').fill('')
  await expect(page.getByRole('button', { name: /^Rename/ })).toHaveCount(1)
  await page.reload()
  await page.getByRole('button', { name: 'History' }).click()
  await expect(page.getByText('Mountains')).toBeHidden()
})

test('a dropped connection does not make Casper forget the conversation', async ({ page }) => {
  const { ask, conversations, sockets } = await mockCasper(page)
  await page.goto('/')
  await ask('tallest mountain')
  await sockets.at(-1)!.close()
  await expect.poll(conversations, { timeout: 8000 }).toEqual([[['tallest mountain', 'Answer to tallest mountain.']]])
})
