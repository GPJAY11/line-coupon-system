import os
from dataclasses import dataclass

@dataclass
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./line_coupon.db")
    line_channel_secret: str = os.getenv("LINE_CHANNEL_SECRET", "")
    line_access_token: str = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")
    line_coupon_id: str = os.getenv("LINE_COUPON_ID", "")
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
    session_secret: str = os.getenv("SESSION_SECRET", "dev-only-change-me")
    admin_username: str = os.getenv("ADMIN_USERNAME", "owner")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "")
    ai_api_key: str = os.getenv("AI_API_KEY", "")
    ai_base_url: str = os.getenv("AI_BASE_URL", "")
    ai_model: str = os.getenv("AI_MODEL", "")

    def normalized_db_url(self):
        u = self.database_url
        if u.startswith("postgres://"):
            u = "postgresql+psycopg://" + u[len("postgres://"):]
        elif u.startswith("postgresql://"):
            u = "postgresql+psycopg://" + u[len("postgresql://"):]
        return u

settings = Settings()
