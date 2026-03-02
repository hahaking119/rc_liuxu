from pydantic import BaseSettings, AnyUrl


class Settings(BaseSettings):
    db_url: str = "mysql+pymysql://appuser:apppassword@db:3306/notifications"
    rabbitmq_url: AnyUrl = "amqp://guest:guest@rabbitmq:5672//"

    max_retries: int = 3
    backoff_base_seconds: int = 60
    request_timeout_seconds: int = 30
    # 重试调度：轮询间隔(秒)；将待重试任务重新入队后临时把 next_retry_at 推后，避免多实例重复入队
    retry_scheduler_interval_seconds: int = 30
    retry_claim_seconds: int = 60

    class Config:
        env_prefix = "APP_"
        env_file = ".env"


def get_settings() -> Settings:
    return Settings()

