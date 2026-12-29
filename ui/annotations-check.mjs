import assert from "node:assert/strict"
import { join } from "node:path"

// Called after two answers in the offline post. Save only the second one.
export async function checkAnnotations(page, screens) {
  const assistant = page.getByRole("complementary", { name: "Reading assistant" })
  const quote = (await assistant.locator("blockquote").innerText()).trim()
  const last = assistant.locator("[data-exchange]").last()
  const [question, answer] = await last.locator("p").allInnerTexts()
  const toolbar = page.getByRole("button", { name: "Highlights", exact: true })
  const panel = page.getByRole("dialog", { name: "Highlights", exact: true })
  const click = name => panel.getByRole("button", { name, exact: true }).click()
  const note = panel.getByRole("textbox", { name: "Private annotation" })
  const closed = () => panel.waitFor({ state: "hidden" })

  await last.getByRole("button", { name: "Save exchange with highlight" }).click()
  assert.ok(await panel.getByRole("checkbox", { name: "Include this exchange" }).isChecked())
  const observation = "Check the same tasks again after the next change."
  await note.fill(observation)
  const saving = page.waitForRequest("**/api/save_reading_annotation")
  await click("Save highlight")
  const payload = (await saving).postDataJSON()
  assert.equal(payload.excerpt.quote, quote)
  assert.equal(payload.excerpt.context, "")
  assert.equal(payload.exchanges.length, 1)
  assert.deepEqual(Object.keys(payload.exchanges[0]).sort(), ["answer", "by", "question"])
  assert.equal(payload.exchanges[0].question, question)
  assert.equal(payload.exchanges[0].answer, answer)
  await closed()
  await page.waitForFunction(text => [...(CSS.highlights.get("reader-highlights") ?? [])].some(range => range.toString() === text), quote)

  await toolbar.click()
  await panel.getByText(observation, { exact: true }).waitFor()
  await panel.locator("summary").click()
  await panel.getByText(answer, { exact: true }).waitFor()
  if (screens) await page.screenshot({ path: join(screens, "post-highlights.png"), animations: "disabled" })
  await click("Edit highlight")
  const revised = "Compare against the same baseline on Thursday."
  await note.fill(revised)
  await click("Save highlight")
  await closed()
  await toolbar.click()
  await panel.getByText(revised, { exact: true }).waitFor()
  await panel.getByText(question, { exact: true }).waitFor()
  await click("Show highlight")
  await closed()
  await toolbar.click()
  await click("Delete highlight")
  await click("Delete")
  await page.waitForFunction(() => !CSS.highlights.get("reader-highlights")?.size)
  await click("Close highlights")
  await closed()
  assert.ok(await assistant.isVisible())
}
