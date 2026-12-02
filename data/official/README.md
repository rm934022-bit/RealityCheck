# Official Competition Dataset Drop-In Directory

Place the official ZENITH'26 RT-03 files in this directory once provided:

1. Product catalogue (`products.csv`, `products.json`, `catalogue.csv`, or `catalogue.json`)
2. Official retail policy documents (`policies.json`, `policies.md`, or `policies.csv`)

If the official dataset uses different column names, update `data/schema_mapping.json` without changing backend code.

Then run ingestion and rebuild the FAISS indexes:

```bash
python -m backend.app.ingestion.ingest --source data/official
python -m backend.app.retrieval.build_index
```
