import asyncio
import random
import traceback
import base64
from typing import Any, Optional
from io import BytesIO
import re

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event
from gsuid_core.logger import logger

from ..config import config
from ..exception import MemeGeneratorException
from ..manager import meme_manager
from ..request import generate_meme
from ..utils import download_image, is_image_url, resize_image, extract_mentions, remove_mentions, get_user_avatar, get_sender_avatar


# 创建表情包制作服务
meme_sv = SV(
    name='表情包制作',
    pm=6,
    priority=5,
    enabled=True,
    area='ALL'
)


async def extract_images_and_texts(ev: Event) -> tuple[list[bytes], list[str], list[str]]:
    """从Event对象中提取图片、文字和被@用户列表 - 照搬NoneBot的handle_params逻辑"""
    images = []
    texts = []
    at_users = []
    
    # 1. 从Event对象直接获取图片（明确发送的图片，最高优先级）
    image_urls = []
    
    # 获取单个图片
    if hasattr(ev, 'image') and ev.image:
        image_urls.append(ev.image)
    
    # 获取图片列表，但要避免重复
    if hasattr(ev, 'image_list') and ev.image_list:
        for url in ev.image_list:
            if url not in image_urls:  # 避免重复添加
                image_urls.append(url)
    
    # 下载所有明确发送的图片
    for image_url in image_urls:
        try:
            logger.info(f"正在下载图片: {image_url}")
            image_data = await download_image(image_url)
            if image_data:
                images.append(image_data)
                logger.info(f"图片下载成功，大小: {len(image_data)} 字节")
            else:
                logger.warning(f"图片下载失败，返回空数据: {image_url}")
        except Exception as e:
            logger.error(f"下载图片异常 {image_url}: {e}")
            import traceback
            traceback.print_exc()
    
    # 2. 处理@用户 - 按照消息中的实际顺序处理
    # 首先从消息段中按顺序提取@用户（保持原始顺序）
    if hasattr(ev, 'message') and ev.message:
        for seg in ev.message:
            if isinstance(seg, dict) and seg.get('type') == 'at':
                user_id = seg.get('data', {}).get('qq', '')
                if user_id and user_id not in at_users:
                    at_users.append(user_id)
    
    # 处理@机器人的情况 - 检查原始消息中是否@了机器人
    if hasattr(ev, 'is_tome') and ev.is_tome:
        bot_id = getattr(ev, 'bot_self_id', None)
        if bot_id:
            # 检查机器人是否已经在列表中（从消息段提取时可能已添加）
            if bot_id not in at_users:
                # 如果没有，可能需要根据消息中的@顺序插入
                # 这里简单添加到末尾，实际项目中可能需要更精确的位置
                at_users.append(bot_id)
    
    # 备用：从at_list补充遗漏的@用户
    if hasattr(ev, 'at_list') and ev.at_list:
        for user_id in ev.at_list:
            if user_id not in at_users:
                at_users.append(user_id)
    
    # 备用方法获取@用户
    if hasattr(ev, 'at') and ev.at:
        if isinstance(ev.at, str) and ev.at not in at_users:
            at_users.append(ev.at)
        elif isinstance(ev.at, list):
            for uid in ev.at:
                if uid not in at_users:
                    at_users.append(uid)
    
    # 从原始文本解析@用户（最后备用方案）
    raw_text = getattr(ev, 'raw_text', '')
    if raw_text and '@' in raw_text:
        mentions = extract_mentions(raw_text)
        for mention in mentions:
            if mention not in at_users:
                at_users.append(mention)
    
    # 按照NoneBot逻辑：@用户时，将其头像添加到图片列表
    for user_id in at_users:
        try:
            avatar_data = await get_user_avatar(user_id)
            if avatar_data:
                images.append(avatar_data)
        except Exception as e:
            logger.warning(f"获取@用户头像失败 {user_id}: {e}")
    
    # 3. 处理文字内容 - 只从ev.text获取参数
    text_content = getattr(ev, 'text', '').strip()
    if text_content:
        # 分割文字参数（空格分隔）
        text_parts = [t.strip() for t in text_content.split() if t.strip()]
        texts.extend(text_parts)
    
    logger.debug(f"提取结果: {len(images)}张图片, {len(texts)}个文字, {len(at_users)}个@用户 (at_users: {at_users})")
    return images, texts, at_users


