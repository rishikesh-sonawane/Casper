import { expect, test } from '@playwright/test'

function silentPcm(frames = 240): string {
  const bytes = new Uint8Array(frames * 2)
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary)
}

test('greets the user by name on load', async ({ page }) => {
  await page.route('**/health', (route) =>
    route.fulfill({
      json: { status: 'ok', greeting: 'Hi Rishi, How can I help you today.', user_name: 'Rishi' },
    }),
  )

  await page.goto('/')
  await expect(page.getByText('Hi Rishi, How can I help you today.')).toBeVisible()
})

test('first mic click speaks the greeting once', async ({ page }) => {
  const ttsRequests: string[] = []
  await page.route('**/health', (route) =>
    route.fulfill({
      json: { status: 'ok', greeting: 'Hi Rishi, How can I help you today.', user_name: 'Rishi' },
    }),
  )
  await page.route('**/tts', async (route) => {
    ttsRequests.push(String(route.request().postData()))
    await route.fulfill({ json: { pcm: '', sample_rate: 24000 } })
  })
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage(() => {})
  })

  await page.goto('/')
  const mic = page.getByRole('button', { name: /listening/i })
  await mic.click()
  await mic.click()
  await expect.poll(() => ttsRequests.length).toBe(1)
  expect(ttsRequests[0]).toContain('Hi Rishi, How can I help you today.')
})

test('typed message goes to real /ws and renders the streamed reply', async ({ page }) => {
  const sent: string[] = []

  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      sent.push(String(message))
      const frame = JSON.parse(String(message))
      if (frame.type !== 'user_text') return

      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      ws.send(JSON.stringify({ type: 'agent_text', text: 'Hello from Cas', is_final: false }))
      ws.send(JSON.stringify({ type: 'agent_text', text: 'Hello from Casper.' }))
      ws.send(JSON.stringify({ type: 'status', state: 'speaking' }))
      ws.send(
        JSON.stringify({
          type: 'agent_audio',
          pcm: silentPcm(),
          sample_rate: 24000,
        }),
      )
      ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })

  await page.goto('/')
  const input = page.getByPlaceholder(/message/i)
  await input.fill('hello')
  await input.press('Enter')

  await expect(page.getByText('Hello from Casper.')).toBeVisible()
  expect(sent).toContain(JSON.stringify({ type: 'user_text', text: 'hello', speak: false }))
})

test('reply sentences share one bubble and voice transcripts render as user turns', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type !== 'user_text') return
      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      ws.send(JSON.stringify({ type: 'agent_text', text: 'Hello from Casper.' }))
      ws.send(JSON.stringify({ type: 'agent_text', text: 'How are you?' }))
      ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })

  await page.goto('/')
  const input = page.getByPlaceholder(/message/i)
  await input.fill('hello')
  await input.press('Enter')

  await expect(page.getByText('Hello from Casper. How are you?')).toBeVisible()
  await expect(page.getByText('Hello from Casper.', { exact: true })).toHaveCount(0)
})

test('assistant replies show which agent handled them', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type !== 'user_text') return
      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      ws.send(JSON.stringify({ type: 'agent_text', text: "Here's the script.", agent: 'coding' }))
      ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })

  await page.goto('/')
  const input = page.getByPlaceholder(/message/i)
  await input.fill('write a script')
  await input.press('Enter')

  await expect(page.getByText(/routed to coding agent/i)).toBeVisible()
})

test('research replies show source links and confidence', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type !== 'user_text') return
      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      ws.send(
        JSON.stringify({
          type: 'agent_text',
          text: 'Cloves contain eugenol.',
          agent: 'research',
          sources: [
            {
              title: 'Clove',
              url: 'https://en.wikipedia.org/wiki/Clove',
              confidence: 0.9,
            },
          ],
        }),
      )
      ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })

  await page.goto('/')
  const input = page.getByPlaceholder(/message/i)
  await input.fill('research cloves')
  await input.press('Enter')

  const link = page.getByRole('link', { name: /clove · 90%/i })
  await expect(link).toBeVisible()
  await expect(link).toHaveAttribute('href', 'https://en.wikipedia.org/wiki/Clove')
  await expect(page.getByText(/routed to research agent/i)).toBeVisible()
})

test('coding replies expose a saved script download', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type !== 'user_text') return
      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      ws.send(
        JSON.stringify({
          type: 'agent_text',
          text: "Here's the Python script:",
          agent: 'coding',
          artifact: {
            name: 'script.py',
            url: '/artifacts/script.py',
            task: 'write a script',
            created_at: '2026-11-20T00:00:00+00:00',
            success: true,
            output_preview: 'ok',
          },
        }),
      )
      ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })

  await page.goto('/')
  const input = page.getByPlaceholder(/message/i)
  await input.fill('write a script')
  await input.press('Enter')

  const link = page.getByRole('link', { name: 'script.py' })
  await expect(link).toBeVisible()
  await expect(link).toHaveAttribute('href', '/artifacts/script.py')
})

