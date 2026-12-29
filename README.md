# Inference Workbench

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
Local AI chat with real-time hardware and performance monitoring.

![Chat Dashboard](screenshots/Chatpage.png)

### Advanced Model Configuration
Fine-tune inference parameters and manage named model profiles.

![Configuration](screenshots/Config_1.png)

### Real-Time Hardware Telemetry
Monitor GPU, CPU, VRAM, system RAM and storage activity.

![Hardware Telemetry](screenshots/Hardware_telematry.png)

### Unified Model Library
Discover and manage locally stored GGUF models.

![Model Library](screenshots/Model%20library.png)

### Engine Diagnostics
Monitor runtime activity and troubleshoot inference performance.

![Engine Logs](screenshots/Engine%20logs.png)
## Key Features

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
