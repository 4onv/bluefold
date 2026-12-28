import assert from "node:assert/strict"

// Called with the first report open. Leave a review for the export and reopen checks.
export async function checkFindingReview(page) {
  const report = page.getByRole("article", { name: "Research report" })
  const review = report.getByRole("combobox", { name: "Your review of finding 1", exact: true })
  const progress = n => report.getByText(n + " of 1 reviewed", { exact: true }).waitFor()
  await progress(0)
  assert.equal(await review.inputValue(), "")
  let previous = ""
  for (const verdict of ["supports", "contradicts", "", "unclear"]) {
    const saved = page.waitForResponse(response => response.url().endsWith("/api/review_research_finding"))
    await review.selectOption(verdict)
    const response = await saved
    const args = response.request().postDataJSON()
    assert.match(args.id, /^[a-f0-9]{32}$/)
    assert.deepEqual(args, { id: args.id, index: 0, verdict, previous })
    assert.deepEqual(await response.json(), [verdict])
    await progress(verdict ? 1 : 0)
    assert.equal(await review.inputValue(), verdict)
    previous = verdict
  }
}
