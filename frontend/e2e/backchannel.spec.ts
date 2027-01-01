import { readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

// Half a second of speech and then quiet: short enough to be a "mm-hmm".
const speech = readFileSync(fileURLToPath(new URL('../../src/tests/fixtures/audio/speech.wav', import.meta.url)))
const short = join(tmpdir(), 'casper-short-sound.wav')
const clip = Buffer.alloc(44 + 16000 * 2 * 6)
speech.copy(clip, 0, 0, 44)
clip.writeUInt32LE(clip.length - 8, 4)
clip.writeUInt32LE(clip.length - 44, 40)
speech.copy(clip, 44, 44 + 9600, 44 + 9600 + 16000)
writeFileSync(short, clip)

test.use({
  launchOptions: {
    args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${short}`],
  },
})

for (const interrupt of [false, true]) {
  test(`a short sound judged ${interrupt ? 'words stops' : 'a mm-hmm leaves'} Casper ${interrupt ? '' : 'talking'}`, async ({ page }) => {
    const sent: string[] = []
    await page.routeWebSocket('**/ws', (ws) => {
      ws.onMessage((message) => {
        const { type } = JSON.parse(String(message))
        sent.push(type)
        if (type === 'user_text') {
          ws.send(JSON.stringify({ type: 'agent_text', text: 'Once upon a time.' }))
          ws.send(JSON.stringify({ type: 'agent_audio', sample_rate: 24000, pcm: 'AAAA'.repeat(480000) }))
        }
        if (type === 'barge_check') ws.send(JSON.stringify({ type: 'barge_verdict', interrupt }))
      })
    })
    await page.goto('/')
    await page.getByRole('textbox').first().fill('tell me a story')
    await page.keyboard.press('Enter')
    await expect(page.getByText('Once upon a time.')).toBeVisible()
    await page.getByRole('button', { name: 'Start listening' }).click()
    await expect.poll(() => sent.includes('barge_check'), { timeout: 20000 }).toBe(true)
    if (interrupt) await expect.poll(() => sent.includes('user_audio')).toBe(true)
    else await page.waitForTimeout(1000)
    expect(sent.includes('interrupt')).toBe(interrupt)
    if (!interrupt) expect(sent).not.toContain('user_audio')
  })
}
