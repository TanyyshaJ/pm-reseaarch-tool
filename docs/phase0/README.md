# Phase 0: hand-run research and token budgets

Date: 2026-11-30. Industries: **Voice AI** (contact-center voice agents) and **test management platforms**.

## What was run

For each industry, one research sub-agent did what a Market Research sub-agent does in the product: 3 web searches, then read 5 pages and wrote typed findings (claim, source, date, quote, confidence). Raw notes: [raw-voice-ai.md](raw-voice-ai.md), [raw-test-management.md](raw-test-management.md).

| | Voice AI | Test management |
|---|---|---|
| Raw page text read | 201K chars (~50K tokens) | 196K chars (~49K tokens) |
| Agent tokens used | 87,563 | 72,487 |
| Findings | 41 | 40 |
| Tokens per finding | ~2,100 | ~1,800 |
| Wall time | 65 s | 57 s |
| Bad sources caught | analyst page with future date and no primary source; vendor blog; two conflicting market sizes | competitor-written comparison blog; 1 URL served the wrong page |

## What this tells us

1. **Raw pages are the cost.** 60-75% of the tokens were page boilerplate and irrelevant sections. Pages averaged ~40K chars, of which the useful part was a few thousand. So research agents never read raw pages in the build: the **Source Librarian** (Haiku 5.5, $0.10/M input) reads the page and passes on ~1K tokens of verbatim passages. Expected effect: the Sonnet research agent sees ~6-8x fewer tokens.
2. **~40 findings per 5 pages is plenty** for one angle. More pages per sub-agent mostly add duplicates, so tiers cap pages per sub-agent (4 / 6 / 10) and the prompt tells agents to stop when sources stop adding new facts.
3. **Source quality is the real risk, not volume.** Both runs hit sources that should be down-weighted (vendor-written comparisons, analyst listings without primary sources, conflicting estimates). The research prompt now encodes credibility rules and "record conflicts as separate low-confidence findings"; the Critic agent (phase 2) is still needed.
4. **Useful for PMs?** The output already answers the first questions a PM asks (who the players are, pricing ranges, recent funding, what's changing), with sources. Gate check still needed: show these to 5 PMs (see below).

## Budgets set from these measurements

Per research sub-agent with the Librarian (estimate, to be confirmed by the first live run):

| Part | Model | Tokens | Cost |
|---|---|---|---|
| Research loop (5-7 turns, cached brief) | Sonnet 5.5 | ~35K in, ~3K out | ~$0.10 |
| Page extraction (5 pages) | Haiku 5.5 | ~50K in, ~4K out | ~$0.01 |
| Web searches | | 3-4 | ~$0.04 |
| **Total** | | | **~$0.15** |

Run budgets (in `backend/app/tiers.py`). The ceiling is hard: at 90% research stops and the remainder goes to synthesis.

| Tier | Sub-agents | Estimate | Hard ceiling |
|---|---|---|---|
| Quick | 2 angles + discovery + 5 profiles | ~$1.10 | $2.00 |
| Standard | 4 angles + discovery + 12 profiles | ~$2.75 | $4.50 |
| Deep | 6 angles + discovery + 25 profiles | ~$7.50 | $12.00 |

The shared industry cache cuts repeat cost: an industry scan and each public competitor profile are reused for 14 days across all workspaces. In the test suite, a second run on the same competitors made zero new research calls.

## Still to do to close phase 0

- [ ] One live run per industry with `backend/scripts/phase0_measure.py` (needs an Anthropic API key; about $2-3 total at Quick depth) to replace the estimates above with measured numbers.
- [ ] Show the two reports to 5 PMs and ask whether they would save half a day per study (the phase 0 gate).
- [ ] Turn the PMs' "right answers" for both industries into the first eval set (competitor recall, citation accuracy).
