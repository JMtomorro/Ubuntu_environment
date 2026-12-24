# WPS 办公字体 · Ubuntu 24.04

为当前用户安装一次，之后重新登录、重启电脑和打开新文档时都能使用。WPS 文字、演示、表格和其他使用 Fontconfig 的应用共享字体。本仓库没有开机任务，不修改文档，不需要以管理员身份运行脚本。

## 快速安装

从 GitHub 下载并完整解压仓库，或用 Git 克隆。在 `WPS字体` 目录下打开终端。建议预留 2 GB 可用空间。依赖 Ubuntu 桌面版自带的 Python 3、fontconfig、apt 和 dpkg。

```bash
/usr/bin/python3 install.py install
/usr/bin/python3 install.py verify
```

默认解包仓库字体，并从 Ubuntu 软件库获取 Wine 兼容字体、文泉驿正黑、OpenSymbol 和 LyX 数学字体。只提取字体，不注册系统软件包。若暂时不能联网，可用 `/usr/bin/python3 install.py install --offline` 先装仓库里的字体，验证时也加上 `--offline`。联网后可以重复执行普通安装。

**保存文档并完全退出 WPS，包括后台窗口，再重新打开。** 新文档可以直接选择已装字体。已有文档会按指定名称匹配。文件夹可以移动或删除，建议保留仓库供后续验证和卸载。

## 表彰大会字体恢复

此项仅供持有密钥且有权使用这些字体的用户恢复个人备份。普通安装会跳过加密分卷，原有用法不变。

**重装前**，请将 `表彰大会字体恢复密钥.txt` 单独保存在系统盘以外的安全位置。密钥不在仓库里。也可以将整个本地“常用办公字体包”复制到移动硬盘，在该文件夹内运行 `/usr/bin/python3 字体管理.py install`，无需解密。

**重装后**，请完整下载仓库，确保系统中有 `gpg`。在 `WPS字体` 目录里执行以下命令，把示例路径换成密钥文件的位置。无需在命令行输入密钥内容。

```bash
/usr/bin/python3 install.py install --offline --awards-key "/路径/表彰大会字体恢复密钥.txt"
/usr/bin/python3 install.py verify --offline --awards-key "/路径/表彰大会字体恢复密钥.txt"
```

离线模式覆盖 211 个基础文件和本次新增的 25 个文件。系统已提供且校验一致的历史文件会跳过。已有基础字体时可以直接补装。需要 Ubuntu 在线组件时去掉 `--offline`，也可以按需组合下方可选参数。安装时脚本先校验分卷，再用 GnuPG 在临时目录中解密，逐项比对文件大小和 SHA-256。验证命令只核对已安装的文件与配置。

- 新增 16 个 Windows 和 Office 字体文件、方正小标宋简体及 8 个演示字体文件。原始文档和密钥均未上传。
- 汉仪尚巍手书W、汉仪颜楷简、汉仪书魂体简、演示镇魂行楷仅覆盖原演示文稿嵌入的部分字符。编辑新文字时可能需要完整版。其余演示字体包括优设标题黑、演示流云楷、演示创黑FLY Heavy、禹卫书法行书简体。
- 新字体安装到 `~/.local/share/fonts/HUST-Awards`。同批安装的 [78-hust-awards.conf](78-hust-awards.conf) 补全中文名称，解除原兼容配置中与宋体、楷体、黑体、等线、微软雅黑、Calibri、华文中宋、方正小标宋简体等同名的映射。安装后请完全退出并重开 WPS。

## 微软字体（可选）

