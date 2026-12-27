# Research

Open **Research** in Bluefold. You can discover, save and read papers without a training project, GPU or agent account.

## Follow papers and blogs

Choose **Load latest** for the popular papers of the last days from [Hugging Face Papers](https://huggingface.co/papers) and recent posts from 23 blogs, including Anthropic, OpenAI, Google DeepMind, Ai2, Hugging Face, PyTorch, vLLM, METR and Lil’Log. Everything is sorted into six topics: agents, pre-training, post-training, evaluation, inference and infrastructure. Switch between **Papers** and **Blogs**, and choose **Refresh** when you want newer entries. The same topics filter your library.

- A paper opens in Bluefold. A blog post opens at its own site in your browser.
- Plain word rules assign the topics, so an entry can be in several of them or miss one. Entries without a topic are left out.
- If a source does not answer, Bluefold names it and keeps its earlier entries.
- A search also shows matching posts from the list you loaded.

## Find something worth testing

1. Enter two to four keywords, such as “agent evaluation”. **Search** retrieves up to 12 recent papers. For a known paper, paste a numeric arXiv ID or an arxiv.org abstract, PDF or HTML link and choose **Look up**.
2. For agent assistance, choose a signed-in program such as Codex or Claude Code, or a configured model server, in the toolbar. Select **Use agent** to enable a review. The selection is shared with Eval and Train. Changing it affects future requests and leaves existing guides untouched. See [agent setup](../README.md#your-agent-your-own-sign-in). Native Windows supports search and reading. For agent calls, use [WSL 2](desktop.md#windows).
3. Enter an optional question like “How can we reduce cost per successful task without lowering task completion?” **Suggest keywords** sends that question to your agent. Check the proposed public search terms before continuing.
4. Choose **Search & review**. Bluefold queries the index and gives the agent the topic and public metadata. The agent can select up to four papers. If the review fails, you can still inspect the source results. You can also create a guide from an individual abstract.
5. Open a recommendation to inspect the supporting excerpt, proposed experiment and limitations. Choose **Save picks** for the shortlist or use a bookmark for one paper. Save a separately generated guide with **Save guide**.

The [arXiv API](https://info.arxiv.org/help/api/user-manual.html) supplies recent submissions in selected AI, language, machine learning, multi-agent and software categories. All search words must match. Try fewer terms if a search comes back empty. [Hugging Face Papers](https://huggingface.co/papers) can supply arXiv records if that service fails. Coverage and ordering can differ. Results show the original submission date and the source. Check the version on arXiv before citing a result.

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

Open a paper and choose **Read PDF**. Bluefold saves the paper, downloads the original PDF from arXiv once and shows it in the window. After that it opens offline, on the page where you stopped.

- Jump to a section with **Contents**, or type a page number.
- Select a citation to see its reference, then choose **Back to page** to continue where you were.
- Find words with **⌘F** or **Ctrl+F**. Zoom with the buttons or pinch on a trackpad. Select the percentage to fit the page to the window again.
- **Notes** opens your private notes next to the page, with the abstract, the guide and the links to arXiv. Mark the paper as read and choose **Save notes**.

Find saved papers under **Library** by topic, title, author, ID or note. Use **Unread only** to narrow the list. Saved abstracts and guides are available offline even without the PDF. Bluefold accepts PDFs of up to 100 MB. Removing a paper deletes its local notes, guide and PDF.

Bluefold draws the pages with [PDF.js](https://github.com/mozilla/pdf.js), the reader in Firefox. Text copies from earlier versions stay available through **Read offline text** until you download the PDF.

## Data and accounts

- Opening Research or Library contacts nobody. **Load latest** and **Refresh** read the public feed of each blog and the daily list of Hugging Face Papers. These requests contain the version of Bluefold and nothing you typed. For Anthropic, which has no feed of its own, Bluefold reads the feeds that [rss-feeds](https://github.com/Olshansk/rss-feeds) publishes on GitHub.
- **Read PDF** sends the arXiv ID to arXiv. Links inside a paper open in your browser. Bluefold never runs scripts from a PDF.
- Search keywords or the requested ID go to the public index. Preview and edit agent-suggested terms because those terms may reflect your private research question.
- Choosing an agent uses the existing [agent setup](../README.md). Discovery can contact configured providers. The selected program handles sign-in and may use a paid plan. To rank papers Bluefold supplies the question or search topic, public titles, IDs, dates and abstracts. Private reading notes, article bodies, run data and trace contents stay out of the prompt. Only use programs you trust.
- The library lives in `$BLUEFOLD_HOME/research.sqlite3`, normally `~/.bluefold/research.sqlite3`, and is shared across projects for that data folder. PDFs are in `papers/` and the last list of papers and posts is in `reading-list.json` in the same folder. All of it is local and unencrypted. Unsaved search results expire with the service or when evicted. The [Python API](api.md#research) uses the same library.
