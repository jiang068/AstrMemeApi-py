import json
import re
from dataclasses import dataclass
from typing import ClassVar

from astrbot.api import AstrBotConfig
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import At, Plain

from .manager import MemeManager

USER_COMMANDS = {
    "help": ("表情制作", "表情帮助", "表情包帮助", "meme帮助", "meme help"),
    "list": ("表情列表", "表情包列表", "meme列表", "meme list"),
    "info": ("表情详情", "表情信息", "meme详情", "meme info"),
    "preview": ("表情预览", "meme预览", "meme preview"),
    "categories": ("表情分类", "meme分类"),
    "search": ("表情搜索", "搜索表情", "meme搜索", "meme search"),
    "tag": ("表情标签", "标签搜索", "tag搜索"),
    "tags": ("所有标签", "标签列表"),
    "random": ("随机表情", "随机表情包", "meme随机", "meme random"),
    "status": ("表情包状态", "meme状态", "meme status"),
}
ADMIN_COMMANDS = {
    "refresh": ("初始化表情包", "刷新表情包", "重载表情包", "meme init"),
    "enable": ("启用表情", "开启表情"),
    "disable": ("禁用表情", "关闭表情"),
    "global_enable": ("全局启用表情",),
    "global_disable": ("全局禁用表情",),
    "meme_status": ("表情状态",),
    "statistics": ("表情包统计",),
}


@dataclass(frozen=True)
class Command:
    operation: str
    argument: str = ""
    meme_key: str = ""
    admin: bool = False


def scope_key(event: AstrMessageEvent) -> str:
    group_id = event.get_group_id()
    scope_type, scope_id = ("group", group_id) if group_id else ("user", event.get_sender_id())
    return json.dumps([event.get_platform_id(), scope_type, str(scope_id)], ensure_ascii=False)


def mentioned_users(event: AstrMessageEvent) -> list[str]:
    users = []
    seen_text = False
    for component in event.get_messages():
        if isinstance(component, Plain) and component.text.strip():
            seen_text = True
        elif isinstance(component, At):
            user_id = str(component.qq)
            if user_id == str(event.get_self_id()) and not seen_text:
                continue
            if user_id not in {"", "0", "all", "qq_official", "unknown_selfid"}:
                users.append(user_id)
    source = event.message_obj.raw_message
    for mention in getattr(source, "mentions", ()):
        user_id = str(getattr(mention, "id", "") or "")
        if user_id and not getattr(mention, "is_you", False) and user_id not in users:
            users.append(user_id)
    return list(dict.fromkeys(users))


def message_text(event: AstrMessageEvent) -> str:
    text = event.get_message_str()
    # 部分 QQ 适配器在 Plain 中保留提及标记，用户身份仍取自框架消息组件。
    for user_id in [*mentioned_users(event), str(event.get_self_id())]:
        escaped = re.escape(user_id)
        text = re.sub(rf"<@!?{escaped}>", " ", text)
        text = re.sub(rf'<qqbot-at-user\s+id=[\"\']{escaped}[\"\']\s*/>', " ", text)
    return text.strip().removeprefix("/").strip()


class Router:
    def __init__(self, manager: MemeManager):
        self.manager = manager
        aliases = []
        for admin, commands in ((False, USER_COMMANDS), (True, ADMIN_COMMANDS)):
            for operation, names in commands.items():
                for name in names:
                    aliases.append((name, operation, admin))
        self.aliases = [
            (re.compile(re.escape(name) + r"(?=$|\s)", re.IGNORECASE), operation, admin)
            for name, operation, admin in sorted(aliases, key=lambda item: len(item[0]), reverse=True)
        ]

    def resolve(self, event: AstrMessageEvent) -> Command | None:
        text = message_text(event)
        for pattern, operation, admin in self.aliases:
            match = pattern.match(text)
            if match:
                return Command(operation, text[match.end():].strip(), admin=admin)
        prefix = re.match(r"(?:制作表情|表情|meme)(?:\s+|$)", text, re.IGNORECASE)
        if prefix:
            argument = text[prefix.end():].strip()
            return Command("make", argument) if argument else Command("help")
        matched = self.manager.match(text)
        if matched:
            key, argument = matched
            return Command("make", argument, key)
        return None


class MemeCommandFilter(filter.CustomFilter):
    router: ClassVar[Router | None] = None
    admin = False

    def filter(self, event: AstrMessageEvent, cfg: AstrBotConfig) -> bool:
        if self.router is None:
            return False
        command = self.router.resolve(event)
        if command is None or command.admin != self.admin:
            return False
        event.set_extra("astrmemes_command", command)
        return True


class UserCommandFilter(MemeCommandFilter):
    admin = False


class AdminCommandFilter(MemeCommandFilter):
    admin = True
