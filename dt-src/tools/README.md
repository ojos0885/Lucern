# 本地维护与源码交付工具

本目录将原机的备份和验收工具纳入源码版本管理。维护时以这里的脚本为准，再将已验证的脚本复制到运行 HOME 的 `tools/`；不要把用户数据或密钥复制进源码仓库。

## 从源码启动

推荐与本次回归一致的 Windows、Python 3.13、Node.js 22。解压源码后，在 `source/` 目录创建独立环境。安装需要网络；本源码包不包含 Python/Node 运行时、模型权重或依赖二进制包。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -c requirements/windows-py313-runtime-constraints.txt -e .
cd web
npm ci
npm run build
cd ..
$env:DEEPTUTOR_HOME = 'C:\DeepTutor-local-home'
New-Item -ItemType Directory -Force -Path "$env:DEEPTUTOR_HOME\tools" | Out-Null
Copy-Item tools/dt-backup.py,tools/dt-accept.py,tools/dt-accept-cases.json "$env:DEEPTUTOR_HOME\tools\"
.\.venv\Scripts\python.exe -m deeptutor start
```

使用可编辑安装（`-e .`）让启动器能够找到同一份源码的`web/`目录。约束文件记录本次原机依赖版本，只用于 Windows/Python 3.13 的复现参考，不是跨平台锁文件。其他系统按 `pyproject.toml` 安装。模型、解析器及知识库需在新实例独立配置；用户自己的教材、认证数据库、API密钥和索引不在源码包中。启动过程与端口说明参见仓库主README。

## 备份

```powershell
python tools/dt-backup.py --home C:\DeepTutor-local-home export --no-secrets
python tools/dt-backup.py verify backup.zip
python tools/dt-backup.py restore backup.zip --into C:\DeepTutor-restore-check
```

以 `python tools/dt-backup.py --help` 及各子命令帮助为准。先在新的空目录演练，再核对业务数据。正式覆盖恢复必须显式选择apply流程；不要把真实HOME作为测试目录。脱敏备份不保留登录凭据，恢复后需重新设置认证和模型连接。

本工具备份学习数据和已知持久状态，不是整套安装迁移。覆盖原工作区、多工作区 `user/workspaces`、每用户数据、伙伴组、归档、知识库、记忆、计划任务、质量复核、账户授权、根目录及工作区内的 SQLite 数据库，以及 `system/audit/usage.jsonl` 操作历史。SQLite 使用一致性快照，包含已提交但尚在 WAL 的记录；归档不带 WAL/SHM 临时文件。

`user/.runtime` 中的工作区注册表、迁移恢复快照、会话工作目录、任务板、演示资料和知识库移动别名属于持久数据，会随备份保存。恢复到新目录时同步改写注册表 JSON 字段、迁移日志及普通配置中的原目录引用，保留用户和工作区标识，并重建已注册的空工作区。注册了数据目录以外的工作区、目录缺失或仍有迁移锁时，导出会明确拒绝；需先完成迁移或为外部工作区单独安排备份。

前端运行副本、解析缓存、进程租约、运行日志和浏览器配置不进入归档。`system/user-secrets` 与 `system/user-mcp` 可能保存私有凭据，不在学习备份范围内，需另行私有备份；`system/indexes` 在本版本没有发现写入者，也未纳入。未来新增系统目录和审计格式需重新评估，具体排除项见归档 `manifest.excluded`。

`--no-secrets` 对所有纳入的 JSON/YAML/JSONL 配置和注册表已知凭据字段递归脱敏，并省略认证签名密钥；恢复后需要重新配置登录与模型连接。用户写在自由文本、教材或自定义字段中的敏感内容不保证自动识别，分享前仍需检查归档内容。

## 固定问答自动检查

```powershell
python tools/dt-accept.py --dry-run
python tools/dt-accept.py --only A14,A15 --kb your-test-kb --model-tag provider-model-version --corpus-tag parser-index-version --keep-sessions
```

每道题要求末尾“最终答案”段给出JSON：`{"page":{"basis":"printed","number":整数},"answers":{字段名:"完整结果字符串"}}`。使用PDF物理页号时basis为`pdf`。问题会给出每个字段的含义，按字段逐一匹配完整值，所有必答部分都必须通过；交换偏导变量、遗漏小问、给正确公式追加错误项均不能通过。页号只检查明确基准的整数，工具输出不能充当答案。公式使用问题要求的普通ASCII写法，保留运算符和分组。

报告分别保留PASS、FAIL、ERROR和SKIP，每次重试和首次状态都保留。PASS表示固定自动断言通过，不能证明所有推导或额外教学解释正确；等价但未收录的公式写法也可能需要人工复核。报告旁的`.meta.json`记录评估器、案例哈希和模型/解析索引标签。运行会使用配置的模型服务，可能产生调用费用。

## 生成冻结源码包

```powershell
python tools/build-handoff.py --out C:\Deliveries\DeepTutor-source.zip
```

打包当前Git工作树的完整源码，包含未提交源码、新增工具与测试、Python依赖元数据和前端lockfile。排除真实数据、密钥配置、构建缓存和依赖目录；输出路径必须在源码树外，已有同名包不会被覆盖。包内manifest逐文件记录SHA-256，生成后验证ZIP和条目哈希。
