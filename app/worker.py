from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import pika
import requests
from pika.adapters.blocking_connection import BlockingChannel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import SessionLocal, init_db
from app.models import Notification
from app.mq import QUEUE_NAME, ensure_queue, publish_notification


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("worker")


settings = get_settings()


def get_db_session() -> Session:
    return SessionLocal()


def compute_next_retry_at(
    retry_count: int,
    base_seconds: int,
    max_backoff_seconds: int = 3600,
) -> datetime:
    delay = min(base_seconds * (2**retry_count), max_backoff_seconds)
    return datetime.now(timezone.utc) + timedelta(seconds=delay)


def process_notification(notification_id: str, db: Session, settings: Settings) -> None:
    # 多实例下加锁：仅当 status='pending' 时原子更新为 delivering，保证同一通知只被一个 worker 处理
    now = datetime.now(timezone.utc)
    stmt = (
        update(Notification)
        .where(
            Notification.id == notification_id,
            Notification.status == "pending",
        )
        .values(status="delivering", last_attempt_at=now)
    )
    result = db.execute(stmt)
    db.commit()
    if result.rowcount == 0:
        # 已被其他 worker 处理或状态已非 pending，跳过
        logger.info("Notification %s not pending or already claimed, skip", notification_id)
        return

    stmt = select(Notification).where(Notification.id == notification_id)
    notification: Notification | None = db.scalars(stmt).first()
    if not notification:
        logger.warning("Notification %s not found", notification_id)
        return

    headers = notification.headers or {}
    body_bytes: bytes | None
    if notification.body is None:
        body_bytes = None
    elif notification.body_encoding == "base64":
        import base64

        body_bytes = base64.b64decode(notification.body)
    else:
        body_bytes = notification.body.encode("utf-8")

    try:
        response = requests.request(
            method=notification.method,
            url=notification.url,
            headers=headers,
            data=body_bytes,
            timeout=settings.request_timeout_seconds,
        )
        notification.last_http_status = response.status_code
        if 200 <= response.status_code < 300:
            notification.status = "success"
            db.add(notification)
            db.commit()
            logger.info("Notification %s delivered successfully", notification_id)
            return

        # 非 2xx，区分是否可重试
        is_retriable = 500 <= response.status_code < 600
        error_message = f"HTTP status {response.status_code}"
    except requests.RequestException as exc:
        notification.last_error = str(exc)
        notification.last_http_status = None
        is_retriable = True
        error_message = str(exc)

    # 失败且可重试
    notification.retry_count += 1
    max_retries = notification.max_retries or settings.max_retries
    if is_retriable and notification.retry_count <= max_retries:
        base_seconds = settings.backoff_base_seconds
        notification.next_retry_at = compute_next_retry_at(
            retry_count=notification.retry_count,
            base_seconds=base_seconds,
        )
        notification.status = "pending"
        notification.last_error = error_message
        db.add(notification)
        db.commit()
        logger.warning(
            "Notification %s failed (retriable). Will retry %s/%s at %s",
            notification_id,
            notification.retry_count,
            max_retries,
            notification.next_retry_at,
        )
    else:
        notification.status = "failed"
        notification.last_error = error_message
        db.add(notification)
        db.commit()
        logger.error("Notification %s permanently failed: %s", notification_id, error_message)


def run_retry_scheduler() -> None:
    """定时扫描 DB 中待重试的 notification（status=pending 且 next_retry_at <= now），重新入队以便再次投递。"""
    batch_size = 100
    while True:
        try:
            time.sleep(settings.retry_scheduler_interval_seconds)
            now = datetime.now(timezone.utc)
            db = get_db_session()
            try:
                stmt = (
                    select(Notification)
                    .where(
                        Notification.status == "pending",
                        Notification.next_retry_at <= now,
                    )
                    .limit(batch_size)
                )
                due = list(db.scalars(stmt).all())
                for notification in due:
                    # 临时把 next_retry_at 推后，避免其他 worker 实例重复入队
                    claim_until = now + timedelta(seconds=settings.retry_claim_seconds)
                    db.execute(
                        update(Notification)
                        .where(Notification.id == notification.id)
                        .values(next_retry_at=claim_until)
                    )
                db.commit()
                for notification in due:
                    try:
                        publish_notification(notification.id, settings)
                        logger.info("Re-queued notification %s for retry", notification.id)
                    except Exception as e:  # noqa: BLE001
                        logger.warning("Failed to re-queue notification %s: %s", notification.id, e)
            finally:
                db.close()
        except Exception as e:  # noqa: BLE001
            logger.exception("Retry scheduler error: %s", e)


def on_message(
    channel: BlockingChannel,
    method: pika.spec.Basic.Deliver,
    properties: pika.BasicProperties,
    body: bytes,
) -> None:
    db = get_db_session()
    try:
        payload: dict[str, Any] = json.loads(body.decode("utf-8"))
        notification_id = payload.get("notification_id")
        if not notification_id:
            logger.error("Received message without notification_id: %s", payload)
            channel.basic_ack(delivery_tag=method.delivery_tag)
            return

        logger.info("Processing notification %s", notification_id)
        process_notification(notification_id, db, settings)
        channel.basic_ack(delivery_tag=method.delivery_tag)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error processing message: %s", exc)
        time.sleep(1)
        channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
    finally:
        db.close()


def main() -> None:
    init_db()
    # 启动重试调度线程：定期将 status=pending 且 next_retry_at 已到的记录重新入队
    scheduler = threading.Thread(target=run_retry_scheduler, daemon=True)
    scheduler.start()
    logger.info("Retry scheduler started (interval=%ss)", settings.retry_scheduler_interval_seconds)

    parameters = pika.URLParameters(str(settings.rabbitmq_url))
    connection = pika.BlockingConnection(parameters)
    channel = connection.channel()
    ensure_queue(channel)
    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue=QUEUE_NAME, on_message_callback=on_message)
    logger.info("Worker started, waiting for messages...")
    try:
        channel.start_consuming()
    except KeyboardInterrupt:
        logger.info("Worker stopping...")
    finally:
        if connection.is_open:
            connection.close()


if __name__ == "__main__":
    main()

