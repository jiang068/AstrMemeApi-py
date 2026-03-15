from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event
from gsuid_core.logger import logger

from ..manager import meme_manager


# 创建搜索服务
search_sv = SV(
    name='表情包搜索',
    pm=6,
    priority=5,
    enabled=True,
    area='ALL'
)


@search_sv.on_command(('表情搜索', '搜索表情', 'meme搜索'))
async def search_memes(bot: Bot, ev: Event):
    """搜索表情包"""
    try:
        keyword = ev.text.strip()
        if not keyword:
            await bot.send("请输入搜索关键词!\n例如: 表情搜索 猫猫")
            return
        
        if not meme_manager.meme_dict:
            await meme_manager.init()
        
        # 搜索表情包
        results = meme_manager.search_memes(keyword)
        
        # 过滤已启用的表情包
        enabled_results = [
            meme for meme in results 
            if meme_manager.is_meme_enabled(meme.key, ev.user_id)
        ]
        
        if not enabled_results:
            await bot.send(f"未找到与 '{keyword}' 相关的表情包!")
            return
        
        # 构建搜索结果
        text = f"🔍 搜索结果: '{keyword}' (共{len(enabled_results)}个)\n\n"
        
        for i, meme in enumerate(enabled_results[:20]):  # 最多显示20个
            keywords = "、".join(meme.keywords[:2])  # 显示前2个关键词
            if len(meme.keywords) > 2:
                keywords += "..."
            
            text += f"{i+1:2d}. {meme.title}\n"
            text += f"     关键词: {keywords}\n"
            if meme.description:
                desc = meme.description[:30] + "..." if len(meme.description) > 30 else meme.description
                text += f"     说明: {desc}\n"
            text += "\n"
        
        if len(enabled_results) > 20:
            text += f"... 还有{len(enabled_results) - 20}个结果未显示\n"
        
        text += "💡 使用方法: 表情详情 <表情名> 查看详细信息"
        
        await bot.send(text)
        
    except Exception as e:
        logger.error(f"搜索表情包失败: {e}")
        await bot.send("搜索表情包失败!")


@search_sv.on_command(('表情标签', '标签搜索', 'tag搜索'))
async def search_by_tag(bot: Bot, ev: Event):
    """按标签搜索表情包"""
    try:
        tag = ev.text.strip()
        if not tag:
            await bot.send("请输入标签名!\n例如: 表情标签 动物")
            return
        
        if not meme_manager.meme_dict:
            await meme_manager.init()
        
        # 按标签搜索
        results = []
        for meme in meme_manager.meme_dict.values():
            if meme_manager.is_meme_enabled(meme.key, ev.user_id):
                if tag.lower() in [t.lower() for t in meme.tags]:
                    results.append(meme)
        
        if not results:
            await bot.send(f"未找到标签为 '{tag}' 的表情包!")
            return
        
        # 构建结果
        text = f"🏷️ 标签搜索: '{tag}' (共{len(results)}个)\n\n"
        
        for i, meme in enumerate(results[:15]):  # 最多显示15个
            keywords = "、".join(meme.keywords[:2])
            text += f"{i+1:2d}. {meme.title} ({keywords})\n"
        
        if len(results) > 15:
            text += f"... 还有{len(results) - 15}个结果未显示\n"
        
        await bot.send(text)
        
    except Exception as e:
        logger.error(f"按标签搜索失败: {e}")
        await bot.send("按标签搜索失败!")


@search_sv.on_command(('所有标签', '标签列表'))
async def list_tags(bot: Bot, ev: Event):
    """显示所有可用标签"""
    try:
        if not meme_manager.meme_dict:
            await meme_manager.init()
        
        # 收集所有标签
        all_tags = {}
        for meme in meme_manager.meme_dict.values():
            if meme_manager.is_meme_enabled(meme.key, ev.user_id):
                for tag in meme.tags:
                    if tag not in all_tags:
                        all_tags[tag] = 0
                    all_tags[tag] += 1
        
        if not all_tags:
            await bot.send("当前没有可用的标签!")
            return
        
        # 按使用频率排序
        sorted_tags = sorted(all_tags.items(), key=lambda x: x[1], reverse=True)
        
        text = f"🏷️ 所有可用标签 (共{len(sorted_tags)}个):\n\n"
        
        for i, (tag, count) in enumerate(sorted_tags[:30]):  # 最多显示30个
            text += f"{i+1:2d}. {tag} ({count}个表情)\n"
        
        if len(sorted_tags) > 30:
            text += f"... 还有{len(sorted_tags) - 30}个标签未显示\n"
        
        text += "\n💡 使用方法: 表情标签 <标签名> 查看该标签下的表情"
        
        await bot.send(text)
        
    except Exception as e:
        logger.error(f"获取标签列表失败: {e}")
        await bot.send("获取标签列表失败!")