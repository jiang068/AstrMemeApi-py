import json
import random
import shlex
from collections import Counter
from pathlib import Path

import httpx
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Image, Plain
from astrbot.api.star import Context, Star
from astrbot.core.utils.astrbot_path import get_astrbot_data_path

from .api import MemeAPI, MemeError, MemeInfo, ParameterError
from .config import Settings
from .manager import MemeManager
from .media import MediaInputs
from .routing import (
    AdminCommandFilter,
    Command,
    MemeCommandFilter,
    Router,
    UserCommandFilter,
    scope_key,
)

HELP = """表情包制作
表情列表 [页码]：查看可用表情
表情详情 <名称>：查看图片、文字和额外参数要求
表情预览 <名称>：查看示例图片
表情搜索 <关键词>：搜索表情
表情标签 <标签>：按标签查询
表情分类 [页码]、标签列表 [页码]：查看分类与标签
<表情关键词> [文字] [图片/@用户]：制作表情
表情 <表情关键词> [文字]：首次使用时也可调用
随机表情 [文字] [图片/@用户]：从参数适用的表情中选择

含空格的单段文字用引号包住，多段文字以空格分开。
支持本条消息图片、引用消息图片和 @用户头像。
命令支持直接发送，也支持 / 前缀。

管理员：初始化表情包、刷新表情包、重载表情包、
启用表情 <名称>、禁用表情 <名称>、
全局启用表情 <名称>、全局禁用表情 <名称>、
表情状态 <名称>、表情包统计。"""


def parse_arguments(text: str) -> tuple[list[str], dict]:
    tokens = shlex.split(text)
    texts = []
    args = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in {"--参数", "--args"}:
            index += 1
            if index == len(tokens):
                raise ParameterError("--参数 后应跟一个用单引号包住的 JSON 对象")
            value = json.loads(tokens[index])
            if not isinstance(value, dict):
                raise ParameterError("额外参数应为 JSON 对象")
            args.update(value)
        else:
            texts.append(token)
        index += 1
    return texts, args


