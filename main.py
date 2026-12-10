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
from astrbot.core.star.star import star_map
from astrbot.core.star.star_handler import star_handlers_registry
from astrbot.core.utils.astrbot_path import get_astrbot_data_path

from .api import MemeAPI, MemeError, MemeInfo, ParameterError
from .config import Settings
from .manager import MemeManager
from .media import MediaInputs
from .routing import (
    ADMIN_COMMANDS,
    MAKE_PREFIXES,
    RESERVED_NAMES,
    USER_COMMANDS,
    Command,
    command_argument,
    command_pattern,
    message_text,
    scope_key,
)

HELP = """表情包制作
表情列表：一张图查看全部可用表情
表情详情 <名称>：查看图片、文字和额外参数要求
表情预览 <名称>：查看示例图片
表情搜索 <关键词>：搜索表情
表情标签 <标签>：按标签查询
表情分类、标签列表：查看分类与标签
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
        self.dynamic_handlers = []

    async def initialize(self):
        try:
            await self.manager.load_local()
            if self.settings.memes_check_resources_on_startup:
                await self.manager.refresh()
            self.manager.on_catalog_changed = self.register_meme_commands
            self.register_meme_commands()
        except Exception:
            self.manager.on_catalog_changed = None
            self.remove_meme_commands()
            await self.api.close()
            raise

    async def terminate(self):
        self.manager.on_catalog_changed = None
        self.remove_meme_commands()
        await self.api.close()

    def remove_meme_commands(self):
        removed = {handler.handler_full_name for handler in self.dynamic_handlers}
        for handler in self.dynamic_handlers:
            star_handlers_registry.remove(handler)
        self.dynamic_handlers.clear()
        metadata = star_map.get(__name__)
        if metadata is not None:
            metadata.star_handler_full_names = [
                name for name in metadata.star_handler_full_names if name not in removed
            ]

    def register_meme_commands(self):
        names_by_key = {}
        reserved = {value.casefold() for value in (*RESERVED_NAMES, *MAKE_PREFIXES)}
        for name, key in self.manager.names.items():
            if name not in reserved:
                names_by_key.setdefault(key, []).append(name)
        self.remove_meme_commands()
        for index, (key, names) in enumerate(sorted(names_by_key.items())):
            handler = self.meme_handler(key)
            handler.__name__ = f"make_catalog_meme_{index}"
            handler.__module__ = __name__
            pattern = command_pattern(names, excluded=(*RESERVED_NAMES, *MAKE_PREFIXES))
            filter.regex(pattern, desc=f"制作表情：{self.manager.memes[key].title}")(handler)
            metadata = star_handlers_registry.get_handler_by_full_name(
                f"{__name__}_{handler.__name__}"
            )
            if metadata is None:
                raise RuntimeError(f"表情命令注册失败：{key}")
            self.dynamic_handlers.append(metadata)
        plugin = star_map.get(__name__)
        if plugin is not None:
            plugin.star_handler_full_names.extend(
                handler.handler_full_name for handler in self.dynamic_handlers
            )
        logger.info(f"[AstrMemesApi] 已注册 {len(self.dynamic_handlers)} 个表情制作命令")

    def meme_handler(self, key: str):
        async def handle(event: AstrMessageEvent):
            matched = self.manager.match(message_text(event))
            # 有空格的长关键词可能同时匹配短关键词，仅处理最长的匹配项。
            if matched is None or matched[0] != key:
                return
            await self.run_user(event, Command("make", matched[1], key))

        return handle

    async def run_user(self, event: AstrMessageEvent, command: Command):
        logger.info(
            f"[AstrMemesApi] 命中用户命令：{command.operation}，表情：{command.meme_key or '未指定'}"
        )
        try:
            results = await self.handle_user(event, command)
        except Exception as error:
            results = [self.error_result(event, error)]
        await self.send_results(event, results)

    async def run_admin(self, event: AstrMessageEvent, command: Command):
        logger.info(f"[AstrMemesApi] 命中管理员命令：{command.operation}")
        try:
            results = [await self.handle_admin(event, command)]
        except Exception as error:
            results = [self.error_result(event, error)]
        await self.send_results(event, results)

    @staticmethod
    async def send_results(event: AstrMessageEvent, results: list):
        try:
            # 直接交给适配器发送，发送结束后再终止事件传播。
            for result in results:
                await event.send(result)
        finally:
            event.stop_event()

    async def dispatch_user(self, event: AstrMessageEvent, operation: str):
        argument = command_argument(event, USER_COMMANDS[operation])
        await self.run_user(event, Command(operation, argument))

    async def dispatch_admin(self, event: AstrMessageEvent, operation: str):
        argument = command_argument(event, ADMIN_COMMANDS[operation])
        await self.run_admin(event, Command(operation, argument))

    @filter.regex(command_pattern(USER_COMMANDS["help"]))
    async def meme_help(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "help")

    @filter.regex(command_pattern(USER_COMMANDS["list"]))
    async def meme_list(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "list")

    @filter.regex(command_pattern(USER_COMMANDS["info"]))
    async def meme_info(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "info")

    @filter.regex(command_pattern(USER_COMMANDS["preview"]))
    async def meme_preview(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "preview")

    @filter.regex(command_pattern(USER_COMMANDS["categories"]))
    async def meme_categories(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "categories")

    @filter.regex(command_pattern(USER_COMMANDS["search"]))
    async def meme_search(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "search")

    @filter.regex(command_pattern(USER_COMMANDS["tag"]))
    async def meme_tag(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "tag")

    @filter.regex(command_pattern(USER_COMMANDS["tags"]))
    async def meme_tags(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "tags")

    @filter.regex(command_pattern(USER_COMMANDS["random"]))
    async def meme_random(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "random")

    @filter.regex(command_pattern(USER_COMMANDS["status"]))
    async def plugin_status(self, event: AstrMessageEvent):
        await self.dispatch_user(event, "status")

    @filter.regex(command_pattern(MAKE_PREFIXES, excluded=RESERVED_NAMES))
    async def make_named_meme(self, event: AstrMessageEvent):
        argument = command_argument(event, MAKE_PREFIXES)
        operation = "make" if argument else "help"
        await self.run_user(event, Command(operation, argument))

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.regex(command_pattern(ADMIN_COMMANDS["refresh"]))
    async def refresh_memes(self, event: AstrMessageEvent):
        await self.dispatch_admin(event, "refresh")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.regex(command_pattern(ADMIN_COMMANDS["enable"]))
    async def enable_meme(self, event: AstrMessageEvent):
        await self.dispatch_admin(event, "enable")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.regex(command_pattern(ADMIN_COMMANDS["disable"]))
    async def disable_meme(self, event: AstrMessageEvent):
        await self.dispatch_admin(event, "disable")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.regex(command_pattern(ADMIN_COMMANDS["global_enable"]))
    async def global_enable_meme(self, event: AstrMessageEvent):
        await self.dispatch_admin(event, "global_enable")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.regex(command_pattern(ADMIN_COMMANDS["global_disable"]))
    async def global_disable_meme(self, event: AstrMessageEvent):
        await self.dispatch_admin(event, "global_disable")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.regex(command_pattern(ADMIN_COMMANDS["meme_status"]))
    async def meme_status(self, event: AstrMessageEvent):
        await self.dispatch_admin(event, "meme_status")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.regex(command_pattern(ADMIN_COMMANDS["statistics"]))
    async def meme_statistics(self, event: AstrMessageEvent):
        await self.dispatch_admin(event, "statistics")

    def error_result(self, event: AstrMessageEvent, error: Exception):
        if isinstance(error, ParameterError):
            logger.warning(f"[AstrMemesApi] 参数不符合要求：{error.detail or error}")
            message = f"⚠️ {error}"
            if self.settings.memes_prompt_params_error and error.detail:
                message += f"\n\n详细原因：{error.detail}"
            return event.plain_result(message)
        logger.exception("[AstrMemesApi] 命令处理失败")
        if isinstance(error, httpx.TimeoutException):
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
            logger.info(f"[AstrMemesApi] 读取表情素材：{meme.key}")
            images = await self.media.collect(event)
            return [await self.make(event, meme, images, texts, args)]
        if operation == "random":
            texts, args = parse_arguments(argument)
            logger.info("[AstrMemesApi] 读取随机表情素材")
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
            if not memes:
                raise MemeError("当前没有可用表情，请检查表情目录和启用状态。")
            image = await self.api.render_list(memes)
            return [
                event.chain_result([
                    Plain(f"可用表情共 {len(memes)} 个。\n"),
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
            caption = f"找到 {len(memes)} 个表情：\n"
            caption += "\n".join(f"{meme.title}（{meme.key}）" for meme in memes)
            return [event.plain_result(caption)]
        if operation in {"categories", "tags"}:
            tags = {}
            for meme in self.manager.available(scope):
                for tag in meme.tags or {"未分类"}:
                    tags.setdefault(tag, []).append(meme.title)
            ordered = sorted(tags.items(), key=lambda item: (-len(item[1]), item[0]))
            if not ordered:
                raise MemeError("当前没有可用分类与标签，请检查表情目录和启用状态。")
            lines = [f"表情分类与标签，共 {len(ordered)} 类："]
            for tag, titles in ordered:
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

    @staticmethod
    def count_requirement(minimum: int, maximum: int, unit: str) -> str:
        if maximum == 0:
            return "无需提供"
        if minimum == maximum:
            return f"需要 {minimum} {unit}"
        if minimum == 0:
            return f"可选，最多 {maximum} {unit}"
        return f"需要 {minimum}～{maximum} {unit}"

    def parameter_hint(self, meme: MemeInfo, image_count: int, texts: list[str]) -> str:
        params = meme.params_type
        effective_images = self.image_count(meme, image_count)
        effective_texts = self.effective_texts(meme, texts)
        text_count = len(effective_texts)
        images_ok = params.min_images <= effective_images <= params.max_images
        texts_ok = params.min_texts <= text_count <= params.max_texts
        image_status = f"当前 {image_count} 张"
        if effective_images > image_count:
            image_status += f"，将自动补充本人头像，合计 {effective_images} 张"
        text_status = f"当前 {text_count} 段"
        if not texts and effective_texts:
            text_status += "（使用默认文字）"
        lines = [
            f"【{meme.title}】参数不符合要求",
            f"{'✅' if images_ok else '❌'} 图片："
            f"{self.count_requirement(params.min_images, params.max_images, '张')}；{image_status}。",
            f"{'✅' if texts_ok else '❌'} 文字："
            f"{self.count_requirement(params.min_texts, params.max_texts, '段')}；{text_status}。",
        ]
        if not images_ok:
            if params.max_images == 0:
                lines.append("请移除附带的图片和作为图片输入的 @用户。")
            elif effective_images < params.min_images:
                if params.min_images == 2 and image_count == 0 and self.settings.memes_use_sender_when_no_image:
                    lines.append("请附带一张图片或 @一位用户，另一张会自动使用你的头像。")
                else:
                    lines.append(f"请再补充 {params.min_images - effective_images} 张图片，可发送图片或 @用户。")
            else:
                lines.append(f"请减少 {effective_images - params.max_images} 张图片或对应的 @用户。")
        if not texts_ok:
            if params.max_texts == 0:
                lines.append("请移除命令后的文字。")
            elif text_count < params.min_texts:
                lines.append(f"请再补充 {params.min_texts - text_count} 段文字；各段用空格分开，段内空格用引号包住。")
            else:
                lines.append(f"请减少 {text_count - params.max_texts} 段文字；同一段中的空格用引号包住。")
        lines.append(f"发送【表情详情 {meme.key}】查看用法。")
        return "\n".join(lines)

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
            raise ParameterError(self.parameter_hint(meme, len(images), texts))
        if self.image_count(meme, len(images)) > len(images):
            logger.info(f"[AstrMemesApi] 读取发送者头像：{meme.key}")
            images = [await self.media.avatar(event, event.get_sender_id()), *images]
        texts = self.effective_texts(meme, texts)
        logger.info(
            f"[AstrMemesApi] 请求生成表情：{meme.key}，图片 {len(images)} 张，文字 {len(texts)} 段"
        )
        try:
            image = await self.api.generate(meme.key, images, texts, args)
        except ParameterError as error:
            hint = self.parameter_hint(meme, len(images), texts)
            hint += "\n图片、文字或额外参数未通过检查，请按表情详情核对输入。"
            raise ParameterError(hint, detail=str(error)) from error
        logger.info(f"[AstrMemesApi] 表情生成完成：{meme.key}")
        chain = []
        if random_info and self.settings.memes_random_meme_show_info:
            chain.append(Plain(f"随机表情：{meme.title}\n"))
        chain.append(Image.fromBytes(image))
        return event.chain_result(chain)

    @staticmethod
    def detail(meme: MemeInfo) -> str:
        params = meme.params_type
        lines = [
            f"名称：{meme.title}",
            f"标识：{meme.key}",
            f"关键词：{'、'.join(meme.keywords)}",
            f"标签：{'、'.join(sorted(meme.tags)) or '未分类'}",
            f"图片：{AstrMemesAPI.count_requirement(params.min_images, params.max_images, '张')}",
            f"文字：{AstrMemesAPI.count_requirement(params.min_texts, params.max_texts, '段')}",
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
