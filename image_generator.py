"""
表情包列表图片生成器
将表情包关键词制作成图片格式显示，每列20个
"""
import io
from PIL import Image, ImageDraw, ImageFont
import os
import tempfile
from typing import List, Dict, Any


def get_chinese_font(font_size: int = 12):
    """获取中文字体 - 使用 gsuid_core 的字体文件"""
    font_path = "gsuid_core/utils/fonts/MiSans-Bold.ttf"
    
    try:
        font = ImageFont.truetype(font_path, font_size)
        print(f"成功加载字体: {font_path}")
        return font
    except Exception as e:
        print(f"字体加载失败 {font_path}: {e}")
        # 备选方案：使用默认字体
        try:
            return ImageFont.load_default()
        except:
            return None

def create_meme_list_image(meme_list: List[Dict[str, Any]], 
                          columns: int = 10, 
                          items_per_column: int = 60,
                          max_total_items: int = 1000) -> str:
    """
    创建表情包列表图片
    
    Args:
        meme_list: 表情包列表数据
        columns: 列数
        items_per_column: 每列显示的项目数
        max_total_items: 最多显示的总项目数
    
    Returns:
        str: 生成的图片文件路径
    """
    
    # 提取关键词，只显示第一个关键词
    keywords = []
    for i, meme in enumerate(meme_list):
        if i >= max_total_items:
            break
        
        # 获取第一个关键词 - 如果是中文字体不可用，使用序号代替
        first_keyword = meme.get('keywords', ['未知'])[0] if meme.get('keywords') else '未知'
        keywords.append({
            'index': i + 1,
            'keyword': first_keyword,
            'fallback': f"{i+1:3d}. meme_{i+1}"  # 备选ASCII显示
        })
    
    # 计算实际需要的列数 - 显示所有表情包
    total_items = len(keywords)
    actual_columns = (total_items + items_per_column - 1) // items_per_column
    
    # 设置图片参数
    font_size = 12
    line_height = 16
    column_width = 150  # 缩小列宽
    padding = 15
    header_height = 40
    
    # 计算图片尺寸
    img_width = actual_columns * column_width + padding * 2
    img_height = header_height + items_per_column * line_height + padding * 2
    
    # 创建图片
    img = Image.new('RGB', (img_width, img_height), color='white')
    draw = ImageDraw.Draw(img)
    
    # 加载字体
    font = get_chinese_font(font_size)
    
    if font is None:
        print("无法加载字体")
        # 创建一个简单的错误图片
        error_img = Image.new('RGB', (400, 100), color='white')
        error_draw = ImageDraw.Draw(error_img)
        error_draw.text((10, 30), "无法加载字体", fill='red')
        temp_path = os.path.join(tempfile.gettempdir(), "font_error.png")
        error_img.save(temp_path, 'PNG')
        return temp_path
    
    # 绘制标题
    title = f"📝 可用表情包列表 (共{len(meme_list)}个)"
    title_bbox = draw.textbbox((0, 0), title, font=font)
    title_width = title_bbox[2] - title_bbox[0]
    title_x = (img_width - title_width) // 2
    draw.text((title_x, padding), title, fill='black', font=font)
    
    # 绘制关键词列表
    for i, item in enumerate(keywords):
        col = i // items_per_column
        row = i % items_per_column
        
        x = padding + col * column_width
        y = header_height + padding + row * line_height
        
        # 显示中文内容
        display_text = f"{item['index']:3d}. {item['keyword']}"
        draw.text((x, y), display_text, fill='black', font=font)
    
    # 如果还有更多表情包，添加提示
    if len(meme_list) > total_items:
        remaining = len(meme_list) - total_items
        footer_y = img_height - padding - line_height
        footer_text = f"... 还有 {remaining} 个表情包"
        draw.text((padding, footer_y), footer_text, fill='gray', font=font)
    
    # 保存图片到临时文件
    temp_dir = tempfile.gettempdir()
    temp_file = os.path.join(temp_dir, f"meme_list_{hash(str(meme_list))}.png")
    img.save(temp_file, 'PNG')
    
    return temp_file

def create_meme_category_image(categories: Dict[str, List[str]], 
                             columns: int = 2,
                             max_categories: int = 20) -> str:
    """
    创建表情包分类图片
    
    Args:
        categories: 分类数据 {分类名: [表情包列表]}
        columns: 列数
        max_categories: 最多显示的分类数
    
    Returns:
        str: 生成的图片文件路径
    """
    
    # 设置图片参数
    font_size = 14
    line_height = 20
    column_width = 300
    padding = 20
    header_height = 50
    
    # 准备分类数据
    category_items = []
    for category, memes in list(categories.items())[:max_categories]:
        meme_count = len(memes)
        # 显示前5个表情包，如果超过就显示省略
        if meme_count <= 5:
            meme_str = "  • " + "\n  • ".join(memes)
        else:
            meme_str = "  • " + "\n  • ".join(memes[:5]) + f"\n  ... 还有{meme_count-5}个"
        
        category_items.append(f"📁 {category} ({meme_count}个)\n{meme_str}")
    
    # 计算每列的项目数
    items_per_column = (len(category_items) + columns - 1) // columns
    
    # 计算图片尺寸
    img_width = columns * column_width + padding * 2
    img_height = header_height + items_per_column * 150 + padding * 2  # 每个分类大约150像素高度
    
    # 创建图片
    img = Image.new('RGB', (img_width, img_height), color='white')
    draw = ImageDraw.Draw(img)
    
    # 加载字体
    font = get_chinese_font(font_size)
    if font is None:
        font = ImageFont.load_default()
    
    # 绘制标题
    title = "📂 表情包分类"
    title_bbox = draw.textbbox((0, 0), title, font=font)
    title_width = title_bbox[2] - title_bbox[0]
    title_x = (img_width - title_width) // 2
    draw.text((title_x, padding), title, fill='black', font=font)
    
    # 绘制分类列表
    current_y = header_height + padding
    for i, category_text in enumerate(category_items):
        col = i // items_per_column
        
        if i % items_per_column == 0:  # 新列开始
            current_y = header_height + padding
            
        x = padding + col * column_width
        
        # 分行绘制
        lines = category_text.split('\n')
        for line in lines:
            draw.text((x, current_y), line, fill='black', font=font)
            current_y += line_height
        
        current_y += 10  # 分类间隔
    
    # 保存图片
    temp_dir = tempfile.gettempdir()
    temp_file = os.path.join(temp_dir, f"meme_categories_{hash(str(categories))}.png")
    img.save(temp_file, 'PNG')
    
    return temp_file