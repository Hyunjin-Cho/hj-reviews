// Tests of what the OpenCode plugin knows about the skills. Run them with: claude plugin test .
import { expect, test } from 'claude-code/testing'
import { call, skill, started } from '../hooks/opencode/skills'

const TEXT = '---\nname: hj-review\ndescription: >\n  Review a project.\n  Costs $& tokens.\ndisable-model-invocation: true\n---\n\n# hj-review\n\n    python3 ${CLAUDE_SKILL_DIR}/scripts/lead.py look\n\n---\n`${CLAUDE_SKILL_DIR}` is the folder.\n'

test('a skill comes with its real folder', () => {
  for (const text of [TEXT, TEXT.replaceAll('\n', '\r\n')]) {
    const { path, description, content } = skill('hj-review', '/home/a b/$&/hj-review/SKILL.md', text)
    expect(path).toBe('/home/a b/$&/hj-review/SKILL.md')
    expect(description).toBe('Review a project. Costs $& tokens.')
    expect(content).toBe('\n# hj-review\n\n    python3 /home/a\\ b/$&/hj-review/scripts/lead.py look\n\n---\n`/home/a\\ b/$&/hj-review` is the folder.\n')
  }
  expect(skill('hj-review', 'C:\\dev\\hj-review\\SKILL.md', TEXT).content.includes('python3 C:/dev/hj-review/scripts/lead.py')).toBe(true)
  expect(() => skill('hj-review', '/a/SKILL.md', '# no front matter')).toThrow()
})

test('only a review shows the logo, each its own', () => {
  const cases: [string, string | undefined][] = [
    ['/hj-review', 'hj-review'],
    ['/hj-review-ultra look', 'hj-review-ultra'],
    [call('hj-review', 'look'), 'hj-review'],
    [call('hj-review-ultra', ''), 'hj-review-ultra'],
    ['/hj-review-notes', undefined],
    ['what does /hj-review do?', undefined],
    ['the skill has id: "hj-review"', undefined],
  ]
  for (const [text, id] of cases) expect(started(text)).toBe(id)
})