async def process_images_by_priority(
    ev: Event, 
    images: list[bytes], 
    at_users: list[str], 
    min_images: int
) -> list[bytes]:
    """根据NoneBot逻辑处理图片优先级 - 直接照搬NoneBot的排序逻辑"""
    
    # NoneBot的处理逻辑：
    # 1. 先处理用户明确提供的图片和@用户头像（这些在extract_images_and_texts中已经处理）
    # 2. 然后根据所需图片数量补充发送者头像
    
    final_images = list(images)  # 复制现有图片列表
    
    # 当所需图片数为 2 且已指定图片数为 1 时，使用发送者的头像作为第一张图
    if min_images == 2 and len(final_images) == 1:
        sender_avatar = await get_sender_avatar(ev)
        if sender_avatar:
            final_images.insert(0, sender_avatar)  # 插入到第一位
    
    # 当所需图片数为 1 且没有已指定图片时，使用发送者的头像
    elif min_images == 1 and len(final_images) == 0:
        sender_avatar = await get_sender_avatar(ev)
        if sender_avatar:
            final_images.append(sender_avatar)
    
    return final_images


@meme_sv.on_keyword('表情制作')
async def meme_help(bot: Bot, ev: Event):
    """表情制作帮助"""
    help_text = (
        "🎨 表情包制作帮助\n\n"
        "📝 基本用法:\n"
        "• 表情列表 - 查看所有可用表情\n"
        "• 表情详情 <表情名> - 查看表情详细信息\n"
        "• 表情搜索 <关键词> - 搜索相关表情\n"
        "• <表情名> [图片/文字] - 制作表情\n\n"
        "🖼️ 图片来源:\n"
        "• 发送图片\n"
        "• @某个用户(获取头像)\n"
        "• 回复包含图片的消息\n\n"
        "✏️ 文字输入:\n"
        "• 直接在命令后输入文字\n"
        "• 支持多行文字\n\n"
        "💡 示例:\n"
        "• 摸 @张三\n"
        "• 亲亲 [图片] 我爱你\n"
        "• 随机表情 [图片]"
    )
    await bot.send(help_text)


@meme_sv.on_command('随机表情')
async def random_meme(bot: Bot, ev: Event):
    """随机表情制作"""
    try:
        images, texts, at_users = await extract_images_and_texts(ev)
        
        # 获取可用的表情包
        available_memes = []
        for meme_key, meme_info in meme_manager.meme_dict.items():
            if meme_manager.is_meme_enabled(meme_key, ev.user_id):
                # 简单检查参数要求
                image_count = len(images)
                text_count = len(texts)
                
                # 这里应该根据表情包的具体要求来判断，暂时简化处理
                if image_count >= 0 and text_count >= 0:
                    available_memes.append(meme_info)
        
        if not available_memes:
            await bot.send("没有可用的表情包!")
            return
        
        # 随机选择一个表情包
        selected_meme = random.choice(available_memes)
        
        await bot.send(f"🎲 随机选择: {selected_meme.title}")
        
        # 制作表情包
        await make_meme(bot, ev, selected_meme.key, images, texts, at_users)
        
    except Exception as e:
        logger.error(f"随机表情制作失败: {e}")
        await bot.send("随机表情制作失败!")


async def make_meme(bot: Bot, ev: Event, meme_key: str, images: list[bytes], texts: list[str], at_users: list[str] = None):
    """制作表情包"""
    if at_users is None:
        at_users = []
        
    try:
        # 检查表情包是否存在
        if meme_key not in meme_manager.meme_dict:
            await bot.send(f"表情包 '{meme_key}' 不存在!")
            return
        
        meme_info = meme_manager.meme_dict[meme_key]
        
        # 检查表情包是否启用
        if not meme_manager.is_meme_enabled(meme_key, ev.user_id):
            await bot.send(f"表情包 '{meme_info.title}' 已被禁用!")
            return
        
        # 获取表情包的参数要求
        params_type = getattr(meme_info, 'params_type', None)
        if params_type:
            min_images = getattr(params_type, 'min_images', 0)
            max_images = getattr(params_type, 'max_images', 10)
            min_texts = getattr(params_type, 'min_texts', 0) 
            max_texts = getattr(params_type, 'max_texts', 10)
            default_texts = getattr(params_type, 'default_texts', [])
        else:
            # 如果没有参数信息，使用默认值
            min_images = 0
            max_images = 10
            min_texts = 0
            max_texts = 10
            default_texts = []
        
        # 使用新的图片处理逻辑
        processed_images = await process_images_by_priority(ev, images, at_users, min_images)
        
        # 当所需文字数 > 0 且没有输入文字时，使用默认文字
        if config.memes_use_default_when_no_text and min_texts > 0 and len(texts) == 0:
            if default_texts:
                texts = list(default_texts)  # 复制默认文字列表
            else:
                # 如果没有默认文字，生成一些通用文字
                texts = ["文字"] * min_texts
        
        # 验证参数数量
        if not (min_images <= len(processed_images) <= max_images):
            await bot.send(f"表情包制作失败: 图片数量不符，图片数量应为 {min_images}" + 
                         (f" ~ {max_images}" if max_images > min_images else ""))
            return
        
        if not (min_texts <= len(texts) <= max_texts):
            await bot.send(f"表情包制作失败: 文本数量不符，文本数量应为 {min_texts}" +
                         (f" ~ {max_texts}" if max_texts > min_texts else ""))
            return
        
        # await bot.send("🎨 正在制作表情包...")
        
        # 生成表情包
        result = await generate_meme(meme_key, processed_images, texts)
        
        # 发送结果
        if result:
            # 使用GsCore标准的图片发送方式
            try:
                # 直接发送图片字节数据，让GsCore处理转换
                await bot.send(result)
            except Exception as e:
                logger.warning(f"发送图片失败: {e}")
                try:
                    # 备用方案：保存为临时文件
                    import tempfile
                    import os
                    
                    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
                        tmp.write(result)
                        tmp_path = tmp.name
                    
                    # 使用文件路径发送
                    await bot.send(f"[CQ:image,file=file:///{tmp_path.replace(chr(92), '/')}]")
                    
                    # 延迟清理临时文件
                    async def cleanup():
                        await asyncio.sleep(2)
                        try:
                            os.unlink(tmp_path)
                        except:
                            pass
                    asyncio.create_task(cleanup())
                        
                except Exception as e2:
                    logger.error(f"发送图片失败: {e2}")
                    await bot.send("表情包生成成功，但发送失败！")
            
            logger.info(f"用户 {ev.user_id} 制作了表情包: {meme_key}")
        else:
            await bot.send("表情包制作失败!")
            
    except MemeGeneratorException as e:
        error_msg = f"表情包制作失败: {str(e)}"
        if config.memes_prompt_params_error:
            await bot.send(error_msg)
        logger.error(error_msg)
    except Exception as e:
        logger.error(f"表情包制作异常: {traceback.format_exc()}")
        await bot.send("表情包制作失败，请稍后重试!")


