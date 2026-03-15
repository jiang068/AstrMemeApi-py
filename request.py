from datetime import datetime
from typing import Any, Literal, Optional, Union, cast, overload, List, Dict, Set

import httpx
import json
from pydantic import BaseModel
from gsuid_core.logger import logger

from .config import config
from .exception import (
    ArgMismatch,
    ArgModelMismatch,
    ArgParserMismatch,
    ImageNumberMismatch,
    MemeFeedback,
    MemeGeneratorException,
    NoSuchMeme,
    OpenImageFailed,
    ParamsMismatch,
    TextNumberMismatch,
    TextOrNameNotEnough,
    TextOverLength,
)


class MemeKeyWithProperties(BaseModel):
    meme_key: str
    disabled: bool = False
    labels: List[Literal["new", "hot"]] = []


class CommandShortcut(BaseModel):
    key: str
    args: Optional[List[str]] = None
    humanized: Optional[str] = None


class MemeArgsType(BaseModel):
    args_model: Dict[str, Any]
    args_examples: List[Dict[str, Any]]
    parser_options: List[Any]


class MemeParamsType(BaseModel):
    min_images: int
    max_images: int
    min_texts: int
    max_texts: int
    default_texts: List[str]
    args_type: Optional[MemeArgsType] = None


class MemeInfo(BaseModel):
    key: str
    params_type: MemeParamsType
    keywords: List[str]
    shortcuts: List[CommandShortcut]
    tags: Set[str]
    date_created: datetime
    date_modified: datetime
    
    # 添加一些便利属性用于兼容
    @property
    def title(self) -> str:
        """获取表情包标题（使用第一个关键词）"""
        return self.keywords[0] if self.keywords else self.key
    
    @property
    def description(self) -> str:
        """获取表情包描述"""
        return f"图片数量: {self.params_type.min_images}-{self.params_type.max_images}, 文字数量: {self.params_type.min_texts}-{self.params_type.max_texts}"
    
    @property
    def category(self) -> str:
        """获取分类"""
        return list(self.tags)[0] if self.tags else "默认"



@overload
async def send_request(
    router: str,
    request_type: Literal["POST", "GET"],
    response_type: Literal["JSON"],
    **kwargs,
) -> Union[Dict[str, Any], List[Any]]: ...


@overload
async def send_request(
    router: str,
    request_type: Literal["POST", "GET"],
    response_type: Literal["BYTES"],
    **kwargs,
) -> bytes: ...


@overload
async def send_request(
    router: str,
    request_type: Literal["POST", "GET"],
    response_type: Literal["TEXT"],
    **kwargs,
) -> str: ...


async def send_request(
    router: str,
    request_type: Literal["POST", "GET"],
    response_type: Literal["JSON", "BYTES", "TEXT"],
    **kwargs,
):
    """发送请求到 meme 生成器 API"""
    base_url = config.meme_generator_base_url
    async with httpx.AsyncClient(timeout=300) as client:
        try:
            request_method = client.post if request_type == "POST" else client.get
            resp = await request_method(base_url + router, **kwargs)
            status_code = resp.status_code
            
            if status_code == 200:
                if response_type == "JSON":
                    return resp.json()
                elif response_type == "BYTES":
                    return resp.content
                else:
                    return resp.text
            elif 520 <= status_code < 600:
                message = resp.json()["detail"]
                if 560 <= status_code < 570:
                    raise MemeFeedback(message)
                elif status_code == 551:
                    raise ArgParserMismatch(message)
                elif status_code == 552:
                    raise ArgModelMismatch(message)
                elif 550 <= status_code < 560:
                    raise ArgMismatch(message)
                elif status_code == 541:
                    raise ImageNumberMismatch(message)
                elif status_code == 542:
                    raise TextNumberMismatch(message)
                elif status_code == 543:
                    raise TextOrNameNotEnough(message)
                elif 540 <= status_code < 550:
                    raise ParamsMismatch(message)
                elif status_code == 531:
                    raise NoSuchMeme(message)
                elif status_code == 532:
                    raise TextOverLength(message)
                elif status_code == 533:
                    raise OpenImageFailed(message)
                else:
                    raise MemeGeneratorException(message)
            else:
                resp.raise_for_status()
        except httpx.ConnectError:
            raise MemeGeneratorException("无法连接到 meme 生成器 API")
        except httpx.TimeoutException:
            raise MemeGeneratorException("请求超时")


async def get_meme_keys() -> List[str]:
    """获取所有表情包键名"""
    return cast(List[str], await send_request("/memes/keys", "GET", "JSON"))


async def get_meme_info(meme_key: str) -> MemeInfo:
    """获取表情包信息"""
    data = await send_request(f"/memes/{meme_key}/info", "GET", "JSON")
    return MemeInfo(**data)


async def get_memes_info() -> List[MemeInfo]:
    """获取所有表情包信息"""
    data = await send_request("/memes/", "GET", "JSON")
    return [MemeInfo(**item) for item in data]


async def generate_meme(
    meme_key: str,
    images: List[bytes] = [],
    texts: List[str] = [],
    args: Dict[str, Any] = {},
) -> bytes:
    """生成表情包"""
    files = [("images", image) for image in images]
    data = {"texts": texts, "args": json.dumps(args)}
    
    return await send_request(
        f"/memes/{meme_key}/",
        "POST",
        "BYTES",
        files=files,
        data=data,
    )


async def render_meme_list(
    memes: List[MemeKeyWithProperties],
    **kwargs
) -> bytes:
    """渲染表情包列表图片"""
    data = {"meme_list": [meme.model_dump() for meme in memes]}
    data.update(kwargs)
    
    return await send_request("/memes/render_list", "POST", "BYTES", json=data)


async def get_meme_preview(meme_key: str) -> bytes:
    """获取表情包预览图片"""
    return await send_request(f"/memes/{meme_key}/preview", "GET", "BYTES")