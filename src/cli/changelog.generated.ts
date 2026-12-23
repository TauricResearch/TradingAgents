// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Generated from CHANGELOG.md; do not edit.
import type { VersionNotes } from "./whats-new.js";

export const CHANGELOG: readonly VersionNotes[] = [
  {
    "version": "1.0.4",
    "sections": [
      {
        "heading": "New",
        "items": [
          "Updates: Update automatically, in the update prompt, installs new releases in the background."
        ]
      },
      {
        "heading": "Fixed",
        "items": [
          "Updates: Ctrl+C stops an update that is downloading.",
          "Ratings: every instrument rated in one question is saved, not only the last.",
          "Plan mode: the step list also works when no agents are available, as without a Tauric key.",
          "Citations: one that matches no result shows as [?] instead of disappearing.",
          "Correlation: a series that does not change has no correlation, instead of -1 or +1.",
          "Comps: a peer listed twice counts once.",
          "Portfolio optimizer: weights always add up to 100% and stay within the cap, also for near-identical holdings."
        ]
      },
      {
        "heading": "Updated",
        "items": [
          "Tauric API: supports the upcoming 3.0.0.",
          "Tauric API: an answer this version cannot read says how to update.",
          "Dependencies: minor updates."
        ]
      }
    ]
  },
  {
    "version": "1.0.3",
    "sections": [
      {
        "heading": "Updated",
        "items": [
          "Tauric API 2.x support. Users of TradingAgents 1.0.2 or earlier should upgrade to restore compatibility with Tauric.",
          "Price history. Retrieves all pages within the requested time range."
        ]
      },
      {
        "heading": "Fixed",
        "items": [
          "Handles unrecognized values in extensible Tauric API fields.",
          "Distinguishes data that has not yet been published from missing data.",
          "Respects Tauric's rate-limit retry instructions and reports daily allowance exhaustion and reset times.",
          "Deduplicates identical data requests within a research run."
        ]
      }
    ]
  },
  {
    "version": "1.0.2",
    "sections": [
      {
        "heading": "Fixed",
        "items": [
          "Limits: a question that reaches its time, step or token limit ends with an answer written from the research so far, saying what is missing.",
          "Agents: a specialist's report reaches the lead agent whole; a long text cut to fit says where to read the rest.",
          "Models: a reply cut off mid-stream by an OpenAI-compatible server is retried.",
          "News: the news list marks a time that is an article's listing time, not its publication time.",
          "Export: an answer's open code block is closed with the fence that opened it.",
          "Updates: two starts at the same moment no longer both run the update.",
          "macOS: a lock left by a process that has ended is recognized even when its process ID is in use again, as on Linux.",
          "Skills: a folder without SKILL.md in a skills directory is passed over without a notice.",
          "Setup: a blank row between each field's title and its input.",
          "Start: no stray `^[[?0u` before the logo in terminals with the kitty keyboard protocol.",
          "Plan: the step count includes the step the answer finished (5/5, not 4/5)."
        ]
      },
      {
        "heading": "Updated",
        "items": [
          "Google: Gemini 4 Carbon is the default; Gemini 4 Argon, deprecated by Google, is removed.",
          "Dependencies: AI SDK providers, pdfkit 0.21.0 and other minor updates."
        ]
      }
    ]
  },
  {
    "version": "1.0.1",
    "sections": [
      {
        "items": [
          "A plan's report asks the question the planning started from; replies added while planning follow it in the PDF.",
          "A report opens with the answer, without the progress notes written along the way.",
          "Price history reads two, three and five years.",
          "A year of price history that spans February 29 is no longer refused.",
          "Storing a key names the provider's API key (for example, \"Stored the Tauric API key\").",
          "A correlation of returns needs at least three returns (four shared dates); over three dates it reported a perfect +1 or -1."
        ]
      }
    ]
  },
  {
    "version": "1.0.0",
    "sections": [
      {
        "items": [
          "TradingAgents: Towards Agentic Finance Research."
        ]
      },
      {
        "heading": "Research",
        "items": [
          "Agents: Equity Research, Macro Strategy, Quant Research and Risk Analysis research in parallel and report back.",
          "Skills: sixteen built-in research methods, from an earnings review to a DCF valuation.",
          "Your own agents and skills, as Markdown files.",
          "Plan mode: review and revise a research plan before it runs.",
          "Sources: every figure is cited to the data it came from."
        ]
      },
      {
        "heading": "Data and models",
        "items": [
          "Data: with a Tauric API key, market data, fundamentals, filings, news, economic series and prediction-market odds.",
          "Compute: statistics, risk, technical indicators, valuation and portfolio construction over the data read.",
          "Models: Tauric AI, OpenAI, Anthropic, Google, DeepSeek, OpenRouter, AI subscriptions (ChatGPT), or self-hosted models."
        ]
      },
      {
        "heading": "Sessions and output",
        "items": [
          "Sessions: resume any session, and sync sessions to your Tauric account.",
          "Export: a PDF report or Markdown; `/copy` copies the answer.",
          "Scripting: `tradingagents -p` answers one question; `--json` streams events; `--limit` caps time, tokens and steps."
        ]
      },
      {
        "heading": "Install",
        "items": [
          "`curl -fsSL https://tauric.ai/tradingagents/install.sh | sh` or `npm i -g @tauric/tradingagents`; updates are offered at start."
        ]
      }
    ]
  }
];
