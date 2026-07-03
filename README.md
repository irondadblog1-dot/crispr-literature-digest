# CRISPR Literature Digest

An automated weekly digest system for CRISPR / prime-editing papers, built with Claude Code.

## What it does
- Automatically collects and filters new genome-editing papers each week
- Summarizes each paper the way a researcher actually reads it:
  key methods, figure analysis, and critical review of off-target data
- Delivers the digest as a weekly email + PDF (and syncs to Notion)

## Why
Genome editing moves fast. This automates my own literature-review
workflow so I can keep up without spending hours each week.
Reports are generated in Korean, my working language.

## Structure
- `tools/` — pipeline scripts (fetch, analyze, report, email, Notion sync)
- `workflows/` — scheduling / orchestration
- `outputs/` — generated digests
- `assets/`, `logs/`

## Stack
- Claude (Anthropic API) for reasoning & summarization
- Python — see `requirements.txt`

## Status
Running live — I receive the digest every week.
