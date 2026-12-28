# Use a remote GPU

You can keep Bluefold on a laptop and run inference or training on hardware you control. Bluefold does not provision machines. Check the provider’s usage charges and stop rented resources when you finish.

| Goal | Where to start | What runs remotely |
| --- | --- | --- |
| [Benchmark two models or settings](#run-an-inference-benchmark) | **Inference → Benchmark** | The same prompts on both endpoints |
| Ask a research question, review a trace or compare prompts | **Agents → Remote GPU** | Chat completions on a model server |
| [Run the paper experiment](../examples/paper-to-experiment/README.md#run-on-a-remote-gpu) | `record.py --base-url` | One greedy answer and seven samples for each of 16 questions |
| [Fine-tune a model](#train-over-ssh) | **Computers → Connect one** | A training job on an SSH host |

On Windows, [switch to WSL 2](desktop.md#train-with-wsl-2) to run benchmarks, call agents or train models. The native app can open saved benchmark results. The [CLI](desktop.md#command-line) includes `bluefold servers`. The paper recorder runs separately with Python 3.11+.

## Run an inference benchmark

Open a project and choose **Inference → Benchmark**. The server must already accept OpenAI-compatible, non-streaming chat requests with `max_tokens` and `temperature`. Choose a **Baseline** and a **Candidate**. To isolate one setting, use the same model on both sides and change only the output limit or temperature.

- **HTTPS** — Save the base URL and model ID in **Inference → Model servers → Remote GPU → Add model server**. Select that profile in the benchmark. You can skip the assistant’s structured JSON test.
- **SSH** — Verify the host key and check that OpenSSH can connect without a password and forward ports. Add the host under **Resources → Computers → Connect one**. In the benchmark, select the SSH computer and enter the model ID and remote port. For port `8000`, Bluefold opens a temporary tunnel to `127.0.0.1:8000/v1` on that computer and closes it when the run ends.

If the server requires a token, set it in Bluefold’s launch environment. Enter only the variable name, such as `BLUEFOLD_GPU_KEY`, in the profile or SSH settings.

1. Use **Refund example** to check connectivity. For a meaningful comparison, choose a recorded workload with up to 100 labeled cases and exact reference answers.
2. Start with **Concurrency** 1. Bluefold alternates batches between endpoints, with up to eight simultaneous requests per batch. **Warmup** repeats the first prompt on each endpoint. Eight cases with two repeats and one warmup per endpoint produce 32 measured requests and two warmups. All 34 may incur charges. The limit is 500 requests including warmups.
3. Choose **Preview requests** to review prompts, destinations and limits locally. Approve and select **Run benchmark**. Both endpoints receive each prompt as one user message. References and trace history stay local. Bluefold saves measured replies in the project. Providers may log requests.
4. Reopen the run in **Experiments**. **Cancel benchmark** stops new batches. Active requests may finish and incur charges. The model server keeps running.

### Read and reproduce the results

Open a case to inspect paired replies. Bluefold checks exact answers after trimming outer whitespace. Tools and external checks do not run. Only attempts graded on both sides count toward fixes or regressions. Resolve errors and token limits before comparing speed.

Latency and throughput include network time. Cost estimates use reported token counts and your prices per million tokens. Warmups are excluded. Repeats reveal instability on the same cases. Use **Run again** to review current inputs and settings. Use **Serving details** to record the model revision, hardware, serving configuration, cache state and competing load. These notes stay local. For SSH hosts, the saved GPU list comes from the last computer check. It cannot identify which device handled an individual request.

## Choose a model endpoint

Use a trusted OpenAI-compatible chat server. Bluefold appends `/chat/completions` to the base URL. The desktop assistant requires structured JSON responses using `response_format.type=json_schema`. Check your server’s configuration, for example [structured outputs in vLLM](https://docs.vllm.ai/en/stable/features/structured_outputs/).

- **Hosted endpoint** — Get the HTTPS base URL and model ID from your provider or administrator. Include the API prefix, for example `https://gpu.example.org/v1`. Leave credentials out of URLs. Use a dedicated API key with appropriate limits.
- **Manual tunnel for the assistant or recorder** — Start a model server bound to the GPU host’s loopback interface. For an existing server on port 8000, run the following [SSH local forward](https://man.openbsd.org/ssh#L) on your laptop and keep it open. Replace `user@gpu-host` with your SSH target. Verify the host identity before connecting.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18000:127.0.0.1:8000 user@gpu-host
```

Use `http://127.0.0.1:18000/v1` in Bluefold. The SSH tunnel carries requests to the remote host. The model and its weights stay there. The managed profile always displays as remote, even with a loopback address. HTTP is accepted only on loopback. Redirects are refused.

## Connect the desktop assistant

The **Remote GPU** form is available in [Bluefold 0.1.3](https://github.com/bluefold-ai/bluefold/releases/tag/v0.1.3) and later. On 0.0.1–0.1.2, choose **Bluefold → Check for Updates… → Update**.

1. If the endpoint needs a bearer token, set it in the environment that starts Bluefold. Use a dedicated variable such as `BLUEFOLD_GPU_KEY`. If using a shell, start Bluefold from that same shell. An app launched from a desktop icon might have a different environment.
2. Open **Agents → Remote GPU → Add model server**. Enter a unique name, base URL and exact model ID. Enter the variable **name** in **Key environment variable**, or leave it blank for a server without authentication.
3. Choose **Save server**. Bluefold stores a profile under `$BLUEFOLD_HOME/model-servers.json` (normally `~/.bluefold/model-servers.json`). It does not store the key value or send a test. **Configured** means the local settings are present. A missing key leaves the profile unavailable until you set the variable and restart.
4. **Test it** sends a small request to check the model’s JSON response. **Select** makes it available for future requests in Research, Eval and Train. Review what you send. The server can see prompts and any task inputs or paper metadata included in the request.
5. To change a profile, deselect it, use **Forget**, then add the replacement. Forgetting removes a local connection. It leaves the server running. Wait for active jobs using that connection to finish first.

### Command line

From the source checkout, use `uv run bluefold` in place of `bluefold` if needed. Replace the example address and model with your own. Omit `--key-env` if the server does not require a token.

```sh
bluefold servers add Lab --base-url https://gpu.example.org/v1 --model team/model --key-env BLUEFOLD_GPU_KEY
bluefold servers
```

Copy the generated agent ID from the list. `bluefold agents test AGENT_ID` sends one request. You can use that ID with `bluefold improve RUN --agent AGENT_ID` or the [Python API](api.md#agents-and-improvements). `bluefold servers forget AGENT_ID` removes a deselected connection.

## Train over SSH

Open **Computers** and add an SSH host. Start a training run and select that computer. A model server alone cannot start training jobs. The training path uses SSH and the host’s own installation of uv and model access. For Linux training, Bluefold probes the NVIDIA cards and available space. See [requirements and commands](../README.md#a-graphics-card-of-your-own).

Training copies the job, training data and practice rows to that computer. Bluefold sends test questions only when you request the final check. Make sure the host is authorized to process your data.

## What we verified

We ran the benchmark through OpenSSH on one Mac with a synthetic chat server. The 34-request example above detected both deliberately wrong candidate replies. A separate run cancelled during warmup stopped after one request.

We also ran the eight synthetic refund cases through two OpenSSH tunnels on one Apple M4 Pro. Qwen2.5 1.5B Instruct ran locally on Metal with temperature 0, concurrency 1 and one warmup per side. With output limits of 32 and 8 tokens, all 18 requests completed. Both configurations returned the same answers and passed four of eight cases. No reply hit its limit. This verifies the workflow on a local GPU. Eight synthetic cases cannot establish a speed or quality advantage on a remote host.

We tested an isolated SSH connection with both ends on the same Apple silicon Mac, using a loopback chat service backed by Qwen2.5 1.5B Instruct. A desktop connection test succeeded and all 128 paper requests completed. We also tested the controls with a stand-in server. We have not verified this workflow on a separate NVIDIA host or a paid GPU provider.
