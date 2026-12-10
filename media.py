import base64
from collections.abc import Mapping
from urllib.parse import quote

from astrbot.api.event import AstrMessageEvent
from astrbot.api.message_components import Image, Reply
from astrbot.api.star import Context

from .api import MemeError
from .routing import mentioned_users


def field(value, name: str, default=""):
    return value.get(name, default) if isinstance(value, Mapping) else getattr(value, name, default)


class MediaInputs:
    def __init__(self, context: Context):
        self.context = context

    async def image_bytes(self, image: Image) -> bytes:
        # 图片 URL、本地文件、base64 的读取与下载统一交给 AstrBot。
        data = base64.b64decode(await image.convert_to_base64(), validate=True)
        if not data:
            raise MemeError("提供的图片内容为空")
        return data

    async def avatar(self, event: AstrMessageEvent, user_id: str) -> bytes:
        avatar_url = ""
        is_sender = user_id == event.get_sender_id()
        if is_sender:
            avatar_url = event.get_extra("sender_avatar") or ""
        get_user_info = getattr(event, "get_user_info", None)
        if not avatar_url and callable(get_user_info):
            profile = await get_user_info(user_id)
            avatar_url = field(profile, "avatar") or field(profile, "avatar_url")
        platform_name = event.get_platform_name()
        if not avatar_url and platform_name in {"qq_official", "qq_official_webhook"}:
            if is_sender:
                source = event.message_obj.raw_message
                avatar_url = field(field(source, "author", None), "avatar")
                if not avatar_url:
                    raw_data = field(source, "raw_data", {})
                    avatar_url = field(field(raw_data, "author", None), "avatar")
            if not avatar_url:
                platform = self.context.get_platform_inst(event.get_platform_id())
                appid = getattr(platform, "appid", "")
                if not appid:
                    raise MemeError("QQ 官方平台缺少 AppID，请检查平台配置")
                avatar_url = f"https://q.qlogo.cn/qqapp/{quote(str(appid), safe='')}/{quote(user_id, safe='')}/640"
        if not avatar_url and platform_name == "aiocqhttp" and user_id.isdecimal():
            avatar_url = f"https://q1.qlogo.cn/g?b=qq&nk={user_id}&s=640"
        if not avatar_url:
            raise MemeError("当前平台未提供该用户的头像，请在命令中附带图片")
        return await self.image_bytes(Image.fromURL(avatar_url))

    async def collect(self, event: AstrMessageEvent) -> list[bytes]:
        components = event.get_messages()
        images = [component for component in components if isinstance(component, Image)]
        if not images:
            images = [
                image
                for component in components
                if isinstance(component, Reply)
                for image in component.chain or []
                if isinstance(image, Image)
            ]
        data = [await self.image_bytes(image) for image in images]
        for user_id in mentioned_users(event):
            data.append(await self.avatar(event, user_id))
        return data
