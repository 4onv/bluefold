# Post-training

## Inspect a run without training

Switch to **Post-training** and choose **Home → Analyze training → Explore example**. Saved runs also appear in [Experiments](desktop.md#experiments). The simulated receipt assistant uses supervised fine-tuning (SFT) with LoRA. You can inspect it offline without a model or GPU.

Select **Replay steps** and pause or scrub to compare points along the two curves. Open **Validate** for the lowest recorded loss. Validation loss reached 1.07 at step 60, then rose to 1.26 at step 120 while training loss kept falling. Would a shorter run give better answers? Compare both runs on the same practice questions. A fresh 60-step schedule can produce different weights from checkpoint 60 of a longer run.

Choose **Compare example answers** to try a simulated 60-step candidate. Open **Regressed → RF-030**. The shorter run marks a payment as settled while the bank is still processing it. These fictional results illustrate the review process and stay out of your experiments.

## Check data before training

For your first run, open **Post-training → Runs → Dataset files**. Choose **SFT** for one target answer per prompt or **DPO** for a preferred and a rejected answer. Drop a dataset with at least eight distinct prompts, choose a file or enter a local path. Bluefold prepares the splits and opens **New run** for review. If you already have runs, open **New run** directly. On native Windows, choose **Prepare data**.

If you split the dataset yourself, choose **Use separate files** for training, practice and an optional final test. For DPO, supply `chosen` and `rejected` for training and practice, and a reference answer for the final test.

- Fix invalid rows, duplicate IDs, contradictory labels and questions that cross split boundaries. Matching uses the training engine's question keys. Review paraphrases separately.
- Review warnings about repeated questions, ignored columns, small evaluation splits or an answer covering at least 80% of ten or more examples. Warnings allow you to continue.
- Expand **Prompt and answer statistics** to inspect lengths and answer concentration. P95 is the length at or below which 95% of the rows fall. Lengths are in characters. Test rows stay hidden.
- For files selected by path, use **Check again** after edits. For a file copied into the project, choose the updated file again. Bluefold rechecks the inputs before preparing the job.

Checks run locally. Each split accepts up to 20,000 rows and 500 MB, with a 4 MiB record limit. Use the single-file option to convert JSON arrays or TSV. See [training examples from an agent](eval.md#send-corrections-to-train) to start with reviewed corrections.

## Open your own run

- Under **Train → Watch**, open a training folder, log or recipe. Watch follows TensorBoard, MLflow, Trackio, `trainer_state.json`, and JSON Lines or CSV metrics with a step number. For multiple runs, choose **Analyze** beside one run. The charts can show up to five together. **Keep as a run** needs a loss series and imports the standard loss, learning rate and gradient norm fields. Use Watch to inspect the original preference or reinforcement learning metrics.
- For a Bluefold job, open **Train → Runs** and select the run. **Remote mirror** uses progress already copied from the training computer. Opening the report starts no SSH connection or training job.

**Data** shows available split sizes. **Recipe** shows saved job settings or hints from nearby files. **Train** and **Validate** summarize recorded measurements. **Verify** shows available practice scores. A recipe alone cannot establish that training ran.

For external logs, keep the recipe in the run folder. Bluefold checks common files such as `train.py`, `config.yaml`, `training_args.json` and `adapter_config.json`. It reads literal settings without executing scripts. It skips recipe detection for MLflow and Trackio logs. The recipe scan checks up to 2,048 directory entries and reads up to 16 files (256 KiB each, 1 MiB total). Open one recipe directly if hints conflict. A recipe in the project root is shown separately when it cannot be linked to a nested log. Its settings stay out of the recommendations.

## Pick one experiment

| Observed pattern | What to check |
| --- | --- |
| Validation loss rises after a low | Compare an earlier stopping point on fixed practice examples. |
| Preference margin or accuracy is low | Check chosen and rejected completions for reversed labels or truncation. |
| KL rises or entropy falls without a reward gain | Compare multiple answers to identical prompts and inspect the reward components. |

Use **Copy experiment plan** to take a finding back to your trainer. Keep the final test separate from tuning.

Choose **Plan a trial** on an eligible run, or **Review trial** to start from a suggested change. Edit the step budget, initial learning rate or batch size. Review the old and new values and select **Create draft**. Changing batch size preserves the step budget, so the total number of examples seen can change. All other settings stay fixed. Bluefold checks the original job, dependencies and data before drafting. Choose **Start training** separately. Once both linked runs finish, the report compares available practice scores and loss if the model revision, data, method, tool version, device and other settings match.

Drafts require a finished, failed or stopped local job created in Bluefold with a supported trainer version. External logs, remote runs and the example cannot create local drafts. For multiple jobs, **Train → Plan runs → Plan and train** starts training within your run and time limits using a fixed plan or your agent.

## Compare practice answers

Suppose a candidate goes from 30 to 34 exact matches on 40 receipts. It fixed five and broke one. A developer who only sees the net gain might miss a previously correct refund.

1. Open the finished run and select **Ask the practice questions**. To compare against its original model, also select **Ask the model before training**. To compare two trained runs, collect practice answers for each.
2. Choose **Compare runs** from the run or the Runs list. Home and the run page prefer a linked trial’s source when that source has saved practice answers. Change the baseline or swap two runs to inspect another pair.
3. Check the setting differences and exact matches. **Regressed** puts newly broken answers first. Expand an ID to see the question, expected answer and both responses. DPO comparisons use the reference answer, usually the chosen completion. Exact match cannot establish a general preference win.
4. Choose **Revise**, **Keep baseline** or **Advance to held-out**. Add a note and **Save review**. Find it in **Experiments → Post-training**. Open the candidate to plan the next trial or explicitly request a final test.

Advancing requires at least 30 fully paired, distinct questions, one or more fixes, no regressions and no recorded use of the same held-out set. The final test also checks for overlap with previously released questions. Capped answers and pairs with different input lengths or grouping are excluded. A changed model revision, trainer, prompt, template, practice set, device or incompatible answer settings can prevent comparison. Missing evidence is shown separately. A lower loss alone cannot qualify a candidate.

The comparison reads local job files and recorded practice answers. The review saves aggregate results, setting changes and your note. Opening a saved review rechecks its sources and hides case links if the evidence changed. Bluefold now records a checksum when it saves practice answers. For older answer files without an original checksum, edits made before the first comparison that preserve provenance and exact-match counts may go undetected.

Saving a decision leaves weights and test questions untouched. **Use the test questions** checks the candidate against its own base model, even when the practice baseline was another trained run. Use a separate independent evaluation to compare two trained adapters. Test the full agent again if its behavior is what matters.

## Optional agent review

**Ask my agent** previews the method, tuning, numeric settings, counts, practice scores, metric summaries and finding codes. **Suggest an experiment** sends that summary to the selected assistant. It excludes raw examples, source files, paths, model names and final test results. Advice changes no settings. On native Windows, use [WSL 2](desktop.md#train-with-wsl-2) for agent reviews and training.

See the [Python API](api.md#post-training-workflows) to automate report collection.
