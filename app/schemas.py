from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, HttpUrl, validator


class RetryPolicy(BaseModel):
    max_retries: int = Field(default=3, ge=0, le=10)
    backoff_base_seconds: int = Field(default=60, ge=1, le=3600)


class NotificationCreate(BaseModel):
    business_name: str = Field(..., max_length=64)
    business_id: Optional[str] = Field(default=None, max_length=64)
    method: str = Field(..., description="HTTP method, e.g. POST/GET")
    url: HttpUrl
    headers: Optional[Dict[str, str]] = None
    body: Optional[str] = None
    body_encoding: Optional[str] = Field(
        default=None,
        description="If 'base64', body will be decoded as base64 before sending",
    )
    retry_policy: Optional[RetryPolicy] = None

    @validator("method")
    def validate_method(cls, v: str) -> str:
        allowed = {"GET", "POST", "PUT", "PATCH", "DELETE"}
        upper = v.upper()
        if upper not in allowed:
            raise ValueError(f"method must be one of {allowed}")
        return upper


class NotificationAccepted(BaseModel):
    notification_id: str
    status: str


class NotificationStatus(BaseModel):
    notification_id: str
    business_name: str
    business_id: Optional[str]
    status: str
    retry_count: int
    last_http_status: Optional[int]
    last_attempt_at: Optional[str]
    created_at: str
    extra: Dict[str, Any] = {}

