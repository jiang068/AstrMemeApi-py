from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event
from gsuid_core.logger import logger
import os

from ..manager import meme_manager
from ..image_generator import create_meme_list_image, create_meme_category_image


# 创建帮助服务
help_sv = SV(
    name='表情包帮助',
    pm=6,
    priority=5,
    enabled=True,
    area='ALL'
)


@help_sv.on_command(('表情列表', '表情包列表', 'meme列表', 'meme list'))
async def meme_list(bot: Bot, ev: Event):
    """显示表情包列表"""
    try:
        logger.info("开始处理表情包列表请求")
        
        if not meme_manager.meme_dict:
            logger.info("表情包字典为空，正在初始化...")
            await meme_manager.init()
        
        # 获取启用的表情包
        enabled_memes = []
        for meme_key, meme_info in meme_manager.meme_dict.items():
            if meme_manager.is_meme_enabled(meme_key, ev.user_id):
                enabled_memes.append(meme_info)
        
        logger.info(f"找到 {len(enabled_memes)} 个启用的表情包")
        
        if not enabled_memes:
            await bot.send("当前没有可用的表情包!")
            return
        
        # 按关键词排序
        enabled_memes.sort(key=lambda x: x.keywords[0] if x.keywords else x.key)
        
        # 为图片生成器准备数据
        meme_data = []
        for meme in enabled_memes:
            meme_data.append({
                'title': meme.title,
                'key': meme.key,
                'keywords': meme.keywords,
                'description': meme.description
            })
        
        logger.info("正在生成表情包列表图片...")
        
        # 生成图片 - 显示所有表情包
        try:
            image_path = create_meme_list_image(meme_data, columns=10, items_per_column=60)
            logger.info(f"图片生成成功: {image_path}")
            
            # 发送图片
            if os.path.exists(image_path):
                # 读取图片文件为字节数据
                with open(image_path, 'rb') as f:
                    image_data = f.read()
                
                # 直接发送图片字节数据
                await bot.send(image_data)
                
                # 清理临时文件
                try:
                    os.remove(image_path)
                except:
                    pass
            else:
                logger.error("图片文件不存在，回退到文字模式")
                await send_text_list(bot, enabled_memes)
                
        except Exception as e:
            logger.error(f"图片生成失败: {e}")
            # 回退到文字模式
            await send_text_list(bot, enabled_memes)
        
    except Exception as e:
        logger.error(f"获取表情包列表失败: {e}")
        import traceback
        traceback.print_exc()
        await bot.send("获取表情包列表失败!")


async def send_text_list(bot: Bot, enabled_memes):
    """发送文字版表情包列表（作为图片生成失败时的备选方案）"""
    text_list = f"📝 可用表情包列表 (共{len(enabled_memes)}个):\n\n"
    
    for i, meme in enumerate(enabled_memes[:50]):  # 只显示前50个，避免消息过长
        keywords = "、".join(meme.keywords[:3])  # 只显示前3个关键词
        if len(meme.keywords) > 3:
            keywords += "..."
            
        text_list += f"{i+1:2d}. {meme.title}\n"
        text_list += f"     关键词: {keywords}\n"
        if meme.description:
            desc = meme.description[:50] + "..." if len(meme.description) > 50 else meme.description
            text_list += f"     说明: {desc}\n"
        text_list += "\n"
    
    if len(enabled_memes) > 50:
        text_list += f"... 还有 {len(enabled_memes) - 50} 个表情包\n\n"
    
    text_list += "💡 使用方法: 表情详情 <表情名> 查看详细信息"
    
    logger.info(f"准备发送表情包列表，字符数: {len(text_list)}")
    await bot.send(text_list)


