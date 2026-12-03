# alg-fair-cluster-repo

A curated repository of papers, notes, and resources on the **algorithmic foundations of fair clustering**.

## Overview

This repository collects work at the intersection of:

- Clustering algorithms
- Fairness in machine learning
- Theoretical computer science
- Optimization and approximation methods

The goal is to make it easier to discover and organize research on how clustering objectives and constraints can be designed to satisfy fairness criteria.

## Topics Covered

- Fairness notions for clustering (e.g., balance, representation, group fairness)
- Constrained and fair variants of classic clustering problems
- Approximation and complexity results
- Trade-offs between utility and fairness
- Practical and empirical studies of fairness-aware clustering
- Related surveys and benchmark datasets (when available)

## Repository Structure

- `index.html` – the website (reads `data/papers.json`); `survey.html` – the survey (web edition, also built to `survey.pdf`)
- `data/` – `papers.json` (the paper database), blacklist, Scholar author ids
- `survey/` – survey web content, references, and the LaTeX source in `survey/latex/`
- `scripts/` and `.github/workflows/` – discovery, citation refresh, admin review, and survey build automation
- `papers/` – the original per-paper JSON records (archive)

See [MAINTENANCE.md](MAINTENANCE.md) for how the automation works.

## How to Use This Repository

1. Browse the paper collection by topic or method.
2. Use notes for quick summaries of key ideas and results.
3. Follow links to official papers, code, and supplementary material.

## Contributing

Contributions are welcome.

You can contribute by:

- Adding relevant papers (with complete citation + link)
- Improving categorization and tags
- Adding concise summaries or reading notes
- Reporting broken links or metadata issues

If contributing via pull request, please keep entries consistent in format and include enough context for others to evaluate relevance.

## Suggested Paper Entry Format

Use a consistent format like:

- **Title**:  
- **Authors**:  
- **Venue/Year**:  
- **Link**:  
- **Keywords**:  
- **One-line summary**:  

## Scope

This repository focuses on **algorithmic and computational aspects** of fair clustering.  
General fairness resources may be included when directly relevant to clustering models or methods.

## License

Add a license section here (e.g., MIT, Apache-2.0, or CC for notes) once selected.

## Maintainer

Maintained by [@vakiliana](https://github.com/vakiliana).
