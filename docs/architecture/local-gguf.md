# Локальная генерация и GGUF

## Рекомендуемый старт для компьютера с 16 GB RAM

Для обычного RAG можно начать с `qwen2.5:3b` в Ollama. Тег Ollama публикует Q4_K_M артефакт около 1.9 GB; семейство поддерживает русский язык и tools. Размер файла модели не равен полной потребности в оперативной памяти: runtime, контекст, KV cache, backend и браузер требуют дополнительную RAM. Начните с короткого контекста и проверьте фактический расход памяти на целевом компьютере.

Официальная карточка: `https://ollama.com/library/qwen2.5:3b`.

```bash
ollama pull qwen2.5:3b
ollama serve
```

В `.env`:

```dotenv
LLM_PROVIDER=ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:3b
LLM_API_KEY=
AGENTIC_ENABLED=true
AGENT_MAX_TOOL_CALLS=3
AGENT_MAX_CONTEXT_CHUNKS=8
MAX_CONTEXT_CHARS=12000
```

Пользователь управляет генерацией переключателем в чате. Когда выключено, backend не вызывает LLM и работает как BM25 retrieval-only.

## Другие локальные модели

Для GGUF можно запустить llama.cpp server или KoboldCpp с OpenAI-compatible `/v1` endpoint. Проект не загружает GGUF самостоятельно: inference server управляет памятью и model lifecycle. Следуйте `scripts/run-gguf-server.ps1` и подставляйте URL/alias в `.env`. Для старых roleplay моделей Agentic RAG следует выключить, пока tool calling явно не проверен.

## Ресурсные настройки

- Ограничивайте размер RAG-контекста (`MAX_CONTEXT_CHARS`).
- Начинайте с 3B Q4; 7B и больше используйте только после измерения RAM/latency.
- Закройте другие memory-heavy процессы при inference на CPU.
- Не считать размер скачанного gguf полной потребностью RAM.
- LLM можно полностью отключить через `LLM_PROVIDER=none` или UI switch.
