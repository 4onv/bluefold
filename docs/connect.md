# Capture an agent run

Open **Home → Connect an agent** in the [development build](../CONTRIBUTING.md#the-window). Run a Python script, [receive OpenTelemetry traces](#receive-traces) or [import a Codex or Claude Code session](eval.md#connect-an-agent).

## Try a refund lookup

The [example](../examples/agent-eval/trace_agent.py) uses a fake model and simulated receipts. From the repository root on macOS, Linux or WSL 2, set up an isolated folder.

```sh
demo=$(mktemp -d)
cp examples/agent-eval/trace_agent.py "$demo/"
uv venv --python 3.12 "$demo/.venv"
uv pip install --python "$demo/.venv/bin/python" 'langgraph==1.3.6' 'langchain-core==1.9.7'
echo "$demo"
```

1. Under **My app**, paste the printed folder path and choose **Detect**. Bluefold reads source and dependency files locally without running or editing the project.
2. Check the destination project, version, interpreter, entry point (`trace_agent.py`) and tracing adapter (**LangGraph / LangChain**). Leave temporary downloads enabled for this example. To see `find_receipt` and its definition line, enable **Show matching function names and lines**.
3. Choose **Run and capture**. In **Calls**, select the failed tool call and its successful retry. **Timing** shows how long each took. In **Workflow**, look for the unvisited branch marked **Not observed**.
4. Choose **Inspect saved run**. The task stays unverified until you supply evidence. Use [**Label task**](eval.md#connect-an-agent) to record expected and observed answers.

## Run your own script

Install your app's dependencies first. Bluefold looks for Python in `.venv` or `venv` before checking the system path and its own runtime. Detection checks up to 192 files (6 MiB total). For a partial scan, choose a smaller folder or enter the full script path.

**Review next run** scans the project again and asks you to check the new plan. Local names are optional hints matched against unique function definitions in the entry script. They disappear when you leave the view. Neither names nor line numbers go into the saved trace.

For help picking an entry and adapter, choose **Ask my agent**. Review the frameworks, tracing libraries and numbered candidates before choosing **Suggest a connection**. The request excludes code, filenames and paths. Each launch needs separate approval.

| Tracing | What you can see |
| --- | --- |
| LangGraph / LangChain | OpenInference calls and, when available, the first compiled LangGraph workflow with up to 100 nodes and 300 edges |
| OpenAI Agents SDK | Spans emitted by the SDK's tracing processor |
| OpenTelemetry SDK | Spans created by your Python app |
| Python process only | Duration and exit status |

**Run only trusted code.** The script runs as you without arguments or interactive input. It can read credentials, change files, incur charges and send data to existing providers. With downloads enabled, uv installs missing tracing packages in a temporary folder. Bluefold saves available steps when the run ends (five minutes and 2,000 steps maximum). **Stop capture** cannot undo side effects.

## Receive traces

1. Choose **Receive traces → Start receiver**. Keep the temporary write key private. Only one capture can run per Bluefold service.
2. Apply the displayed settings to an instrumented app or collector on this computer, including Node.js apps. In a POSIX shell, prefix each assignment with `export`. The temporary endpoint `http://127.0.0.1:<port>/v1/traces` accepts uncompressed OTLP/HTTP JSON and, when shown, Protobuf.
3. Run a task and flush the exporter. The preview shows the most recently updated trace as completed spans arrive. Choose **Finish and save** to save all received traces. The receiver also finishes after 10 idle minutes or one hour.

Filter sensitive fields before exporting. Raw spans can remain in memory until the receiver closes. Keep requests within 2 MiB and each capture within 16 MiB, 100 traces and 5,000 spans.

Both modes save structural evidence in the local project, including call relationships, timing, status and available token counts. Bluefold excludes raw prompts, answers, tool names and arguments from these saved traces. [Automate captures with the Python API](api.md#automatic-agent-connections).
