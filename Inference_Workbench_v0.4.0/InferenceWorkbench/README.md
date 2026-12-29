# Inference Workbench

**A local AI inference interface, hardware monitoring dashboard and model management tool powered by llama.cpp.**

Inference Workbench is designed for users running large language models on their own computers. It brings model management, chat, inference configuration and real-time hardware telemetry together in a single browser-based interface.

The project's goal is to make local inference more transparent: users should be able to see which model is running, how hardware resources are being used, and how configuration changes affect performance.

**Current version:** v0.4.0 — experimental release; live routing depends on backend support.

## Features

- **Local AI chat:** streaming responses, separate reasoning display when supported, local chat history and configurable sampling.
- **Model library:** build a persistent catalog from common AI app stores, a selected folder or all accessible local fixed drives on Windows. Group split GGUFs and verified byte-identical copies, retaining alternate file locations.
- **Model inspector:** examine GGUF metadata, architecture, tensor types, expert counts, context length and tensor descriptors without loading weight data.
- **Hardware telemetry:** monitor CPU usage, system RAM, GPU utilisation, dedicated VRAM and storage throughput. Temperature, power, clock speed and PCIe transfer rates depend on hardware support.
- **Memory visualisation:** view physical memory usage alongside the startup memory budget reported by compatible llama.cpp builds, including MoE expert cache, compute buffers and mapped/pinned host weights.
- **Inference configuration:** adjust context size, GPU layer offloading, CPU threads, batch sizes, reasoning, sampling and supported MoE cache options through the interface.
- **Named model configurations:** save, select, update, rename and delete multiple model-specific load and sampling profiles.
- **Appearance:** Daylight, Midnight, Slate and system-matched themes; Standard, Focus and Monitor layouts.
- **Model lifecycle:** start and stop a managed llama.cpp server or connect to an existing local server.
- **Benchmarking:** observe token generation and prompt processing rates when reported by the backend; export telemetry history as CSV.
- **Engine version and updates:** show detected running or configured llama.cpp build, and check for new official stable release tags. Never installs automatically.
- **MoE routing:** optional native MCT1 trace reader displays real observed expert selections when the engine produces records.
- **Diagnostics:** view managed engine logs and detect obvious repetitive output with an optional heuristic repetition guard.

## Architecture

Inference Workbench does not replace llama.cpp's inference kernels. It currently operates as a local orchestration and monitoring layer on top of llama.cpp:

```text
Browser interface (127.0.0.1:8091)
             |
   Inference Workbench
    Python local server
       /            \
Hardware metrics    llama.cpp server (127.0.0.1:8080)
                         |
                    GGUF models
                         |
                    CPU / GPU
```

The existing model files remain on the user's machine. Models are not included with the application, and no cloud inference service is required.

## Requirements