test('mic button streams audio frames to /ws', async ({ page }) => {
  const sent: Array<{ type: string; final?: boolean }> = []

  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type === 'user_audio') sent.push(frame)
    })
  })

  await page.goto('/')
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect.poll(() => sent.length, { timeout: 5000 }).toBeGreaterThan(1)
  expect(sent.every((frame) => frame.type === 'user_audio' && frame.final === false)).toBe(true)
})

test('live partial transcript is visible while speaking', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type === 'user_audio') {
        ws.send(JSON.stringify({ type: 'agent_text', text: 'I think the wea', is_final: false }))
      }
    })
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(page.getByText('I think the wea')).toBeVisible()
})

test('always-on streams wake audio and reacts to a wake frame', async ({ page }) => {
  const sent: Array<{ type: string; mode?: string; enabled?: boolean }> = []
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      sent.push(frame)
      if (frame.type === 'user_audio' && frame.mode === 'wake') {
        ws.send(JSON.stringify({ type: 'wake' }))
      }
    })
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Enable always-on' }).click()
  await expect.poll(() => sent.some((f) => f.type === 'always_on' && f.enabled), { timeout: 5000 }).toBe(true)
  await expect.poll(() => sent.some((f) => f.type === 'user_audio' && f.mode === 'wake'), { timeout: 5000 }).toBe(true)
  await expect(page.getByRole('button', { name: 'Stop listening' })).toBeVisible()
})

test('always-on switches itself off when no wake model is installed', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      if (JSON.parse(String(message)).type === 'always_on') {
        ws.send(JSON.stringify({ type: 'error', code: 'WAKE_MODEL_MISSING_005', text: 'No wake model.' }))
      }
    })
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Enable always-on' }).click()
  await expect(page.getByText(/No wake model/).first()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Enable always-on' })).toBeVisible()
})

test('mic streams bounded 100ms frames (not one per render quantum)', async ({ page }) => {
  const times: number[] = []
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type === 'user_audio') times.push(Date.now())
    })
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Start listening' }).click()
  await page.waitForTimeout(1200)
  expect(times.length).toBeLessThan(30) // ~10/sec expected, not ~375/sec
  expect(times.length).toBeGreaterThan(2)
})

test('toggling mic twice does not leak the first capture session', async ({ page }) => {
  const frames: Array<{ type: string; final?: boolean }> = []
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      if (frame.type === 'user_audio') frames.push(frame)
    })
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Start listening' }).click()
  await page.waitForTimeout(300)
  await page.getByRole('button', { name: 'Stop listening' }).click()
  const countAtStop = frames.length
  await page.waitForTimeout(600)
  expect(frames.length - countAtStop).toBeLessThan(3) // old worklet stopped posting
})

test('shows Casper thinking and lets the user stop the reply', async ({ page }) => {
  const sent: string[] = []
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      sent.push(frame.type)
      if (frame.type === 'user_text') ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      if (frame.type === 'interrupt') ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })
  await page.goto('/')
  const input = page.getByPlaceholder(/message/i)
  await input.fill('hello')
  await input.press('Enter')
  await expect(page.getByText('Thinking…')).toBeVisible()

  await page.getByRole('button', { name: 'Stop reply' }).click()
  expect(sent).toContain('interrupt')
  await expect(page.getByText('Ready')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send message' })).toBeVisible()
})

test('a dropped connection does not leave Casper thinking', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      if (JSON.parse(String(message)).type !== 'user_text') return
      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      setTimeout(() => void ws.close(), 300)
    })
  })
  await page.goto('/')
  const input = page.getByPlaceholder(/message/i)
  await input.fill('hello')
  await input.press('Enter')
  await expect(page.getByText('Thinking…')).toBeVisible()
  await expect(page.getByText(/Reconnecting/)).toBeVisible()
  await expect(page.getByText('Ready')).toBeVisible()
})

test('speaking from another page opens the chat', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      if (JSON.parse(String(message)).type !== 'user_audio') return
      ws.send(JSON.stringify({ type: 'agent_text', text: 'what time is', is_final: false }))
    })
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Settings' }).click()
  await expect(page.getByRole('heading', { name: 'Settings' })).toBeVisible()
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(page.getByTestId('partial-transcript')).toHaveText('what time is')
  await expect(page.getByRole('heading', { name: 'Settings' })).toHaveCount(0)
})

test('the sidebar collapses, keeps working and stays collapsed after a reload', async ({ page }) => {
  await page.goto('/')
  const sidebar = page.locator('aside')
  await page.getByRole('button', { name: 'Collapse sidebar' }).click()
  await expect(sidebar).toHaveCSS('width', '61px')

  await page.reload()
  await expect(sidebar).toHaveCSS('width', '61px')
  await page.getByRole('button', { name: 'Models', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Models', exact: true })).toBeVisible()

  await page.getByRole('button', { name: 'Expand sidebar' }).click()
  await expect(sidebar).toHaveCSS('width', '240px')
})
