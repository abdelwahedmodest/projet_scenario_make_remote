name: make-blueprint-to-python
description: Convert a Make.com scenario blueprint JSON into a modular Python project with one file per module, line-by-line comments, a .env file with key placeholders, a setup script for full or per-module testing, and a README.md. Use when asked to convert a workflow or blueprint into Python scripts, modularize an automation pipeline, or generate a testable multi-step Python project.
---

# Make Blueprint to Python

## Summary

Convert an automation scenario or blueprint JSON into a clean, modular Python project where each workflow step has its own script, line-by-line documentation, environment configuration, and module-level test support.

## When to Use

* Convert a Make.com blueprint JSON or similar automation workflow into Python code.
* Split a multi-step automation pipeline into standalone, testable Python module files.
* Generate a starter Python project with `.env` placeholders, a setup script, and a `README.md`.

## Steps

1. Parse the scenario flow in execution order and map each module to a dedicated numbered Python file (such as `01_...py`, `02_...py`).
2. Extract all external services, API keys, OAuth credentials, sheet IDs, folder IDs, blog IDs, prompts, and filter rules from the blueprint.
3. Write every Python file with clear line-by-line comments explaining the exact purpose of each line.
4. Create a `.env` file containing placeholders for every credential and configurable ID needed by each module.
5. Create a setup script (`setup.sh`) and `requirements.txt` supporting dependency installation, running the full pipeline, and running or testing individual module files one by one.
6. Create a `README.md` documenting setup steps, `.env` variables, per-module testing commands, and full execution.

## Gotchas

* Do not hardcode real secrets or personal tokens in source files; keep all credentials and IDs in `.env` with explicit placeholders.
* Preserve exact field mappings, filters, and data transformations between steps so downstream modules receive the expected inputs.
* Make sure each module can accept inputs or mock data so it can be tested in isolation without running the entire pipeline.
