// What OpenCode needs to know about the two skills, without reading a file, so that it can be tested.

/** One skill from the text of its SKILL.md, with its real folder in the commands. Claude Code fills that in by itself, OpenCode does not. */
export function skill(id: string, path: string, text: string) {
  const parts = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(text.replaceAll("\r\n", "\n"))
  const description = /^description: >\n((?: {2}.*\n?)+)/m.exec(parts?.[1] ?? "")?.[1]
  if (!parts?.[2] || !description) throw new Error(`${id}: SKILL.md is not in the expected form`)
  const slashes = path.replaceAll("\\", "/") // Git Bash reads them on Windows, too
  const folder = slashes.slice(0, slashes.lastIndexOf("/")).replaceAll(" ", "\\ ")
  return { id, path, description: description.replace(/\s+/g, " ").trim(), content: parts[2].replaceAll("${CLAUDE_SKILL_DIR}", () => folder) }
}

/** What /hj-review sends to the model. The logo knows a start by this sentence. */
export const call = (id: string, words: string) => `Load the \`${id}\` skill with the skill tool (\`id: "${id}"\`) and follow its workflow for: ${words}`

const CALLED = /^\/hj-review(-ultra)?(?:\s|$)|\(`id: "hj-review(-ultra)?"`\) and follow its workflow/

/** Which review a message starts, or nothing. */
export function started(text: string): "hj-review" | "hj-review-ultra" | undefined {
  const called = CALLED.exec(text)
  return called ? (called[1] ?? called[2] ? "hj-review-ultra" : "hj-review") : undefined
}
