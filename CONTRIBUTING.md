# Contributing to Native ETI Analyzer

Thank you for helping improve Native ETI Analyzer. The project supports engineering investigation of DAB/DAB+ ETI(NI) recordings, including FIC/FIG analysis, service mapping, PAD extraction, and DLS/DL+/SLS reporting. Contributions that improve correctness, reproducibility, and diagnostic clarity are especially welcome.

> **Project status:** Experimental. Do not describe a decoder change as ETSI-compliant or validated against real broadcast data unless the corresponding evidence is included.

## Before you contribute

- Check existing issues and pull requests before starting overlapping work.
- For a substantial change, open an issue describing the problem, affected FIG or decoder stage, proposed behavior, and validation approach.
- Keep pull requests focused. Separate parser correctness fixes from GUI or report-layout changes where possible.
- Do not upload confidential proprietary ETI recordings, credentials, copyrighted audio, or unapproved logs. Use minimal synthetic fixtures or recordings you have permission to share.
- Confirm you have permission to contribute the code and any third-party material. Project code is licensed under the **MIT License**; see [LICENSE](LICENSE). By submitting a contribution, you agree that your contribution may be distributed under the project MIT License. Do not submit code you cannot license on these terms.

## Development setup

1. Fork the repository and create a branch from the current default branch.
2. Install Python **3.10+** and create a virtual environment:

   ```powershell
   py -m venv .venv
   .venv\Scripts\activate
   python -m pip install --upgrade pip
   python -m pip install PyQt6
   ```

3. Install any additional dependencies documented by the repository or imported by the module you are changing.
4. Launch the analyzer:

   ```powershell
   python native_eti_analyzer_enhanced.py
   ```

5. For a limited command-line run:

   ```powershell
   python native_eti_analyzer_enhanced.py "sample.eti" --subchannel 0 --frames 500 --output-dir reports
   ```

   Here `--subchannel` refers to **ETI stream position**, not the broadcast `SubChId`.

## What to work on

Priority areas include:

- **ETI framing:** synchronization, bounds checking, malformed-frame recovery, and EOF handling.
- **FIC/FIB:** CRC validation, FIG parsing, service labels, and component-to-subchannel mapping.
- **FIG decoding:** especially FIG 0/6 linking sets, 0/13 user applications, 0/18 announcement support, 0/19 announcement switching, and 0/21 bearer-specific frequencies.
- **PAD decoding:** DLS segment reconstruction, DL+ command-to-label association, MOT slideshow reassembly, and accurate timestamps.
- **Performance:** reduce repeated full-file scans, cache safely, and avoid excessive memory use.
- **PyQt6:** responsive progress reporting, cancellation, accessibility, and robust error messages.
- **HTML/JSON reports:** preserve service attribution, raw payloads, decoding status, and the established section order.

## Coding expectations

- Target Python 3.10+ and use clear names, small functions, and type hints for new public interfaces where practical.
- Keep binary parsing defensive: validate lengths before indexing, handle truncated input, and avoid silently accepting malformed structures.
- Distinguish **observed bytes**, **decoded fields**, and **inferred relationships** in outputs and comments.
- Preserve raw FIG/PAD payloads when useful for traceability; never fabricate missing data.
- Keep the native processing path independent of ETISnoop and WSL2.
- Do not update Qt widgets from worker threads. Use signals to communicate progress and results to the GUI thread.
- Cancellation must be cooperative and must not label a partial recording as fully analyzed.
- Avoid introducing new mandatory dependencies without explaining their purpose and impact on Windows users.
- Do not reformat unrelated modules in a bug-fix pull request.

## Tests and validation

Every parser or decoder change should include a regression test or a reproducible fixture.

Recommended local checks:

```powershell
python -m compileall -q .
python -m unittest discover -v
```

If some optional tests require unavailable modules or recordings, list exactly which tests could not run and why.

### Decoder test vectors

For each new FIG, DLS, DL+, or SLS vector, include:

