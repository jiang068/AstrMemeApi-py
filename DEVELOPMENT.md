# 开发说明

## 文件职责

| 文件 | 职责 |
| --- | --- |
| `main.py` | 插件生命周期、用户命令、管理员命令、参数校验和发送结果 |
| `routing.py` | 命令别名、动态关键词匹配、自定义消息过滤器和聊天范围 |
| `config.py` | 配置模型、API 地址及数字范围校验 |
| `api.py` | HTTP 客户端、API 数据模型、multipart 图片提交与 API 错误 |
| `manager.py` | 表情目录索引、搜索、目录缓存、黑白名单持久保存 |
| `media.py` | AstrBot 图片读取、引用消息图片与用户头像 |
| `_conf_schema.json` | AstrBot WebUI 配置表单 |

入口继承 `Star`，通过构造函数接收 `Context` 和 `AstrBotConfig`。`initialize()` 读取本地状态，按配置选择是否刷新 API 目录；`terminate()` 解除过滤器引用并关闭 HTTP 客户端。

## 消息与权限

使用 `filter.custom_filter` 注册两个入口：普通命令与管理命令。管理入口额外使用 `filter.permission_type(filter.PermissionType.ADMIN)`。两个入口匹配的命令集合相互独立。

过滤器只接受明确的管理命令、普通命令、显式制作前缀或已加载的表情关键词。关键词按长度递减匹配，后方需要空白或消息结束。静态命令优先，制作匹配使用精确关键词；详情及管理命令允许模糊查询名称。

关键词索引在目录刷新时更新，过滤器持续读取同一个管理器，刷新过程无需重复注册事件处理器。任意命令接受可选的 `/` 前缀。匹配后调用 `event.stop_event()`。

图片取自 `Image`、引用消息取自 `Reply.chain`、提及取自 `At`，兼容旧版 QQ 官方原始消息提供的 `mentions`。图片通过 `Image.convert_to_base64()` 读取，框架负责处理 URL、文件和 base64；结果通过 `Image.fromBytes()` 发送。

获取头像时，优先使用 AstrBot 的 `sender_avatar` 与事件提供的 `get_user_info()`。旧版适配器缺少用户信息方法时，QQ 官方使用平台实例的 AppID 和用户 OpenID，OneBot 使用数字 QQ 头像地址。OpenID 始终保留字符串。

聊天管理范围使用平台实例 ID、聊天类型、原始群 ID 或用户 ID 组合，群 ID 通过 `event.get_group_id()` 获取。

## API 与数据

对接原项目使用的 Python 版 meme-generator 路由：

| 请求 | 用途 |
| --- | --- |
| `GET /memes/keys` | 获取目录标识 |
| `GET /memes/{key}/info` | 获取模板和参数要求 |
| `POST /memes/{key}/` | 提交 `images`、`texts`、JSON 字符串 `args` |
| `POST /memes/render_list` | 生成中文列表图片 |
| `GET /memes/{key}/preview` | 获取预览图片 |

提交制作请求时始终使用 multipart；图片字段包含文件名，文字和参数字段使用无文件名的表单字段。文字为空时显式提交空文字，由服务端过滤，覆盖服务端默认文字。保留原始图片字节及动画帧。

图片和文字数量在本地校验。随机制作只选择当前聊天启用且数量适用的模板，额外 JSON 参数由 API 的对应参数模型检查。API 请求使用实例内共享客户端及并发信号量，API 地址直接连接，客户端关闭环境代理。

数据目录取自 `astrbot.core.utils.astrbot_path.get_astrbot_data_path()`。`catalog.json` 保存 API 目录，`rules.json` 保存管理模式及聊天名单。JSON 使用标准库解析，API 模型和持久数据使用 Pydantic 校验。写入在后台线程中执行，同目录写入完成后替换目标文件；目录刷新与规则修改使用同一个异步锁。

目录刷新成功后保存并更新内存索引，失败时报告当前操作错误。HTTP 错误及 API 自定义错误会传到命令入口记录并反馈。

## 发布

将本目录作为独立仓库根目录，保留全部 Python 模块、`metadata.yaml`、`_conf_schema.json` 和 `requirements.txt`。创建远程仓库后，在 `metadata.yaml` 添加实际的 `repo` 地址；后续更新时递增 `version`。用户在 AstrBot 面板填写该仓库地址安装，依赖由 AstrBot 管理。

## 参考

- [原 GsCore 插件](https://github.com/jiang068/GsMemeApi-py)
- [AstrBot 插件开发](https://docs.astrbot.app/dev/star/plugin-new.html)
- [AstrBot 消息事件](https://docs.astrbot.app/dev/star/guides/listen-message-event.html)
- [AstrBot 发送消息](https://docs.astrbot.app/dev/star/guides/send-message.html)
- [AstrBot 配置](https://docs.astrbot.app/dev/star/guides/plugin-config.html)
- [Python 版 meme-generator API 路由](https://github.com/MemeCrafters/meme-generator/blob/v0.1.11/meme_generator/app.py)
