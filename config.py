from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator


class Settings(BaseModel):
    meme_generator_base_url: str = "http://127.0.0.1:2400"
    memes_disabled_list: list[str] = Field(default_factory=list)
    memes_check_resources_on_startup: bool = False
    memes_prompt_params_error: bool = False
    memes_use_sender_when_no_image: bool = True
    memes_use_default_when_no_text: bool = True
    memes_random_meme_show_info: bool = True
    request_timeout: int = Field(default=300, ge=1, le=600)
    max_parallel_requests: int = Field(default=4, ge=1, le=16)
    list_page_size: int = Field(default=60, ge=1, le=100)

    @field_validator("meme_generator_base_url")
    @classmethod
    def check_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("API 地址应为完整的 HTTP 或 HTTPS 地址")
        if parsed.query or parsed.fragment:
            raise ValueError("API 地址应仅包含协议、主机、端口和可选路径")
        return value
