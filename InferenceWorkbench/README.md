# Inference Workbench

**A local AI inference interface, hardware monitoring dashboard and model management tool powered by llama.cpp.**

Inference Workbench is designed for users running large language models on their own computers. It brings model management, chat, inference configuration and real-time hardware telemetry together in a single browser-based interface.

The project's goal is to make local inference more transparent: users should be able to see which model is running, how hardware resources are being used, and how configuration changes affect performance.

**Current version:** v0.1 — experimental early release.

## Features

- **Local AI chat:** streaming responses, separate reasoning display when supported, local chat history and configurable sampling.
- **Model library:** discover existing GGUF files, including split models, in a user-selected directory.
- **Model inspector:** examine GGUF metadata, architecture, tensor types, expert counts, context length and tensor descriptors without loading weight data.
- **Hardware telemetry:** monitor CPU usage, system RAM, GPU utilisation, dedicated VRAM and storage throughput. Temperature, power, clock speed and PCIe transfer rates depend on hardware support.
- **Memory visualisation:** view physical memory usage alongside the startup memory budget reported by compatible llama.cpp builds, including MoE expert cache, compute buffers and mapped/pinned host weights.
- **Inference configuration:** adjust context size, GPU layer offloading, CPU threads, batch sizes, reasoning, sampling and supported MoE cache options through the interface.
- **Model lifecycle:** start and stop a managed llama.cpp server or connect to an existing local server.
- **Benchmarking:** observe token generation and prompt processing rates when reported by the backend; export telemetry history as CSV.
- **Diagnostics:** view managed engine logs and detect obvious repetitive output with an optional heuristic repetition guard.

## Architecture

Inference Workbench does not replace llama.cpp's inference kernels. It currently operates as a local orchestration and monitoring layer on top of llama.cpp:

```text
Browser interface (127.0.0.1:8090)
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
6. Open [http://127.0.0.1:8090](http://127.0.0.1:8090) if the interface does not open automatically.

Keep the application console window open while using Workbench.

### Configure your first model

1. In **Model library**, set the models directory to the location of your GGUF files and scan the directory.
2. Select your model and choose **Configure**.
3. In **Configuration**, set the correct path to your own `llama-server.exe` and core GGUF file. Clear the companion file field unless the model explicitly requires an external GGUF companion.
4. Choose suitable memory and inference settings. The initial profile is tailored to an experimental large MoE model, not a universal configuration.
5. Save the settings and click **Load model**.
6. Once the backend is ready, open **Chat** and enter a prompt.

If llama.cpp is already running on port 8080, the application can connect to it without starting another process. Do not launch two model servers on the same port.

To unload a model started by Workbench, use **Configuration → Stop managed engine**. Stop separately launched servers in their own console.

## Development

The application consists of a Python local HTTP server and a lightweight HTML, CSS and JavaScript interface. The optional telemetry dependencies are listed in `requirements.txt`.

```text
README.md
Start_Workbench.bat
workbench.py
gguf.py
requirements.txt
test_workbench.py
web/
  index.html
  style.css
  app.js
```

Run the unit tests from the project directory:

```bash
python -m unittest -v
```

The first release includes tests for GGUF metadata reading, launch command creation and engine log parsing. Streaming API integration has also been tested using a simulated backend; full Windows/CUDA and graphical validation remains an ongoing task.

## Known limitations

- Inference Workbench is an orchestration and monitoring layer, not an independent inference engine or a modified llama.cpp fork.
- Some command-line options are specific to newer llama.cpp builds. Unsupported flags will appear in the engine logs, and model compatibility depends on the installed backend.
- GPU telemetry currently targets the first detected NVIDIA GPU. Missing measurements are shown as unavailable; disk, RAM and CPU figures are system-wide.
- Memory allocation estimates are not the same as live tensor residency. Exact expert activation, cache hit-rate and per-tensor placement data will require deeper backend instrumentation.
- Configuration is currently stored as one global profile; individual model profiles are planned.
- Repetition detection is heuristic and does not guarantee output quality. Heavily quantised models, unsuitable sampling settings, runtime bugs and unstable hardware can affect output.
- This is an experimental project intended for a trusted local, single-user machine, not a public network service.

## Roadmap

Planned development priorities include:

- [ ] Saved per-model inference profiles and simpler model switching.
- [ ] Improved automatic model configuration and compatibility checks.
- [ ] Automated benchmarks, reproducibility and output-quality checks.
- [ ] Detailed MoE expert routing, cache hit-rate and activation visualisations.
- [ ] Research into predictive expert loading and CPU/GPU scheduling.
- [ ] Improved memory allocation diagnostics across VRAM, system RAM and SSD.
- [ ] Broader hardware and operating-system support.

These items are development goals, not features promised by the current release.

## Feedback and contributions

Feedback, bug reports and suggestions are welcome. When reporting an inference issue, include the model name and quantisation, llama.cpp build, hardware configuration, relevant settings and a short excerpt of the engine log. Remove private paths, API keys or sensitive prompt content before sharing.

Please avoid committing local configuration files, virtual environments, downloaded models or generated logs to the repository.

## Acknowledgements

This project builds on the [llama.cpp](https://github.com/ggml-org/llama.cpp) and GGML ecosystem. It uses [psutil](https://github.com/giampaolo/psutil) and NVIDIA's NVML Python bindings for supported hardware telemetry. The project is independent and is not affiliated with or endorsed by these projects or vendors.

The upstream software and model files retain their respective licences. Check the licence of any model before distributing it. A licence for Inference Workbench should be specified by its repository owner before reuse or redistribution of the project's source code.
