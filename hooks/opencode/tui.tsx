// Shows the moving start logo in the terminal UI of OpenCode, above the prompt, like register.tsx does in Claude Code.
// It is drawn as cells and not as a picture, so every terminal with true color shows it. It never reaches the model.
import { readFileSync } from "node:fs"
import { Plugin } from "@opencode/plugin/tui"
import { FrameBufferRenderable, RGBA, type BoxRenderable } from "@opentui/core"
import { createSignal, onCleanup, Show } from "solid-js"
import { scene, SECONDS, SMALL, type Logo } from "../logo"
import { started } from "./skills"

const EVERY = 80 // milliseconds between two pictures
const ROWS = 13
// A review that starts without the command is seen when the skill loads
const SKILL = /^(?:hj-reviews:)?hj-review(-ultra)?$/

type Start = { ultra: boolean; began: number }

const colors = new Map<number, RGBA>()
function rgba(color: number): RGBA {
  let value = colors.get(color)
  if (!value) colors.set(color, (value = RGBA.fromInts((color >> 16) & 255, (color >> 8) & 255, color & 255, 255)))
  return value
}

/** Two pixels per cell, one above the other: the upper one is the color of the letter, the lower one the color behind it. */
function paint(canvas: FrameBufferRenderable, logo: Logo) {
  const buffer = canvas.frameBuffer
  for (let row = 0; row < logo.rows; row++) {
    for (let x = 0; x < logo.columns; x++) {
      const top = logo.dots[row * 2 * logo.columns + x]
      const below = logo.dots[(row * 2 + 1) * logo.columns + x]
      if (top !== undefined && below !== undefined) buffer.setCell(x, row, "▀", rgba(top), rgba(below))
    }
  }
  for (const word of logo.words) buffer.drawText(word.text, word.column, word.row, rgba(word.color))
  canvas.requestRender()
}

export default Plugin.define({
  id: "hj-reviews.logo.tui",
  setup(context) {
    const { version } = JSON.parse(readFileSync(new URL("../../.claude-plugin/plugin.json", import.meta.url), "utf8")) // the one place where it stands
    const [starts, setStarts] = createSignal<Record<string, Start>>({}) // by session
    const skillCalls = new Set<string>()

    const show = (session: string, ultra: boolean) => setStarts((all) => ({ ...all, [session]: { ultra, began: Date.now() } }))
    const hide = (session: string) => setStarts(({ [session]: _, ...others }) => others)

    const stop = context.data.listen(({ details }) => {
      try {
        const { type, data } = details as { type: string; data?: any }
        if (type === "session.inbox.enqueued" && data.item?.type === "user") {
          // The next message of the user takes the logo away, unless it starts a review itself
          const called = started(data.item.payload?.text ?? "")
          if (called) show(data.sessionID, called === "hj-review-ultra")
          else if (starts()[data.sessionID]) hide(data.sessionID)
        } else if (type === "session.tool.input.started" && /(?:^|__)skill$/.test(data.name)) {
          skillCalls.add(data.id)
        } else if (type === "session.tool.called" && skillCalls.delete(data.id)) {
          const loaded = SKILL.exec(data.input?.id ?? "")
          if (loaded && !starts()[data.sessionID]) show(data.sessionID, Boolean(loaded[1]))
        }
      } catch {} // a logo must never stop a review
    })

    function Lighthouse(props: Start) {
      let box: BoxRenderable | undefined
      let canvas: FrameBufferRenderable | undefined
      const draw = () => {
        // Its width is known after the first layout. A window that gets narrower or wider gets the other size
        if (!box || box.isDestroyed || box.width < SMALL) return
        const logo = scene(Math.min((Date.now() - props.began) / 1000, SECONDS), props.ultra, box.width, version)
        if (canvas?.width !== logo.columns) {
          canvas?.destroy()
          canvas = new FrameBufferRenderable(context.renderer, { width: logo.columns, height: logo.rows, respectAlpha: true })
          box.add(canvas)
        }
        paint(canvas, logo)
      }
      const timer = setInterval(() => {
        draw()
        if (Date.now() - props.began > SECONDS * 1000 && canvas) clearInterval(timer)
      }, EVERY)
      onCleanup(() => clearInterval(timer))
      return <box ref={box} width="100%" height={ROWS} marginBottom={1} flexShrink={0} overflow="hidden" onSizeChange={() => queueMicrotask(draw)} />
    }

    const remove = context.ui.slot({
      prepend: "session.composer.top",
      render: (input) => (
        <Show when={starts()[input.sessionID]} keyed>
          {(start) => <Lighthouse ultra={start.ultra} began={start.began} />}
        </Show>
      ),
    })

    return () => {
      stop()
      remove()
    }
  },
})
