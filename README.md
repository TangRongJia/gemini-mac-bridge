# Gemini Mac Bridge

让 Gemini 桌面应用通过一个共享文件夹调用 Mac 上的固定查询。运行时只用 Python 标准库，无需 API Key，也无需开放网络监听端口。独立个人项目，与 Google 无隶属关系。

例如，在 Gemini 里问「我的 Mac 是什么架构，现在有多少磁盘空间？」。Gemini 写入 `@demo01 arch disk`，Mac 执行两条预先定义的命令，Gemini 核对编号和结果后再回答。

## 实现思路

Gemini 的任务模式能读写获准的文件夹。用两个文本文件传递请求和结果，就能把模型对自然语言的理解和本机执行分开。只要支持文件读写，其他客户端也能使用同一协议。

```mermaid
sequenceDiagram
    participant G as Gemini 任务
    participant X as Exchange 文件夹
    participant P as Start.command
    participant M as macOS
    G->>X: 写入 request.txt，附唯一编号
    P->>X: 每 0.5 秒检查请求
    P->>P: 验证代号、长度和数量
    P->>M: 按固定参数调用本机工具
    M-->>P: 输出与退出状态
    P->>X: 原子替换 result.txt
    G->>X: 核对编号和完成标记
```

[Start.command](Start.command) 使用文件锁避免同一目录重复启动，拒绝符号链接和多重硬链接请求。它先校验整批代号，再去重执行。结果先写临时文件，再原子替换。长任务会发布进度。**这是单请求通道**，并发覆盖可能丢单，编号仅用于匹配结果。重启时会重新读取留在目录里的请求。

## 五分钟试用

需要 macOS、可执行的 `/usr/bin/python3`（建议 3.9 以上）以及支持本机文件夹的 Gemini 任务模式。先确认 Python 可用。缺少 Apple 命令行开发工具时可运行 `xcode-select --install`。

```bash
git clone https://github.com/TangRongJia/gemini-mac-bridge.git
cd gemini-mac-bridge
/usr/bin/python3 --version
./Start.command
```

1. 保持终端开启，在 Gemini 新建任务，连接克隆目录下的 **Exchange**，仅共享该子目录。
2. 复制下面的提示词。在没有 Gemini 的情况下，也可以手动写文件测试。
3. 关闭服务时，在终端按 Control+C。停止后客户端仍能写文件，但不会收到新结果。

> 先阅读 Exchange/README.txt。用新的请求编号查询本机架构和磁盘空间，核对编号和结束标记，引用实际输出。如果超时，请直接说明。

在仓库目录的另一个终端验证：

```bash
printf '%s\n' '@demo01 arch time' > Exchange/request.txt
sleep 2
cat Exchange/result.txt
```

首行应包含 `@demo01` 和 UTC 时间，两个查询应分别显示 `exit=0`，末行应为「查询结束」。[客户端协议](Exchange/README.txt) 也说明了如何处理拒绝、超时和旧结果。

## 支持哪些任务

| 代号 | 用途与限制 |
| --- | --- |
| `help` | 列出可用查询 |
| `version arch time uptime cpu cores ram memory load` | 系统版本、架构、时间、运行时长、芯片、核心、内存和负载 |
| `disk apps home library large` | 分别查看可用空间、应用、主目录、资源库和大文件 |
| `storage` | 汇总以上五项。大文件限定主目录下四层内、超过 500 MiB 的前 20 项。权限受限时统计可能偏小 |
| `network route` | 已启用接口与系统路由判断，不能据此断定互联网可用 |
| `git python dev` | 版本及常见开发工具、MySQL 服务和本机容器。依赖本机已安装的工具，部分检查针对 Apple Silicon Homebrew |
| `bookcheck` | 可选示例。对本机 18089 端口的图书系统执行 9 项固定 GET 检查，仅返回状态和汇总数据。仓库不包含该业务系统 |

### 创建空目录

单独发送 `@p01 plan my-project`，核对预览后，用新编号加上返回的 `create` 行。名称只能含英文字母、数字、短横线和下划线，首字符为字母或数字，最长 63 字符。预览 180 秒有效，不能覆盖已有项目。创建目录与授权访问是两件事，写代码时仍要在 Gemini 内单独批准项目文件夹。**同一客户端能完成两步，预览不能替代人工授权。**

### 自定义命令的两次确认

后台服务忽略 `shell.txt`。如需执行自定义命令，用户手动启动 [Review.command](Review.command)，先检查完整命令和引用的脚本，再输入随机确认码。脚本在仓库根目录以当前用户权限运行 zsh。核对输出后输入 `SEND` 才会写入 `shell-result.txt`，至多返回 32 KiB。按回车取消本次确认。未分享时可能仍留有上次结果。

**人工执行没有沙箱。** 命令执行时已可修改文件或联网，取消分享不能撤销这些操作。不要运行不理解的命令或将审核脚本接入自动启动。

## 登录时启动（可选）

先停止前台实例，在固定位置执行以下命令。[service.py](service.py) 会根据当前目录生成用户 LaunchAgent，不覆盖同名配置。移动仓库前先卸载。

```bash
/usr/bin/python3 service.py install
/usr/bin/python3 service.py status
# 不再需要登录启动时执行
/usr/bin/python3 service.py uninstall
```

服务名为 `local.geminitools.queries`。卸载只移除当前目录注册的配置，保留文件。如果已经使用旧版 GeminiTools，请沿用原服务或先停用旧版，避免混用两个 Exchange。

## 权限与排查

- 任何能写入 Exchange 的程序都能触发自动查询和空目录操作。不要把它放到多人共享盘，也不要共享脚本所在目录。只使用可信的本机工具和项目。
- 磁盘查询可能暴露文件名，开发环境查询可能暴露路径、容器名和版本。共享前评估这些信息能否交给模型。请求、输出和审核记录会保留在本机，已通过 .gitignore 排除。
- 编号不变时先检查是否选中了正确的 Exchange、服务是否运行、上次扫描是否结束。若后台无法访问目录，可先在前台运行排查 macOS 访问权限。
- 运行 `/usr/bin/python3 -m unittest -v` 可在隔离的临时主目录验证批量查询、非法输入、创建预览、重复提交和自定义脚本隔离。
