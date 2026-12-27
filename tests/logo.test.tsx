// Tests of the start logo. Run them with: claude plugin test .
import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import { cells, scene, SECONDS, svg } from '../hooks/logo'

const ROW = { plugin: 'hj-reviews', component: 'Placed', requestId: 'row' } as const
const START = 1_800_000_000_000
const prompt = (text: string) => ({ text, wait: false, origin: { kind: 'composer' } }) as const
const typed = (name: string) => ({ ...prompt(`/${name}`), command: { name, args: '' } })

// Stands for everything beneath the plugin
function engine(on: On, room = true) {
  const placed: string[] = []
  const sent: string[] = []
  const painted: string[] = []
  on('prompt.submit', (_, e) => {
    sent.push(e.text)
    return { text: e.text }
  })
  on('fs.read', () => ({ value: '{"version": "10.4.0"}' }))
  on('ui.place', (_, e) => {
    if (!room) throw new Error('no room')
    placed.push(e.id)
    return { value: { isPlaced: true, requestId: ROW.requestId } }
  })
  on('ui.blit', (_, e) => {
    if ('cells' in e && e.cells) painted.push(e.cells)
    return { value: {} }
  })
  return { placed, painted, sent, clock: mock.clock(on, { now: START }) }
}

test('a review shows the logo, anything else does not', async ($, on) => {
  const { placed } = engine(on)
  for (const name of ['hj-review', 'hj-reviews:hj-review', 'hj-reviews:hj-review-ultra', 'hj-review-notes', 'review']) await $.prompt.submit(typed(name))
  await $.prompt.submit(prompt('what does /hj-review do?'))
  expect(placed).toEqual([`logo-${START}`, `logo-${START}`, `logo-ultra-${START}`])
})

test('a review starts even when the logo fails', async ($, on) => {
  const { sent } = engine(on, false)
  await $.prompt.submit(typed('hj-review'))
  expect(sent).toEqual(['/hj-review'])
})

test('it moves in the terminal, then stands still', async ($, on) => {
  const { painted, clock } = engine(on)
  await $.prompt.submit(typed('hj-review'))
  const ui = await $.ui.mount({ ...ROW, surface: 'terminal', props: { id: `logo-${START}`, plugin: 'hj-reviews' }, viewport: { columns: 100, rows: 40 } })
  expect(await ui.find({ type: 'Raster' })).toBeDefined()
  await clock.advance(1000)
  const early = painted.length
  expect(early > 5).toBe(true)
  await clock.advance(4000)
  const end = painted.length
  await clock.advance(4000)
  expect(painted.length).toBe(end)
  expect(painted.at(-1)).toBe(cells(scene(SECONDS, false, 98, '10.4')))
  await ui.unmount()
})

test('every surface and width gets a drawing', async ($, on) => {
  engine(on)
  for (const id of [`logo-${START}`, `logo-ultra-${START}`]) {
    const props = { id, plugin: 'hj-reviews' }
    for (const [columns, type] of [[200, 'Raster'], [80, 'Raster'], [60, 'Raster'], [30, 'Text']] as const) {
      const ui = await $.ui.mount({ ...ROW, surface: 'terminal', props, viewport: { columns, rows: 40 } })
      expect(await ui.find({ type })).toBeDefined()
      await ui.unmount()
    }
    for (const surface of ['desktop', 'vscode', 'mobile'] as const) {
      const ui = await $.ui.mount({ ...ROW, surface, props })
      expect(await ui.find({ type: 'Svg' })).toBeDefined()
      await ui.unmount()
    }
  }
})

test('the pictures fit their limits', () => {
  for (const ultra of [false, true]) {
    expect(svg(ultra, '10.4').length < 131_072).toBe(true)
    for (const columns of [40, 71, 72, 300]) {
      const logo = scene(1, ultra, columns, '10.4')
      expect(logo.columns <= columns).toBe(true)
      expect(logo.dots.length).toBe(logo.columns * (logo.rows - 1) * 2)
      expect(logo.words.every(word => word.column + word.text.length <= logo.columns)).toBe(true)
    }
  }
})
