// The start logo: a lighthouse whose beam sweeps over lines of code until it stops on a bug.
// scene() gives the picture of one moment as pixels. cells() packs it for a terminal, where one
// character holds two pixels, one above the other. svg() makes a moving picture for the apps.

export type Logo = { columns: number; rows: number; dots: number[]; words: Word[] }
type Word = { column: number; row: number; text: string; color: number }

export const SECONDS = 3.2 // after this nothing moves any more
export const WIDE = 72
export const SMALL = 40

const LETTERS: Record<string, string[]> = {
  H: ['10001', '10001', '10001', '11111', '10001', '10001', '10001'],
  J: ['00111', '00010', '00010', '00010', '00010', '10010', '01100'],
  R: ['11110', '10001', '10001', '11110', '10100', '10010', '10001'],
  E: ['11111', '10000', '10000', '11110', '10000', '10000', '11111'],
  V: ['10001', '10001', '10001', '10001', '10001', '01010', '00100'],
  I: ['111', '010', '010', '010', '010', '010', '111'],
  W: ['10001', '10001', '10001', '10101', '10101', '11011', '10001'],
}
const DUSK = [0x0d1033, 0x232060, 0x4d2f7d, 0x8f3f7f, 0xd9606b, 0xf7a56b]
const AURORA = [0x050a1f, 0x0b1a3a, 0x0f3a52, 0x17695f, 0x3fae7c, 0x9fe0a0]
const DITHER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
const STARS = [[2, 2], [22, 1], [5, 6], [64, 0], [30, 0], [48, 1], [18, 4], [71, 2]]
const CODE = [[17, 24, 9], [17, 36, 14], [17, 55, 12], [19, 28, 6], [19, 37, 10], [19, 50, 15], [21, 22, 12], [21, 38, 5], [21, 46, 20], [23, 30, 16], [23, 50, 8], [23, 62, 9]]
const ROCK = [[3, 17, 17], [1, 18, 20], [0, 19, 21], [0, 20, 19], [0, 21, 17], [0, 22, 14], [0, 23, 11]]
const HEIGHT = 24
const SEA = 16
const LAMP = { x: 11, y: 4 }
const WHITE = 0xffffff
const LIGHT = 0xffe9a8
const RED = 0xff3b30

const between = (value: number) => Math.min(1, Math.max(0, value))
const grain = (x: number, y: number) => {
  const value = Math.sin(x * 127.1 + y * 311.7) * 43758.5453
  return value - Math.floor(value)
}
const mix = (from: number, to: number, share: number) =>
  [16, 8, 0].reduce((sum, bit) => sum + (Math.round(((from >> bit) & 255) * (1 - share) + ((to >> bit) & 255) * share) << bit), 0)

/** The logo `seconds` after it appeared. `columns` is the room there is for it. */
export function scene(seconds: number, ultra: boolean, columns: number, version: string): Logo {
  const width = columns >= WIDE ? WIDE : SMALL
  const wide = width === WIDE
  const dots = new Array<number>(width * HEIGHT).fill(0)
  const at = (x: number, y: number) => dots[y * width + x] ?? 0
  const dot = (x: number, y: number, color: number) => {
    if (x >= 0 && x < width && y >= 0 && y < HEIGHT) dots[y * width + x] = color
  }
  const box = (x: number, y: number, w: number, h: number, color: number) => {
    for (let i = 0; i < w; i++) for (let j = 0; j < h; j++) dot(x + i, y + j, color)
  }

  // Sky, stars and water
  const sky = ultra ? AURORA : DUSK
  for (let y = 0; y < SEA; y++) {
    const level = (y / (SEA - 1)) ** 1.25 * (sky.length - 1)
    const step = Math.floor(level)
    for (let x = 0; x < width; x++) {
      const next = level - step > ((DITHER[(y % 4) * 4 + (x % 4)] ?? 0) + 0.5) / 16 ? 1 : 0
      dot(x, y, sky[Math.min(sky.length - 1, step + next)] ?? 0)
    }
  }
  for (let y = SEA; y < HEIGHT; y++) box(0, y, width, 1, mix(ultra ? 0x0c3344 : 0x2a1f55, 0x070d22, (y - SEA) / 7))
  STARS.forEach(([x = 0, y = 0], n) => dot(x, y, mix(sky[1] ?? 0, WHITE, 0.55 + 0.45 * Math.sin(seconds * 3 + n * 1.7))))

  // Lines of code float on the water. The beam moves over them and stops at the bug
  const moved = between(seconds / 2.6)
  const target = wide ? 57 : 32
  const spot = 20 + (target - 20) * moved * moved * (3 - 2 * moved)
  for (const [y = 0, x = 0, length = 0] of CODE) {
    for (let i = 0; i < length; i++) {
      const lit = between(1 - Math.abs(x + i - spot - (y - 19) * 0.6) / 9)
      dot(x + i, y, mix(ultra ? 0x1f5a66 : 0x4a3a86, LIGHT, lit))
    }
  }
  const dx = spot - LAMP.x
  const dy = 19 - LAMP.y
  for (let x = LAMP.x + 2; x < width; x++) {
    for (let y = 0; y < HEIGHT; y++) {
      const along = ((x - LAMP.x) * dx + (y - LAMP.y) * dy) / (dx * dx + dy * dy)
      const off = Math.abs((x - LAMP.x) * dy - (y - LAMP.y) * dx) / Math.hypot(dx, dy)
      const reach = 0.7 + along * 5
      if (along > 0 && along <= 1.12 && off < reach) dot(x, y, mix(at(x, y), 0xfff0b0, (0.62 - along * 0.34) * (1 - (off / reach) * 0.55)))
    }
  }
  const found = between((seconds - 2.1) / 0.4)
  if (found > 0) {
    const color = mix(LIGHT, RED, found)
    box(target - 3, 19, 7, 1, color)
    box(target - 4, 18, 1, 3, color)
    box(target + 4, 18, 1, 3, color)
  }

  // Rock and tower
  for (const [x = 0, y = 0, length = 0] of ROCK) for (let i = 0; i < length; i++) dot(x + i, y, grain(x + i, y) > 0.72 ? 0x3b3350 : 0x1c182e)
  for (let y = 6; y < 17; y++) {
    const half = y < 9 ? 1 : y < 13 ? 2 : 3
    const paint = (y >= 8 && y < 10) || (y >= 12 && y < 14) ? 0xd8433b : 0xf5efe2
    for (let x = -half; x <= half; x++) dot(LAMP.x + x, y, mix(paint, 0x2a1f45, x > 0 ? 0.34 : x < 0 ? 0 : 0.1))
  }
  box(10, 15, 2, 2, 0x2a1f45)
  box(8, 5, 7, 1, 0x2b2340)
  box(9, 3, 5, 2, 0x2b2340)
  box(10, 3, 3, 2, 0xfff3b8)
  box(9, 2, 5, 1, 0xd8433b)
  box(10, 1, 3, 1, 0xb5332f)
  dot(11, 0, 0xf5efe2)

  if (wide) {
    for (const shadow of [1, 0]) {
      let x = 21 + shadow
      for (const letter of 'HJ REVIEW') {
        const rows = LETTERS[letter]
        rows?.forEach((row, j) => [...row].forEach((bit, i) => bit === '1' && dot(x + i, 3 + shadow + j, shadow ? 0x140f2e : mix(WHITE, 0xffdf9a, j / 6))))
        x += rows ? (rows[0]?.length ?? 0) + 1 : 3
      }
    }
  }

  const row = HEIGHT / 2
  const start = `${wide ? '' : 'HJ REVIEW '}v${version}`
  const words = [
    { column: 1, row, text: start, color: 0xe8894f },
    { column: start.length + 3, row, text: wide ? `${ultra ? 'ultra · ' : ''}reading every line` : ultra ? 'ultra' : 'reading', color: 0x8a93a3 },
  ]
  return { columns: width, rows: row + 1, dots, words }
}

