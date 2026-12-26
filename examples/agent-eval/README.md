# Measure a refund agent

Open **Eval → Monitor → Open sample project** in an empty monitor, then **Regression**. The sample uses synthetic data. You can complete the checks without connecting an agent or downloading a model.

## Compare the same eight cases

Choose **1.7** as the baseline and **1.8** as the candidate. Apply a two-second deadline, then change it to three seconds.

| Measure | 1.7 | 1.8 |
| --- | ---: | ---: |
| Answers matching the reference | 6/8 | 7/8 |
| Correct within 2 seconds | 4/8 | 4/8 |
| Correct within 3 seconds | 6/8 | 7/8 |
| Tokens per pass | 971.3 | 832.6 |

Open RF-018. The correct answer arrives after two failed lookups in 1.8. In this example “unknown” is the expected status when the lookup service is unavailable. RF-012 is the opposite case. A receipt confirms settlement, so the same answer fails. Each version uses 5,828 tokens including failures. No price was recorded.

## Check the work behind the answer

Reset the limits. Choose **Score a new version**, name it **audit**, select [checks.jsonl](checks.jsonl) and choose **Score answers**. The numbers and independent checks in this file are simulated. All eight answers match the expected text. RF-018 fails a separate check and RF-012 has insufficient evidence. The candidate has six passes, one failure and one unverified case. Its total spend is $0.14, including failed and unverified work. At $0.02 per request, four pass within the limit.

In a real workflow, have a separate test runner compare the ledger before and after each task and check the write history. Record a failure for a duplicate transfer even if the answer text is correct. Send Bluefold just the verdict and measurements. Keep the raw ledger private. Bluefold does not run the external test for you.

## Test consistency

Choose **Check repeatability**. Use [trials.jsonl](trials.jsonl) and three attempts per case. These 24 synthetic rows represent independent attempts of one configuration, separate from the audit above.

- Single attempt gives 87.5% across the eight cases.
- At least one of three attempts passes on every case, giving 100%.
- All three attempts pass on five cases, giving 62.5%.

If a case has more than the selected number of attempts, Bluefold averages over the possible groups of that size without replacement. Every eligible case has equal weight. Cases with no trials, unverified trials or too few trials are reported separately. Changed, missing or excluded cases can bias conclusions. Keep a fixed suite and inspect the coverage.

## Apply this to training

Compare a fixed recipe, Codex and Claude Code on the same task families with the same base model, data split, hardware and compute limit. Keep evaluation inputs separate from Train. Use reviewed examples from other cases for SFT or DPO. After training, test the model directly and run the full agent separately. Use fresh test outputs with the same reference cases. Report exact matches, external checks and cost for each configuration. A higher model score alone cannot establish that the agent used its tools correctly.
