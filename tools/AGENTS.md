Same structure as the private `~/tools`. This repository is public: nothing
private goes here.

On code changes increase the build part of the version in `pyproject.toml` and
update the tests in `tests` and the specs in `specs`.

Add a new tool as a separate package in this directory and list it in
`pyproject.toml`: the command in `project.scripts` (`project.gui-scripts` for
background programs, they get no console window on Windows), the package in
`module-name`.

A periodic task is a tool with `catalog-info.yaml` in its package: the command
in `metadata.name`, `all` or `leader` in `metadata.periodic`. It runs every
hour once the other computers have pulled it, see `specs/periodic.md`. Leader
tasks must tolerate a repeated run. On Windows there is no access to the
desktop. Import by absolute names: `uv run <name>` from this directory runs
the package with the same name as a script.

Secrets come from `~/.env`, written by the `configure_*` scripts.