# 动态注册表情包制作命令
async def register_meme_commands():
    """动态注册表情包制作命令"""
    try:
        if not meme_manager.meme_dict:
            await meme_manager.init()
        
        logger.info(f"开始注册 {len(meme_manager.meme_dict)} 个表情包命令")
        
        # 收集所有关键词，按长度排序（长的优先）
        all_keywords = []
        for meme_key, meme_info in meme_manager.meme_dict.items():
            for keyword in meme_info.keywords:
                all_keywords.append((keyword, meme_key, meme_info))
        
        # 按关键词长度降序排序，长的关键词优先级更高
        all_keywords.sort(key=lambda x: len(x[0]), reverse=True)
        
        # 注册命令，长关键词优先
        registered_keywords = set()
        
        # 系统保留关键词，避免冲突
        system_keywords = {
            'list', 'help', 'status', 'search', 'info', 'init', 
            '列表', '帮助', '状态', '搜索', '信息', '初始化',
            'meme list', 'meme help', 'meme status', 'meme search'
        }
        
        for keyword, meme_key, meme_info in all_keywords:
            # 跳过系统保留关键词
            if keyword.lower() in system_keywords:
                logger.warning(f"跳过系统保留关键词: {keyword}")
                continue
                
            # 跳过已注册的关键词（避免冲突）
            if keyword in registered_keywords:
                logger.warning(f"关键词冲突，跳过: {keyword} (已被其他表情包使用)")
                continue
                
            # 创建命令处理函数
            def create_meme_handler(key: str, name: str):
                async def handler(bot: Bot, ev: Event):
                    """处理命令：仅当消息以关键字开头（关键字后可直接结束或跟空白）时触发。

                    使用正则避免子串触发（例如：'左右横跳' 不应触发 '跳'）。
                    """
                    user_input = (getattr(ev, 'raw_text', '') or '')

                    # 构造正则：^关键字(?:\s+|$)  —— 开头是关键字，随后要么是空白要么是结束
                    pattern = rf'^{re.escape(name)}(?:\s+|$)'
                    if re.match(pattern, user_input):
                        images, texts, at_users = await extract_images_and_texts(ev)
                        await make_meme(bot, ev, key, images, texts, at_users)
                    # 其它情况不处理
                return handler
            
            # 注册关键词命令
            handler = create_meme_handler(meme_key, keyword)
            meme_sv.on_keyword(keyword)(handler)
            registered_keywords.add(keyword)
            
            logger.debug(f"注册表情包命令: {keyword} -> {meme_key}")
        
        logger.success(f"已注册 {len(registered_keywords)} 个表情包命令")
    except Exception as e:
        logger.error(f"注册表情包命令失败: {e}")
        import traceback
        traceback.print_exc()


# 等待初始化完成后再注册命令
async def delayed_init():
    """延迟初始化命令"""
    await asyncio.sleep(2)  # 等待其他模块初始化完成
    await register_meme_commands()


# 安全的初始化调度
def schedule_delayed_init():
    """调度延迟初始化"""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            loop.create_task(delayed_init())
    except Exception as e:
        logger.debug(f"延迟初始化将在事件循环启动后执行: {e}")

# 尝试调度初始化
schedule_delayed_init()