# Ubuntu_environment

Ubuntu 桌面环境的可复用配置。

| 想做什么 | 从这里开始 |
| --- | --- |
| 在 Ubuntu 用 `towin` 发给 Windows，单按 F11 取回文字、图片和文件 | [双向剪贴板与自动重连](双机协作/Windows/README.md) · [安装脚本](双机协作/Windows/install.py) |
| 用 `to3`、`from3` 双向传文字、图片、文件和文件夹 | [安装与用法](双机协作/README.md#双向传文字图片和文件) · [安装脚本](双机协作/install-clip3.sh) |
| 在工作站截图，回到笔记本按 F10 取图、Ctrl+V 粘贴 | [两台 Ubuntu 之间传截图](双机协作/README.md) · [取图脚本](双机协作/shot.py) |
| 换机恢复常用软件，选择 FlClash、输入法和在线翻译工具 | [常用软件清单](常用软件.md) |
| 解决 WPS 文档、公式和幻灯片字体缺失 | [WPS 字体安装与验证](WPS字体/README.md) |
| WPS 演示导出 PDF 缺字、重叠或覆盖后丢失内容 | [换机指令、安装与实测](WPS导出PDF/README.md) · [一键配置](WPS导出PDF/setup.sh) |
| 右键新建 .md、.txt、.docx，排查改后缀不生效 | [新建文档与修改后缀](环境修复/2026-12-23_Ubuntu右键新建文档与修改后缀.md) · [安装模板](环境修复/install-document-templates.py) |
| 蓝牙打不开，或索尼 XM5 能连上却听不到腾讯会议 | [蓝牙与会议音频排查](环境修复/2026-12-17_Ubuntu蓝牙打不开与索尼XM5腾讯会议无声.md) |

**交给新 AI 配置双机时**，把[双机协作说明](双机协作/README.md)开头的指令发给它，说明哪台是工作站、哪台是笔记本，以及需要双向传输、F10 取图还是两者都需要。说明中包含轻量下载方法，可跳过字体包。

## [WPS 演示导出 PDF](WPS导出PDF/README.md)

换 Ubuntu 时，可以把下面一段直接发给新 Codex。无需安装 Skill。

> 请按 https://github.com/JMtomorro/Ubuntu_environment 的 WPS导出PDF/README.md 配置这台 Ubuntu。核对原生 WPS 和依赖，复用或完整克隆仓库，用桌面用户执行 bash WPS导出PDF/setup.sh，验证三款字体、真实 WPS 导出和右键同名覆盖。用临时测试稿确认两种渲染器都能显示六行中文，再报告结果。保留现有文档及未保存的工作，不上传个人文件。

平时从桌面重开 WPS 后可直接导出。重要演示稿先按 Ctrl+S，再右键 PPTX，选择 **脚本 → WPS 校验导出 PDF（覆盖同名）**。校验通过后才写入同名 PDF。详见[适用范围和排查方法](WPS导出PDF/README.md#维护和排查)。

## [WPS 办公字体](WPS字体/README.md)

适用于 Ubuntu 24.04。安装后同一用户可以长期使用，重新打开 WPS 即可生效。其他使用 Fontconfig 的应用也会读取这些字体。

```bash
git clone https://github.com/JMtomorro/Ubuntu_environment.git
cd Ubuntu_environment/WPS字体
/usr/bin/python3 install.py install
```

[安装说明](WPS字体/README.md) 包含微软字体的可选安装步骤、原有字体恢复、验证和卸载方法。[字体兼容对应表](WPS字体/字体兼容对应表.tsv) 列出文档字体名及对应的实际字形。

如需[恢复表彰大会新增的 25 个字体文件](WPS字体/README.md#表彰大会字体恢复)，请在重装前另存恢复密钥。个人字体以加密分卷备份，普通安装会跳过这些分卷。仓库不含密钥或个人文档。请按各字体的许可使用。
