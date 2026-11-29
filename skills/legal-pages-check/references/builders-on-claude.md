# Builders on Claude

When the app uses Claude (the facts say `ai_providers` includes Anthropic, or the inventory finds
an Anthropic SDK), the `builders-on-claude` rule pack applies. Its rules come from Anthropic's own
pages, read on 2026-11-29, and are paraphrased (no text from those pages is bundled). The pack file
`rules/builders-on-claude.json` is the authority; this page is a short guide to it.

| Rule | Status | What the pages are checked for |
|---|---|---|
| `anthropic.aup.ai-disclosure` | checked | A chatbot or agent for consumers tells users they are talking with an AI. The chat screen matters most; the pages check can only see the pages |
| `anthropic.aup.highrisk-human-review` | checked | In high-risk areas (such as legal, medical or financial recommendations to individuals), a qualified person reviews the output before it is delivered. Always a question for a lawyer |
| `anthropic.aup.highrisk-ai-used-notice` | checked | People who receive such a recommendation are told AI was used |
| `anthropic.commercial.verify-outputs-notice` | checked | Apps using the API tell users not to rely on factual statements in AI output without checking them |
| `anthropic.minors.public-compliance-statement` | checked | Apps that let minors use them say they use AI and state their child safety and privacy approach |
| `anthropic.data.no-overpromise` | unchecked | The pages do not promise that the AI provider keeps nothing or deletes at once |
| `anthropic.brand.no-anthropic-name` | checked | The pages do not suggest Anthropic built, endorses or partners with the app |

Facts that decide which of these run: `uses_ai_features`, `ai_providers`, `anthropic_access`,
`chat_with_end_users`, `high_risk_area`, `human_review_step`, `children_audience` (see
`intake.md`). Rules whose facts are missing are listed in the report as not evaluated.

These rules are about the app's own pages. They do not decide whether the user's use of Claude is
allowed; that is between the user and Anthropic's terms, which the user should read.
