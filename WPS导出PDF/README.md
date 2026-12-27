# Ubuntu 上的 WPS 演示导出 PDF

首次配置后，日常可以照常在 WPS 演示里输出标准 PDF。重要演示稿建议先按 **Ctrl+S**，再在 Ubuntu 文件管理器里右键单个 PPTX，选 **脚本 → WPS 校验导出 PDF（覆盖同名）**。这个入口会先导出、检查再写入同目录的同名 PDF。它只读取已保存的 PPTX。

## 换机时直接发给新 Codex

> 请按 https://github.com/JMtomorro/Ubuntu_environment 的 WPS导出PDF/README.md 配置本机。先核对 Ubuntu、原生 WPS 演示、用户目录和依赖，复用已有仓库或完整克隆。用桌面用户运行 bash WPS导出PDF/setup.sh，验证三款字体、保护测试、真实 WPS 导出和文件管理器右键入口。再用临时测试稿跑一次同名覆盖，确认导出的六行中文在两种渲染器下都可见。请处理能自行解决的问题，说明实际验证结果。保留已有启动器、文档和未保存的工作。需要我确认 WPS 许可或提供个人字体密钥时请说明，勿代为接受许可，勿上传个人文件。无需安装 Codex Skill。

新电脑只需要这个仓库和本机 WPS。无需旧聊天、旧文件名、旧机器的主目录或演讲稿。个人专用字体另按下文恢复。

## 安装与验收

