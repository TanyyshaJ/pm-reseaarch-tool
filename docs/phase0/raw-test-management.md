# Phase 0 raw notes: test management platforms (hand run, 2026-11-30)

Run shape: 3 web searches + 5 page fetches by one research sub-agent.
Measured: 5 pages = 196,142 chars of raw page text (~49K tokens), ~120K of which was read verbatim.
Sub-agent total usage: 72,487 tokens, 5 tool calls, 57 s. Output: 40 findings (+5 trend notes).
=> ~1,800 tokens of agent usage per finding when the agent reads raw pages itself.
Quality notes: 1 of 5 URLs served the wrong page (SmartBear blog index); 1 source is a competitor's own blog (TestRail) - credibility scoring needed.

## Findings (abridged; full sub-agent report kept in thread history)
- TestRail: independent, platform-agnostic hub. Professional $38/seat/mo, Enterprise $76/seat/mo (1-20 users). AI test-case generation from requirements. (testrail.com/blog/tricentis-competitors, 2026-01-23)
- Zephyr (SmartBear): Jira-native. Standard from $10/mo for 10 users, Advanced from $30/mo for 10 users. Cloud, BYOC, on-prem, Data Center. (same)
- Testpad: checklist manual testing, $59/$119/$299 per month for 3/10/25 testers. (same)
- Tuskr: $9/$15/$29 per user/mo, 5-user minimum, AI test case generation. (same; G2 lists $7.5 annual)
- TestLink: free, open source. (same)
- Aqua Cloud, TestCollab ($35-45/user/mo, QA Copilot), TestMonitor (UAT, $39+/user/mo). (same, summarized portion)
- BrowserStack Test Management: AI-powered unified platform; Team $99/mo, Team Pro $199/mo; separate Test Management for Jira. Vendor claim: 90% faster authoring. (browserstack.com/guide/ai-test-case-management-tools, 2026-06-17)
- Qase: test cases from Jira/GitHub issues; Startup $24, Business $30 per user/mo; free tier 3 users/2 projects; has an MCP server. (BrowserStack, G2)
- Testmo: not AI-first; from $99/mo for 10 users. (BrowserStack)
- Katalon, mabl, testRigor, Sauce Labs, HeadSpin, qTest (Tricentis, Tosca Copilot): adjacent AI testing tools. (BrowserStack)
- G2 top 5 for 2026: BrowserStack, Tuskr, Qase, Panaya (ERP change, enterprise), Kualitee (AI assistant Hootie, free Growth tier). (learn.g2.com/best-test-management-tools, 2026-06-26)
- Market size claims: test management software $6.25B by 2035, 16.78% CAGR (Market Research Future via G2); AI-enabled testing $35.96B by 2032, 22.3% CAGR (MarketsandMarkets via BrowserStack). Third-party, unverified.
- Tricentis acquired Tabnine 2026-07-30, terms undisclosed, to power its Agentic Quality Engineering Platform. (dealroom.co news 142212)
- SmartBear/QMetry acquisition: NOT verified (URL served wrong page). Search titles indicate a Dec 2024 deal (businesswire 20241203747368).
- Qase raised $7.2M (TechCrunch, 2023-08-25, title only).

## Trends
- AI test-case generation is now table stakes across vendors.
- Consolidation: Tricentis and SmartBear buying AI/context tooling.
- Jira-native vs standalone hub is the main positioning split.
- Pricing mostly per user/month: entry $7-40, team $30-200.