- Windows 11 or Windows 10 with a compatible Python installation (initial development is Windows-first; not validated on every Windows version).
- Python 3.10 or newer, available from [python.org](https://www.python.org/downloads/windows/).
- A compatible build of [llama.cpp](https://github.com/ggml-org/llama.cpp), including `llama-server.exe`.
- At least one GGUF language model.
- For NVIDIA GPU telemetry and CUDA inference: a supported NVIDIA GPU, a compatible driver and the appropriate llama.cpp CUDA binaries and runtime libraries.
- Internet access on the first launch to install the Python telemetry dependencies.

Hardware and model memory requirements vary substantially with model architecture, quantisation, context size and offloading settings. A GPU is not required for CPU-only inference.

## Installation

1. Download this repository using **Code → Download ZIP**, or clone it with Git.
2. Extract the complete ZIP archive to a normal folder on your computer. Do not launch the application from inside the ZIP viewer.
3. Install Python if necessary.
4. Double-click `Start_Workbench.bat` from the extracted project folder.
5. The launcher creates a local Python virtual environment and installs the dependencies on the first run.
6. Open [http://127.0.0.1:8091](http://127.0.0.1:8091) if the interface does not open automatically.

Keep the application console window open while using Workbench.

### Configure your first model

1. In **Model library**, choose **Scan AI apps**, **Scan PC** or enter a folder and click **Search folder**. The first visit attempts a known-app scan if no catalog exists.
2. Select your model and choose **Configure**.
3. In **Configuration**, set the correct path to your own `llama-server.exe` and core GGUF file. Clear the companion file field unless the model explicitly requires an external GGUF companion.
4. Choose suitable memory and inference settings. The initial profile is tailored to an experimental large MoE model, not a universal configuration.
5. Save the settings and click **Load model**.
6. Once the backend is ready, open **Chat** and enter a prompt.

If llama.cpp is already running on port 8080, the application can connect to it without starting another process. Do not launch two model servers on the same port.

To unload a model started by Workbench, use **Configuration → Stop managed engine**. Stop separately launched servers in their own console.

## What's new in v0.4.0

### Upgrade without losing your v3 data

1. **Stop the managed model and close the old Workbench console.** Back up your v3 folder first.
2. Extract the release ZIP. Copy the contents of its `InferenceWorkbench` folder **over the existing v3 project folder**, without deleting any local files. The release does not contain `settings.json`, `profiles/`, `model_catalog.json`, `.venv/` or model weights.
3. Alternatively, if using a fresh v4 folder, copy your old `settings.json`, entire `profiles/` directory and `model_catalog.json` into it before starting. Older profiles missing the new trace option are read with tracing off; no manual edits or profile recreation are needed.
4. Run `Start_Workbench.bat`. Use the same dashboard address (default `http://127.0.0.1:8091`) to preserve browser-local chat history and appearance preferences. Refresh the browser. Verify the logo reads **WORKBENCH · 0.4.0**. If the port is occupied, close the previous console rather than starting a second copy.

### Native expert routing heatmap (diagnostic preview)

1. In **Configuration → MoE diagnostics**, enable **Capture native expert routing trace**.
2. Save as a new named profile (e.g. “MoE diagnostics”) to preserve your normal performance profile; stop/load the managed engine so the environment setting takes effect.
3. Open **Appearance → Monitor · expanded hardware**, switch the monitor to **MoE heatmap**, then generate a response. You can also see the monitor under **Performance**.
4. Workbench tails the native `MCT1` binary routing file, recognizing partial headers and records as they arrive. The display shows actual observed expert selections over up to 64 token rows **per observed layer**, not a synchronized whole-model token window. Gray means unobserved; zero means not selected in that observed layer window. Trace status shows file bytes, records and diagnostic messages. Last observations are timestamped.
5. If the trace remains empty, verify the engine supports `LLAMA_MOE_CACHE_TRACE` and that MoE cache lookup is enabled. Some builds may not implement or flush this trace. The trace header alone does not prove any expert has been observed. Do not claim that the heatmap works on a particular build until records are present.

**Important:** Native MCT1 reports routing IDs, not residency. The VRAM/RAM/SSD table therefore keeps those tiers unknown unless an explicitly instrumented backend supplies real placement, using the existing `WORKBENCH_MOE_V1` contract. Native capture disables lookup inside the graph on supporting builds, may reduce speed and grows a temporary trace file until the engine stops. Keep it off when benchmarking peak performance. Workbench deletes the managed trace on the next model launch or normal dashboard exit; a crash may leave `iw-moe-*.trace` in the system temp folder. Run diagnostics for short sessions.

Optional: if your matching llama.cpp **source** already contains the documented MCT1 writer but buffers its output, the included `patch_trace_flush.py` checks for the known source anchors. It is dry-run by default and does not download, install or compile anything. Run `python patch_trace_flush.py "C:\path\to\llama.cpp"`. Only if compatible, add `--apply` to back up and patch the specific writer to flush the header and records. Rebuild that exact engine using its existing CUDA/build options, and point a diagnostic profile/installation at the new executable. This experimental source patch is not tested against a live CUDA build and does not provide memory placement.

Native format and trace behavior: [llama.cpp MoE cache documentation](https://github.com/ggml-org/llama.cpp/blob/master/docs/moe-cache.md), [upstream trace reader](https://github.com/ggml-org/llama.cpp/blob/master/scripts/moe-cache-tune.py).

### Engine build and update notices

The sidebar below the logo identifies the managed engine via its build log or launch executable, an external engine via its reported `/props` build information, or clearly labels the configured executable when offline. The local executable's version is queried in a background process. When the dashboard starts, and every 15 minutes thereafter, it requests the latest stable release tag from the official ggml-org/llama.cpp GitHub API. **Check** requests a manual refresh (rate-limited to one per 30 seconds). The persistent update link and toast show a newer numeric build tag as soon as a check finds it. No executable is downloaded or replaced. Custom forks can have different build numbering and model compatibility; check release notes before switching. Offline/error states are visible. Only the public release endpoint is queried, not your model paths.

### Improved model library

**Scan AI apps** discovers existing common locations for Magnitude (including its documented custom `modelsDirectory`), LM Studio, Hugging Face, Ollama, llama.cpp, GPT4All and candidate Jan folders, plus the currently configured search root. Expand **Known AI model locations** to see which were found. The scanner reads only the documented path value from Magnitude's config and never displays unrelated settings or credentials. See [Magnitude storage documentation](https://github.com/magnitudedev/magnitude/blob/main/docs/reference/configuration-file.mdx).

- Supports named GGUF files, Hugging Face snapshot file links and extensionless, magic-checked GGUF blobs in content-addressed stores. Ollama manifest model tags are shown where available. Split GGUF packages are grouped, and identifiable drafters/projectors are visible as auxiliary files, not offered as standalone core models.
- Content-verified identical copies are grouped into a single listing with alternate locations retained; filesystem identity caching avoids rehashing the same linked file. Distinct quants and different model/companion packages remain separate. Unknown formats such as safetensors are not llama.cpp-loadable GGUFs and are not cataloged.
- For any custom directory not listed, enter it and use **Search folder**, or use **Scan PC** on Windows. No model is moved, copied, renamed or deleted. A file's discovery does not guarantee its architecture/quantization is supported by the chosen engine.

## What's new in v0.3.0

### Live data paths and MoE monitor

Choose **Appearance → Monitor · expanded hardware**. Under Inference in the hardware sidebar, the **Data flow / MoE heatmap** selector switches between two views. The same monitor is available in Performance, including in Focus layout.

- The diagram depicts the GPU, CPU/system RAM and storage with direction indicators and measured rates. GPU receive/transmit counters are provided by NVML when supported. Read and write rates are aggregate OS disk counters, not measured per-model or per-link traffic. SSD activity may include Engram, other weights, paging or unrelated apps; it is not attributed to a particular file. RAM-controller bandwidth is not measured. An animated line indicates a positive measured rate, not a physically calibrated animation.
- The expert view reads declared expert counts and routed expert layer descriptors from the selected GGUF header in a background thread. Split models only describe the selected shard's descriptors. The active managed model takes precedence over edited configuration. Externally launched servers do not establish model-file identity. The UI shows reported cache budgets and parses compatible llama.cpp aggregate cache-summary log lines if the runtime emits them. Such reports are timestamped and may be cumulative or only emitted occasionally.
- In v0.3 live routing was unavailable until an instrumented engine reported it. v0.4 adds the native trace reader described above. Unknown cells are gray, not zero; no synthetic live data is shown.

### Upgrade from v0.2

Stop the managed model and close the Workbench console first. Back up your existing app folder, including `settings.json`, `profiles/` and `model_catalog.json`. Extract the v0.3 ZIP and copy its project files over the existing folder, keeping your local settings, profiles and catalog. If using a separate folder, copy those local files into the new folder. Existing browser-local chats and appearance preferences are kept when using the same URL/origin. The dashboard default is now **8091**, matching the v0.2 test installation; set the `WORKBENCH_PORT` environment variable before starting to use another port, including 8090 for an older installation. The model server port remains independently configurable (default 8080). The ZIP contains no models, virtual environment, private settings or profile snapshots.

### Optional backend expert instrumentation contract

For future llama.cpp integration, an instrumented managed server may emit a single-line JSON log beginning with `WORKBENCH_MOE_V1 ` (a trailing space before JSON). Example schema, as documentation only:

```json
{"window_tokens":16,"layers":[{"layer":3,"experts":[{"id":1,"activations":8,"location":"gpu"},{"id":2,"activations":0,"location":"ram"}]}]}
```

Each row is a unique layer ID (0–255); each expert ID (0–2047) is unique within its layer. Activations are nonnegative integer routing counts in the stated token window. Location must be `gpu`, `ram`, `ssd` or `unknown`, describing the backend-reported tier at snapshot time, not all physical copies. Omitted cells are unknown, not inactive. Reports are stamped on receipt; stale observations remain labeled as last reported. This is a Workbench ingestion contract, not a claimed upstream llama.cpp API. Implement and verify the producer separately before using it to infer real placement or activation.

## What's new in v0.2.0

### Upgrade from v0.1

1. Stop the managed engine and close Workbench's console.
2. Back up the existing Workbench folder, especially `settings.json`. The v0.2 ZIP contains no personal settings, models or virtual environment.
3. Extract the ZIP and copy the contents of its `InferenceWorkbench` folder over your existing app folder. Do not delete your old `settings.json` or `.venv`. Alternatively use a new folder and copy your old settings file into it.
4. Run `Start_Workbench.bat` normally. Your previously saved settings become the current editable configuration. To retain them as a named profile, use **Save as new** before switching models.

### Named configurations

Open Configuration for a model. Enter a name such as "Fast chat", "Long context", "Reasoning" or "Stable baseline", then click **Save as new**. Each profile is an independent JSON file under `profiles/` beside the app. The core GGUF path, companion, context, GPU/CPU offloading, expert caching, reasoning and sampling settings are stored; the runtime executable path, model search folder and local server port remain shared machine-wide settings. Names must be unique within a model, but may be reused on different models.

Use the **Saved configuration** dropdown to restore a snapshot into the editor. When opening a different model via the library, its most recently updated saved configuration is selected if one exists. Otherwise the existing rough starting configuration is used; review its fields before loading. Use **Update settings** to overwrite a selected snapshot after confirmation, **Rename** to change only its name, and **Delete** to remove only the profile file. Enter a new name and use **Save as new** to keep multiple configurations. The original settings are not overwritten when simply saving or selecting a named snapshot.

Selected profiles do not automatically reload a managed model. Use **Stop managed engine** followed by **Load model** to apply loading parameters; **Save settings** records the current configuration and updates sampling for the next request when the same model is running. The chat and inspector show the name of the configuration used at launch, not necessarily the currently edited snapshot. External servers must be reconfigured externally.

### Unified model discovery

- **Scan PC** searches accessible fixed drives on Windows (including local SSDs and HDDs), without moving or deleting models. Confirm the search and use the progress panel or **Cancel scan**.
- **Search folder** adds another directory to the same catalog, including a removable or network folder if explicitly entered. Overlapping searches are merged. The resulting index is stored in `model_catalog.json`; a cancelled search retains the previous completed index.
- Split GGUF shards are grouped into a model entry. Engram companions remain associated with their folder; incomplete or ambiguous packages are retained separately. Identical packages are grouped only after content verification, including matching Engram companions. Names or file sizes alone never establish identity. Copies with differing data remain separate. A location selector preserves each verified duplicate location and its path-specific saved profiles.
- Content verification reads potential duplicate files and can take time for large models. Avoid scanning during performance benchmarks. The scan skips inaccessible entries, Windows system/recycle folders and symbolic links/reparse points; it does not guarantee discovery of every possible file. Rescan after files have been moved, renamed or deleted. The app finds GGUFs only, not other model formats.

### Appearance

Use the **Appearance** button at the top of the app. Select **Daylight**, **Midnight**, **Slate**, or **Match system**, and choose a workspace:
- **Standard:** balanced workspace with telemetry alongside chat.
- **Focus:** extra chat/configuration space; memory and performance information remain available on the Performance page.
- **Monitor:** expanded telemetry area with two-column hardware cards on wide displays.

Appearance settings are browser-local and independent of model profiles.

## Development

The application consists of a Python local HTTP server and a lightweight HTML, CSS and JavaScript interface. The optional telemetry dependencies are listed in `requirements.txt`.

```text
README.md
Start_Workbench.bat
workbench.py
gguf.py
model_discovery.py
moe_telemetry.py
requirements.txt
test_workbench.py
test_moe_telemetry.py
test_monitor.js
web/
  index.html
  style.css
  app.js
  monitor.js
```

Run the unit tests from the project directory:

```bash
python -m unittest -v
```

Tests cover GGUF metadata, launch arguments, engine logs, named-profile persistence and validation, duplicate verification, split GGUF grouping and catalog persistence. Tests also cover MoE metadata, report parsing, snapshot validation, partial native trace writes, rolling routing windows, custom Magnitude storage, GGUF blobs and file symlinks, update comparison and legacy-profile migration. Run the dependency-free frontend logic checks with `node test_monitor.js` (Node.js is optional and not required to run Workbench). Full Windows/CUDA hardware validation remains an ongoing task.

## Known limitations

- Inference Workbench is an orchestration and monitoring layer, not an independent inference engine or a modified llama.cpp fork.
- Some command-line options are specific to newer llama.cpp builds. Unsupported flags will appear in the engine logs, and model compatibility depends on the installed backend.
- GPU telemetry currently targets the first detected NVIDIA GPU. Missing measurements are shown as unavailable; disk, RAM and CPU figures are system-wide.
- Memory allocation estimates are not the same as live tensor residency. Exact expert activation and per-expert placement require deeper backend instrumentation; aggregate cache reports are displayed only if emitted by the managed backend.
- Profiles are tied to the model file path. If a model is moved, its old profiles are not automatically migrated to the new location. Duplicate packages retain a location selector. Back up the settings and profiles directory before upgrades.
- Repetition detection is heuristic and does not guarantee output quality. Heavily quantised models, unsuitable sampling settings, runtime bugs and unstable hardware can affect output.
- This is an experimental project intended for a trusted local, single-user machine, not a public network service.

## Roadmap

Planned development priorities include:

- [x] Named per-model inference profiles and simpler model switching.
- [x] Unified, duplicate-aware local GGUF discovery.
- [x] Selectable themes and layouts.
- [ ] Improved automatic model configuration and compatibility checks.
- [ ] Automated benchmarks, reproducibility and output-quality checks.
- [x] Hardware data-flow monitor, expert metadata and backend-reported cache summaries.
- [ ] Instrument llama.cpp to publish live per-expert routing and placement snapshots.
- [ ] Research into predictive expert loading and CPU/GPU scheduling.
- [ ] Improved memory allocation diagnostics across VRAM, system RAM and SSD.
- [ ] Broader hardware and operating-system support.

These items are development goals, not features promised by the current release.

## Feedback and contributions

Feedback, bug reports and suggestions are welcome. When reporting an inference issue, include the model name and quantisation, llama.cpp build, hardware configuration, relevant settings and a short excerpt of the engine log. Remove private paths, API keys or sensitive prompt content before sharing.

Please avoid committing local configuration files (settings.json, profiles/, model_catalog.json), virtual environments, downloaded models or generated logs to the repository.

## Acknowledgements

This project builds on the [llama.cpp](https://github.com/ggml-org/llama.cpp) and GGML ecosystem. It uses [psutil](https://github.com/giampaolo/psutil) and NVIDIA's NVML Python bindings for supported hardware telemetry. The project is independent and is not affiliated with or endorsed by these projects or vendors.

The upstream software and model files retain their respective licences. Check the licence of any model before distributing it. A licence for Inference Workbench should be specified by its repository owner before reuse or redistribution of the project's source code.