已实测 Ubuntu 24.04、原生 deb 版 WPS 12.1.2.30327.AK.preread.sw 中文界面、系统 Python 3.12。先确认能运行 `/usr/bin/wpp`。未装 WPS 时，优先使用用户提供的安装包或核对 [WPS Linux 官方下载](https://linux.wps.cn/)。首次运行请由本人阅读并确认许可。脚本不接受协议，不需要登录 WPS。

1. 检查依赖。以下是 Ubuntu 24.04 的包名。已满足可跳过，仅缺少部分时按需安装。系统 Python 模块请用 `/usr/bin/python3` 检查。

   ```bash
   sudo apt-get install git python3-fitz python3-fonttools python3-lxml python3-pil \
       python3-xlib fontconfig poppler-utils qpdf lsof dbus-daemon xauth \
       x11-xkb-utils libxfont2 libnotify-bin xvfb eot2ttf
   ```

2. 在普通桌面用户下完整获取仓库。已有本地仓库时先检查未提交修改，使用已有目录，不要覆盖个人改动。只下载本文件夹会缺少字体分卷。

   ```bash
   git clone --depth 1 https://github.com/JMtomorro/Ubuntu_environment.git
   cd Ubuntu_environment
   bash WPS导出PDF/setup.sh
   ```

   [setup.sh](setup.sh) 默认先运行 [WPS字体](../WPS字体/README.md) 的离线安装和验证，再生成 WPS 兼容配置。已装好基础办公字体的电脑可以用 `bash WPS导出PDF/setup.sh --skip-base`。缺少 Xvfb 或 eot2ttf 时，安装器会尝试从 APT 下载并核对对应包，提取所需的用户级文件。完全离线时请预装这些依赖。请勿用 sudo 运行仓库脚本。

3. 验收必须包括真实导出。安装输出应显示思源宋体 CN Heavy、思源宋体 CN Light、思源黑体 CN Bold 均匹配，8 项保护测试通过，最后显示“WPS 实际导出通过”。[selftest.py](selftest.py) 在私有 Xvfb 显示和临时 WPS 配置中打开无个人信息的六行测试稿，并调用 WPS 的标准 PDF 输出。它检查字体及文本，还用 MuPDF 和 Poppler 检查各行的白字像素。测试不会操作真实桌面。换版本后如果无法识别对话框，请使用下方手动验证，不要把安装成功当成导出通过。

4. 确认右键脚本有执行权限，用临时目录试跑两次。第二次运行会覆盖同名测试 PDF。下列命令在仓库根目录执行，只清理刚创建的测试目录。

   ```bash
   (
       set -eu
       work=$(mktemp -d)
       trap 'rm -rf -- "$work"' EXIT
       data=${XDG_DATA_HOME:-"$HOME/.local/share"}
       action="$data/nautilus/scripts/WPS 校验导出 PDF（覆盖同名）"
       test -x "$action"
       /usr/bin/python3 -B WPS导出PDF/probe.py make "$work/测试稿.pptx"
       for pass in 1 2; do
           "$action" "$work/测试稿.pptx"
           /usr/bin/python3 -B WPS导出PDF/probe.py verify "$work/测试稿.pdf"
       done
   )
   ```

5. **先保存工作，完全退出 WPS，包括旧的后台窗口，再从应用菜单或文件管理器重开。** 已运行的 WPS 可能从新桌面入口接收文件，继续使用旧字体列表。不要强制结束带有未保存文档的进程。

如果还需恢复个人字体，按[个人加密备份说明](../WPS字体/README.md#表彰大会字体恢复)使用本人持有的密钥。密钥须在重装前另存。三款思源兼容字体与测试稿无需这份密钥。不要把密钥、个人字体、用户目录或 PPTX/PDF 添加到 Git。

## 日常怎么用

| 场景 | 操作 |
| --- | --- |
| 普通演示稿 | 从应用菜单或文件管理器启动 WPS，保存 PPTX，选择标准 PDF 输出。兼容字体从 WPS 启动时生效。 |
| 重要场合、需要同名覆盖、页面含动画 | 先 Ctrl+S，再右键 PPTX → 脚本 → WPS 校验导出 PDF（覆盖同名）。看到“校验通过”后打开 PDF。阅读器若保留旧文件，请关闭 PDF 标签再重开。 |
| 文件管理器没有“脚本”菜单 | 使用下面的命令。该菜单面向 GNOME Files / Nautilus，本地文件才会传递路径。 |
| 只有 PDF 或需要检查历史导出 | 先运行 check。repair 只处理已识别的 WPS 字体错误。遇到指定静态版式时要提供同名已保存的 PPTX 并显式开启 --layout。 |

```bash
tool="${XDG_DATA_HOME:-$HOME/.local/share}/wps-pdf-compat"
# 用已保存的 PPTX 重新导出。移除 --replace 可拒绝已有同名文件。
/usr/bin/python3 -B "$tool/export_pdf.py" --replace "/路径/演示稿.pptx"
# 只读检查。退出码 0 表示已通过所列检查，1 表示有疑点，2 表示未完成。
/usr/bin/python3 -B "$tool/wps_pdf.py" check "/路径/演示稿.pdf"
# 需要时选择一种修复方式。成功时原名替换，不保留额外副本。
/usr/bin/python3 -B "$tool/wps_pdf.py" repair "/路径/演示稿.pdf"
/usr/bin/python3 -B "$tool/wps_pdf.py" repair --layout "/路径/演示稿.pdf"
```

右键操作在临时目录读取一份已保存的演示稿，调用本机 WPS，校验 PDF 结构、页数、尺寸、嵌入字体和逐页渲染结果。它还会比对由画布外移入的独立文字框。目标存在时仅接受可识别的普通 WPS 演示导出。发现签名、加密、批注、增量编辑、链接、文件写入冲突、画外文字无法核对或源文件变化时停止替换。完成后删除临时材料，不修改 PPTX。请只处理本人信任的本地文件。

普通 WPS 的“输出为 PDF”会走字体兼容路径，**不会执行右键入口的版式检查**。这套安装不添加常驻进程，不扫描其他文档。原机器已有的单文件检查服务只覆盖它原先登记的路径。新电脑可直接使用右键入口，无需迁移该服务。

## 为什么这次会缺字

在同一版 WPS、同一份已保存的稿件中，只切换字体配置做了对照。编辑区正常，进入 PDF 导出预览时就能复现白字消失。原始输出中 Poppler 报 `Mismatch between font type and embedded font file`，MuPDF 报 `FT_Load_Glyph`。能抽取文字、甚至 `pdffonts` 显示嵌入成功，都不能证明文字画出来了。

| 现场表现 | 确认的问题与处理 |
| --- | --- |
| 封面和横幅只剩阴影，数字还在，中文消失 | 该导出器将 CID CFF 字形流写入 TrueType 的 FontFile2 / CIDFontType2，字形编号与字符编号也错位。[faces.py](faces.py) 校验原字体后在本机将轮廓转换为 TrueType，核对 92,840 个字形的编号与字宽，并保留字符映射。WPS 专用 Fontconfig 配置将中英文名称引到兼容字形。原 OTF 保留，其他应用的全局匹配不变。 |
| 旧 PDF 反复覆盖后又缺字 | 每次覆盖都会重新生成 PDF，之前修好的对象也随之消失。[wps_pdf.py](wps_pdf.py) 核对原字体、字符映射、字形轮廓和已知 CFF 布局后，修正旧导出的字体声明与 CID 索引。新导出优先在 WPS 端规避。 |
| 标题发暗并与第一行相叠 | WPS 静态输出把标题画在深色蒙层之前，又把第一行图片文字放进标题区域。[layout.py](layout.py) 仅在对应的 960×540 点版式中核对标题、蒙层、行数和实际相交区域，再调整 PDF 绘制顺序和行位置。 |
| 整页只剩暗背景，放映时却有文字 | 原稿的文字框起点在画布外，放映时才移入。静态导出舍弃了它。已识别的清单版式会核对同名稿、五处背景图、唯一运动路径、字体及嵌入许可，按终点、行距和金色填充重新绘制，逐字核对。不会改变 PPT 动画。 |

实测的 17 页样例使用原字体时有 4 页出现字体错误，另有两页静态版式问题。启用兼容字体后，四处字体警告消失。校验导出再处理两处版式。测试覆盖了修改文字后同名重导、重复安装、错误配对拒绝写入和再次校验。仓库不含该样例的稿件或图片。

## 维护和排查

- **重装或升级 WPS 后**，重新运行 `bash WPS导出PDF/setup.sh --skip-base`。配置可重复执行。桌面入口已有个人改动时会停止，先检查冲突，不要删除用户配置。仅需独立配置时可在首次安装用 `/usr/bin/python3 -B WPS导出PDF/install.py install --no-desktop --with-export`。
- **自定义启动器、终端启动或字体列表未更新**，在退出旧进程后用下列命令验证。普通 `fc-match` 可能仍显示原 OTF。原有独立字体启动器需要在它生成的 Fontconfig XML 末尾、结束标签前包含本工具的 `compat.conf` 绝对路径。私有 HOME 请使用真实桌面用户的路径。保留启动器原先的字体目录和设置。

   ```bash
   tool="${XDG_DATA_HOME:-$HOME/.local/share}/wps-pdf-compat"
   FONTCONFIG_FILE="$tool/fonts.conf" fc-match -f '%{file}\n' '思源宋体 CN Heavy'
   FONTCONFIG_FILE="$tool/fonts.conf" /usr/bin/wpp -multiply "/路径/演示稿.pptx"
   ```

- **手动实测**，在仓库根目录运行 `/usr/bin/python3 -B WPS导出PDF/probe.py make "$HOME/测试稿.pptx"`。由 WPS 将它导出为同名标准 PDF。再运行 `/usr/bin/python3 -B WPS导出PDF/probe.py verify "$HOME/测试稿.pdf"`。测试稿生成器拒绝覆盖已存在的 PPTX。
- **适用范围**，右键入口适用于已保存、无宏、无隐藏页、无外链媒体的本地 PPTX。测试 UI 依据所列 WPS 版本。其他版本、容器化 WPS、第三方 PDF 导出器、未提供的商业字体、文字转图片、复杂动画和任意图层遮挡无法一概保证。不可确认的版式请在 WPS 里单独核对静态导出效果。已有 PDF 的延时写入和外部编辑无法仅靠文件元数据完全判断。
- **卸载**，在仓库根目录运行 `/usr/bin/python3 -B WPS导出PDF/install.py uninstall`。只移除校验一致的用户级配置、生成的兼容字形、按需提取的本地组件和菜单脚本。基础办公字体单独管理。若存在手动修改，先核对差异再处理。

安装文件位于 `$XDG_DATA_HOME/wps-pdf-compat`，默认是 `~/.local/share/wps-pdf-compat`。本目录只发布代码与说明。字体来源和许可见[字体包说明](../WPS字体/README.md#文件与许可)。运行时产生的兼容字形仅在本机使用。
