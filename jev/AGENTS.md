# Recognition scope

- Own hosted TypeSafe requests (`client.py`), the local OpenJev adapter (`openjev.py`), count validation, outlines, pricing and the evaluation CLI. Open only the provider being changed unless work compares providers.
- Keep hosted image headers and OpenJev JSON transport distinct. Use TypeSafe's docs/skill for hosted contract changes and the OpenJev upstream docs for local features. Keep credentials server-side.
- Compute totals from catalog prices and validated quantities. Preserve uncertainty notices and normalized geometry. OpenJev estimated outlines can be omitted when areas cannot be separated.
- Use synthetic images and mocked HTTP for tests. Live inference, and particularly paid TypeSafe calls or private images, requires authorization within the task. See `docs/evaluation.md` only for evaluation work.
