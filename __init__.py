import asyncio
from gsuid_core.sv import SL, SV, Plugins
from gsuid_core.bot import Bot
from gsuid_core.models import Event
from gsuid_core.logger import logger

# 注册插件
Plugins(
    name="GsMemeAPI",
    force_prefix=['表情', 'meme'],
    allow_empty_prefix=False
)

# 创建基础服务
meme_sv = SV(
    name='表情包制作',
    pm=6,
    priority=5,
    enabled=True,
    area='ALL'
)

# 基本测试命令
@meme_sv.on_command('测试表情包')
async def test_meme_plugin(bot: Bot, ev: Event):
    """测试表情包插件是否正常工作"""
    await bot.send("🎨 表情包插件加载成功！\n发送 '初始化表情包' 来初始化插件")

# 创建初始化服务
init_sv = SV(
    name='表情包初始化',
    pm=1,  # 超级用户权限
    priority=5,
    enabled=True,
    area='ALL'
)

@init_sv.on_command(('初始化表情包', '刷新表情包'))
async def init_memes(bot: Bot, ev: Event):
    """手动初始化表情包管理器"""
    await bot.send("正在初始化表情包插件...")
    try:
        # 延迟导入，避免循环导入
        from .config import config, meme_config
        from .manager import meme_manager
        
        await meme_manager.init()
        
        # 重新注册命令
        from .matchers.command import register_meme_commands
        await register_meme_commands()
        
        await bot.send(f"表情包管理器初始化成功！\n已加载 {len(meme_manager.meme_dict)} 个表情包")
        logger.success(f"表情包插件手动初始化完成，已加载 {len(meme_manager.meme_dict)} 个表情包")
    except Exception as e:
        logger.error(f"表情包管理器初始化失败: {e}")
        await bot.send(f"表情包管理器初始化失败：{str(e)}")

# 状态查看服务
status_sv = SV(
    name='表情包状态',
    pm=6,
    priority=5,
    enabled=True,
    area='ALL'
)

@status_sv.on_command('表情包状态')
async def plugin_status(bot: Bot, ev: Event):
    """查看插件状态"""
    try:
        status_text = "🤖 GScore表情包插件状态\n\n"
        status_text += "✅ 插件已加载\n"
        
        try:
            from .config import config
            status_text += f"🌐 API地址: {config.meme_generator_base_url}\n"
            
            # 测试API连接
            from .request import send_request
            await send_request("/", "GET", "JSON")
            api_status = "✅ 正常"
        except Exception:
            api_status = "❌ 连接失败"
        
        status_text += f"🔗 API连接: {api_status}\n"
        
        try:
            from .manager import meme_manager
            meme_count = len(meme_manager.meme_dict)
            status_text += f"📦 表情包数量: {meme_count} 个\n"
        except:
            status_text += f"� 表情包数量: 未初始化\n"
        
        await bot.send(status_text)
        
    except Exception as e:
        logger.error(f"获取插件状态失败: {e}")
        await bot.send("获取插件状态失败!")

logger.success("🎨 GScore表情包插件基础模块加载完成")

# 延迟导入其他功能模块
def load_additional_modules():
    """延迟加载额外模块"""
    try:
        from .matchers import help, search, manage
        logger.info("🔧 额外功能模块加载成功")
    except Exception as e:
        logger.warning(f"🔧 额外功能模块加载失败: {e}")

# 调度延迟加载
try:
    asyncio.get_event_loop().call_later(1, load_additional_modules)
except:
    # 如果事件循环未运行，则在导入时加载
    load_additional_modules()