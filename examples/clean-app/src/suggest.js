// Made-up demo feature: suggest list items with an AI model.
import Anthropic from "@anthropic-ai/sdk";

const client = new Anthropic();

export async function suggest(list) {
  const reply = await client.messages.create({
    model: "demo-model",
    max_tokens: 100,
    messages: [{ role: "user", content: `Suggest one more item for this list: ${list}` }],
  });
  return reply.content[0].text;
}
