# Gemini Mac Bridge

让 Gemini 桌面应用通过一个共享文件夹调用 Mac 上的固定查询。运行时只用 Python 标准库，无需 API Key，也无需开放网络监听端口。独立个人项目，与 Google 无隶属关系。

把要检查的文件副本放在 `Exchange/Work` 下，连接 `Exchange`，就可以向 Gemini 提出这样的请求。

> 阅读 README.txt，找出重复文件和空文件，检查 CSV 中的空值，再看看网页有没有缺失的样式表。请引用检查结果，先不要改原件。

**v2** 增加独立编号请求、CSV 与网页检查、中文目录名和服务自检。仍可用旧的 `request.txt`。详见[操作示例](EXAMPLES.md)。

## 实现思路

Gemini 的任务模式能读写获准的文件夹。用两个文本文件传递请求和结果，就能把模型对自然语言的理解和本机执行分开。只要支持文件读写，其他客户端也能使用同一协议。

```mermaid
sequenceDiagram
    participant G as Gemini 任务
    participant X as Exchange 文件夹
    participant P as Start.command
    participant M as macOS
    G->>X: 写入 request-demo01.txt
    P->>X: 连续两次检查文件是否稳定
    P->>P: 验证代号、长度和数量
    P->>M: 按固定参数调用本机工具
    M-->>P: 输出与退出状态
    P->>X: 原子替换 result-demo01.txt
    G->>X: 核对编号和完成标记
```

[Start.command](Start.command) 使用文件锁避免同一目录重复启动，拒绝符号链接和多重硬链接请求。它先校验整批代号，再去重执行。结果先写临时文件，再原子替换。长任务会发布进度。[文件收发模块](bridge_io.py) 在空闲时每 0.35 秒扫描一次，按修改时间依次处理稳定请求。正在执行的磁盘扫描可能延迟后续请求。

### 两种文件协议

| 使用场景 | 输入文件 | 单行内容示例 | 输出文件 |
| --- | --- | --- | --- |
| 多个任务一起提交 | `request-demo01.txt` | `arch disk` | `result-demo01.txt` |
| 兼容旧版，一次一单 | `request.txt` | `@demo02 arch disk` | `result.txt` |

