import asyncio
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter
from rapidfuzz import process

from .api import MemeAPI, MemeError, MemeInfo
from .config import Settings


class MemeRule(BaseModel):
    mode: Literal["black", "white"] = "black"
    allow: list[str] = Field(default_factory=list)
    deny: list[str] = Field(default_factory=list)


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".new")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(path)


class MemeManager:
    def __init__(self, api: MemeAPI, settings: Settings, directory: Path):
        self.api = api
        self.settings = settings
        self.cache_path = directory / "catalog.json"
        self.rules_path = directory / "rules.json"
        self.memes: dict[str, MemeInfo] = {}
        self.rules: dict[str, MemeRule] = {}
        self.names: dict[str, str] = {}
        self.triggers: list[tuple[re.Pattern, str]] = []
        self.loaded = False
        self.lock = asyncio.Lock()
        self.on_catalog_changed: Callable[[], None] | None = None

    async def load_local(self):
        if self.rules_path.exists():
            content = await asyncio.to_thread(self.rules_path.read_text, encoding="utf-8")
            self.rules = TypeAdapter(dict[str, MemeRule]).validate_json(content)
        if self.cache_path.exists():
            content = await asyncio.to_thread(self.cache_path.read_text, encoding="utf-8")
            memes = TypeAdapter(list[MemeInfo]).validate_json(content)
            self.set_catalog({meme.key: meme for meme in memes})

    def set_catalog(self, memes: dict[str, MemeInfo]):
        names = {}
        for meme in sorted(memes.values(), key=lambda meme: meme.key):
            for name in [meme.key, *meme.keywords]:
                if name.strip():
                    names.setdefault(name.strip().casefold(), meme.key)
        triggers = [
            (
                re.compile(
                    r"\s+".join(re.escape(part) for part in name.split()) + r"(?=$|\s)",
                    re.IGNORECASE,
                ),
                key,
            )
            for name, key in sorted(names.items(), key=lambda item: len(item[0]), reverse=True)
        ]
        self.memes = memes
        self.names = names
        self.triggers = triggers
        self.loaded = True
        if self.on_catalog_changed is not None:
            self.on_catalog_changed()

    async def ensure_loaded(self):
        async with self.lock:
            if not self.loaded:
                await self._refresh()

    async def refresh(self):
        async with self.lock:
            await self._refresh()

    async def _refresh(self):
        memes = await self.api.catalog()
        await asyncio.to_thread(
            write_json,
            self.cache_path,
            [meme.model_dump(mode="json") for meme in memes.values()],
        )
        self.set_catalog(memes)

    def match(self, text: str) -> tuple[str, str] | None:
        for pattern, key in self.triggers:
            match = pattern.match(text)
            if match:
                return key, text[match.end():].strip()
        return None

    def find(self, name: str) -> MemeInfo:
        name = name.strip().casefold()
        key = self.names.get(name)
        if key is None:
            result = process.extractOne(name, self.names.keys(), score_cutoff=60)
            if result:
                key = self.names[result[0]]
        if key is None:
            raise MemeError(f"未找到表情：{name}。请发送【表情搜索 关键词】查询。")
        return self.memes[key]

    def globally_disabled(self, meme: MemeInfo) -> bool:
        names = {name.casefold() for name in [meme.key, *meme.keywords]}
        return any(name.casefold() in names for name in self.settings.memes_disabled_list)

    def enabled(self, meme: MemeInfo, scope: str) -> bool:
        if self.globally_disabled(meme):
            return False
        rule = self.rules.get(meme.key)
        if rule is None:
            return True
        return scope in rule.allow if rule.mode == "white" else scope not in rule.deny

    def available(self, scope: str) -> list[MemeInfo]:
        return sorted(
            (meme for meme in self.memes.values() if self.enabled(meme, scope)),
            key=lambda meme: (meme.title, meme.key),
        )

    def search(self, keyword: str, scope: str, tag_only: bool = False) -> list[MemeInfo]:
        keyword = keyword.casefold()
        results = []
        for meme in self.available(scope):
            tags = [tag.casefold() for tag in meme.tags or {"未分类"}]
            if tag_only:
                matched = keyword in tags
            else:
                matched = any(
                    keyword in name.casefold() for name in [meme.key, *meme.keywords, *tags]
                )
            if matched:
                results.append(meme)
        return results

    async def change_rule(self, key: str, operation: str, scope: str):
        async with self.lock:
            rule = self.rules.get(key, MemeRule()).model_copy(deep=True)
            if operation in {"global_enable", "global_disable"}:
                rule.mode = "black" if operation == "global_enable" else "white"
            elif operation == "enable":
                if rule.mode == "white" and scope not in rule.allow:
                    rule.allow.append(scope)
                elif scope in rule.deny:
                    rule.deny.remove(scope)
            elif operation == "disable":
                if rule.mode == "black" and scope not in rule.deny:
                    rule.deny.append(scope)
                elif scope in rule.allow:
                    rule.allow.remove(scope)
            else:
                raise ValueError(f"未知管理操作：{operation}")
            updated = {**self.rules, key: rule}
            await asyncio.to_thread(
                write_json, self.rules_path, {key: rule.model_dump() for key, rule in updated.items()}
            )
            self.rules = updated
