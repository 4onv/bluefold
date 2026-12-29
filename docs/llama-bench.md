# Inspect a llama.cpp sweep

Open **Tools → llama-bench** and choose a JSON or JSONL export. Files are processed locally. The importer retains numeric measurements and assigns each distinct model filename a number within the file. Paths, device identifiers, raw samples and machine descriptions are discarded.

## Capture results

Run on the benchmark host. Replace `model.gguf` with a model you already have. This CPU example requests zero GPU layers and sweeps two thread counts.

```sh
llama-bench -m model.gguf -ngl 0 -t 4,8 -p 512 -n 128 -o json > sweep.json
```

For a Mac using Metal, repeat with the intended offload settings. Check actual backend and layer placement in the runtime logs. The table reports the requested `n_gpu_layers` value verbatim, including `-1`. The [upstream guide](https://github.com/ggml-org/llama.cpp/blob/master/tools/llama-bench/README.md) covers output formats and command options.

## Try a synthetic sweep

Save the following as `example.jsonl`. Select run 1 as the baseline. Run 2 shows a 20% higher mean speed. Run 3 uses a different phase so it has no relative change.

```jsonl
{"model_filename":"model.gguf","n_prompt":512,"n_gen":0,"n_depth":0,"n_threads":4,"avg_ts":900,"stddev_ts":12}
{"model_filename":"model.gguf","n_prompt":512,"n_gen":0,"n_depth":0,"n_threads":8,"avg_ts":1080,"stddev_ts":19}
{"model_filename":"model.gguf","n_prompt":0,"n_gen":128,"n_depth":0,"n_threads":8,"avg_ts":42.5,"stddev_ts":1.5}
```

The importer accepts one UTF-8 JSON array, a single object or one object per JSONL line. Limit files to 8 MiB and 2,048 runs. Each run needs explicit nonnegative integer `n_prompt` and `n_gen` values, at least one token and a positive `avg_ts`. Embedding runs are unsupported.

## Read the table

- **Prompt** measures prompt processing. **Generation** measures token generation. **Combined** times both together. The [benchmark implementation](https://github.com/ggml-org/llama.cpp/blob/master/tools/llama-bench/llama-bench.cpp) uses the sum of prompt and generated tokens for combined speed.
- **Mean** and **SD** show the exported `avg_ts` and `stddev_ts` in tokens per second. A dash means missing or inapplicable. The standard deviation describes spread across repetitions.
- **Change** uses the selected run as the denominator. The viewer requires matching model filenames, prompt and generation counts and a known matching context depth. Verify the model contents, quantization, machine and build independently. Different configurations can change several variables at once.

On clients with Code support, select a run and choose **Edit inference code** to prepare an experiment using the selected numeric settings. Review the proposed instruction and your source attachments before sending. Repeat the benchmark and validate output correctness separately.
