# Copilot/VS .vs 日志提取 GUI

本工具用于从指定根目录下批量提取 VS/VS Code 在 `.vs/**/copilot*` 目录产生的以 GUID 命名的会话文件，自动修复乱码并格式化为可读 Markdown，按创建日期归档，并可一键聚合成总文档。

## 功能
- 扫描根目录下所有子项目的 `.vs/**/copilot*` 目录中以 GUID 命名的文件
- 自动修复 UTF-8/GBK 混编码并可选过滤不可读字符
- 解析并排版为结构化 Markdown，按“文件创建日期”归档到子文件夹
- 将所有 Markdown 聚合为一个总文档（可按名称或修改时间排序）
- 支持日期范围筛选（开始/结束）

## 运行环境
- Python 3.8+
- 依赖：PyQt5（GUI），同目录下的 `text_tools.py` 与 `aggregate_markdown.py`

安装依赖（如未安装）：

```pwsh
python -m pip install --upgrade pip
python -m pip install PyQt5
```

## 启动
在项目根目录执行：

```pwsh
python .\copilot_chat_gui.py
```

启动后会出现“Copilot/VS .vs 提取与聚合”窗口。

## 使用说明
1. 根路径：选择需要扫描的源码根目录（会递归查找 `.vs/**/copilot*`）
2. 输出目录：生成的 Markdown 会按日期归档保存到此目录下
3. 聚合输出(文件)：聚合后的总文档文件名（相对路径将写入到“输出目录”内）
4. 选项：
   - 编码偏好：混合编码冲突时优先使用的编码（utf8/gbk）
   - 过滤不可读字符 (-F)：剔除不可见/控制字符（保留换行/制表符）
   - 聚合排序：聚合时按文件名或修改时间排序
5. 文件创建日期范围：仅处理创建日期在范围内的文件
6. 按钮：
   - 扫描并转换：仅扫描并生成分散 Markdown
   - 聚合 Markdown：仅对既有 Markdown 执行聚合
   - 一键处理：先扫描转换，再执行聚合

## 输出结构
- 转换后的文件：`<输出目录>/<YYYY-MM-DD>/<GUID>.md`
- 聚合文件：在“聚合输出(文件)”指定的位置，默认 `AGGREGATED.md`

> 说明：日期筛选与归档均使用“文件创建日期”。

## 注意事项
- 仅处理路径中包含 "copilot" 的 `.vs` 目录文件。
- 若扫描结果为空，确认日期范围是否正确，以及实际是否存在 `.vs/**/copilot*` 目录与 GUID 文件。
- Windows 下建议用 PowerShell 启动，路径包含中文/空格均可。

## 可选：打包为单文件可执行程序
如需分发给无 Python 环境的机器，可使用 PyInstaller（需自行安装）：

```pwsh
python -m pip install pyinstaller
pyinstaller -F -w .\copilot_chat_gui.py
```

打包产物位于 `dist/` 目录。

## 许可证
本项目使用 MIT 许可证，见 `LICENSE`。
