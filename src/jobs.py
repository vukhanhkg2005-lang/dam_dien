"""Offline Celery job. Only the reviewed public catalog can be published."""
import os
from celery import Celery
from redis.exceptions import RedisError

from .catalog import connect, publish
from .routes import Routes

app = Celery("damdien", broker=os.environ.get("CELERY_BROKER_URL"))
app.conf.update(
    task_default_queue="damdien.catalog",
    accept_content=["json"], task_serializer="json", task_ignore_result=True,
    worker_prefetch_multiplier=1, broker_connection_retry_on_startup=True,
    task_acks_late=True, task_reject_on_worker_lost=True,
    beat_schedule={"catalog": {"task": "catalog.refresh", "schedule": 300,
                              "options": {"expires": 280}}},
)


@app.task(name="catalog.refresh", autoretry_for=(RedisError,), retry_backoff=True, max_retries=3)
def refresh():
    routes = Routes()
    stations = routes.places["stations"]
    if not stations or any(n["charger_kw"] and n["id"] not in stations
                           for r in routes.catalog for n in r["nodes"]):
        raise ValueError("Incomplete station snapshot")
    with connect(os.environ["REDIS_URL"]) as client:
        return publish(routes.places, client, os.environ["CATALOG_KEY"].encode())
