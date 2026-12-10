import asyncio
import json
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field, TypeAdapter

from .config import Settings


class MemeError(Exception):
    pass


class ParameterError(MemeError):
    def __init__(self, message: str, *, detail: str = ""):
        super().__init__(message)
        self.detail = detail


class MemeParams(BaseModel):
    min_images: int = Field(ge=0)
    max_images: int = Field(ge=0)
    min_texts: int = Field(ge=0)
    max_texts: int = Field(ge=0)
    default_texts: list[str]
    args_type: dict[str, Any] | None = None


class MemeInfo(BaseModel):
    key: str
    params_type: MemeParams
    keywords: list[str]
    shortcuts: list[dict[str, Any]] = Field(default_factory=list)
    tags: set[str] = Field(default_factory=set)
    date_created: datetime | None = None
    date_modified: datetime | None = None

    @property
    def title(self) -> str:
        return self.keywords[0] if self.keywords else self.key


class MemeAPI:
    def __init__(self, settings: Settings):
        self.client = httpx.AsyncClient(
            base_url=settings.meme_generator_base_url + "/",
            timeout=settings.request_timeout,
            trust_env=False,
        )
        self.semaphore = asyncio.Semaphore(settings.max_parallel_requests)

    async def close(self):
        await self.client.aclose()

    async def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        async with self.semaphore:
            response = await self.client.request(method, path.lstrip("/"), **kwargs)
        if 520 <= response.status_code < 600:
            payload = response.json()
            detail = payload.get("detail", payload)
            message = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
            error_type = ParameterError if 540 <= response.status_code < 560 else MemeError
            raise error_type(message)
        response.raise_for_status()
        return response

    async def catalog(self) -> dict[str, MemeInfo]:
        response = await self.request("GET", "memes/keys")
        keys = TypeAdapter(list[str]).validate_python(response.json())

        async def load(key: str):
            response = await self.request("GET", f"memes/{quote(key, safe='')}/info")
            meme = MemeInfo.model_validate(response.json())
            if meme.key != key:
                raise ValueError(f"API 返回的表情标识与请求不符：{key}")
            return meme

        memes = await asyncio.gather(*(load(key) for key in keys))
        return {meme.key: meme for meme in memes}

    async def render_list(self, memes: list[MemeInfo]) -> bytes:
        response = await self.request(
            "POST",
            "memes/render_list",
            json={
                "meme_list": [{"meme_key": meme.key} for meme in memes],
                "text_template": "{keywords}",
                "add_category_icon": True,
            },
        )
        return self.image_content(response)

    async def preview(self, key: str) -> bytes:
        response = await self.request("GET", f"memes/{quote(key, safe='')}/preview")
        return self.image_content(response)

    async def generate(
        self, key: str, images: list[bytes], texts: list[str], args: dict[str, Any]
    ) -> bytes:
        # 即使只有文字也使用 multipart；空 texts 显式覆盖 API 的默认文字。
        files = [("texts", (None, text)) for text in texts or [""]]
        files.append(("args", (None, json.dumps(args, ensure_ascii=False))))
        files.extend(
            ("images", (f"image_{index}.bin", image, "application/octet-stream"))
            for index, image in enumerate(images)
        )
        response = await self.request("POST", f"memes/{quote(key, safe='')}/", files=files)
        return self.image_content(response)

    @staticmethod
    def image_content(response: httpx.Response) -> bytes:
        if not response.content:
            raise MemeError("API 返回了空图片")
        content_type = response.headers.get("content-type", "").split(";", 1)[0]
        if content_type in {"application/json", "text/html"}:
            raise MemeError(f"API 返回了 {content_type}，请检查服务地址")
        return response.content
