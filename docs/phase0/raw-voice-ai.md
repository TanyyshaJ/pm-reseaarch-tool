# Phase 0 raw notes: Voice AI, contact-center voice agents (hand run, 2026-11-30)

Run shape: 3 web searches + 5 page fetches by one research sub-agent.
Measured: 5 pages = 201,460 chars of raw page text (~50K tokens).
Sub-agent total usage: 87,563 tokens, 5 tool calls, 65 s. Output: 41 findings.
=> ~2,100 tokens of agent usage per finding when the agent reads raw pages itself.
Quality notes: the market-size page is a paid analyst listing with a future publication date and no primary sources; one page is a vendor blog; two market-size estimates conflict ($27.45B by 2032 vs $14-20B by 2030). Exactly the cases the Critic and confidence labels exist for.

## Findings (abridged)
Market size
- Voice agents market ~$2.32B in 2025, to $27.45B by 2032, 42% CAGR; NA ~$974M, APAC fastest at 44% (MarketsandMarkets, low credibility).
- Analysts cited by TechCrunch: $14-20B by 2030, >30% YoY (techcrunch 2026-01-13). Conflicts with the above.
- Human inbound call ~$7.16 vs voice AI $0.07-0.15/min (MarketsandMarkets, vendor framing).
- Gartner: agentic AI resolves 80% of common service issues by 2029; Cisco: 68% of interactions by 2028 (via Voiceflow 2026-08-17).
Funding
- Deepgram: $130M Series C led by AVP at $1.3B (2026-01-13), >$215M total, cash-flow positive, acquired OfOne (QSR ordering). 1,300+ orgs.
- Vapi: $50M Series B led by Peak XV (2026-05-12), $72M total, 1B+ calls, 1M+ developers; strong in fin services, healthcare, insurance, auto.
- Earlier: Sesame $250M B (Oct 2025), ElevenLabs $180M C at $3.3B (Jan 2025), Gradium $70M seed (Dec 2025).
- Also from search titles (not read): Modulate $25M (2026-09-28), Smallest.ai $13M A (2026-07-30), Rime $24M A, Coval $28M A (voice agent testing), VoiceLine EUR10M (2026-02-24).
Vendors (segments)
- Managed enterprise: PolyAI (Raven model, quote-only), Parloa (EU, multilingual, BYO models), Cognigy, Synthflow (from $30K/yr).
- Developer platforms: Vapi ($0.05/min hosting + pass-through; HIPAA $2K/mo), Retell ($0.07-0.31/min, between API and no-code), Bland ($0.12-0.14/min, outbound sales/collections, 1M concurrent calls).
- Model/infra: ElevenLabs Agents (~$0.08/min, 90.5% tool-call success), Deepgram Voice Agent API ($4.50/hr all-in), Cartesia (40ms TTFA).
- Builders/CX: Voiceflow (model-agnostic, usage pricing), Zendesk AI voice, Salesforce Agentforce Voice; SMB: Zeeg ($49/mo).
Trends
- Reliability, not latency, is the bottleneck: best model still fails ~31% of realistic support calls; tau-Voice top score 56.5% -> 68.6% in 8 weeks (eesel 2026-09-29).
- Model lock-in risk: platforms tied to one model fall behind within a quarter.
- Voice agent testing/QA is a new sub-segment (Coval, Cekura).
- Regulation: FCC NPRM 2026-03-26 on onshoring customer service (CG Docket 26-52).
- Failure stories (Taco Bell drive-thru) shape enterprise caution: start with one high-volume intent.
