import asyncio
from backend.llm.client import llm_client, OllamaUnavailableError
from backend.llm.tasks import LLMTask

async def main():
    try:
        out = await llm_client.complete(LLMTask.ANSWER_QUESTION, "Say hello and your model name (short)")
        print("LLM response:\n", out)
    except OllamaUnavailableError as e:
        print("Ollama unavailable:", e)

if __name__ == '__main__':
    asyncio.run(main())
