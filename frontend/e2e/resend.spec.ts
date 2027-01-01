import { expect, test } from '@playwright/test'

test('code can be copied, and a question edited or asked again', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  const sent: { type: string; text?: string; turns?: string[][] }[] = []
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      sent.push(frame)
      const say = (data: object) => ws.send(JSON.stringify(data))
      if (frame.type === 'interrupt') say({ type: 'status', state: 'idle' })
      if (frame.type !== 'user_text') return
      say({ type: 'status', state: 'processing' })
      say({ type: 'agent_text', text: `Answer to ${frame.text}\n\`\`\`python\nprint(1)\n\`\`\`` })
      say({ type: 'status', state: 'idle' })
    })
  })
  await page.goto('/')
  const box = page.getByPlaceholder(/message/i)
  for (const text of ['first', 'second', 'third']) {
    await box.fill(text)
    await box.press('Enter')
    await expect(page.getByText(`Answer to ${text}`)).toBeVisible()
  }

  // New replies move in; returning to the chat must not replay them.
  await expect(page.locator('[role=log] .rise').first()).toBeVisible()
  await page.getByRole('button', { name: 'History', exact: true }).click()
  await page.getByRole('button', { name: 'Chat', exact: true }).click()
  await expect(page.getByText('Answer to third')).toBeVisible()
  await expect(page.locator('[role=log] .rise')).toHaveCount(0)

  await page.getByRole('button', { name: 'Copy code' }).first().click()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('print(1)')

  await page.getByRole('button', { name: 'Edit message' }).nth(1).click()
  await page.getByLabel('Edit your message').fill('second, reworded')
  await page.getByLabel('Edit your message').press('Enter')
  await expect(page.getByText('Answer to second, reworded')).toBeVisible()
  await expect(page.getByText('Answer to third')).toBeHidden()
  await expect(page.getByText('Answer to first')).toBeVisible()
  // Only the new question and its answer move in.
  await expect(page.locator('[role=log] .rise')).toHaveCount(2)
  expect(sent.filter((f) => f.type === 'conversation').at(-1)?.turns?.map((t) => t[0])).toEqual(['first'])

  await page.getByRole('button', { name: 'Ask again' }).first().click()
  await expect(page.getByText('Answer to second, reworded')).toBeHidden()
  expect(sent.at(-1)).toMatchObject({ type: 'user_text', text: 'first' })
})
