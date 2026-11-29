v1 Эксперимент, будет переписыватся в будущем с 0

📖 **[Как устроен проект: весь пайплайн простыми словами](docs/HOW_IT_WORKS.md)** · [схема](docs/pipeline.svg)

Тестов не будет (они будут, когда я буду переписывать в некст раз)

TODO

1. Реализовать процесс прерывания

- pause (звук = 0, TTS = 1, LLM = 1, queue = 1)
- skip (звук = 0, TTS = 0, LLM = 1, queue = 1)

2. Реализовать функцию play/stop

- stop (звук = 0, TTS = 0, LLM = (0/1), queue = 0)
self.output.abort() 
self.accepting_new = False 
await asyncio.gather(
    self.llm.cancel(),
    self.tts.interrupt(),
    return_exceptions=True,
)
self.tts.clear_queue()

Состояния
  IDLE      — ничего не играет, ждём сообщения
  ACTIVE    — играем / синтезируем
  PAUSED    — volume=0, пайплайн работает
  STOPPING  — идёт graceful shutdown
  STOPPED   — всё погашено, ждём start()

Переходы:
  IDLE    --speak-->     ACTIVE
  ACTIVE  --pause-->     PAUSED
  PAUSED  --resume-->    ACTIVE
  ACTIVE  --skip-->      ACTIVE       (отменили фразу, очередь играет дальше)
  ACTIVE  --stop-->      STOPPING --> STOPPED
  PAUSED  --stop-->      STOPPING --> STOPPED
  STOPPED --start-->     IDLE

  Lock для всего этого 

3. Реализовать name на вход (промпт)

4. Подключить к модельке

5. Мимика рта в зависимости от длинны текста 