"""Settings from environment / .env. Model names live only in .env (no defaults in code)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env",), extra="ignore")

    app_env: str = "dev"
    web_origin: str = "http://localhost:3000"
    database_url: str = f"sqlite+aiosqlite:///{REPO_ROOT / 'database' / 'storage' / 'vericlaim.db'}"
    upload_dir: str = str(REPO_ROOT / "database" / "storage" / "uploads")
    data_dir: str = str(REPO_ROOT / "database")
    max_file_mb: int = 10
    max_total_mb: int = 30
    max_files: int = 10
    upload_rate_per_min: int = 10

    llm_mode: Literal["live", "mock"] = "mock"
    llm_concurrency: int = 3
    llm_timeout_s: int = 30
    llm_max_retries: int = 2
    pipeline_concurrency: bool = True  # step 3 work runs during step 2 (SSE order unchanged)
    fraud_tabular_in_score: bool = False  # tabular model in the noisy-OR (docs/DECISIONS.md: off, measured)
    llm_min_interval_s: float = 0.0  # pacing between generation calls (free-tier per-minute quotas); 0 = off
    llm_cache_dir: str = str(REPO_ROOT / "database" / "storage" / "llm-cache")
    gemini_api_key: str = ""
    openai_api_key: str = ""
    vision_model: str = ""
    vision_fallback: str = ""
    doc_model: str = ""
    doc_fallback: str = ""
    text_model: str = ""
    text_fallback: str = ""
    embed_model: str = ""
    judge_model: str = ""  # eval only (eval/judge.py): must be another provider than TEXT_MODEL
    image_fewshot: bool = False  # VehiDE few-shot in the ImageAgent; off until the bench shows it helps
    vision_reasoning: str = ""  # LiteLLM reasoning_effort for vision + doc ("" = provider default)
    text_reasoning: str = ""

    @model_validator(mode="after")
    def _resolve_paths(self) -> "Settings":
        """Relative paths (local dev) resolve from the repo root, whatever the working directory."""

        def fix(p: str) -> str:
            return p if Path(p).is_absolute() else str(REPO_ROOT / p)

        self.upload_dir = fix(self.upload_dir)
        self.data_dir = fix(self.data_dir)
        self.llm_cache_dir = fix(self.llm_cache_dir)
        if self.database_url.startswith("sqlite") and ":///" in self.database_url:
            prefix, path = self.database_url.split(":///", 1)
            if path and path != ":memory:" and not path.startswith("/"):
                self.database_url = f"{prefix}:///{REPO_ROOT / path}"
        return self

    fraud_medium_threshold: float = 0.35
    fraud_high_threshold: float = 0.60
    min_confidence_auto: float = 0.70

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir)

    @property
    def contract_path(self) -> Path:
        return self.data_path / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"


@lru_cache
def get_settings() -> Settings:
    return Settings()
