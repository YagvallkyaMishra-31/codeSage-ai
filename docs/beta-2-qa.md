# CodeSage AI Beta 2

Advisory developer preview. Install the CLI from the wheel or copy the pinned workflow from the release. Studio runs from the repository checkout. Restart Studio and rescan existing projects to refresh diagnostics. The website serves a static demo. Local analysis, Docker and optional Ollama run on the tester’s machine.

## Retest results

* QA-01. Editing an assertion, generating an example or switching runtimes clears the previous verdict and disables export until a new comparison. Chrome checks covered the built UI with controlled responses and live Docker comparisons on is-number.
* QA-02. Reversing the is-number fix from 98e8ff1 to 2227061 produced one new finding at index.js line 11, down from seven. Docker reproduced it. Tests retain real conditional diagnostics alongside intentional logged coercions.
* QA-03. The symptom query ranked index.js first. Two local phi3:mini requests used the same rule-assisted edit. Both passed the independent Node assertion and the generated rule-based check. Invalid model edits with a supported alternative have a visible fallback. Manual edits remain available. The boltons accent question now cites the conditional call and explains that ascii defaults to False.

## Coverage and limits

67 backend tests, Action policy integration, frontend lint and build, clean wheel installation, CLI and MCP, Python and Node verification, import and rescan, trace resolution, follow-ups, feedback storage, patch download, history, report round trips and malformed inputs passed locally. Both known historical patch cases passed targeted checks. Both controlled retry cases recovered. The paired benchmark matched its stored results.

These are known regression cases. They cannot estimate accuracy on new repositories. Review generated code and tests before execution. Live issue submission and PR comments, fork workflows, private billing, large-repository load and cross-platform desktop coverage remain unverified.
