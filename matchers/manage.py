from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event
from gsuid_core.logger import logger

from ..manager import meme_manager, MemeMode


# 创建管理服务 - 需要更高权限
manage_sv = SV(
    name='表情包管理',
    pm=3,  # 管理员权限
    priority=5,
    enabled=True,
    area='ALL'
)

# 创建超级用户管理服务
super_manage_sv = SV(
    name='表情包超级管理',
    pm=1,  # 超级用户权限
    priority=5,
    enabled=True,
    area='ALL'
)


@manage_sv.on_command(('启用表情', '开启表情'))
async def enable_meme(bot: Bot, ev: Event):
    """启用表情包 - 管理员权限"""
    try:
        meme_name = ev.text.strip()
        if not meme_name:
            await bot.send("请指定要启用的表情包名称!\n例如: 启用表情 摸摸")
            return
        
        # 查找表情包
        meme = meme_manager.find_meme(meme_name)
        if not meme:
            await bot.send(f"未找到表情包: {meme_name}")
            return
        
        # 启用表情包 (对当前群/用户)
        target_id = getattr(ev, 'group_id', ev.user_id)
        meme_manager.enable_meme(meme.key, target_id)
        
        await bot.send(f"已启用表情包: {meme.title}")
        logger.info(f"管理员 {ev.user_id} 启用了表情包: {meme.key}")
        
    except Exception as e:
        logger.error(f"启用表情包失败: {e}")
        await bot.send("启用表情包失败!")


@manage_sv.on_command(('禁用表情', '关闭表情'))
async def disable_meme(bot: Bot, ev: Event):
    """禁用表情包 - 管理员权限"""
    try:
        meme_name = ev.text.strip()
        if not meme_name:
            await bot.send("请指定要禁用的表情包名称!\n例如: 禁用表情 摸摸")
            return
        
        # 查找表情包
        meme = meme_manager.find_meme(meme_name)
        if not meme:
            await bot.send(f"未找到表情包: {meme_name}")
            return
        
        # 禁用表情包 (对当前群/用户)
        target_id = getattr(ev, 'group_id', ev.user_id)
        meme_manager.disable_meme(meme.key, target_id)
        
        await bot.send(f"已禁用表情包: {meme.title}")
        logger.info(f"管理员 {ev.user_id} 禁用了表情包: {meme.key}")
        
    except Exception as e:
        logger.error(f"禁用表情包失败: {e}")
        await bot.send("禁用表情包失败!")


@super_manage_sv.on_command('全局启用表情')
async def global_enable_meme(bot: Bot, ev: Event):
    """全局启用表情包 - 设为黑名单模式"""
    try:
        meme_name = ev.text.strip()
        if not meme_name:
            await bot.send("请指定要全局启用的表情包名称!\n例如: 全局启用表情 摸摸")
            return
        
        # 查找表情包
        meme = meme_manager.find_meme(meme_name)
        if not meme:
            await bot.send(f"未找到表情包: {meme_name}")
            return
        
        # 设为黑名单模式 (默认启用)
        meme_manager.set_meme_mode(meme.key, MemeMode.BLACK)
        
        await bot.send(f"已将表情包 '{meme.title}' 设为全局启用模式 (黑名单模式)")
        logger.info(f"超级用户 {ev.user_id} 全局启用了表情包: {meme.key}")
        
    except Exception as e:
        logger.error(f"全局启用表情包失败: {e}")
        await bot.send("全局启用表情包失败!")


@super_manage_sv.on_command('全局禁用表情')
async def global_disable_meme(bot: Bot, ev: Event):
    """全局禁用表情包 - 设为白名单模式"""
    try:
        meme_name = ev.text.strip()
        if not meme_name:
            await bot.send("请指定要全局禁用的表情包名称!\n例如: 全局禁用表情 摸摸")
            return
        
        # 查找表情包
        meme = meme_manager.find_meme(meme_name)
        if not meme:
            await bot.send(f"未找到表情包: {meme_name}")
            return
        
        # 设为白名单模式 (默认禁用)
        meme_manager.set_meme_mode(meme.key, MemeMode.WHITE)
        
        await bot.send(f"已将表情包 '{meme.title}' 设为全局禁用模式 (白名单模式)")
        logger.info(f"超级用户 {ev.user_id} 全局禁用了表情包: {meme.key}")
        
    except Exception as e:
        logger.error(f"全局禁用表情包失败: {e}")
        await bot.send("全局禁用表情包失败!")


