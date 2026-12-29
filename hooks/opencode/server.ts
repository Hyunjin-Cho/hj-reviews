// The part of the OpenCode plugin that runs in its server: the two skills and the commands /hj-review and /hj-review-ultra.
// Install: opencode plugin add github:Hyunjin-Cho/hj-reviews
import { readFileSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { Plugin, Skill } from "@opencode/plugin"
import { call, skill } from "./skills"

export default Plugin.define({
  id: "hj-reviews",
  async setup(ctx) {
    const skills = ["hj-review", "hj-review-ultra"].map((id) => {
      const path = fileURLToPath(new URL(`../../skills/${id}/SKILL.md`, import.meta.url))
      return skill(id, path, readFileSync(path, "utf8"))
    })
    await ctx.skill.transform((editor) => {
      for (const { id, path, description, content } of skills) {
        // autoinvoke: a review costs tokens, so it never starts by itself
        editor.add({ id: Skill.ID.make(id), name: Skill.Name.make(id), description, autoinvoke: false, path: Skill.Info.fields.path.make(path), content })
      }
    })
    await ctx.command.transform((editor) => {
      for (const { id, description } of skills) {
        editor.add({
          name: id,
          description,
          execute: async ({ sessionID, prompt, delivery }) => {
            await ctx.session.prompt({ ...prompt, sessionID, text: call(id, prompt.text), delivery })
          },
        })
      }
    })
  },
})
