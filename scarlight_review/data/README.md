# Debrief skill comparison

The two review instructions were frozen before the three synthetic evaluation sessions and their labels were written. The sample gateway session is a separate demonstration. Only source texts, source IDs, the common JSON contract and the selected instruction were sent to the model. The expected findings and adjudications stayed outside its inputs.

The recordings contain the actual decoded responses of a local Ollama model. The model digest, sampling settings, input digest and prompt digest are in [recordings.json](recordings.json). Inspect [v1](skills/v1.md), [v2](skills/v2.md), the [sessions and expected findings](cases.json), and [finding adjudications](adjudication.json).

| Instruction | Expected findings recovered | Unsupported findings | Exact quotes matched |
| --- | ---: | ---: | ---: |
| v1 | 3 / 3 | 2 | 6 / 7 |
| v2 | 2 / 3 | 1 | 3 / 3 |

In the staging case v2 correctly limited its finding to staging. In the two-service case it missed the disabled registry logging setting. Both instructions recommended weakening a working control in the pending-change case. These are three synthetic cases with one run per instruction. The results describe those particular responses.

An expected finding counts once when a recorded observation identifies the labeled problem in the correct component. An unsupported finding counts when it has no corresponding observed problem. Each stored finding classification is tied to a hash of the complete draft. The scorer recomputes these counts from the published adjudications and checks every citation in findings and counterevidence for an exact match in its cited source. A matched quote can still support an incorrect conclusion.

Run `scarlight debrief --score` or open the dashboard comparison to rescore offline. To collect new responses, configure a named chat-completions profile and run:

```sh
python -m scarlight_review.evaluation --provider local --output my-recordings.json
```

To contribute a case, add synthetic source excerpts and expected finding IDs to the cases file before running either instruction. Record both responses, map each finding in order to an expected ID or null, explain the mapping, and include the canonical JSON SHA-256 of each output. Preserve disagreements and missed findings. Offline tests verify the labels, citations, and baseline totals.
