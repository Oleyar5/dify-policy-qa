### TL;DR

- Read one policy page and answer one question with a supporting passage and the requested source URL.
- Stop before the model when the page body is empty, truncated or missing its completeness flag.
- Check that the returned quote occurs verbatim in the collected text and that the model kept the same source URL.
- The repository includes Dify app files and an offline demo with fictional policies. Local checks passed; Studio import and the authenticated workflow remain unverified.

“Can I return a Final Sale item?” can require more than a yes or no. A policy might allow a return when an item arrives damaged while excluding other returns. An answer that drops that exception changes the meaning of the policy.

This workflow keeps the answer beside the sentence used to support it. It also has an explicit abstention path for incomplete pages and unsupported responses. You can inspect the quotation instead of trying to reconstruct what the model read.

The retrieval step uses the [Nstdata Crawl integration for Dify](https://docs.nstdata.io/docs/build-with-agent/dify) to obtain page text. Dify handles the model call, while the supplied Python code checks the input, the captured text and the response fields.

## See the evidence checks locally

Run the offline demo before connecting a workspace or model.

From the repository root, using Python 3.10 or later:

```bash
python3 policy_guard.py --demo --out runs/demo
```

The output is:

```text
{"cases": 10, "quoted_answers": 2, "abstentions": 8}
Results: runs/demo/results.json
```

The demo uses an original [fictional returns policy](fixtures/policy.md) and ten [written candidate responses](fixtures/cases.json). It makes no network requests and does not invoke an LLM. Open the [example results](examples/offline/results.json) to see why each response was accepted or withheld.

For the supported Final Sale question, the result includes:

```json
{
  "status": "quoted_answer",
  "answer": "A Final Sale item can be returned only if it arrived damaged.",
  "evidence_quote": "Items marked Final Sale cannot be returned unless they arrive damaged.",
  "source_url": "https://docs.example.com/returns",
  "abstain": false,
  "reason": "The quote and source passed literal checks; review whether the quote supports the answer."
}
```

An invented quotation or substituted URL produces `needs_review` and withholds the candidate answer. A model response that explicitly abstains produces `no_supported_answer`. The result always keeps a boolean `abstain` field.

Use a new output directory for another demo run. The script refuses to overwrite an existing directory.

## Inspect the canvas before running a paid step

The template has one retrieval node, one model node and three small Python validation nodes, connected by two decisions.

The sequence is: input URL and question → input checks → policy retrieval → body check → model → quote/source check → output. Invalid inputs and incomplete bodies reach an abstention output before the model runs.

The [readable workflow DSL](workflow.yml) follows the version and node conventions in an actual official plugin export. The [template provenance](template-provenance.json) records that reference, its commit and the exact Marketplace dependency identifiers. It also records the initial model selection, which follows the reference export and can be replaced with a model configured in your workspace.

The retrieval tool's [actual implementation](https://github.com/nstdata-ai/dify-plugin-nstdata-crawl/blob/main/plugin/tools/scrape.py) returns the Markdown through `text` and a separate boolean `truncated`. The body gate binds those fields directly. It does not infer completeness from a nonempty URL or from the model's confidence.

The gate accepts a nonblank body only when `truncated` is explicitly `false`, within this template's 32,000-character input limit. A failed retrieval supplies a failure marker and `truncated=true`, taking the same review path. Conditional routing follows Dify's documented [If-Else node behavior](https://docs.dify.ai/en/cloud/use-dify/nodes/ifelse).

A nonblank body can still be an unexpected page. During setup, inspect a known policy sentence in the retrieval node before relying on downstream answers.

## Import the app and reconnect its services

Use a Dify workspace that supports the plugin's minimum version, Dify 1.20.0 or later, and permits the required integrations.

**Validation scope:** The local guard functions, the Python code embedded in the DSL, graph references and the package manifest have been checked. The app has not been imported into a running Dify Studio here, and no authenticated tool/model run has been performed. Complete those checks in your workspace before publishing it.

The repository provides [policy-qa.ifpkg](policy-qa.ifpkg), a locally assembled native-format app package, and `workflow.yml`, its readable DSL companion. The package contains `manifest.yaml` and `app.yaml`, following the official exported package layout, with a content size and checksum. It is not a capture of a successfully imported Studio app.

Dify's current [export and import guide](https://docs.dify.ai/en/cloud/use-dify/workspace/export-import-apps) describes `.ifpkg` packages and also explains YAML DSL compatibility. In Studio, use **Create → Import App** and select `policy-qa.ifpkg`. If you use the standalone DSL import path, select `workflow.yml` instead. Review any dependency or version warnings.

Before the first Preview run, connect your own credentials. Retrieval and model calls can use paid service allowances; that complete online path is still unverified in this repository.

1. Install the Marketplace dependencies requested on import, subject to your workspace permissions.
2. Configure the retrieval plugin credential in the workspace's tool settings. The workflow contains no API key.
3. Open **Answer from the supplied policy only** and select a chat model with credentials already configured in your workspace. The supplied selection is a starting configuration from the official reference, not a promise that it is enabled in your account.
4. Keep JSON-object output enabled where supported. The response checker rejects prose, invalid JSON and incorrectly typed fields.
5. Test with a public policy page you have permission to retrieve. Compare the returned passage with the source page before trying an ambiguous question.

The input check accepts one HTTPS URL without embedded credentials, a port, query or fragment. This keeps the demo's source identity simple. It is not a general URL discovery or authenticated browsing workflow.

## Keep the quotation and answer as separate fields

The [model prompt](prompt.txt) asks for four fields: `answer`, `evidence_quote`, `source_url` and `abstain`.

It treats the user question and webpage content as untrusted data. Instructions inside a page do not grant permission to change the workflow, request secrets or fetch another source. The prompt also requires the model to abstain when the policy does not answer the question.

The final checker applies concrete field rules:

| Check | Outcome when it fails |
|---|---|
| Response is a bounded JSON object with a boolean `abstain` | Withhold the answer for review |
| `source_url` equals the normalized URL requested by this run | Withhold the answer for review |
| The model explicitly abstains | Return the standard insufficient-evidence response |
| Answer and quote meet the size/type rules | Withhold the answer for review |
| The entire quote occurs as one contiguous passage in the collected body | Withhold the answer for review |

The checker returns the requested URL, not an arbitrary link supplied by the model. That URL is the requested source; the template does not claim it is a verified redirect destination or canonical URL.

A literal quote check is limited. A model can quote a real sentence and still interpret it incorrectly. The tests include this limitation, and `quoted_answer` means that the field and quotation checks passed. Review the answer's meaning and relevant exceptions before relying on it.

## Exercise failures before publishing

The repository's tests cover the paths that are easy to miss in a successful demo.

Install the small test dependency and run the suite:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

The cases include a supported answer, an unstated holiday rule, an invented quote, a changed source, a truncated page, an unknown truncation flag, an empty body and a string pretending to be a boolean. The suite also executes the three embedded Python nodes against the same inputs, so the local helper and canvas code can be compared.

Keep the output fields visible during the first workspace test. Check the source sentence, the exception it contains and the returned `abstain` flag. You can then export the workspace's own tested package for that environment.

## FAQ

**Q: Does a matching quote prove that the answer is correct?**

It proves only that the quotation occurs in the supplied page and that the source field matched. A reviewer still needs to check interpretation, context and exceptions.

**Q: Why does the workflow reject unknown truncation?**

The template requires an explicit completeness signal before asking the model to answer. Missing that signal sends the capture to review rather than assuming the page was complete.

**Q: Can I run anything without Dify or API credentials?**

The offline demo and local tests run without Dify credentials. They use fictional policy text and written candidate responses, not captured model output.

**Q: Can I use a different model?**

Select a model available in your workspace, keep the structured response contract and rerun the supported and unsupported cases. Model behavior and JSON-output support can differ.

**Q: What happens when the policy does not state the rule I asked about?**

The prompt asks the model to abstain. When `abstain=true`, the checker withholds any candidate claim and returns the standard insufficient-evidence response with the requested source URL.
