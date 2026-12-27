import type { Register } from 'claude-code'
import { cells, scene, SECONDS, SMALL, svg } from './logo'

// Shows the logo under the line that starts a review. It never reaches the model, so it costs no tokens.
const REVIEW = /(?:^|:)hj-review(-ultra)?$/
const EVERY = 80 // milliseconds between two pictures

export const register: Register = on => {
  const widths = new Map<string, number>() // of the logos that a terminal shows and that still move
  let version = ''

  on('prompt.submit', async ($, e, next) => {
    const result = await next(e)
    const name = REVIEW.exec(e.command?.name ?? '')
    if (!name) return result
    const began = await $.clock.now()
    const id = `logo${name[1] ?? ''}-${began}`
    const row = await $.ui.place({ id })
    if (!row.isPlaced) return result
    const timer = $.clock.every(EVERY, async () => {
      const seconds = Math.min(((await $.clock.now()) - began) / 1000, SECONDS)
      const columns = widths.get(id)
      if (columns) await $.ui.blit({ requestId: row.requestId, key: 'logo', cells: cells(scene(seconds, id.includes('ultra'), columns, version)) })
      if (seconds === SECONDS) {
        timer.cancel()
        widths.delete(id)
      }
    })
    return result
  }).catch(($, e, next) => next(e)) // a logo must never stop a review

  on('ui.render', { component: 'Placed' }, async ($, e, next) => {
    const { id, plugin } = e.props
    if (plugin !== $.plugin.name || !id.startsWith('logo')) return next(e)
    version ||= String(JSON.parse(await $.fs.read(`${$.plugin.root}/.claude-plugin/plugin.json`)).version).replace(/\.0$/, '')
    const ultra = id.includes('ultra')
    if (e.surface !== 'terminal') {
      const { Svg } = $.ui.resolve(e)
      return <Svg source={svg(ultra, version)} alt="HJ REVIEW: the review has started" width={576} />
    }
    const { Box, Raster, Text } = $.ui.resolve(e)
    const room = (e.viewport?.columns ?? 80) - 2
    if (room < SMALL) return <Text color="yellow">{`HJ REVIEW v${version}`}</Text>
    // A redraw in the middle goes on where the picture is, a later one shows the end
    const seconds = ((await $.clock.now()) - Number(id.split('-').at(-1))) / 1000
    const logo = scene(Math.min(seconds, SECONDS), ultra, room, version)
    if (seconds < SECONDS) widths.set(id, logo.columns)
    return (
      <Box paddingY={1}>
        <Raster key="logo" columns={logo.columns} rows={logo.rows} cells={cells(logo)} />
      </Box>
    )
  })
}
