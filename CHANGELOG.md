# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com), versions follow [Semantic Versioning](https://semver.org).

## [0.1.0] - Unreleased

First version.

- Fact lock for numbers, units, citations, formulas, references, links and figures, with a separate check for changed meaning, in English and Chinese.
- Local editor for Markdown, LaTeX and BibTeX with aligned facts, versions, conflicts, single rewrites that can be taken back, light and dark theme, and a phone layout.
- 26 writing rules with automatic fixes that must pass the lock.
- `thesislock check` with text, JSON and SARIF output, `thesislock guard`, and a GitHub Action.
- Optional rewrites from an OpenAI-compatible model and optional DOI lookup at Crossref.
- Labelled evaluation set with published results and known misses.