请分别阅读 [微软核心字体许可](许可/微软核心字体许可.txt) 和 [Aptos 官方下载及许可入口](https://www.microsoft.com/en-us/download/details.aspx?id=106087)。只有接受相应许可时才使用对应参数。两个选项可以单独使用。

```bash
/usr/bin/python3 install.py install --accept-core --accept-aptos
/usr/bin/python3 install.py verify --accept-core --accept-aptos
```

- `--accept-core` 从 11 个完整原始安装包中提取 30 个字体文件，含 Arial、Times New Roman、Courier New、Verdana、Georgia、Comic Sans MS、Impact、Trebuchet MS、Andale Mono、Arial Black 和 Webdings。脚本用 Ubuntu 提供的 SHA-256 核对每个原始包，仅调用 cabextract 解压，不运行 EXE。缺少解压工具时会临时从 Ubuntu 下载。原始包须保留完整许可和版权声明，不可用于营利分发。
- `--accept-aptos` 从微软官方地址获取 Aptos 系列的 28 个文件，含 Display、Mono、Narrow 和 Serif。若官方地址变动，可加 `--aptos-zip "/路径/Microsoft Aptos Fonts.zip"` 指向同一版本的原包。离线使用以上两项需要准备好原包并预装 cabextract。
- 验证命令的参数应与安装命令一致。显示的总数是整个备份清单，本次所选缺少 0 项表示所选组件已到位。未选组件可能显示系统默认的替代字体。

## 原有字体与个人备份

按安装记录和用户字体目录整理，共登记 319 个文件。包括 252 个办公字体文件、42 个此前加装的文件和 25 个表彰大会字体文件。同一字族的粗体、斜体等可能分别计数。清单不包括 Ubuntu 基础字体或应用内部的网页图标资源。

| 来源 | 文件数 | 恢复途径 |
| --- | ---: | --- |
| 仓库内字体档案 | 211 | 默认安装，含思源、Fandol、霞鹜文楷、Noto CJK 扩展字重、文泉驿微米黑、文鼎、IPA、Carlito、Caladea、Selawik、Inter、TeX Gyre 及 11 个此前加装的演示字体等 |
| Ubuntu 软件库 | 19 | 默认联网补齐，已安装且哈希相同的历史文件会跳过 |
| 微软核心字体 | 30 | 接受许可后从原始安装包提取 |
| Aptos | 28 | 接受许可后从微软获取 |
| 表彰大会演示字体 | 25 | 仅通过 [个人加密备份](#表彰大会字体恢复) 恢复，密钥另存 |
| WPS 与个人专用字体 | 6 | 4 个随 WPS 安装，另有 Slidexiaxing-Regular 和 JMTalkBrush 未确认再分发授权，只在个人备份中保留 |

如需恢复最后 6 个文件，请先安装对应版本的 WPS，再按你持有的许可，从个人完整备份的“此前加装”目录导入。脚本只按清单查找这 6 个文件，不上传任何本地内容。不要把个人备份放入 Git 工作区。

```bash
/usr/bin/python3 install.py install --accept-core --accept-aptos --local "/路径/常用办公字体包/此前加装"
```

## 默认安装的字形与版式

[字体兼容对应表](字体兼容对应表.tsv) 列出 161 个常见名称。下表适用于未启用表彰大会补充包的默认配置。兼容映射不改变字体文件，也不将字体嵌入文档。部分映射还依赖 Ubuntu 桌面版的 Noto、Liberation 等基础字体。

| 文档字体 | 本机兼容字形 |
| --- | --- |
| 宋体、仿宋、楷体、黑体（含常见 GB2312 名称） | FandolSong、FandolFang、FandolKai、FandolHei |
| 微软雅黑、等线 | Source Han Sans SC |
| 华文中宋、方正小标宋 | Source Han Serif SC SemiBold |
| Calibri、Cambria | Carlito、Caladea |
| Segoe UI、Consolas | Selawik、Cascadia Mono |
| Wingdings、Tahoma | Wine 兼容版本，部分特殊符号可能缺失 |

兼容字形与 Windows 原版的字宽、笔画和字符覆盖可能不同。对外发送前请检查换行、页数、罕见汉字、符号和公式。需要原版字体时，先确认其许可允许在目标设备上使用。可查看[微软字体再分发说明](https://learn.microsoft.com/en-us/typography/fonts/font-faq)。如果已有同名字体，请核对实际匹配结果，避免别名与原版竞争。

```bash
fc-match 宋体
fc-match 仿宋
fc-match 'Times New Roman'
fc-match 'Aptos Display'
sha256sum -c SHA256SUMS --quiet
```

## 管理和卸载

默认安装位置为 `~/.local/share/fonts/OfficeCommon-v1`、`~/.local/share/fonts/OfficePrior-v1` 和 `~/.config/fontconfig/conf.d/65-officecommon-v1.conf`，支持 XDG 用户目录。遇到同路径不同内容会停止。重复安装会跳过相同文件。

```bash
/usr/bin/python3 install.py uninstall
```

卸载只移除安装记录中仍与原始哈希一致的文件。此前手动安装或由其他安装包管理的字体会保留。若 APT 软件包更新导致哈希改变，请先用离线模式安装固定版本的仓库字体，再检查更新的来源和清单。

## 文件与许可

- [文件清单](files.json) 保存文件大小、SHA-256 和来源。分卷文件由脚本自动按顺序读取，请保留所有分卷。校验失败时请重新获取完整仓库。
- [下载来源](下载来源.txt) 和 [许可目录](许可/) 记录不同字族的来源与使用条件。字体分别遵循各自的许可。微软核心字体保留完整原始安装包和许可。Fandol 的原始发行文件与说明见 [CTAN](https://ctan.org/pkg/fandol)。其余 Ubuntu 字体的上游信息见对应软件包的 copyright 文本。
