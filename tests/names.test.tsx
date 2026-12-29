// Tests of the short names in the list of commands. Run them with: claude plugin test .
import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'

const shown = { description: 'long text', isHidden: false }

// Stands for everything beneath the plugin
function engine(on: On, { taken = [] as string[], window = true } = {}) {
  const names: string[] = []
  const ran: string[] = []
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', (_, e) => {
    if (taken.includes(e.name)) throw new Error('refused')
    names.push(e.name)
    return { value: { command: e.name } }
  })
  on('command.describe', () => shown)
  on('command.run', (_, e) => {
    ran.push(`${e.command} ${e.args}`)
    return {}
  })
  on('session.surfaces', () => ({ value: window ? ['terminal'] : [] }))
  return { names, ran, clock: mock.clock(on, { now: 1_800_000_000_000 }) }
}
const start = { cwd: '/x', surface: 'terminal', isInteractive: true } as const
const describe = (command: string) => ({ command, ...shown, immediate: false, provider: { plugin: 'hj-reviews', tier: 'user' } }) as const

test('the list has the short names and not the long ones', async ($, on) => {
  const { names } = engine(on)
  await $.session.start(start)
  expect(names).toEqual(['hj-review', 'hj-review-ultra'])
  for (const [name, hidden] of [['hj-reviews:hj-review', true], ['hj-reviews:hj-review-ultra', true], ['hj-review', false], ['other:hj-review', false]] as const)
    expect((await $.command.describe(describe(name))).isHidden).toBe(hidden)
})

test('a short name starts the skill with the same words', async ($, on) => {
  const { ran, clock } = engine(on)
  await $.session.start(start)
  await $.command.run({ command: 'hj-review-ultra', args: 'look at src' })
  await clock.advance(10)
  expect(ran).toEqual(['hj-reviews:hj-review-ultra look at src'])
})

test('a name that is taken stays with its owner, and the long one stays in the list', async ($, on) => {
  const { ran, clock } = engine(on, { taken: ['hj-review'] })
  await $.session.start(start)
  expect((await $.command.describe(describe('hj-reviews:hj-review'))).isHidden).toBe(false)
  expect((await $.command.describe(describe('hj-reviews:hj-review-ultra'))).isHidden).toBe(true)
  await $.command.run({ command: 'hj-review', args: 'x' })
  await clock.advance(10)
  expect(ran).toEqual(['hj-review x'])
})

test('without a window it names the command that works', async ($, on) => {
  const { ran } = engine(on, { window: false })
  await $.session.start(start)
  const answer = await $.command.run({ command: 'hj-review', args: 'x' })
  expect(answer.exitCode).toBe(1)
  expect(answer.text?.includes('/hj-reviews:hj-review')).toBe(true)
  expect(ran).toEqual([])
})