@help_sv.on_command(('表情详情', '表情信息', 'meme详情'))
async def meme_info(bot: Bot, ev: Event):
    """显示表情包详细信息"""
    try:
        meme_name = ev.text.strip()
        if not meme_name:
            await bot.send("请指定要查看的表情包名称!\n例如: 表情详情 摸摸")
            return
        
        # 查找表情包
        meme = meme_manager.find_meme(meme_name)
        if not meme:
            await bot.send(f"未找到表情包: {meme_name}")
            return
        
        # 检查是否启用
        if not meme_manager.is_meme_enabled(meme.key, ev.user_id):
            await bot.send(f"表情包 '{meme.title}' 已被禁用!")
            return
        
        # 构建详细信息
        info_text = f"📋 表情包详情\n\n"
        info_text += f"🏷️ 名称: {meme.title}\n"
        info_text += f"🔑 标识: {meme.key}\n"
        info_text += f"🏷️ 关键词: {' | '.join(meme.keywords)}\n"
        
        if meme.description:
            info_text += f"📝 说明: {meme.description}\n"
        
        if meme.tags:
            info_text += f"🏷️ 标签: {' | '.join(meme.tags)}\n"
        
        if meme.category:
            info_text += f"📂 分类: {meme.category}\n"
        
        # 参数信息
        if meme.params:
            info_text += f"\n⚙️ 参数要求:\n"
            for param in meme.params:
                param_desc = f"  • {param.name} ({param.type})"
                if param.description:
                    param_desc += f": {param.description}"
                if param.default is not None:
                    param_desc += f" [默认: {param.default}]"
                info_text += param_desc + "\n"
        
        info_text += f"\n📅 创建时间: {meme.date_created.strftime('%Y-%m-%d')}"
        info_text += f"\n📅 修改时间: {meme.date_modified.strftime('%Y-%m-%d')}"
        
        await bot.send(info_text)
        
    except Exception as e:
        logger.error(f"获取表情包详情失败: {e}")
        await bot.send("获取表情包详情失败!")


@help_sv.on_command(('表情分类', 'meme分类'))
async def meme_categories(bot: Bot, ev: Event):
    """显示表情包分类"""
    try:
        if not meme_manager.meme_dict:
            await meme_manager.init()
        
        # 统计分类
        categories = {}
        for meme in meme_manager.meme_dict.values():
            if meme_manager.is_meme_enabled(meme.key, ev.user_id):
                category = meme.category or "默认"
                if category not in categories:
                    categories[category] = []
                # 使用第一个关键词或key作为显示名称
                display_name = meme.keywords[0] if meme.keywords else meme.key
                categories[category].append(display_name)
        
        if not categories:
            await bot.send("当前没有可用的表情包!")
            return
        
        logger.info("正在生成表情包分类图片...")
        
        # 生成图片
        try:
            image_path = create_meme_category_image(categories, columns=2)
            logger.info(f"分类图片生成成功: {image_path}")
            
            # 发送图片
            if os.path.exists(image_path):
                # 读取图片文件为字节数据
                with open(image_path, 'rb') as f:
                    image_data = f.read()
                
                # 直接发送图片字节数据
                await bot.send(image_data)
                
                # 清理临时文件
                try:
                    os.remove(image_path)
                except:
                    pass
            else:
                logger.error("分类图片文件不存在，回退到文字模式")
                await send_text_categories(bot, categories)
                
        except Exception as e:
            logger.error(f"分类图片生成失败: {e}")
            # 回退到文字模式
            await send_text_categories(bot, categories)
        
    except Exception as e:
        logger.error(f"获取表情包分类失败: {e}")
        await bot.send("获取表情包分类失败!")


async def send_text_categories(bot: Bot, categories):
    """发送文字版分类列表（作为图片生成失败时的备选方案）"""
    text = "📂 表情包分类:\n\n"
    for category, memes in sorted(categories.items()):
        text += f"📁 {category} ({len(memes)}个)\n"
        for meme in memes[:5]:  # 只显示前5个
            text += f"  • {meme}\n"
        if len(memes) > 5:
            text += f"  ... 还有{len(memes) - 5}个\n"
        text += "\n"
    
    await bot.send(text)