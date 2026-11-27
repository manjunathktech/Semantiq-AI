from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    DATABASE_URL: str = "sqlite:///./docuchat.db"
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/auth/google/callback"
    GROQ_API_KEY: str = ""
    PINECONE_API_KEY: str = ""
    PINECONE_INDEX_NAME: str = "rag-index"
    LLAMA_PARSE_API_KEY: str = ""
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    MODEL: str = "openai/gpt-oss-20b"
    JWT_SECRET: str
    FRONTEND_URL: str = "http://localhost:5173"
    COOKIE_SECURE: bool = False
    MAX_FILE_MB: int = 25

    # --- sign-in notification email ---
EMAIL_PROVIDER: str = "smtp"
EMAIL_FROM: str = ""
EMAIL_API_KEY: str = ""
SMTP_HOST: str = "smtp.gmail.com"
SMTP_PORT: int = 587
SMTP_USERNAME: str = ""

settings = Settings()