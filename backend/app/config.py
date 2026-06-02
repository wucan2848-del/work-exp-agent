from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = ""
    # 默认：硅基流动（国内、低价，OpenAI 兼容；对话 + 中文向量同一密钥）
    openai_base_url: str = "https://api.siliconflow.cn/v1"
    openai_chat_model: str = "Qwen/Qwen2.5-72B-Instruct"
    openai_embed_model: str = "BAAI/bge-small-zh-v1.5"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:8000"

    # 环境变量 DATA_DIR，例如 E:/work-exp-agent-data（.env 中配置）
    data_dir: Path = Path(__file__).resolve().parent.parent / "data"

    def api_base(self) -> str:
        return (self.openai_base_url or "https://api.siliconflow.cn/v1").rstrip("/")

    def embeddings_enabled(self) -> bool:
        m = (self.openai_embed_model or "").strip().lower()
        return bool(m) and m not in ("none", "off", "disabled", "skip")

    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
