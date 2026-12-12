---
name: ipo-analysis
description: Research an Indian IPO through listing verification, prospectus audit, independent debate and lead portfolio manager synthesis. Use for Indian IPO analysis and bidding research.
metadata:
  group: Companies
---

Start with indian_listing_status for an exact exchange symbol or a supported company alias. A verified listing goes to stock analysis using the returned ticker. A failed verification remains unverified and belongs in the final report. Directory entry identifiers require independent exchange identity verification.

Read indian_ipo_list when the offering needs to be identified, then indian_ipo_details by its reported name or directory identifier. Retain the dossier evidence id. Each unavailable metric is an unresolved disclosure. Explain source access failures and stale cache observations before interpreting the numbers.

Use update_plan to show the committee stages. Brief ipo-auditor and ipo-debate with the dossier's evidence id. In the default parallel mode, call both in one step so the existing engine runs their independent analyses concurrently. When the user requests sequential research, run the auditor first and pass its report id along with the dossier to the debate.

After both memos return, brief ipo-manager with the dossier, auditor memo and debate memo ids. Include listing verification evidence and the user's horizon and constraints. The manager weighs the disagreement and produces the action verdict and reasoning. If an agent fails or reaches a limit, report that stage's status and the resulting evidence gap. Cancellation stops the committee through the engine's existing shared signal.

Present the verdict, listing verification, pricing and lot investment, GMP estimate and date, fresh/OFS split, proceeds, period-labelled financials, leverage, peer valuation, bull and bear cases, bidding considerations, exit considerations and long-term reasoning. Keep undisclosed fields visible. Cite source evidence and distinguish GMP-derived estimates from reported issue prices. The terminal report and its export use the engine's existing report path.
