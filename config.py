from typing import Dict
from datetime import timedelta

from gsuid_core.data_store import get_res_path
from gsuid_core.utils.plugins_config.gs_config import StringConfig
from gsuid_core.utils.plugins_config.models import (
    GSC,
    GsStrConfig,
    GsBoolConfig,
    GsListStrConfig,
)

# 表情包插件配置默认值
CONFIG_DEFAULT: Dict[str, GSC] = {
    'meme_generator_base_url': GsStrConfig(
        'Meme生成器API地址',
        '表情包生成器的API地址，默认为本地地址',
        'http://127.0.0.1:2400'  # 修改为正确的端口
    ),
    'memes_disabled_list': GsListStrConfig(
        '禁用表情包列表',
        '设置禁用的表情包名称列表',
        []
    ),
    'memes_check_resources_on_startup': GsBoolConfig(
        '启动时检查资源',
        '是否在启动时检查表情包资源',
        True
    ),
    'memes_prompt_params_error': GsBoolConfig(
        '提示参数错误',
        '是否在参数错误时提示用户',
        False
    ),
    'memes_use_sender_when_no_image': GsBoolConfig(
        '无图片时使用发送者头像',
        '当没有图片时是否自动使用发送者头像',
        True  # 默认启用
    ),
    'memes_use_default_when_no_text': GsBoolConfig(
        '无文字时使用默认文本',
        '当没有文字时是否使用默认文本',
        True  # 默认启用
    ),
    'memes_random_meme_show_info': GsBoolConfig(
        '随机表情显示信息',
        '是否在随机表情时显示表情信息',
        True
    ),
}

# 设定配置文件保存路径
CONFIG_PATH = get_res_path('GsMemeAPI') / 'config.json'

# 创建配置管理器
meme_config = StringConfig('GsMemeAPI', CONFIG_PATH, CONFIG_DEFAULT)


class MemeConfig:
    """表情包配置类"""
    
    @property
    def meme_generator_base_url(self) -> str:
        return meme_config.get_config('meme_generator_base_url').data
    
    @property
    def memes_disabled_list(self) -> list[str]:
        return meme_config.get_config('memes_disabled_list').data
    
    @property
    def memes_check_resources_on_startup(self) -> bool:
        return meme_config.get_config('memes_check_resources_on_startup').data
    
    @property
    def memes_prompt_params_error(self) -> bool:
        return meme_config.get_config('memes_prompt_params_error').data
    
    @property
    def memes_use_sender_when_no_image(self) -> bool:
        return meme_config.get_config('memes_use_sender_when_no_image').data
    
    @property
    def memes_use_default_when_no_text(self) -> bool:
        return meme_config.get_config('memes_use_default_when_no_text').data
    
    @property
    def memes_random_meme_show_info(self) -> bool:
        return meme_config.get_config('memes_random_meme_show_info').data


# 全局配置实例
config = MemeConfig()