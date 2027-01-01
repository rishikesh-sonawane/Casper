import { expect, test } from '@playwright/test'

test('a file can be attached, dropped and removed', async ({ page }) => {
  const sent: { type: string; name?: string; data?: string }[] = []
  await page.route('**/health', (route) => route.fulfill({ json: {} }))
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      sent.push(frame)
      if (frame.type === 'document' && frame.data) ws.send(JSON.stringify({ type: 'document', name: frame.name, pages: 2, whole: true }))
    })
  })
  await page.goto('/')
  await expect(page.getByTestId('connection-state')).toContainText(/connected/i)

  await page.getByTestId('file-input').setInputFiles({ name: 'lease.txt', mimeType: 'text/plain', buffer: Buffer.from('rent') })
  await expect(page.getByText('2 pages, ready')).toBeVisible()
  expect(sent.at(-1)).toEqual({ type: 'document', name: 'lease.txt', data: 'cmVudA==' })

  await page.getByRole('button', { name: 'Remove lease.txt' }).click()
  await expect(page.getByText('lease.txt')).toBeHidden()
  expect(sent.at(-1)).toEqual({ type: 'document' })

  const files = await page.evaluateHandle(() => {
    const data = new DataTransfer()
    data.items.add(new File(['x'], 'notes.md'))
    return data
  })
  await page.dispatchEvent('main', 'dragover', { dataTransfer: files })
  await expect(page.getByText('Drop to attach')).toBeVisible()
  await page.dispatchEvent('main', 'dragleave', { dataTransfer: files })
  await expect(page.getByText('Drop to attach')).toBeHidden()
  await page.dispatchEvent('main', 'dragover', { dataTransfer: files })
  await page.dispatchEvent('main', 'drop', { dataTransfer: files })
  await expect(page.getByText('Drop to attach')).toBeHidden()
  await expect(page.getByText('notes.md')).toBeVisible()
})
