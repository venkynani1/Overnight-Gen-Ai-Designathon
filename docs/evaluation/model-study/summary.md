# Model effectiveness study (live platform, 15 Dec 2026)

Run on https://hexaiq-assess.vercel.app through the same path as a real candidate. Assistant model: `anthropic/claude-haiku-5.5`. Prompt evaluator: `openai/gpt-6-luna`. Both go through AICredits.

The run had 192 attempts (189 in the main run plus 3 in a trial). Estimated spend is about ₹187, priced at ₹185 per million input tokens and ₹925 per million output tokens; the AICredits invoice is the real figure. One attempt failed with a network error and is excluded.

## Code writing

Each try was one prompt containing the full problem statement, with the target language named. The hidden tests decided pass or fail.

| Language | Passed first time | Cut off by the 1,500-token reply limit | Wrong code | Pass rate when not cut off |
|---|---|---|---|---|
| Python | 22/22 | 0 | 0 | 100% |
| JavaScript | 21/21 | 0 | 0 | 100% |
| Java 21 | 19/21 | 2 | 0 | 100% |
| C++17 | 19/20 | 1 | 0 | 100% |
| C17 | 3/21 | 18 | 0 | 100% |
| C# (.NET 8) | 13/22 | 9 | 0 | 100% |
| Go | 21/21 | 0 | 0 | 100% |
| **All** | **118/148** | **30** | **0** | **100%** |

- Every failure was a reply cut off by the platform's own reply limit, not wrong code.
- Commit 46208cb raises the limit to 4,000 tokens. A cut-off reply no longer counts against the candidate's prompt allowance.
- The 30 cut-off combinations should be rerun after that commit is deployed.

**What this does and does not show:** given a complete, precise spec, the model writes correct code for problems of this size. It says nothing about harder problems. It also doesn't measure candidates' own, vaguer prompts; that is what the evaluator is for.

## Prompt-quality evaluator

The test covered 7 problems, each with 3 prompt qualities built so their order is known: vague, partial and expert. Each prompt was scored twice.

- **Ordering:** vague < partial < expert held on all 7 problems, on every repeat.
- **Mean scores out of 40:** vague 2.2, partial 13.0, expert 31.8.
- **Repeatability:** two scorings of the same prompt differed by 1.95 points on average, at most 8. Partial prompts were the noisiest.

**What this does and does not show:** the evaluator separates clearly different prompts and is fairly stable. It does not show that it agrees with Hexaware's human graders. That needs the blind-grading study at `/admin/study` (QWK and correlation against human scores).
