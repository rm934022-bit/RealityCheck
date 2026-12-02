# Models Directory

Place organiser-provided local embedding and small instruct models here when running fully offline.

Configure via `.env`:

```env
EMBEDDING_BACKEND=sentence_transformers
EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_MODEL_PATH=models/weights/your-embedding-model

LLM_ADAPTER=transformers
LLM_MODEL_PATH=models/weights/your-instruct-model
```

Or connect an external local OpenAI-compatible runtime (`Ollama`, `llama.cpp` server, `vLLM`):

```env
LLM_ADAPTER=openai_compatible
LLM_API_BASE_URL=http://localhost:11434/v1
LLM_MODEL_NAME=qwen2.5:1.5b-instruct
```

When no local instruct model weights are configured, set `LLM_ADAPTER=deterministic` to run the zero-hallucination deterministic grounded synthesizer backed strictly by SQLite and FAISS evidence.
