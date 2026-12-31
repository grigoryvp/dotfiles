Same structure as the private `~/tools`. This repository is public: nothing
private goes here.

On code changes increase the build part of the version in `pyproject.toml` and
update the tests in `tests` and the specs in `specs`.

Add a new tool as a separate package in this directory and list it in
`pyproject.toml`: the command in `project.scripts` (`project.gui-scripts` for
background programs, they get no console window on Windows), the package in
`module-name`.

Secrets come from `~/.env`, written by the `configure_*` scripts.
