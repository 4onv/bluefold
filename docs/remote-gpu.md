# Use a remote GPU

You can keep Bluefold on a laptop and run inference or training on hardware you control. Bluefold does not provision machines. Check the provider’s usage charges and stop rented resources when you finish.

| Goal | Where to start | What runs remotely |
| --- | --- | --- |
| Ask a research question, review a trace or compare prompts | **Agents → Remote GPU** | Chat completions on a model server |
| [Run the paper experiment](../examples/paper-to-experiment/README.md#run-on-a-remote-gpu) | `record.py --base-url` | One greedy answer and seven samples for each of 16 questions |
| [Fine-tune a model](#train-over-ssh) | **Computers → Connect one** | A training job on an SSH host |

The **Remote GPU** form is available in [Bluefold 0.1.3](https://github.com/bluefold-ai/bluefold/releases/tag/v0.1.3) and later. On 0.0.1–0.1.2, choose **Bluefold → Check for Updates… → Update**. On Windows, [switch to WSL 2](desktop.md#train-with-wsl-2) for agent calls and training. The [CLI](desktop.md#command-line) includes `bluefold servers`. The paper recorder runs separately with Python 3.11+.

## Choose a model endpoint

Use a trusted OpenAI-compatible chat server. Bluefold appends `/chat/completions` to the base URL. The desktop assistant requires structured JSON responses using `response_format.type=json_schema`. Check your server’s configuration, for example [structured outputs in vLLM](https://docs.vllm.ai/en/stable/features/structured_outputs/).

- **Hosted endpoint** — Get the HTTPS base URL and model ID from your provider or administrator. Include the API prefix, for example `https://gpu.example.org/v1`. Leave credentials out of URLs. Use a dedicated API key with appropriate limits.
- **GPU host behind SSH** — Start a model server bound to the GPU host’s loopback interface. For an existing server on port 8000, run the following [SSH local forward](https://man.openbsd.org/ssh#L) on your laptop and keep it open. Replace `user@gpu-host` with your SSH target. Verify the host identity before connecting.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18000:127.0.0.1:8000 user@gpu-host
```

Use `http://127.0.0.1:18000/v1` in Bluefold. The SSH tunnel carries requests to the remote host. The model and its weights stay there. The managed profile always displays as remote, even with a loopback address. HTTP is accepted only on loopback. Redirects are refused.

## Connect the desktop assistant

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

We tested an isolated SSH connection with both ends on the same Apple silicon Mac, using a loopback chat service backed by Qwen2.5 1.5B Instruct. A desktop connection test succeeded and all 128 paper requests completed. We also tested the controls with a stand-in server. We have not verified this workflow on a separate NVIDIA host or a paid GPU provider.
