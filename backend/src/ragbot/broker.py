from taskiq_redis import ListQueueBroker

from ragbot.settings import get_settings

broker = ListQueueBroker(get_settings().redis_queue_url)
