
## Latest version — v0.4.0

Inference Workbench is a local AI inference management, optimisation and hardware monitoring platform powered by llama.cpp.

### What's new in v0.4.0

- **Engine version monitoring** — Automatic llama.cpp build detection and new-release notifications.
- **MoE expert monitoring** — Native routing trace support and live expert activation heatmaps with compatible inference engines.
- **Intelligent model discovery** — Automatic detection of models stored by Magnitude, LM Studio, Ollama, Hugging Face and llama.cpp.
- **Unified model library** — Content-verified duplicate detection without moving or deleting model files.
- **Expanded GGUF support** — Improved discovery of split models, linked model files and auxiliary models.
- **Backward compatibility** — Retains existing model configuration profiles when upgrading correctly.

### Upgrading from v0.3.0

Back up your existing installation and preserve the following:

- `settings.json`
- `profiles/`
- `model_catalog.json`

Close the previous Workbench instance before launching the new version.

### Development status

v0.4.0 is an experimental release. Live MoE routing requires a compatible backend, and exact expert memory residency monitoring remains under development.

All 22 Python unit tests and frontend logic tests have passed.

# Inference Workbench v0.3.0

**Local AI inference, advanced hardware telemetry and intelligent
model management powered by llama.cpp.**

Current version: **v0.3.0 — Experimental Release**

## Overview

Inference Workbench is designed for enthusiasts, developers and
researchers running large language models on their own hardware.

The project brings local AI inference, model management, memory
visualisation, performance monitoring and advanced runtime
configuration together in one modern interface.

Our objective is to make large-model inference more accessible,
transparent and efficient on consumer hardware.

## What's New in v0.3.0

- Live hardware data-flow visualisation.
- GPU PCIe receive and transmit throughput monitoring.
- Real-time SSD read and write monitoring.
- Expanded hardware monitoring dashboard.
- Mixture of Experts (MoE) heatmap interface.
- Expert architecture and memory allocation information.
- Support for backend-reported expert cache statistics.

Live per-expert routing and memory placement require additional
backend instrumentation and remain under development.


## Application Screenshots

### Live Inference Dashboard
![Chat Dashboard](Screenshots_v3/Chat%20page.png)

### Advanced Model Configuration
![Configuration](Screenshots_v3/Config_1.png)

### Real-Time Hardware Telemetry
![Hardware Telemetry](Screenshots_v3/Hardware_telematry.png)

### Unified Model Library
![Model Library](Screenshots_v3/Model%20library.png)

### Engine Diagnostics
![Engine Logs](Screenshots_v3/Engine%20logs.png)


### Model Management

- Automatic GGUF model discovery across local drives.
- Duplicate model detection without moving model files.
- Support for split GGUF models and compatible Engram companions.
- Detailed model architecture and metadata inspection.

### Advanced Inference Configuration

- Multiple named configuration profiles for individual models.
- GPU layer offloading and CPU thread configuration.
- MoE expert caching and CPU/GPU workload controls.
- Configurable context length, batch sizes and Flash Attention.
- Reasoning controls and sampling parameters.
- Speculative decoding options for compatible backends.

### Real-Time Performance Monitoring

- GPU utilisation, temperature, power and clock speeds.
- Dedicated VRAM and system RAM utilisation.
- Storage throughput.
- GPU expert cache memory budgets.
- Mapped and pinned host weights.
- Token generation and prompt processing speeds.
- Engine logs and performance diagnostics.

### Modern User Interface

- Daylight theme.
- Midnight theme.
- Slate theme.
- Automatic system theme.
- Standard, Focus and expanded Monitor layouts.
- Local conversation history.

## Experimental Performance Results

Initial testing on consumer desktop hardware:

| Hardware | Specification |
|---|---|
| GPU | NVIDIA GeForce RTX 4090 — 24 GB |
| CPU | AMD Ryzen 7 9800X3D — 8 cores, 16 threads |
| System RAM | 80 GB DDR5 |
| Operating System | Windows 11 |

| Model | Observed Generation Speed |
|---|---:|
| Qwen 35B A3B | 148 tokens/s |
| DeepSeek V4.1 Flash Cloudroom IQ1_S | 16.03 tokens/s |

These are experimental, configuration-specific results.
Performance and output quality vary with quantisation, workload,
hardware, cache state and inference settings.

## Getting Started

1. Download the latest release.
2. Extract the ZIP archive.
3. Install Python 3.10 or newer.
4. Obtain a compatible llama.cpp server build.
5. Run Start_Workbench.bat.
6. Configure your engine and GGUF model paths.
7. Load a model and begin inference.

The application runs locally on:

http://127.0.0.1:8091

[Detailed installation and configuration guide](InferenceWorkbench/README.md)

## Development Roadmap

- [x] Local AI chat and inference configuration
- [x] Real-time hardware telemetry
- [x] Named model configuration profiles
- [x] Unified model discovery and duplicate detection
- [x] Multiple interface themes and layouts
- [x] Hardware data-flow visualisation
- [ ] Live per-expert activation and memory placement
- [ ] Automated inference configuration optimisation
- [ ] Predictive MoE expert caching
- [ ] Advanced comparative benchmarking
- [ ] Broader GPU and operating system support

## Project Philosophy

Local AI should not be restricted to enterprise hardware.

Inference Workbench explores how GPU memory, system RAM, CPU
processing and high-speed storage can work together to make
large language models more accessible on consumer computers.

## Project Status

Inference Workbench is under active development.
Community feedback, testing, suggestions and contributions
are welcome.

Powered by [llama.cpp](https://github.com/ggml-org/llama.cpp).
