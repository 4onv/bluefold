# Research

Open **Research** in Bluefold. You can discover, save and read papers without a training project, GPU or agent account.

## Follow papers and blogs

Choose **Load latest** for the popular papers of the last days from [Hugging Face Papers](https://huggingface.co/papers) and recent posts from 23 blogs, including Anthropic, OpenAI, Google DeepMind, Ai2, Hugging Face, PyTorch, vLLM, METR and Lil’Log. Everything is sorted into six topics: agents, pre-training, post-training, evaluation, inference and infrastructure. Switch between **Papers** and **Blogs**, and choose **Refresh** when you want newer entries. The same topics filter your library.

- **For you** lists what is close to the papers and posts in your library, closest first, and names the saved title it resembles. Bluefold compares titles, abstracts and topics on your computer, with the method of [arxiv-sanity-lite](https://github.com/karpathy/arxiv-sanity-lite). It works from the first saved entry and gets better with a few more.
- Papers and posts open in the window. The arrow next to a post opens the original in your browser.
- Plain word rules assign the topics, so an entry can be in several of them or miss one. A paper without a topic only appears under **For you**.
- If a source does not answer, Bluefold names it and keeps its earlier entries.
- A search also shows matching posts from the list you loaded.

## Find something worth testing

1. Enter two to four keywords, such as “agent evaluation”. **Search** retrieves up to 12 recent papers. For a known paper, paste a numeric arXiv ID or an arxiv.org abstract, PDF or HTML link and choose **Look up**.
2. For agent assistance, choose a signed-in program such as Codex or Claude Code, or a configured model server, in the toolbar. Select **Use agent** to enable a review. The selection is shared with Eval and Train. Changing it affects future requests and leaves existing guides untouched. See [agent setup](../README.md#your-agent-your-own-sign-in). Native Windows supports search and reading. For agent calls, use [WSL 2](desktop.md#windows).
3. Enter an optional question like “How can we reduce cost per successful task without lowering task completion?” **Suggest keywords** sends that question to your agent. Check the proposed public search terms before continuing.
4. Choose **Search & review**. Bluefold queries the index and gives the agent the topic and public metadata. The agent can select up to four papers. If the review fails, you can still inspect the source results. You can also create a guide from an individual abstract.
5. Open a recommendation to inspect the supporting excerpt, proposed experiment and limitations. Choose **Save picks** for the shortlist or use a bookmark for one paper. Save a separately generated guide with **Save guide**.

The [arXiv API](https://info.arxiv.org/help/api/user-manual.html) supplies recent submissions in selected AI, language, machine learning, multi-agent and software categories. All search words must match. Try fewer terms if a search comes back empty. [Hugging Face Papers](https://huggingface.co/papers) can supply arXiv records if that service fails. Coverage and ordering can differ. Results show the original submission date and the source. Check the version on arXiv before citing a result.

## Deep research

Use **Research → Deep research** when a decision depends on several sources. For example, *Can we reduce retries without losing successful tasks?* You can set this as the first Research tab in **Settings → General**.

1. **Plan.** Enter a study question. Type your own search terms, or choose **Plan searches** to send just the question to your [selected agent](../README.md#your-agent-your-own-sign-in). Review its two to four subquestions and edit or remove any terms you would prefer to keep private.
2. **Search.** Choose **Public papers** for arXiv keywords or an ID. **My library** searches saved titles, IDs, sources, abstracts and blog summaries locally. Leave the terms blank to see up to 48 recent publications. You can mix the two scopes in successive searches. Each batch runs up to four queries in order. Stop after the current query to keep partial results. Failed searches appear in history and count toward the 24-search limit.
3. **Read.** Expand a title to inspect the summary. **Read paper** opens Bluefold’s reader. Return with **Back**. Select two to eight sources. Different versions of one work count once. Bluefold keeps the version you saw first.
4. **Compare.** Choose **Review sources** to inspect exactly which records will go to the agent. **Create report** sends the question and the selected public metadata and summaries in a separate request. Both planning and synthesis may cost money. Manual search and reading saved reports work without an agent.
5. **Check the evidence.** Expand a source under a finding, or choose **Show all evidence**. Longer abstracts open at the excerpt. Choose **Show full abstract** to read the highlighted words in context. Bluefold checks that the words occur in the cited summary and requires at least two sources across the findings. Read the originals to judge whether the claims follow. Check the limitations and use **Review follow-up** to edit a suggested search before running it. A new report leaves the original intact. If the agent finds too little evidence, open **Show the details** to inspect the gaps and any suggested search. No experiment or report is saved.
6. **Test one change.** With a project open, choose **Review change**, select a case and optionally attach the paper. Choosing to save an unsaved paper adds it to Library when you open the plan. Edit the proposed change, metric and acceptance criteria before saving. An existing plan is protected. Run the comparison separately and [verify it on the same cases](eval.md#plan-and-verify-a-change). In the retry example, check cost per successful task and inspect cases that previously succeeded only after the last retry.

**Saved reports** keeps the question, search history, agent, requested model, selected summaries and response on this device across projects. Reopen a report offline, export it with **Save Markdown**, or delete it. Deleting a library item leaves its snapshot in reports. Deleting a report leaves library items, exported files and saved plans intact. Review the question and search history before sharing an export.

## From a paper to an experiment

[Open the self-consistency demo](https://bluefold-ai.github.io/bluefold/paper/) to follow one idea from a published paper to a local change plan.

1. Look up [2203.11171v4](https://arxiv.org/abs/2203.11171v4) in **Research**. Read Section 2. Write down the proposed change and the criterion for keeping it.
2. Compare one greedy answer with a vote over five sampled answers on the same 16 problems. Select **Question 2** to inspect the numerical correction. Then try **Question 1**. What did the parser miss?
3. [Create a Bluefold project with the recorded answers](../examples/paper-to-experiment/README.md). The optional `--save-paper` flag saves the arXiv record and attaches its citation. Choose **Verify change** and compare the suite goal with the release review.

### More papers to try

Try [τ-bench](https://arxiv.org/abs/2406.12045) or [AI Agents That Matter](https://arxiv.org/abs/2407.01502) for evaluation and [Direct Preference Optimization](https://arxiv.org/abs/2305.18290) for training. These are starting points, separate from live search results.

- **Eval** — Select the same held-out cases for both versions. Write down one change, a deadline or cost cap, and a success criterion. Use [Regression and repeated trials](eval.md) to compare outcomes, failures and cost per pass.
- **Train** — Keep the model, data split and evaluation settings fixed. Change one training choice and check the held-out results. Review any preference pairs before using them.

A guide is based only on the abstract. Bluefold checks the returned identifiers and the exact text of each excerpt. These checks cannot establish the validity of a scientific claim or predict a result on your tasks. Read the original, inspect the experimental setup and reproduce the comparison. Research never starts a run or adds training data.

### Try a small study in your browser

Start with a question you can check on the [simulated refund agent](https://bluefold-ai.github.io/bluefold/#stability). Does returning `unknown` when a receipt is missing prevent false confirmations while preserving valid ones?

1. Hold the eight cases and their expected answers fixed. Choose **Retry once**. Read each column across all three runs and note which cases change.
2. Choose **Return unknown**. Count how many cases pass every run. Check the cases with a valid receipt as well as the two missing receipts.
3. Save both Markdown reports. For **Retry once**, 22 of 24 executions pass, but only 6 of 8 cases pass every run. For **Return unknown**, all 8 pass every run. The second run deliberately injects a retry timeout. The example tests a fallback rule and cannot estimate failure rates for a real model.

For a follow-up, try to disprove the result. What happens when the first lookup fails but the retry returns a valid receipt? [Propose an experiment](https://github.com/bluefold-ai/bluefold/issues/new?template=experiment.yml) with an invented input, a baseline and a check that someone else can run.

## Read a paper

Open any result or saved paper. The top bar keeps **Overview**, **Text** and **PDF** within reach. The first time you choose Text or PDF, Bluefold saves the paper and requests that format from arXiv. Once downloaded, both copies work offline. Switching views preserves draft notes.

- **Overview** shows the abstract first. Expand long author lists, review an optional agent guide or write private notes.
- **Text** gives you a single column with adjustable type. Open **Contents** to jump to a section. The footer shows your section, scroll progress and estimated reading time remaining. Bluefold typesets supported formulas in new copies and keeps unrecognized expressions as plain text. Some papers have no arXiv HTML version. Use PDF for those papers and to verify equations, figures and tables.
- **PDF** shows the original pages. Jump by page number or use **Contents** when the file includes an outline. Follow an internal citation and choose **Back to page** to return. Open **Zoom options** to fit the width, fit a page or use actual size. Click the percentage to reset. Trackpad pinch also works.

Use **Aa** to change the reading font and size in text, abstracts, posts and research reports without changing the interface. These controls are also available in **Settings → Appearance**. Use **⌘F** or **Ctrl+F** to search an open text or PDF. Enter advances to the next match, Shift+Enter goes back and Escape closes search.

Select a passage in a saved item and click **Add to notes**. The excerpt joins your private draft. Edit it in **Notes**, optionally choose **Mark as read**, then click **Save notes**. Bluefold remembers the last view, approximate text position and PDF page separately. Scrolling to the end leaves the read flag unchanged.

Find saved papers and posts under **Library** by topic, title, author, source, summary, ID or note. Use **Unread only** to narrow the list. The Library topic is independent of Discover. Removing a paper deletes its notes, guide, text, PDF and reading position. PDFs up to 100 MB are displayed with [PDF.js](https://github.com/mozilla/pdf.js).

## Read a blog post

Select a post to read it in the window. Bluefold downloads the page from the blog and shows the article with its pictures, tables, code and formulas, without the menus around it. Choose **Save to library** to keep the page and its pictures for offline reading, and **Notes** to write beside it.

- Jump between headings with **Contents**. After following an internal reference, choose **Back to passage** to continue reading. Saved posts remember your approximate scroll position.
- **Original** opens the post in your browser. Use it for paid posts, where a blog only sends the free part. A video, an interactive page or a chart that only the blog itself can draw leaves a link in its place.
- A post you save from the list is available offline once you have opened it. The library then shows **Offline page**.
- A post that you read but did not save is deleted at the first refresh after a day.

[Defuddle](https://github.com/kepano/defuddle) finds the article in the page, [DOMPurify](https://github.com/cure53/DOMPurify) removes everything active from it and [Temml](https://temml.org) sets the formulas.

## Data and accounts

- Opening Research or Library contacts nobody. **Load latest** and **Refresh** read the public feed of each blog and the daily list of Hugging Face Papers. These requests contain the version of Bluefold and nothing you typed. For Anthropic, which has no feed of its own, Bluefold reads the feeds that [rss-feeds](https://github.com/Olshansk/rss-feeds) publishes on GitHub.
- Downloading **Text** or **PDF** sends the arXiv ID to arXiv. Links inside a paper open in your browser. Bluefold never runs scripts from a PDF.
- Opening a post asks its blog for the page, and the servers named in the page for its pictures. They see your IP address and the version of Bluefold, and no cookies. Scripts, forms and embedded frames in the page are removed before it is shown.
- Search keywords or the requested ID go to the public index. Preview and edit agent-suggested terms because those terms may reflect your private research question.
- Choosing an agent uses the existing [agent setup](../README.md). Discovery can contact configured providers. The selected program handles sign-in and may use a paid plan. To rank papers Bluefold supplies the question or search topic, public titles, IDs, dates and abstracts. Private reading notes, article bodies, run data and trace contents stay out of the prompt. Only use programs you trust.
- The library and saved research reports live in `$BLUEFOLD_HOME/research.sqlite3`, normally `~/.bluefold/research.sqlite3`, and are shared across projects for that data folder. PDFs are in `papers/`, pages of posts are in `posts/` and the last list of papers and posts is in `reading-list.json` in the same folder. All of it is local and unencrypted. Unsaved search results expire with the service or when evicted. The [Python API](api.md#research) uses the same library.
