# Arabic Speech & Call Center Data Processing Pipeline

An automated Python ETL pipeline for validating, normalizing, and structuring annotated speech datasets exported from Label Studio into training-ready JSONL format.

## Features
- Automated ingestion of Label Studio JSON exports.
- Audio resampling and standardization to `16kHz` mono WAV using `ffmpeg`.
- Stream metadata verification (`duration`, `sample_rate`, `channels`) via `ffprobe`.
- Automated quality gate checks before exporting final `JSONL` records.
