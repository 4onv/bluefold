# Analyze a training run

Switch to **Post-training** and choose **Home → Analyze training → Explore example**. Saved runs also appear in [Experiments](desktop.md#experiments). The simulated receipt assistant uses supervised fine-tuning (SFT) with LoRA. You can inspect it offline without a model or GPU.

Select **Replay steps** and pause or scrub to compare points along the two curves. Open **Validate** for the lowest recorded loss. Validation loss reached 1.07 at step 60, then rose to 1.26 at step 120 while training loss kept falling. Would a shorter run give better answers? Compare both runs on the same practice questions. A fresh 60-step schedule can produce different weights from checkpoint 60 of a longer run.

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

When a finding supports a specific change, **Review trial → Create draft** adjusts the step budget, initial learning rate or batch size. All other settings stay fixed. Bluefold checks the original job, dependencies and data before drafting. Choose **Start training** separately. Once both linked runs finish, the report compares available practice scores and loss if the model revision, data, method, tool version, device and other settings match.

Drafts require a finished, failed or stopped local job created in Bluefold with a supported trainer version. External logs, remote runs and the example cannot create local drafts. For multiple jobs, **Train → Plan runs → Plan and train** starts training within your run and time limits using a fixed plan or your agent.

## Optional agent review

**Ask my agent** previews the method, tuning, numeric settings, counts, practice scores, metric summaries and finding codes. **Suggest an experiment** sends that summary to the selected assistant. It excludes raw examples, source files, paths, model names and final test results. Advice changes no settings. On native Windows, use [WSL 2](desktop.md#train-with-wsl-2) for agent reviews and training.

See the [Python API](api.md#post-training-workflows) to automate report collection.
