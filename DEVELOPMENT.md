# 开发说明

## 文件职责

| 文件 | 职责 |
| --- | --- |
| `main.py` | 插件生命周期、用户命令、管理员命令、参数校验和发送结果 |
| `routing.py` | 命令别名、原生正则表达式、消息文字与聊天范围 |
| `config.py` | 配置模型、API 地址及数字范围校验 |
| `api.py` | HTTP 客户端、API 数据模型、multipart 图片提交与 API 错误 |
| `manager.py` | 表情目录索引、搜索、目录缓存、黑白名单持久保存 |
| `media.py` | AstrBot 图片读取、引用消息图片与用户头像 |
| `_conf_schema.json` | AstrBot WebUI 配置表单 |

入口继承 `Star`，通过构造函数接收 `Context` 和 `AstrBotConfig`。`initialize()` 读取本地状态，按配置选择是否刷新 API 目录，并为已加载目录注册表情命令；`terminate()` 移除动态表情命令并关闭 HTTP 客户端。

## 消息与权限

基础功能在 `main.py` 中使用 `filter.regex` 分别注册 18 个处理函数。每项功能的别名放在同一个正则表达式中。7 个管理处理函数分别附带 `filter.permission_type(filter.PermissionType.ADMIN)`。

目录加载后，按表情模板调用原生 `filter.regex` 装饰器注册动态制作处理函数，每个模板包含其标识及关键词别名。函数闭包绑定当前插件实例，注册信息使用 `main.py` 的模块路径，并加入插件的处理函数清单。动态函数在 `initialize()` 或命令运行期间注册，已绑定当前实例，只接收事件参数。

刷新目录时，通过管理器回调移除旧动态规则并注册新规则。卸载时同步清理规则及处理函数清单。基础命令在导入阶段完成注册，帮助命令独立于 API 目录加载。

任意命令接受可选的 `/` 前缀。制作规则排除基础命令和显式制作前缀；有空格的长关键词和短关键词同时匹配时，只处理最长匹配项。制作使用精确关键词，详情及管理命令允许模糊查询名称。

全部处理函数使用协程，通过 `await event.send(result)` 将结果直接交给适配器。发送结束后调用 `event.stop_event()`；发送异常时同样结束事件并交给框架记录。正常结果和错误提示共用这一发送流程。

命令命中、素材读取、补充发送者头像、生成请求和生成完成分别记录 INFO 日志。初始化先读取缓存并按配置刷新目录，完成后统一注册一次表情规则；之后的目录刷新通过回调更新规则。

图片取自 `Image`、引用消息取自 `Reply.chain`、提及取自 `At`，兼容旧版 QQ 官方原始消息提供的 `mentions`。图片通过 `Image.convert_to_base64()` 读取，框架负责处理 URL、文件和 base64；结果通过 `Image.fromBytes()` 发送。

文字参数仅从消息链的 `Plain` 组件提取，其他组件在文字中保留空白分隔。被提及用户通过 `At` 提供头像，框架生成的提及展示文字不计入模板文字数量。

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

表情列表将当前聊天的全部可用表情一次提交给 `memes/render_list`，生成并发送一张完整目录图片。

提交制作请求时始终使用 multipart；图片字段包含文件名，文字和参数字段使用无文件名的表单字段。文字为空时显式提交空文字，由服务端过滤，覆盖服务端默认文字。保留原始图片字节及动画帧。

图片和文字数量在本地校验。随机制作只选择当前聊天启用且数量适用的模板，额外 JSON 参数由 API 的对应参数模型检查。API 请求使用实例内共享客户端及并发信号量，API 地址直接连接，客户端关闭环境代理。

参数错误提示显示表情名称、图片及文字的要求、当前数量和修改方法；数量为零时明确显示无需提供。自动补充的本人头像和默认文字会标明。生成服务拒绝参数时附带同样的用法提示，配置项只控制是否追加接口原始错误。预期的参数错误记录为 WARNING，其他异常保留完整错误日志。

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
