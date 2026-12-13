import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
for blank in [
    name
    for name in (
        "ANTHROPIC_API_KEY",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "TAVILY_API_KEY",
        "NEBIUS_API_KEY",
        "NEBIUS_BASE_URL",
        "NEBIUS_VISION_MODEL",
    )
    if os.environ.get(name) == ""
]:
    del os.environ[blank]


@dataclass(frozen=True)
class Settings:
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "")
    nebius_api_key: str = os.getenv("NEBIUS_API_KEY", "")
    nebius_base_url: str = os.getenv("NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1")
    nebius_vision_model: str = os.getenv("NEBIUS_VISION_MODEL", "nvidia/Nemotron-3.5-Super-VL")
    nebius_concurrency: int = 6
    nebius_timeout: int = 30
    frontend_origin: str = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    app_name: str = "Vetted"
    model: str = os.getenv("MODEL", "claude-opus-5-5")
    data_dir: Path = BASE_DIR / "data"
    prompts_dir: Path = BASE_DIR / "prompts"
    user_agent: str = "TasteAgent/1.0 (vendor due diligence; polite, cached, low volume)"
    vendor_request_cap: int = 40
    vendor_min_interval: float = 1.0
    link_check_cap: int = 30
    page_height_cap: int = 12000
    tavily_credit_cap: int = 150
    tavily_concurrency: int = 8
    case_time_limit: int = int(os.getenv("CASE_TIME_LIMIT", "540"))
    verdict_reserve: int = 180
    model_call_timeout: int = 240
    model_concurrency: int = 5
    investigator_max_calls: int = 10
    archive_top_reasons: int = 3
    effort: dict[str, str] = field(
        default_factory=lambda: {
            "read": "low",
            "look": "medium",
            "ground": "low",
            "verify": "medium",
            "stack": "medium",
            "investigate": "medium",
            "argue": "medium",
            "judge": "high",
            "revote": "high",
            "audit": "medium",
        }
    )
    labels: dict[str, str] = field(
        default_factory=lambda: {
            "SOLID": os.getenv("LABEL_SOLID", "SOLID"),
            "CAUTION": os.getenv("LABEL_CAUTION", "CAUTION"),
            "HOLLOW": os.getenv("LABEL_HOLLOW", "HOLLOW"),
        }
    )
    colors: dict[str, str] = field(default_factory=lambda: {"SOLID": "Green", "CAUTION": "Yellow", "HOLLOW": "Red"})

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"


settings = Settings()
