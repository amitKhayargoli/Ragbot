from ragbot.broker import broker


@broker.task
async def foundation_task() -> str:
    return "ready"
