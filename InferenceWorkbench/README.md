# Inference Workbench · v0.1
A Windows-first local AI inference dashboard using your existing llama.cpp (CUDA) executable. No model downloads or changes to llama.cpp are made by this app. The dashboard listens on 127.0.0.1:8090; by default it connects to llama-server on 127.0.0.1:8080.

## Getting started on Windows 11
1. Extract the complete ZIP into a normal folder, e.g. Desktop\InferenceWorkbench.
2. Install Python 3.10+ from https://www.python.org/downloads/windows/ if necessary. Select Add Python to PATH.
3. Double-click Start_Workbench.bat. The first run installs psutil and NVIDIA's NVML Python bindings into a local virtual environment. Internet access is required for this one-time installation. A command window remains open while the dashboard runs.
4. Open http://127.0.0.1:8090 if your browser does not open automatically.
5. To use an already running llama.cpp server, leave it running on port 8080 and open Chat. Workbench does not stop externally launched servers.
6. Alternatively, unload other models, stop your old llama.cpp batch launcher, then open Configuration, confirm your existing executable and GGUF paths, and click Load model. If the model fails to load, check Engine logs; edit settings and retry.
7. Model library scans the configured model root (defaults to your LM Studio directory). Select Configure, adjust model settings, and click Load model. Companion selection is a convenience only: verify it belongs to the chosen model. Inspect a GGUF file without loading its weights.

The initial profile is tailored to Adam's DeepSeek Cloudroom model and the b13731 CUDA build: 4K context, 8 generation / 16 batch threads, selective expert placement, auto GPU expert cache and 50% CPU share. It is **a test profile**, not a guarantee of stability or optimal output. Set CPU share to 0 and disable expert caching to troubleshoot repetition; for conventional dense GGUF models turn off CPU expert placement and clear the Engram path. The model-library Configure action sets a rough starting profile and does not load automatically. Match runtime flags to your installed build.

## Included
- Live CPU, physical memory, GPU, dedicated VRAM, NVIDIA temperature/power/clock (when supported), system-wide disk read/write, available model-drive space, NVML PCIe transfer rates (when supported)
- GGUF discovery (split files grouped), header metadata, tensor count/types and tensor element counts, first 200 tensor descriptors; no weight payload loaded during inspection
- Streaming local chat (reasoning displayed separately if returned by API), browser-local chat history, benchmark prompt, configurable sampling, heuristic repetition guard
- Configuration editor, launch command preview, managed process lifecycle, console log viewer
- Measured token generation and prompt timings for managed llama-server when log format matches; startup MoE memory budget and pinned/mapped weights separate from live OS usage
- Performance history retained for the current browser session, CSV export, memory and data-flow diagrams

## Notes / limitations
- This is a working orchestration layer, not a new C++ inference kernel or a fork yet. It does not accelerate llama.cpp by itself.
- Telemetry uses psutil and NVML/nvidia-smi; on unsupported hardware unavailable metrics are shown as dashes. GPU readings are for the first NVIDIA GPU only. Disk and CPU totals are system-wide, not exclusive to llama.cpp. CPU temperature, per-expert routing/cache hit rates, precise per-tensor residency and per-expert transfers require deeper engine instrumentation; no simulated live values are shown.
- Startup budget metrics are parsed from the MoE fit log shown by the user's b13731 build and may not appear in other versions. Mapped weights are not necessarily resident, and memory budget is not the same as actual system usage. File tensor counts are per-file, not whole-model counts for multi-file packages. Any declared active parameter counts are visible in the raw metadata table; expert selected counts are shown separately.
- Start flags are based on the supplied b13731 help output. A different llama.cpp build may reject newer options; the console will display the error. External ready server chat uses OpenAI-compatible /v1/chat/completions; external launch settings and logs cannot be controlled by Workbench.
- The repetition guard detects only obvious repeated trailing text and may produce false positives; it does not verify model correctness. Cancellation closes the streaming request; exact backend cancellation latency varies.
- Context length includes system prompts and output. Larger contexts, increased cache sizes and more GPU layers may exhaust memory. Benchmark coherent responses with identical prompts and a fixed seed, not repetition-loop peaks.
- The app is intended for a trusted single-user local machine, not remote deployment. It binds only to loopback and rejects cross-origin control requests. Closing the dashboard's console stops its managed child, where supported by normal shutdown; use Stop managed engine before exiting.
- No shell agent tools are enabled. Your prompts are sent only to the configured loopback server, and chat history is kept in browser local storage. Clear history with the sidebar control. Settings are kept in settings.json beside the app.
- If dependency installation fails, rerun after fixing network access or install manually with Python; the core app runs without optional telemetry packages, but CPU/RAM/disk metrics will be unavailable.
- Source code is included. Python standard library HTTP server plus optional telemetry dependencies; browser UI has no external libraries.
