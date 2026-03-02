from __future__ import annotations

import json
from typing import Any

import pika

from app.config import Settings


QUEUE_NAME = "notification_tasks"


def _get_connection(settings: Settings) -> pika.BlockingConnection:
    parameters = pika.URLParameters(str(settings.rabbitmq_url))
    return pika.BlockingConnection(parameters)


def ensure_queue(channel: pika.adapters.blocking_connection.BlockingChannel) -> None:
    channel.queue_declare(queue=QUEUE_NAME, durable=True)


def publish_notification(notification_id: str, settings: Settings) -> None:
    connection = _get_connection(settings)
    try:
        channel = connection.channel()
        ensure_queue(channel)
        body: dict[str, Any] = {"notification_id": notification_id}
        channel.basic_publish(
            exchange="",
            routing_key=QUEUE_NAME,
            body=json.dumps(body).encode("utf-8"),
            properties=pika.BasicProperties(
                delivery_mode=2,  # persistent
            ),
        )
    finally:
        connection.close()

