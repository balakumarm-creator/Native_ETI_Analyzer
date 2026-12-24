# Native ETI(NI) Analyzer

A native Python prototype for inspecting raw **ETI(NI)** (Ensemble Transport Interface - Network Independent) frames, discovering DAB/DAB+ services, and extracting Programme Associated Data (PAD) such as Dynamic Label Segment (DLS), DL+, and MOT slides without relying on external tools like `ETISnoop`.

---

## ✨ Features

* **Native ETI(NI) Framing:** Synchronizes and parses fixed-size `6144`-byte ETI(NI) frames directly from raw recordings (`.eti`, `.ni`, `.raw`).
* **FIC & FIG Decoding:** Validates Fast Information Blocks (FIB) via CRC-CCITT and decodes Fast Information Groups (FIG) to extract Ensemble IDs, Ensemble Labels, Service IDs, and Subchannel configurations.
* **Audio & PAD Extraction:** Supports automatic or manual codec selection (`auto`, `mp2` for DAB, `dabplus` for DAB+ AAC) to extract raw subchannel streams, DLS text, DL+ tags, and MOT slideshow images.
* **Dual Interface (CLI & GUI):** Run headless batch analyses from the terminal or use the interactive desktop interface to discover and select services visually.
* **Automated Reporting:** Outputs structured JSON reports, raw extracted subchannel binaries, decoded slides, and rich HTML reports.

---

## 📋 Prerequisites

* **Python:** Version **3.10** or higher (`Python 3.10+`).
* **PyQt6** *(Optional)*: Required **only** if you want to launch the graphical user interface (GUI). The CLI works using only the Python standard library and local project modules.

### Local Project Dependencies
Ensure the following helper modules are present in your project directory alongside the main script:
* `eti_pad_pipeline.py` (`decode_mp2_pad`)
* `dabplus_pad.py` (`decode_dabplus_stream`)
* `eti_html_report_enhanced.py` (`write_html_report`)
* `fig_interactive_report_extended.py` (`collect`)
* `service_mapping.py` (`map_services`)
* `per_service_fig.py` (`summarize`)

---

## 🛠️ Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/balakumarm-creator/Native_ETI_Analyzer
   cd Native_ETI_Analyzer
2. **Launch the application:**
   ```bash
   py native_eti_analyzer_enhanced.py

## Disclaimer
The software is under development and most likely contains errors.
This software is provided "as is", without warranty of any kind, express or implied. The author(s) assume no responsibility or liability for any errors, omissions, or damages resulting from the use of this tool or the interpretation of its output. Users are responsible for verifying results and ensuring compliance with applicable policies and regulations.
