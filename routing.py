import json
import re
from dataclasses import dataclass

from astrbot.api.event import AstrMessageEvent
from astrbot.api.message_components import At, Plain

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
MAKE_PREFIXES = ("制作表情", "表情", "meme")
RESERVED_NAMES = tuple(
    name
    for commands in (USER_COMMANDS, ADMIN_COMMANDS)
    for names in commands.values()
    for name in names
)
LEADING_MENTIONS = r"(?:<@!?[^>]+>\s*|<qqbot-at-user\b[^>]*?/\s*>\s*)*"


def name_pattern(names) -> str:
    return "|".join(
        r"\s+".join(re.escape(part) for part in name.split())
        for name in sorted(names, key=len, reverse=True)
    )


def command_pattern(names, excluded=()) -> str:
    boundary = r"(?=$|\s|<@|<qqbot-at-user\b)"
    exclusions = rf"(?!(?:{name_pattern(excluded)}){boundary})" if excluded else ""
    return rf"(?i)^\s*{LEADING_MENTIONS}/?{exclusions}(?:{name_pattern(names)}){boundary}"


def command_argument(event: AstrMessageEvent, names) -> str:
    text = message_text(event)
    match = re.match(command_pattern(names), text)
    if match is None:
        raise ValueError("消息内容与已注册的表情命令不符")
    return text[match.end():].strip()


@dataclass(frozen=True)
class Command:
    operation: str
    argument: str = ""
    meme_key: str = ""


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
    # OneBot 使用 At 组件；QQ 官方原始消息中的 mentions 为可选字段。
    if event.get_platform_name() in {"qq_official", "qq_official_webhook"}:
        source = getattr(event.message_obj, "raw_message", None)
        for mention in getattr(source, "mentions", None) or ():
            user_id = str(getattr(mention, "id", "") or "")
            if user_id and not getattr(mention, "is_you", False) and user_id not in users:
                users.append(user_id)
    return list(dict.fromkeys(users))


def message_text(event: AstrMessageEvent) -> str:
    # 文字参数仅取 Plain，At 的展示昵称和其他消息组件以空白分隔。
    text = "".join(
        component.text if isinstance(component, Plain) else " "
        for component in event.get_messages()
    )
    # 部分 QQ 适配器在 Plain 中保留提及标记，用户身份仍取自框架消息组件。
    for user_id in [*mentioned_users(event), str(event.get_self_id())]:
        escaped = re.escape(user_id)
        text = re.sub(rf"<@!?{escaped}>", " ", text)
        text = re.sub(rf'<qqbot-at-user\s+id=[\"\']{escaped}[\"\']\s*/>', " ", text)
    text = re.sub(rf"^{LEADING_MENTIONS}", "", text.strip(), count=1)
    return text.removeprefix("/").strip()
