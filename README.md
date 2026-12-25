# Native ETI Analyzer

A Python 3.10+ desktop and command-line tool for exploring **DAB/DAB+ ETI(NI)** recordings, inspecting ensemble and service metadata, extracting a selected MSC stream, and generating HTML/JSON analysis reports. The optional desktop interface is built with **PyQt6**.

> **Development / experimental tool.** This project is intended for engineering investigation and validation support, not certified ETSI conformance testing. DLS, DL+, SLS, and some FIG field interpretations are experimental; absence of decoded events does not prove absence of transmission.

## Features

- Parse fixed-size **6,144-byte ETI(NI)** frames and inspect stream configuration.
- Extract FIC/FIB data, validate FIB CRCs, and discover ensemble and service labels.
- Discover services and map them to **SubChId** and **ETI stream position** where the mapping can be established.
- Select a service in the GUI or specify a stream position on the command line.
- Extract the selected MSC stream and attempt **DAB MP2 / DAB+ AAC PAD** analysis.
- Generate an HTML report with selected-service **DLS / DL+ / SLS occurrence timeline**, FIG analysis, service summaries, and diagnostics.
- Inspect FIG extensions **0/6, 0/13, 0/18, 0/19, and 0/21**. Some extension-specific semantics are partial or unverified.
- Analyze the **entire recording by default**, with an optional frame limit.
- GUI progress bar, processing-stage label, elapsed time, approximate ETA, and **Cancel** control.
- Run the native processing path without ETISnoop or WSL2.

## Requirements

- Python **3.10 or newer**
- **PyQt6** for the desktop GUI
- Python modules from this repository, including the PAD, FIG, service-mapping, and HTML-report modules
- Additional third-party packages may be required by individual decoder modules; inspect their imports if you see a `ModuleNotFoundError`.

Install the GUI dependency:

```powershell
py -m pip install PyQt6
```

## Quick start

Clone or download the repository and open a terminal in its root directory.

### Desktop interface

```powershell
py native_eti_analyzer_enhanced.py
```

1. Choose a `.eti`, `.ni`, or raw ETI(NI) recording.
2. Let service discovery complete, or click **Discover services**.
3. Select a service from the dropdown/table, or enter an ETI stream position manually.
4. Leave **Frames** at `Full recording` (value `0`) or enter a positive frame limit.
5. Choose the codec (`auto`, `mp2`, or `dabplus`).
6. Click **Analyze + HTML report**.
7. Monitor progress, elapsed time, and ETA. Use **Cancel** to request termination.
8. Open the generated report from your output directory.

### Command line

```powershell
py native_eti_analyzer_enhanced.py "recording.eti" --subchannel 2 --frames 0 --codec auto --output-dir reports
```

| Option | Meaning |
|---|---|
| `file` | Path to ETI(NI) recording |
| `--subchannel` | **ETI stream position**, not the broadcast SubChId; default `0` |
| `--frames` | Maximum frames to analyze; `0` means until end of file (default) |
| `--codec` | `auto`, `mp2`, or `dabplus` |
| `--output-dir` | Output folder; default `reports` |

## Report contents

The combined HTML report is organized to prioritize engineering review:

1. **Selected service and recording scope**
2. **Discovered services**
3. **DLS / DL+ / SLS occurrence timeline** for the selected service
4. **Ensemble FIG decoding**
5. **Per-service FIG summaries**
6. Detailed DLS, DL+, SLS, and decoder diagnostics

The report can include ensemble/service IDs, stream positions, FIB CRC statistics, FIG payloads, reconstructed DLS text, DL+ tag fields, and recovered MOT slideshow images when available. Timestamps are approximate elapsed positions within the recording, not wall-clock broadcast timestamps.

## Processing and cancellation

The application uses a background `QThread` for analysis. Progress is **stage-weighted**, so percentages and ETA are approximate. The Cancel button requests cooperative cancellation during frame extraction and between subsequent processing stages. Long-running PAD, FIG, or mapping functions may not stop immediately.

A cancelled or failed run should not be interpreted as a complete-recording result. Review the output folder before relying on any files from interrupted analyses.

## Limitations

- Only fixed-size ETI(NI) framing is supported by the current native reader; **ETI(NA) and EDI are unsupported**.
- FIG 0/2 component mapping and some advanced FIG 0/6, 0/19, and 0/21 semantics are incomplete or require independent verification.
- DLS segmentation, DL+ association, PAD extraction, and SLS reconstruction may produce incomplete or incorrect results.
- No independent end-to-end ETISnoop equivalence or production-grade ETSI conformance claim is made.
- Large files may take time because the analysis currently performs additional passes for FIG collection and service mapping.
- Windows GUI execution and cancellation responsiveness should be tested in the target environment.

## Troubleshooting

**`ModuleNotFoundError: No module named 'PyQt6'`**

```powershell
py -m pip install PyQt6
```

**Progress bar or Cancel button not visible:** Verify you launched the corrected `native_eti_analyzer_enhanced.py` rather than an older copy. The corrected version has these controls built in; do not apply the older `add_progress_cancel.py` or `add_elapsed_eta.py` patches.

**`Fixed-size ETI(NI) sync not found`:** Check that the input is a supported ETI(NI) file, not an ETI(NA), EDI, ZIP, or Base64-encoded file.

**Missing DLS/DL+ text:** A missing or invalid tagged-text position may indicate incomplete DLS reconstruction or incorrect DLS/DL+ synchronization, not necessarily missing broadcast content.

**No service mapping:** Verify FIC CRC integrity and confirm that a unique service-to-stream mapping was decoded. SubChId and ETI stream position are not interchangeable.

## Development and validation

Useful regression areas include:

- ETI synchronization and frame boundary handling
- FIB CRC validation and malformed FIB handling
- FIG 0/6, 0/13, 0/18, 0/19, and 0/21 decoding
- Service-to-subchannel mapping
- DLS segment reconstruction and DL+ tag association
- MOT slideshow extraction
- GUI progress, cancellation, and report generation

Compare results with a reference decoder and ETSI specifications before using them as evidence in a broadcast-service defect investigation.

## Data and privacy

ETI recordings and generated reports may contain licensed broadcast material or internal test information. Do not commit recordings, extracted audio, generated slides, reports, or confidential validation logs to a public repository without permission.

Suggested `.gitignore` entries:

```gitignore
__pycache__/
*.py[cod]
.venv/
reports/
results/
*.eti
*.ni
*.raw
*.bin
```

## License

This project is distributed under the **MIT License**. See [LICENSE](LICENSE) for the full terms. Copyright (c) 2026 Balakumar Murugesan. Third-party dependencies and broadcast recordings retain their own licenses and rights.
