# Publish this repository

Suggested repository name: `dify-policy-qa`

Suggested description:

> A Dify policy Q&A template with literal evidence checks, source links and offline examples.

1. Upload the contents of this folder to a new public GitHub repository.
2. Keep `README.md`, `workflow.yml`, `policy-qa.ifpkg` and `policy_guard.py` at the repository root, with the `fixtures`, `examples` and `tests` folders beside them.
3. Include `.gitignore`. On macOS, Command + Shift + Period shows hidden files in Finder.
4. Commit the files. The README becomes the repository homepage.

The `.ifpkg` file is a locally assembled Dify-native app package; `workflow.yml` is its readable YAML DSL companion. Import validation is described in the README. Model/tool credentials are configured in the destination Dify workspace and are not included here.