1. Input payload in hex or a small permitted binary fixture.
2. Expected field values maintained independently of the decoder output.
3. Relevant standard and clause when known, including version.
4. Whether the vector is **synthetic**, **captured**, or **independently reference-verified**.
5. Boundary cases such as zero-length fields, truncation, CRC failures, and repeated segments.

A synthetic test passing does **not** establish standards conformance. For real ETI validation, provide frame ranges, FIB CRC counts, decoded outputs, and any comparison with a reference decoder such as ETISnoop. Do not claim reference comparison unless it was actually performed.

### GUI and report regression checks

When changing the GUI or report generator, verify:

- Service selection uses the correct ETI stream position.
- Full-recording mode (`--frames 0`) and limited mode both work.
- Progress stays within 0–100%; elapsed time and ETA remain usable during long stages.
- Cancel does not generate a report falsely marked complete.
- HTML sections remain in this order:
  1. Selected service and recording scope
  2. Discovered services
  3. Selected-service DLS / DL+ / SLS occurrence timeline
  4. Ensemble FIG decoding
  5. Per-service FIG summaries
  6. Detailed diagnostics and other sections
- Missing data is shown as unavailable or unverified, not as proof that nothing was transmitted.

## Reporting bugs

Please include:

- Python version, operating system, and PyQt6 version (if GUI-related).
- Exact command or GUI steps to reproduce.
- Expected result versus actual result.
- Full traceback or a sanitized error message.
- ETI type, approximate file size, frame limit, selected service ID, SubChId, and ETI position when relevant.
- A small, shareable reproducer or redacted diagnostic excerpt if permitted.

For decoding defects, identify whether the failure appears in **ETI extraction**, **FIC/FIG**, **MSC/PAD**, **DLS/DL+**, **SLS**, or **HTML rendering**. Avoid attaching entire broadcast recordings unless explicitly authorized.

## Pull request process

1. Create a descriptive branch, for example `fix/dls-segment-reassembly` or `feat/fig21-fm-frequency`.
2. Make the smallest change that resolves the issue.
3. Add or update tests and documentation.
4. Run applicable checks and inspect generated HTML output.
5. Open a pull request using this checklist:

   - [ ] Problem and technical approach described
   - [ ] Relevant FIG/ETSI reference documented where applicable
   - [ ] Tests added or updated
   - [ ] Tests run and results reported accurately
   - [ ] Full-recording and frame-limited behavior considered
   - [ ] Service attribution and report order preserved
   - [ ] No confidential data, large recordings, or generated artifacts committed
   - [ ] Remaining limitations and unverified assumptions disclosed

6. Address review comments and keep changes traceable. Maintainers may request additional fixtures or validation before merging.

## Documentation changes

Update `README.md` when user-facing behavior, CLI options, dependencies, supported formats, or known limitations change. Prefer concrete examples and explain uncertainty where decoding is incomplete.

## Security and responsible disclosure

Do not publish credentials, internal network paths, personal information, or confidential validation assets in issues or pull requests. For a security issue, use the repository's private vulnerability-reporting channel if enabled, or contact the maintainers privately rather than opening a public issue.

## Code of conduct

Be respectful and constructive. Review technical claims based on evidence, avoid personal criticism, and help contributors reproduce and resolve issues. If the repository adopts a formal `CODE_OF_CONDUCT.md`, follow it.

---

**Thank you for contributing.** Reliable diagnostics, honest validation status, and reproducible test vectors make this tool more useful for DAB/DAB+ engineering teams.

## Licensing contributions

- The project uses the [MIT License](LICENSE), copyright (c) 2026 Balakumar Murugesan.
- Keep applicable copyright and third-party license notices intact. Identify any reused code and its license in your pull request.
- Do not include proprietary employer code, unapproved test recordings, or third-party assets whose terms conflict with MIT distribution.
- The MIT License covers project code, not independently owned broadcast content or third-party dependencies.
