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
- `fetch_papers.py` — collects new papers weekly
- `analyze_trends.py` — filters and analyzes relevance
- `generate_report.py` — summarizes papers (key methods, figures, off-target critique)
- `send_email.py` — delivers the weekly digest
- `sync_notion.py` / `notion_server.py` — syncs digest to Notion
- `visualize_stats.py` — trend visualization
- `run_pipeline.py` — orchestrates the full weekly run

## Stack
- Claude (Anthropic API) for reasoning & summarization
- Python — see `requirements.txt`

## Status
Running live — I receive the digest every week.
