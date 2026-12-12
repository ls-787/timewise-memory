# Compatibility and changes

## 0.2.0

- All commands include an installed `--demo`. Core tools require Python 3.9 or later. The CI matrix covers 3.9, 3.11 and 3.14. Optional reference experiments use Python 3.13 and the pins in each subdirectory.
- Forgetplan rejects repeated JSON object keys at any depth with exit 2. This includes repeated identical values. Previously the final value won.
- Memorycodec treats explicit null metadata as a discrepancy for a known ID. Non-object, non-null metadata is invalid. Retrievallane includes observed and simulated diagnostics in CLI output and lists reasons for exit 1.
- Factwindow's experiment counts observed mismatches and runs under Python optimization. Memorypatch adds indented and field-level controls to the published comparison.
- Writefold and Claimbalance add resumable per-scope index jobs and source-aware decision review. The [walkthrough](GUIDE.md) connects the dated record tools without migrating an existing database.

## 0.1.0

The original releases introduced eight independent commands for temporal queries, retirement review, merges, erasure planning, scoped retrieval, migration, expiration and entity matching. Existing input files remain usable subject to the validation changes above.

[Install pinned code](INSTALL.md) · [Home](README.md)
