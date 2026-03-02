from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db, init_db
from app.models import Notification
from app.mq import publish_notification
from app.schemas import NotificationAccepted, NotificationCreate, NotificationStatus


app = FastAPI(title="Notification Proxy Service", version="0.1.0")


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.post(
    "/api/v1/notifications",
    response_model=NotificationAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_notification(
    payload: NotificationCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NotificationAccepted:
    # 若提供了 business_id，则按 (business_name, business_id) 进行幂等处理
    if payload.business_id:
        existing = db.scalars(
            select(Notification).where(
                Notification.business_name == payload.business_name,
                Notification.business_id == payload.business_id,
            )
        ).first()
        if existing:
            return NotificationAccepted(notification_id=existing.id, status=existing.status)

    retry_policy = payload.retry_policy.dict() if payload.retry_policy else None
    max_retries = payload.retry_policy.max_retries if payload.retry_policy else settings.max_retries

    notification = Notification(
        business_name=payload.business_name,
        business_id=payload.business_id,
        method=payload.method,
        url=str(payload.url),
        headers=payload.headers,
        body=payload.body,
        body_encoding=payload.body_encoding,
        status="pending",
        retry_policy=retry_policy,
        max_retries=max_retries,
        retry_count=0,
        next_retry_at=datetime.utcnow(),
    )
    db.add(notification)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # 并发场景下，唯一键冲突时再次按 (business_name, business_id) 查询并返回
        if payload.business_id:
            existing = db.scalars(
                select(Notification).where(
                    Notification.business_name == payload.business_name,
                    Notification.business_id == payload.business_id,
                )
            ).first()
            if existing:
                try:
                    publish_notification(existing.id, settings)
                except Exception:
                    raise HTTPException(status_code=500, detail="Failed to enqueue notification")
                return NotificationAccepted(notification_id=existing.id, status=existing.status)
        raise HTTPException(status_code=500, detail="Failed to create notification")

    db.refresh(notification)

    try:
        publish_notification(notification.id, settings)
    except Exception:
        # MQ 写入失败，标记状态为 failed，便于排查
        notification.status = "failed"
        notification.last_error = "Failed to enqueue notification to RabbitMQ"
        db.add(notification)
        db.commit()
        raise HTTPException(status_code=500, detail="Failed to enqueue notification")

    return NotificationAccepted(notification_id=notification.id, status=notification.status)


@app.get(
    "/api/v1/notifications/{notification_id}",
    response_model=NotificationStatus,
)
def get_notification_status(
    notification_id: str,
    db: Session = Depends(get_db),
) -> NotificationStatus:
    notification: Notification | None = db.get(Notification, notification_id)
    if not notification:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")

    return NotificationStatus(
        notification_id=notification.id,
        business_name=notification.business_name,
        business_id=notification.business_id,
        status=notification.status,
        retry_count=notification.retry_count,
        last_http_status=notification.last_http_status,
        last_attempt_at=notification.last_attempt_at.isoformat() if notification.last_attempt_at else None,
        created_at=notification.created_at.isoformat(),
        extra={},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