class AstrMemesAPI(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.settings = Settings.model_validate(dict(config))
        self.api = MemeAPI(self.settings)
        directory = Path(get_astrbot_data_path()) / "plugin_data" / "astrbot_plugin_astrmemesapi"
        self.manager = MemeManager(self.api, self.settings, directory)
        self.media = MediaInputs(context)
        self.router = Router(self.manager)

    async def initialize(self):
        try:
            await self.manager.load_local()
            if self.settings.memes_check_resources_on_startup:
                await self.manager.refresh()
        except Exception:
            await self.api.close()
            raise
        MemeCommandFilter.router = self.router

    async def terminate(self):
        if MemeCommandFilter.router is self.router:
            MemeCommandFilter.router = None
        await self.api.close()

    @filter.custom_filter(UserCommandFilter)
    async def user_command(self, event: AstrMessageEvent):
        event.stop_event()
        command = event.get_extra("astrmemes_command")
        try:
            for result in await self.handle_user(event, command):
                yield result
        except Exception as error:
            yield self.error_result(event, error)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.custom_filter(AdminCommandFilter)
    async def admin_command(self, event: AstrMessageEvent):
        event.stop_event()
        command = event.get_extra("astrmemes_command")
        try:
            yield await self.handle_admin(event, command)
        except Exception as error:
            yield self.error_result(event, error)

    def error_result(self, event: AstrMessageEvent, error: Exception):
        logger.exception("[AstrMemesApi] 命令处理失败")
        if isinstance(error, ParameterError) and not self.settings.memes_prompt_params_error:
            message = "表情参数不符，请发送【表情详情 表情名称】查看图片和文字要求。"
        elif isinstance(error, httpx.TimeoutException):
            message = "Meme API 请求超时，请稍后重试。"
        elif isinstance(error, httpx.RequestError):
            message = "Meme API 连接失败，请检查插件配置中的 API 地址和服务运行状态。"
        elif isinstance(error, httpx.HTTPStatusError):
            message = f"Meme API 返回 HTTP {error.response.status_code}：{error.response.text[:500]}"
        else:
            message = str(error)
        return event.plain_result(f"表情操作失败：{message}")

    async def handle_user(self, event: AstrMessageEvent, command: Command) -> list:
        if command.operation == "help":
            return [event.plain_result(HELP)]
        await self.manager.ensure_loaded()
        scope = scope_key(event)
        operation, argument = command.operation, command.argument
        if operation == "status":
            available = len(self.manager.available(scope))
            return [
                event.plain_result(
                    f"AstrMemesApi 已加载 {len(self.manager.memes)} 个表情，当前聊天可用 {available} 个。"
                )
            ]
        if operation == "make":
            key = command.meme_key
            if not key:
                matched = self.manager.match(argument)
                if matched is None:
                    raise MemeError("未找到该表情关键词，请发送【表情列表】查看。")
                key, argument = matched
            meme = self.manager.memes[key]
            if not self.manager.enabled(meme, scope):
                raise MemeError(f"表情【{meme.title}】已在当前聊天中禁用。")
            texts, args = parse_arguments(argument)
            images = await self.media.collect(event)
            return [await self.make(event, meme, images, texts, args)]
        if operation == "random":
            texts, args = parse_arguments(argument)
            images = await self.media.collect(event)
            choices = [
                meme
                for meme in self.manager.available(scope)
                if self.accepts(meme, len(images), texts)
            ]
            if not choices:
                raise MemeError("当前图片和文字数量没有适用的表情，请调整输入后重试。")
            return [await self.make(event, random.choice(choices), images, texts, args, random_info=True)]
        if operation == "list":
            memes = self.manager.available(scope)
            page, pages, selected = self.page(memes, argument)
            image = await self.api.render_list(selected)
            return [
                event.chain_result([
                    Plain(f"可用表情共 {len(memes)} 个，第 {page}/{pages} 页。发送【表情列表 页码】翻页。\n"),
                    Image.fromBytes(image),
                ])
            ]
        if operation in {"info", "preview"}:
            if not argument:
                raise MemeError("请指定表情名称，例如【表情详情 摸摸】。")
            meme = self.manager.find(argument)
            if not self.manager.enabled(meme, scope):
                raise MemeError(f"表情【{meme.title}】已在当前聊天中禁用。")
            if operation == "preview":
                return [event.chain_result([Image.fromBytes(await self.api.preview(meme.key))])]
            return [event.plain_result(self.detail(meme))]
        if operation in {"search", "tag"}:
            if not argument:
                raise MemeError("请在命令后填写关键词或标签。")
            memes = self.manager.search(argument, scope, tag_only=operation == "tag")
            if not memes:
                return [event.plain_result(f"未找到与【{argument}】匹配的可用表情。")]
            selected = memes[:self.settings.list_page_size]
            caption = f"找到 {len(memes)} 个表情：\n"
            caption += "\n".join(f"{meme.title}（{meme.key}）" for meme in selected)
            if len(memes) > len(selected):
                caption += "\n请使用更具体的关键词缩小范围。"
            return [event.plain_result(caption)]
        if operation in {"categories", "tags"}:
            tags = {}
            for meme in self.manager.available(scope):
                for tag in meme.tags or {"未分类"}:
                    tags.setdefault(tag, []).append(meme.title)
            ordered = sorted(tags.items(), key=lambda item: (-len(item[1]), item[0]))
            page, pages, selected = self.page(ordered, argument)
            lines = [f"表情分类与标签，共 {len(ordered)} 类，第 {page}/{pages} 页："]
            for tag, titles in selected:
                line = f"{tag}（{len(titles)} 个）"
                if operation == "categories":
                    line += "：" + "、".join(titles[:3])
                lines.append(line)
            lines.append("发送【表情标签 标签名】查看该标签下的表情。")
            return [event.plain_result("\n".join(lines))]
        raise ValueError(f"未知用户操作：{operation}")

    def effective_texts(self, meme: MemeInfo, texts: list[str]) -> list[str]:
        if not texts and self.settings.memes_use_default_when_no_text:
            return list(meme.params_type.default_texts)
        return texts

    def image_count(self, meme: MemeInfo, count: int) -> int:
        if self.settings.memes_use_sender_when_no_image:
            if (meme.params_type.min_images, count) in {(1, 0), (2, 1)}:
                return count + 1
        return count

    def accepts(self, meme: MemeInfo, image_count: int, texts: list[str]) -> bool:
        params = meme.params_type
        image_count = self.image_count(meme, image_count)
        text_count = len(self.effective_texts(meme, texts))
        return (
            params.min_images <= image_count <= params.max_images
            and params.min_texts <= text_count <= params.max_texts
        )

    async def make(
        self,
        event: AstrMessageEvent,
        meme: MemeInfo,
        images: list[bytes],
        texts: list[str],
        args: dict,
        random_info: bool = False,
    ):
        if not self.accepts(meme, len(images), texts):
            params = meme.params_type
            raise ParameterError(
                f"【{meme.title}】需要 {params.min_images}～{params.max_images} 张图片、"
                f"{params.min_texts}～{params.max_texts} 段文字。"
            )
        if self.image_count(meme, len(images)) > len(images):
            images = [await self.media.avatar(event, event.get_sender_id()), *images]
        texts = self.effective_texts(meme, texts)
        image = await self.api.generate(meme.key, images, texts, args)
        chain = []
        if random_info and self.settings.memes_random_meme_show_info:
            chain.append(Plain(f"随机表情：{meme.title}\n"))
        chain.append(Image.fromBytes(image))
        return event.chain_result(chain)

    def page(self, items: list, argument: str) -> tuple[int, int, list]:
        if not items:
            raise MemeError("当前没有可用条目，请检查表情目录和启用状态。")
        number = int(argument) if argument else 1
        size = self.settings.list_page_size
        pages = (len(items) + size - 1) // size
        if not 1 <= number <= pages:
            raise MemeError(f"页码范围为 1 至 {pages}。")
        return number, pages, items[(number - 1) * size:number * size]

    @staticmethod
    def detail(meme: MemeInfo) -> str:
        params = meme.params_type
        lines = [
            f"名称：{meme.title}",
            f"标识：{meme.key}",
            f"关键词：{'、'.join(meme.keywords)}",
            f"标签：{'、'.join(sorted(meme.tags)) or '未分类'}",
            f"图片：{params.min_images}～{params.max_images} 张",
            f"文字：{params.min_texts}～{params.max_texts} 段",
            f"默认文字：{' / '.join(params.default_texts) or '无'}",
        ]
        if params.args_type:
            schema = params.args_type.get("args_model", {})
            required = schema.get("required", [])
            for name, field in schema.get("properties", {}).items():
                info = field.get("description") or field.get("title") or name
                suffix = "（必填）" if name in required else ""
                if "default" in field:
                    suffix += f"，默认 {json.dumps(field['default'], ensure_ascii=False)}"
                lines.append(f"参数 {name}：{info}{suffix}")
            examples = params.args_type.get("args_examples", [])
            if examples:
                lines.append("参数示例：--参数 '" + json.dumps(examples[0], ensure_ascii=False) + "'")
        lines.append(f"发送【表情预览 {meme.key}】查看示例。")
        return "\n".join(lines)

    async def handle_admin(self, event: AstrMessageEvent, command: Command):
        operation, argument = command.operation, command.argument
        if operation == "refresh":
            await self.manager.refresh()
            return event.plain_result(f"表情目录已刷新，共加载 {len(self.manager.memes)} 个表情。")
        await self.manager.ensure_loaded()
        scope = scope_key(event)
        if operation == "statistics":
            tags = Counter(tag for meme in self.manager.memes.values() for tag in meme.tags)
            enabled = len(self.manager.available(scope))
            lines = [
                f"表情总数：{len(self.manager.memes)}",
                f"当前聊天可用：{enabled}",
                f"当前聊天禁用：{len(self.manager.memes) - enabled}",
                f"标签总数：{len(tags)}",
                "热门标签：" + "、".join(f"{tag}（{count}）" for tag, count in tags.most_common(10)),
            ]
            return event.plain_result("\n".join(lines))
        if not argument:
            raise MemeError("请在管理命令后填写表情名称。")
        meme = self.manager.find(argument)
        if operation == "meme_status":
            rule = self.manager.rules.get(meme.key)
            mode = "白名单" if rule and rule.mode == "white" else "黑名单"
            enabled = "启用" if self.manager.enabled(meme, scope) else "禁用"
            return event.plain_result(f"{meme.title}（{meme.key}）\n当前聊天：{enabled}\n模式：{mode}")
        await self.manager.change_rule(meme.key, operation, scope)
        labels = {
            "enable": "已在当前聊天启用",
            "disable": "已在当前聊天禁用",
            "global_enable": "已设为默认启用的黑名单模式",
            "global_disable": "已设为默认禁用的白名单模式",
        }
        text = f"{meme.title}：{labels[operation]}。"
        if self.manager.globally_disabled(meme):
            text += "该表情仍在插件配置的全局禁用列表中。"
        return event.plain_result(text)
