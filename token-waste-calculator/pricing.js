"use strict";

// USD per million tokens, in input, cached read, output, and cache write order.
const pricingReviewedOn = "2026-12-12";
const modelPricing = {
  openai: {
    label: "OpenAI standard short-context",
    url: "https://developers.openai.com/api/docs/pricing",
    models: {
      "gpt-6.2-sol": [2, 0.10, 10, 2.50],
      "gpt-6.2-astra": [8, 0.40, 40, 10],
      "gpt-6-luna": [0.10, 0.01, 0.50, 0.125],
    },
    conditions: {
      "gpt-6.2-sol": "Standard, up to 272K input tokens per request. 30-minute write shown; 12-hour write is $5 per million. Long-context rates differ.",
      "gpt-6.2-astra": "Standard, up to 272K input tokens per request. 30-minute write shown; 12-hour write is $20 per million. Long-context rates differ.",
      "gpt-6-luna": "Standard, up to 272K input tokens per request. 30-minute write shown; 12-hour write is $0.25 per million. Long-context rates differ.",
    },
  },
  claude: {
    label: "Anthropic standard direct API",
    url: "https://platform.claude.com/docs/en/about-claude/pricing",
    aliases: {
      "claude-sonnet-4-5-20250929": "claude-sonnet-4-5",
      "claude-opus-4-5-20251101": "claude-opus-4-5",
    },
    models: {
      "claude-sonnet-4-6": [3, 0.30, 15, 3.75],
      "claude-sonnet-4-5": [3, 0.30, 15, 3.75],
      "claude-opus-4-6": [5, 0.50, 25, 6.25],
      "claude-opus-4-5": [5, 0.50, 25, 6.25],
    },
    conditions: {
      "claude-sonnet-4-6": "Direct API standard across the supported 1M context. Five-minute write shown; one-hour write is $6 per million.",
      "claude-sonnet-4-5": "Historical direct API reference (retired November 30, 2026). Five-minute write shown; one-hour write was $6 per million.",
      "claude-opus-4-6": "Direct API standard across the supported 1M context. Five-minute write shown; one-hour write is $10 per million.",
      "claude-opus-4-5": "Direct API standard, 200K context window. Five-minute write shown; one-hour write is $10 per million. Retires January 22, 2027.",
    },
  },
  vertex: {
    label: "Vertex AI standard text",
    url: "https://cloud.google.com/model-garden/pricing",
    models: {
      "gemini-2.5-pro": [1.25, 0.125, 10, null],
      "gemini-2.5-flash": [0.30, 0.03, 2.50, null],
      "gemini-2.5-flash-lite": [0.10, 0.01, 0.40, null],
    },
    conditions: {
      "gemini-2.5-pro": "Vertex Standard, up to 200K input tokens per request. Long-context rates and cache storage differ.",
      "gemini-2.5-flash": "Vertex Standard text. Audio and cache storage are priced separately.",
      "gemini-2.5-flash-lite": "Vertex Standard text. Audio and cache storage are priced separately.",
    },
  },
};
