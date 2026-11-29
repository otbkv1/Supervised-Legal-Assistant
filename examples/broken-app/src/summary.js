// Made-up demo feature: summarize a note with an AI model.
import Anthropic from "@anthropic-ai/sdk";

const client = new Anthropic();

export async function summarize(text) {
  const reply = await client.messages.create({
    model: "demo-model",
    max_tokens: 200,
    messages: [{ role: "user", content: `Summarize this note: ${text}` }],
  });
  return reply.content[0].text;
}
