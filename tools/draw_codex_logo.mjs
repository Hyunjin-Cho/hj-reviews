// Writes hooks/codex_logo.json, the pictures of the start logo for Codex, from the drawing in hooks/logo.ts. Needs Node.js 22.18 or later.
//   node tools/draw_codex_logo.mjs          compares only. Exit 1 when the file is out of date
//   node tools/draw_codex_logo.mjs --write  writes the file
import { readFileSync, writeFileSync } from 'node:fs'
import { SECONDS, SMALL, WIDE, scene } from '../hooks/logo.ts'

const file = new URL('../hooks/codex_logo.json', import.meta.url)
const picture = (ultra, columns) => {
  const { dots } = scene(SECONDS, ultra, columns, '')
  const row = y => dots.slice(y * columns, (y + 1) * columns).map(color => color.toString(16).padStart(6, '0')).join('')
  return Array.from({ length: dots.length / columns }, (_, y) => row(y))
}
const pictures = Object.fromEntries([['hj-review', false], ['hj-review-ultra', true]].map(([name, ultra]) => [name, [WIDE, SMALL].map(columns => picture(ultra, columns))]))
const text = JSON.stringify(pictures, null, 1) + '\n'
if (process.argv.includes('--write')) writeFileSync(file, text)
else if (readFileSync(file, 'utf8') !== text) {
  console.log('hooks/codex_logo.json is out of date. Run: node tools/draw_codex_logo.mjs --write')
  process.exit(1)
}
console.log('hooks/codex_logo.json agrees with hooks/logo.ts')