/** The cells of a terminal, as the element Raster takes them. */
export function cells(logo: Logo): string {
  const plain = 0x01000000 // the terminal's own color
  const packed = new Uint32Array(logo.columns * logo.rows * 3)
  for (let row = 0; row < logo.rows; row++) {
    for (let x = 0; x < logo.columns; x++) {
      const top = logo.dots[row * 2 * logo.columns + x]
      const below = logo.dots[(row * 2 + 1) * logo.columns + x]
      packed.set(top === undefined || below === undefined ? [32, plain, plain] : [0x2580, top, below], (row * logo.columns + x) * 3)
    }
  }
  for (const { column, row, text, color } of logo.words) {
    ;[...text].forEach((letter, i) => packed.set([letter.codePointAt(0) ?? 32, color, plain], (row * logo.columns + column + i) * 3))
  }
  let bytes = ''
  for (const byte of new Uint8Array(packed.buffer)) bytes += String.fromCharCode(byte)
  return btoa(bytes)
}

const FRAMES = 20

/** The same logo as a picture that moves by itself, for the desktop app and VS Code. */
export function svg(ultra: boolean, version: string): string {
  // Fewer colors keep the picture small
  const frame = (seconds: number) => scene(seconds, ultra, WIDE, version).dots.map(color => color & 0xf8f8f8)
  const paint = (dots: number[], under?: number[]) => {
    const lines = new Map<number, string>()
    for (let i = 0; i < dots.length; ) {
      const color = dots[i] ?? 0
      let end = i + 1
      if (under && under[i] === color) { i = end; continue }
      while (end % WIDE && dots[end] === color && !(under && under[end] === color)) end++
      lines.set(color, `${lines.get(color) ?? ''}M${i % WIDE} ${Math.floor(i / WIDE)}h${end - i}`)
      i = end
    }
    return [...lines].map(([color, path]) => `<path stroke="#${color.toString(16).padStart(6, '0')}" d="${path}"/>`).join('')
  }
  const last = frame(SECONDS)
  const step = SECONDS / FRAMES
  const moving = Array.from({ length: FRAMES }, (_, n) => `<g class="f" style="animation-delay:${(n * step).toFixed(2)}s">${paint(frame(n * step), last)}</g>`)
  const words = scene(SECONDS, ultra, WIDE, version).words.map(word => `<text x="${word.column}" y="25.6" fill="#${word.color.toString(16)}">${word.text}</text>`)
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${WIDE} 27" width="576" height="216" shape-rendering="crispEdges">` +
    `<style>.f{opacity:0;animation:s ${step.toFixed(2)}s step-end}@keyframes s{0%{opacity:1}100%{opacity:0}}` +
    `@media(prefers-reduced-motion:reduce){.f{animation:none}}text{font:1.66px ui-monospace,Menlo,Consolas,monospace}</style>` +
    `<g transform="translate(0 .5)" stroke-width="1.02">${paint(last)}${moving.join('')}</g>${words.join('')}</svg>`
  )
}
