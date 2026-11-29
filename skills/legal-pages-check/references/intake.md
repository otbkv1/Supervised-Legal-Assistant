# Intake questions and facts.json

Ask in plain words, a few questions at a time. "I don't know" is always a fine answer: leave that
key out, and the rules that need it are listed in the report as not evaluated. Never guess a value
from the code when the question is about the business (who runs it, where users live, who it is for).

Save the answers to `legal-review/facts.json` (a JSON object), then tell the user the file was
written and that they can edit it. The scripts refuse a file with an unknown key or value (exit
code 2), so use only the keys and values below.

## The questions

1. What is it (website, mobile app, API, plugin, internal tool)? Who runs it: you personally or a
   company? What name should the pages use, and what contact email for legal questions?
2. Where do your users live (countries, US states)? Could any be under 13? Is it meant for
   children or schools? Is there a minimum age?
3. Do people sign up for accounts? Does it take payments or sell subscriptions? Do they renew
   automatically? Does it send marketing emails or text messages?
4. Does it use AI features (a chatbot, generated text or images, summaries)? Which provider? How
   does it reach the provider (direct API, Agent SDK, a cloud platform)? Do end users chat with the
   AI? Is it a companion or mental health chatbot? Does it make images, audio or video?
5. Does it help with decisions in an area such as legal, medical, financial, insurance, housing,
   employment or education? Is a person in the loop before anything reaches the end user?
6. Which app stores (Apple App Store, Google Play)? Which legal pages exist, and where?
7. Does it handle health, financial, biometric or precise location data? Can users upload or post
   content?
8. Which languages are the pages in?
9. Only if users are in California: do you know whether the California Consumer Privacy Act
   covers your business? (Answer yes, no or unsure; the tool does not decide this.)

## Keys and allowed values

| Key | Type | Allowed values or example |
|---|---|---|
| `operator_type` | one of | `company`, `person`, `unsure` |
| `operator_name` | text | "Example Apps Ltd" |
| `contact_email` | text | the address the user gives |
| `operator_country` | text | "US", "DE" |
| `user_regions` | list of text | "US", one entry per US state as "US-CA", "US-UT" and so on, "EU" (add it when any user is in an EU country), "UK", other country codes |
| `children_audience` | one of | `none`, `mixed` (some users may be children), `directed` (made for children), `unsure` |
| `minimum_age` | whole number | 13 |
| `accounts` | true or false | |
| `sells` | one of | `none`, `subscriptions`, `goods`, `both` |
| `auto_renewal` | true or false | |
| `marketing_messages` | list | `email`, `sms` |
| `uses_ai_features` | true or false | |
| `ai_providers` | list of text | "Anthropic" |
| `anthropic_access` | one of | `none`, `api`, `agent_sdk`, `bedrock`, `vertex`, `consumer` |
| `chat_with_end_users` | true or false | |
| `companion_chatbot` | true or false | |
| `mental_health_chatbot` | true or false | |
| `generates_synthetic_media` | true or false | images, audio or video made by AI |
| `high_risk_area` | one of | `none`, `legal`, `medical`, `financial`, `insurance`, `housing`, `employment`, `education`, `other` |
| `human_review_step` | true or false | a person checks AI output before it reaches end users |
| `regulated_occupation` | true or false | the user offers services of a licensed occupation through the app |
| `consequential_decisions` | true or false | the app helps make decisions about people (jobs, loans, housing and similar) |
| `app_stores` | list | `apple`, `google` |
| `sensitive_data` | list | `health`, `financial`, `biometric`, `precise_location` |
| `user_content` | true or false | |
| `languages` | list of text | "en" |
| `ccpa_covered` | one of | `yes`, `no`, `unsure` |

Example:

```json
{
  "operator_type": "company",
  "operator_name": "Example Apps Ltd",
  "user_regions": ["US", "US-CA", "EU", "UK"],
  "children_audience": "none",
  "accounts": true,
  "sells": "subscriptions",
  "auto_renewal": true,
  "uses_ai_features": true,
  "ai_providers": ["Anthropic"],
  "anthropic_access": "api",
  "chat_with_end_users": true,
  "app_stores": ["google"]
}
```

The intake answers are the user's own statements. The report lists them under "Facts you gave";
the tool does not check them.