- 编号使用 1 至 40 个英文字母、数字、短横线或下划线。建议只用小写，每次换新编号。正文可带同名 `@编号`。UTF-8 纯文本允许 BOM，单行最多 512 字节、12 个查询代号。
- 不同文件可以连续提交，按编号核对结果。请留存至多 128 个独立请求文件，达到上限后将完成的请求和结果一起移至 Exchange 外归档。旧版共用文件仍可能被后一次写入覆盖。
- `.bridge-state.json` 在共享目录外记录文件元数据，防止重启时重复执行未更改的请求。若中途关机，请先检查实际效果，再换新编号重试。不要依赖编号做身份认证。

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
printf '%s\n' 'doctor arch time' > Exchange/request-demo01.txt
sleep 2
cat Exchange/result-demo01.txt
```

首行应包含 `@demo01` 和 UTC 时间，自检应显示 v2 在线，架构和时间应分别显示 `exit=0`，末行应为「查询结束」。[客户端协议](Exchange/README.txt) 也说明了如何处理拒绝、超时和旧结果。

## 支持哪些任务

| 代号 | 用途与限制 |
| --- | --- |
| `help doctor` | 列出查询，检查服务、工作目录和已占用的编号数量 |
| `files` | 列出 Work 中的文件大小、空文件、内容相同的非空文件组 |
| `csvcheck` | UTF-8 逗号分隔表的重复整行、缺失单元格、列数异常和空行检查 |
| `webcheck` | 查找静态 HTML 中的本地资源和常见 CSS url() 引用，报告缺失、站点根路径和外部引用 |
| `version arch time uptime cpu cores ram memory load` | 系统版本、架构、时间、运行时长、芯片、核心、内存和负载 |
| `disk apps home library large` | 分别查看可用空间、应用、主目录、资源库和大文件 |
| `storage` | 汇总以上五项。大文件限定主目录下四层内、超过 500 MiB 的前 20 项。权限受限时统计可能偏小 |
| `network route` | 已启用接口与系统路由判断，不能据此断定互联网可用 |
| `git python dev` | 版本及常见开发工具、MySQL 服务和本机容器。依赖本机已安装的工具，部分检查针对 Apple Silicon Homebrew |
| `bookcheck` | 可选示例。对本机 18089 端口的图书系统执行 9 项固定 GET 检查，仅返回状态和汇总数据。仓库不包含该业务系统 |

### 工作副本与限制

[文件检查模块](work_checks.py) 只对 `Exchange/Work` 做只读检查。首次使用时自行建立该目录。只放愿意与 Gemini 共享的文件副本，避免复制数据库、密钥和私有配置。

- 同一批次共用一次扫描，最多 250 个目录项、6 层、每个文件 2 MiB，总计读取 16 MiB。跳过隐藏项目、依赖或编译目录、符号链接和多重硬链接。单个检查的报告超过 32 KiB 会截断。
- CSV 首行为表头，最多 2 万条数据行，重复行比较所有字段。相同订单号对应两条不同记录时，需要再按业务规则核对。不能直接解析 xlsx。
- 网页检查最多处理 500 项，按相对路径和大小写精确匹配，不发起网络请求、不运行 JS、不验证实际布局。动态加载、模块导入、内联样式及复杂 CSS 语法可能漏报。浏览器预览仍有必要。

### 创建空目录

单独发送 `@p01 plan my-project`，核对预览后，用新编号加上返回的 `create` 行。名称允许常用汉字、英文字母、数字、空格、短横线和下划线，首字符为汉字、字母或数字，最长 63 字符。预览 180 秒有效，不能覆盖已有项目。创建目录与授权访问是两件事，写代码时仍要在 Gemini 内单独批准项目文件夹。**同一客户端能完成两步，预览不能替代人工授权。**

### 自定义命令的两次确认

后台服务忽略 `shell.txt`。文件首行须使用 `# job01` 格式的唯一英文数字编号，可含短横线或下划线，编号最多 64 字符，脚本最多 4096 字节。如需执行自定义命令，用户手动启动 [Review.command](Review.command)，先检查完整命令和引用的脚本，再输入随机确认码。脚本在仓库根目录以当前用户权限运行 zsh。核对输出后输入 `SEND` 才会写入 `shell-result.txt`，至多返回 32 KiB。按回车取消本次确认。未分享时可能仍留有上次结果，请核对开头的 `@job01`、时间和退出码。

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

### 从旧版升级

退出之前的前台实例或停用旧版服务，先把之前的请求和回复移到共享目录外备份。首次升级尚无本地处理记录，遗留请求可能会重新执行。保留本地修改后在克隆目录执行 `git pull --ff-only`，或将 `Start.command`、`Review.command`、`bridge_io.py`、`work_checks.py` 和 `Exchange/README.txt` 一起更新。重新启动后提交 `doctor` 检查版本。

## 权限与排查

- 任何能写入 Exchange 的程序都能触发自动查询和空目录操作。不要把它放到多人共享盘，也不要共享脚本所在目录。只使用可信的本机工具和项目。
- 磁盘查询可能暴露文件名，开发环境查询可能暴露路径、容器名和版本。共享前评估这些信息能否交给模型。请求、输出和审核记录会保留在本机，已通过 .gitignore 排除。
- 编号不变时先检查是否选中了正确的 Exchange、服务是否运行、上次扫描是否结束。若后台无法访问目录，可先在前台运行排查 macOS 访问权限。
- 运行 `/usr/bin/python3 -m unittest -v` 可在隔离的临时主目录验证多请求、重启、错误恢复、目录创建、文件检查和人工审核。审核测试只在专用伪终端执行固定的 printf 样例。
