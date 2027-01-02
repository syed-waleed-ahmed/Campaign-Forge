# ADR-060: The provider enforces the shape of an answer where it documents that

- **Status:** accepted
- **Date:** 2026-12-29

## Context

Plain JSON mode gives valid JSON with any keys. A wrong key costs a second request, which matters on a
free plan. Groq ([structured outputs](https://console.groq.com/docs/structured-outputs)) and Gemini
([structured output](https://aistudio.google.com/docs/structured-output)) can hold some models to a JSON
Schema while they write. Both pages were read on 2026-12-29.

## Decision

- A profile names the models that can do this, by exact id. Mistral, Cloudflare, OpenAI and custom
  addresses stay in JSON mode, because nobody has checked them.
- Code makes the schema from the Pydantic contract, in the form that both providers document. Lengths,
  counts and ranges are left out.
- A contract with free keys, a union of two shapes or a reference to itself stays in JSON mode. A test
  lists which contract takes which way.
- A field that code fills is not in the schema.
- If a provider refuses a schema, the same request goes out once in JSON mode. If that works, this model
  is not sent that schema again until the program restarts.
- Pydantic checks every answer as before. `CF_STRICT_SCHEMA=false` switches all of this off.

## Consequences

- A schema prevents wrong keys and types. It does not prevent a headline that is too long or an invented
  source, so repairs stay possible.
- Measured on 2026-12-29 at Gemini with eight agents and one brief: 0 repairs in 13 results with the
  schema, and 2 in 13 without. No schema was refused
  ([all results](../benchmarks/2026-12-29-structured-output-gemini-live.json)). This shows that the
  schemas work, and not how many repairs they save.
- Groq uses one error for an answer that was cut off and for one that is not valid JSON. The program
  tells them apart by the message.
