import json
from enum import IntEnum
from pathlib import Path
from typing import Any, Optional
from rapidfuzz import process

import yaml
from gsuid_core.data_store import get_res_path
from gsuid_core.logger import logger

from .config import config
from .request import MemeInfo, get_meme_info, get_meme_keys


class MemeMode(IntEnum):
    """表情包模式"""
    BLACK = 0  # 黑名单模式
    WHITE = 1  # 白名单模式


class MemeConfig:
    """表情包配置"""
    def __init__(self):
        self.mode: MemeMode = MemeMode.BLACK
        self.white_list: list[str] = []
        self.black_list: list[str] = []


class MemeManager:
    """表情包管理器"""
    
    def __init__(self):
        self.config_path = get_res_path('GsMemeAPI') / 'meme_manager.yml'
        self.__meme_config: dict[str, MemeConfig] = {}
        self.__meme_dict: dict[str, MemeInfo] = {}
        self.__meme_names: dict[str, list[MemeInfo]] = {}
        self.__meme_tags: dict[str, list[MemeInfo]] = {}

    async def init(self):
        """初始化管理器"""
        try:
            # 加载表情包数据
            self.__meme_dict = {
                meme_key: await get_meme_info(meme_key)
                for meme_key in await get_meme_keys()
            }
            
            # 构建名称和标签索引
            self._build_indexes()
            
            # 加载配置
            self._load_config()
            
            logger.success(f"表情包管理器初始化成功，加载了 {len(self.__meme_dict)} 个表情包")
        except Exception as e:
            logger.error(f"表情包管理器初始化失败: {e}")
            raise

    def _build_indexes(self):
        """构建索引"""
        self.__meme_names.clear()
        self.__meme_tags.clear()
        
        for meme in self.__meme_dict.values():
            # 构建名称索引
            for keyword in meme.keywords:
                if keyword not in self.__meme_names:
                    self.__meme_names[keyword] = []
                self.__meme_names[keyword].append(meme)
            
            # 构建标签索引
            for tag in meme.tags:
                if tag not in self.__meme_tags:
                    self.__meme_tags[tag] = []
                self.__meme_tags[tag].append(meme)

    def _load_config(self):
        """加载配置"""
        if self.config_path.exists():
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f) or {}
                
                for meme_key, config_data in data.items():
                    meme_config = MemeConfig()
                    meme_config.mode = MemeMode(config_data.get('mode', 0))
                    meme_config.white_list = config_data.get('white_list', [])
                    meme_config.black_list = config_data.get('black_list', [])
                    self.__meme_config[meme_key] = meme_config
            except Exception as e:
                logger.warning(f"加载表情包配置失败: {e}")

    def _save_config(self):
        """保存配置"""
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            data = {}
            for meme_key, meme_config in self.__meme_config.items():
                data[meme_key] = {
                    'mode': int(meme_config.mode),
                    'white_list': meme_config.white_list,
                    'black_list': meme_config.black_list,
                }
            
            with open(self.config_path, 'w', encoding='utf-8') as f:
                yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
        except Exception as e:
            logger.error(f"保存表情包配置失败: {e}")

    @property
    def meme_dict(self) -> dict[str, MemeInfo]:
        """获取表情包字典"""
        return self.__meme_dict

    @property
    def meme_names(self) -> dict[str, list[MemeInfo]]:
        """获取名称索引"""
        return self.__meme_names

    @property
    def meme_tags(self) -> dict[str, list[MemeInfo]]:
        """获取标签索引"""
        return self.__meme_tags

    def find_meme(self, name: str) -> Optional[MemeInfo]:
        """查找表情包"""
        # 直接匹配键名
        if name in self.__meme_dict:
            return self.__meme_dict[name]
        
        # 匹配关键词
        if name in self.__meme_names:
            return self.__meme_names[name][0]
        
        # 模糊搜索
        all_names = list(self.__meme_dict.keys())
        for meme in self.__meme_dict.values():
            all_names.extend(meme.keywords)
        
        result = process.extractOne(name, all_names, score_cutoff=60)
        if result:
            matched_name = result[0]
            if matched_name in self.__meme_dict:
                return self.__meme_dict[matched_name]
            if matched_name in self.__meme_names:
                return self.__meme_names[matched_name][0]
        
        return None

    def search_memes(self, keyword: str) -> list[MemeInfo]:
        """搜索表情包"""
        results = []
        keyword_lower = keyword.lower()
        
        for meme in self.__meme_dict.values():
            # 检查关键词
            for kw in meme.keywords:
                if keyword_lower in kw.lower():
                    if meme not in results:
                        results.append(meme)
            
            # 检查标题和描述  
            if keyword_lower in meme.title.lower() or keyword_lower in meme.description.lower():
                if meme not in results:
                    results.append(meme)
            
            # 检查标签
            for tag in meme.tags:
                if keyword_lower in tag.lower():
                    if meme not in results:
                        results.append(meme)
        
        return results

    def is_meme_enabled(self, meme_key: str, user_id: str) -> bool:
        """检查表情包是否启用"""
        # 检查全局禁用列表
        if meme_key in config.memes_disabled_list:
            return False
        
        # 检查表情包配置
        if meme_key in self.__meme_config:
            meme_config = self.__meme_config[meme_key]
            if meme_config.mode == MemeMode.WHITE:
                return user_id in meme_config.white_list
            else:
                return user_id not in meme_config.black_list
        
        return True

    def enable_meme(self, meme_key: str, user_id: str):
        """启用表情包"""
        if meme_key not in self.__meme_config:
            self.__meme_config[meme_key] = MemeConfig()
        
        meme_config = self.__meme_config[meme_key]
        if meme_config.mode == MemeMode.WHITE:
            if user_id not in meme_config.white_list:
                meme_config.white_list.append(user_id)
        else:
            if user_id in meme_config.black_list:
                meme_config.black_list.remove(user_id)
        
        self._save_config()

    def disable_meme(self, meme_key: str, user_id: str):
        """禁用表情包"""
        if meme_key not in self.__meme_config:
            self.__meme_config[meme_key] = MemeConfig()
        
        meme_config = self.__meme_config[meme_key]
        if meme_config.mode == MemeMode.WHITE:
            if user_id in meme_config.white_list:
                meme_config.white_list.remove(user_id)
        else:
            if user_id not in meme_config.black_list:
                meme_config.black_list.append(user_id)
        
        self._save_config()

    def set_meme_mode(self, meme_key: str, mode: MemeMode):
        """设置表情包模式"""
        if meme_key not in self.__meme_config:
            self.__meme_config[meme_key] = MemeConfig()
        
        self.__meme_config[meme_key].mode = mode
        self._save_config()


# 全局管理器实例
meme_manager = MemeManager()