@super_manage_sv.on_command(('刷新表情包', '重载表情包'))
async def reload_memes(bot: Bot, ev: Event):
    """重新加载表情包数据"""
    try:
        await bot.send("正在重新加载表情包数据...")
        await meme_manager.init()
        
        # 重新注册命令 (这里需要重新导入command模块来重新注册)
        from ..matchers.command import register_meme_commands
        await register_meme_commands()
        
        await bot.send(f"表情包数据重载完成! 共加载 {len(meme_manager.meme_dict)} 个表情包")
        logger.info(f"超级用户 {ev.user_id} 重载了表情包数据")
        
    except Exception as e:
        logger.error(f"重载表情包失败: {e}")
        await bot.send("重载表情包失败!")


@manage_sv.on_command('表情状态')
async def meme_status(bot: Bot, ev: Event):
    """查看表情包状态"""
    try:
        meme_name = ev.text.strip()
        if not meme_name:
            await bot.send("请指定要查看的表情包名称!\n例如: 表情状态 摸摸")
            return
        
        # 查找表情包
        meme = meme_manager.find_meme(meme_name)
        if not meme:
            await bot.send(f"未找到表情包: {meme_name}")
            return
        
        # 获取状态信息
        target_id = getattr(ev, 'group_id', ev.user_id)
        is_enabled = meme_manager.is_meme_enabled(meme.key, target_id)
        
        status_text = f"📊 表情包状态: {meme.title}\n\n"
        status_text += f"🔑 标识: {meme.key}\n"
        status_text += f"📍 当前状态: {'✅ 启用' if is_enabled else '❌ 禁用'}\n"
        
        # 获取配置信息
        if meme.key in meme_manager._MemeManager__meme_config:
            config = meme_manager._MemeManager__meme_config[meme.key]
            mode_text = "黑名单模式 (默认启用)" if config.mode == MemeMode.BLACK else "白名单模式 (默认禁用)"
            status_text += f"🔧 模式: {mode_text}\n"
            
            if config.black_list:
                status_text += f"⛔ 黑名单: {len(config.black_list)} 个\n"
            if config.white_list:
                status_text += f"✅ 白名单: {len(config.white_list)} 个\n"
        else:
            status_text += f"🔧 模式: 默认模式 (黑名单)\n"
        
        await bot.send(status_text)
        
    except Exception as e:
        logger.error(f"查看表情包状态失败: {e}")
        await bot.send("查看表情包状态失败!")


@super_manage_sv.on_command('表情包统计')
async def meme_statistics(bot: Bot, ev: Event):
    """查看表情包统计信息"""
    try:
        if not meme_manager.meme_dict:
            await meme_manager.init()
        
        total_memes = len(meme_manager.meme_dict)
        enabled_count = 0
        disabled_count = 0
        
        # 统计启用/禁用数量
        for meme_key in meme_manager.meme_dict:
            if meme_manager.is_meme_enabled(meme_key, ev.user_id):
                enabled_count += 1
            else:
                disabled_count += 1
        
        # 统计分类
        categories = {}
        tags = {}
        
        for meme in meme_manager.meme_dict.values():
            # 分类统计
            category = meme.category or "未分类"
            categories[category] = categories.get(category, 0) + 1
            
            # 标签统计
            for tag in meme.tags:
                tags[tag] = tags.get(tag, 0) + 1
        
        stats_text = f"📊 表情包统计信息\n\n"
        stats_text += f"📦 总数: {total_memes} 个\n"
        stats_text += f"✅ 可用: {enabled_count} 个\n"
        stats_text += f"❌ 禁用: {disabled_count} 个\n\n"
        
        stats_text += f"📂 分类统计 ({len(categories)}个):\n"
        for category, count in sorted(categories.items(), key=lambda x: x[1], reverse=True)[:10]:
            stats_text += f"  • {category}: {count}个\n"
        
        if len(categories) > 10:
            stats_text += f"  ... 还有{len(categories) - 10}个分类\n"
        
        stats_text += f"\n🏷️ 热门标签 ({len(tags)}个):\n"
        for tag, count in sorted(tags.items(), key=lambda x: x[1], reverse=True)[:10]:
            stats_text += f"  • {tag}: {count}个\n"
        
        await bot.send(stats_text)
        
    except Exception as e:
        logger.error(f"获取表情包统计失败: {e}")
        await bot.send("获取表情包统计失败!")