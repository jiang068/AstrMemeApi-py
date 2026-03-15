import asyncio
import re
from io import BytesIO
from typing import Optional
from urllib.parse import urlparse

import httpx
from PIL import Image as PILImage
from gsuid_core.logger import logger


async def download_image(url: str) -> Optional[bytes]:
    """下载图片，支持QQ多媒体URL"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://web.qzone.qq.com/',
            'Accept': 'image/webp,image/apng,image/*,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        }
        
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
            logger.debug(f"开始下载图片: {url}")
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            
            # 检查响应内容
            if not response.content:
                logger.error(f"图片响应为空: {url}")
                return None
                
            # 检查内容类型
            content_type = response.headers.get('content-type', '')
            logger.debug(f"图片Content-Type: {content_type}, 大小: {len(response.content)} 字节")
            
            return response.content
    except httpx.TimeoutException:
        logger.error(f"下载图片超时: {url}")
        return None
    except httpx.HTTPStatusError as e:
        logger.error(f"图片下载HTTP错误 {e.response.status_code}: {url}")
        return None
    except Exception as e:
        logger.error(f"下载图片失败 {url}: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return None


def is_image_url(url: str) -> bool:
    """判断是否为图片URL"""
    try:
        parsed = urlparse(url)
        path = parsed.path.lower()
        return any(path.endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp'])
    except:
        return False


async def resize_image(image_data: bytes, max_size: int = 1024) -> bytes:
    """调整图片大小"""
    try:
        with PILImage.open(BytesIO(image_data)) as img:
            # 转换为RGB模式
            if img.mode in ('RGBA', 'LA', 'P'):
                img = img.convert('RGB')
            
            # 计算新尺寸
            width, height = img.size
            if max(width, height) > max_size:
                if width > height:
                    new_width = max_size
                    new_height = int(height * max_size / width)
                else:
                    new_height = max_size
                    new_width = int(width * max_size / height)
                
                img = img.resize((new_width, new_height), PILImage.Resampling.LANCZOS)
            
            # 保存为JPEG
            output = BytesIO()
            img.save(output, format='JPEG', quality=85)
            return output.getvalue()
    except Exception as e:
        logger.error(f"调整图片大小失败: {e}")
        return image_data


def extract_mentions(text: str) -> list[str]:
    """提取@用户"""
    pattern = r'@(\d+)'
    return re.findall(pattern, text)


def remove_mentions(text: str) -> str:
    """移除@用户标记"""
    pattern = r'@\d+'
    return re.sub(pattern, '', text).strip()


def split_text(text: str, max_length: int = 50) -> list[str]:
    """分割文本"""
    if len(text) <= max_length:
        return [text]
    
    result = []
    current = ""
    for char in text:
        if len(current + char) <= max_length:
            current += char
        else:
            if current:
                result.append(current)
                current = char
            else:
                # 单个字符就超长，直接添加
                result.append(char)
                current = ""
    
    if current:
        result.append(current)
    
    return result


async def get_user_avatar(user_id: str) -> Optional[bytes]:
    """获取用户头像"""
    try:
        # 构造QQ头像URL
        avatar_url = f"https://q1.qlogo.cn/g?b=qq&nk={user_id}&s=640"
        return await download_image(avatar_url)
    except Exception as e:
        logger.error(f"获取用户头像失败 {user_id}: {e}")
        return None


async def get_sender_avatar(event) -> Optional[bytes]:
    """从Event对象中获取发送者头像"""
    try:
        # 方法1: 从sender中获取avatar URL
        if hasattr(event, 'sender') and event.sender and 'avatar' in event.sender:
            avatar_url = event.sender['avatar']
            if avatar_url:
                return await download_image(avatar_url)
        
        # 方法2: 使用用户ID构造头像URL
        if hasattr(event, 'user_id') and event.user_id:
            return await get_user_avatar(event.user_id)
        
        return None
    except Exception as e:
        logger.error(f"获取发送者头像失败: {e}")
        return None