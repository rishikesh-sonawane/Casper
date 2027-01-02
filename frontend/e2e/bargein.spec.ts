import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

// Real speech: the default fake mic only beeps, which is too short to interrupt.
const speech = fileURLToPath(new URL('../../src/tests/fixtures/audio/speech.wav', import.meta.url))

test.use({
  launchOptions: {
    args: [
      '--use-fake-device-for-media-stream',
      '--use-fake-ui-for-media-stream',
      `--use-file-for-fake-audio-capture=${speech}`,
    ],
  },
})

test('speaking over audio still playing after the reply was sent interrupts it, and late frames are dropped', async ({ page }) => {
  const sent: Array<{ type: string; at: string }> = []
  let stage = 'before'
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      const frame = JSON.parse(String(message))
      sent.push({ type: frame.type, at: stage })
      if (frame.type === 'user_text') {
        ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
        ws.send(JSON.stringify({ type: 'agent_text', text: 'Once upon a time.' }))
        ws.send(JSON.stringify({ type: 'status', state: 'speaking' }))
        ws.send(JSON.stringify({ type: 'agent_audio', sample_rate: 24000, pcm: 'AAAA'.repeat(480000) }))
        ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
        stage = 'reply sent'
      }
      if (frame.type === 'barge_check') ws.send(JSON.stringify({ type: 'barge_verdict', interrupt: true }))
      if (frame.type === 'interrupt' && stage === 'reply sent') {
        stage = 'interrupted'
        ws.send(JSON.stringify({ type: 'agent_text', text: 'STALE SENTENCE.' }))
        ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
        ws.send(JSON.stringify({ type: 'agent_text', text: 'fresh words', is_final: true }))
      }
    })
  })
  await page.goto('/')
  await page.getByRole('textbox').first().fill('tell me a story')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Once upon a time.')).toBeVisible()
  await page.getByRole('button', { name: 'Start listening' }).click()
  await expect(page.getByText('fresh words')).toBeVisible({ timeout: 20000 })
  await expect(page.getByText('STALE SENTENCE.')).toHaveCount(0)
  expect(sent.filter((f) => f.type === 'user_audio' && f.at === 'reply sent')).toHaveLength(0)
  await expect.poll(() => sent.filter((f) => f.type === 'user_audio' && f.at === 'interrupted').length).toBeGreaterThan(2)
})

test('a question split by a pause becomes one bubble with one answer', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      if (JSON.parse(String(message)).type !== 'user_text') return
      const reply = (text: string) => ws.send(JSON.stringify({ type: 'agent_text', text }))
      const status = (state: string) => ws.send(JSON.stringify({ type: 'status', state }))
      reply('Earlier answer.')
      status('idle')
      status('processing')
      ws.send(JSON.stringify({ type: 'agent_text', text: 'What is the tallest?', is_final: true }))
      reply('The tallest what?')
      status('idle')
      status('processing')
      ws.send(JSON.stringify({
        type: 'agent_text', text: 'What is the tallest building?', is_final: true, replaces_previous: true,
      }))
      reply('The Burj Khalifa.')
      status('idle')
    })
  })
  await page.goto('/')
  await page.getByRole('textbox').first().fill('earlier question')
  await page.keyboard.press('Enter')
  await expect(page.getByText('The Burj Khalifa.')).toBeVisible()
  await expect(page.getByText('What is the tallest building?')).toHaveCount(1)
  await expect(page.getByText('What is the tallest?', { exact: true })).toHaveCount(0)
  await expect(page.getByText('The tallest what?')).toHaveCount(0)
  await expect(page.getByText('Earlier answer.')).toBeVisible()
})

test('the spoken filler is not written into the reply', async ({ page }) => {
  await page.routeWebSocket('**/ws', (ws) => {
    ws.onMessage((message) => {
      if (JSON.parse(String(message)).type !== 'user_text') return
      ws.send(JSON.stringify({ type: 'status', state: 'processing' }))
      ws.send(JSON.stringify({ type: 'agent_text', text: 'One moment.', is_filler: true }))
      ws.send(JSON.stringify({ type: 'agent_text', text: 'Here it is.\n' }))
      ws.send(JSON.stringify({ type: 'agent_text', text: '## Next' }))
      ws.send(JSON.stringify({ type: 'status', state: 'idle' }))
    })
  })
  await page.goto('/')
  await page.getByRole('textbox').first().fill('go')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Here it is.')).toBeVisible()
  await expect(page.getByText('Next', { exact: true })).toBeVisible()
  await expect(page.getByText('One moment.')).toHaveCount(0)
  await expect(page.getByText('##')).toHaveCount(0)
})
