# 两台 Ubuntu 之间传文件、文字和截图

另一台电脑是 Windows 时，请看 [towin、fromwin 和 F11](Windows/README.md)。

**从笔记本 B 操作工作站 A。** [双向传输](#双向传文字图片和文件)读取复制的内容，[F10 取图](#用-f10-传截图)读取已经保存的截图。可以单独配置其中任意一项。

## 用 F10 传截图

**在 A 上截好图，在 B 上按一次 F10，再按 Ctrl+V。** 只在按键时取回 A 最近保存的一张 PNG。两台电脑不用共享剪贴板，也不需要远程桌面常驻。

| 机器 | 操作 | 怎么判断完成 |
| --- | --- | --- |
| A · 截图端，例如工作站 | 按 F10 或 Print，选区域或窗口，确认截图 | A 的截图目录里出现新的 PNG |
| B · 接收端，例如笔记本 | 按 F10，等「已复制」通知 | 在聊天输入框按 Ctrl+V 能看到刚才的图，发送由自己决定 |

两个 F10 各管一台机器。**在 B 按 F10 不会触发 A 的屏幕录制或截图**。如果 A 没保存新图，取回的仍是旧图。

## 复制给新 AI 的指令

**双向传输**

> 请按 [双机协作说明](https://github.com/JMtomorro/Ubuntu_environment/blob/main/双机协作/README.md#双向传文字图片和文件) 在笔记本 B 恢复 to3 和 from3。复用 B 到工作站 A 的 SSH 别名，检查两端桌面类型和依赖。已存在的命令先核对并备份。只在 B 安装，保留原来的 F10 配置。先做不访问剪贴板的检查。测试真实剪贴板前提醒我保存待粘贴内容，用无敏感信息的临时文件验证双向传输。报告接收目录、测试结果和未验证的部分。

**F10 取图**

> 请按 [双机协作说明](https://github.com/JMtomorro/Ubuntu_environment/blob/main/双机协作/README.md) 为我的两台 Ubuntu 配置截图传输。A 是截图端，B 是我粘贴图片的电脑。先确认当前在哪台、B 到 A 的可用 SSH 别名、A 的实际截图目录、两端桌面和已有快捷键。缺的信息一次问清。复用能工作的设置，只装缺少的依赖。用仓库自带的 shot.py，先只保存验证，再配置 B 的按键。保留原快捷键，不要覆盖已有配置，不要上传截图或密钥。需要我在桌面按键或确认主机指纹时叫我。最后用一张有独特标记的无敏感截图验收，并告诉我保存位置、哪些步骤经过实测和如何撤销。

## 已能通过 SSH 登录时，直接从这里开始

以下命令都在 **B 的桌面终端**执行。示例 SSH 别名为 `desk`，请换成实际别名。已有本仓库就直接进入仓库根目录。首次只下载这部分，可跳过体积较大的 WPS 字体包。

```bash
git clone --filter=blob:none --sparse https://github.com/JMtomorro/Ubuntu_environment.git
cd Ubuntu_environment
git sparse-checkout add 双机协作
```

只需要两个传输命令时，跳到[双向传文字图片和文件](#双向传文字图片和文件)。要配置 F10，先在 A 保存一张容易识别的测试图。在 B 运行下面两条命令，前一条成功后再绑键。

```bash
/usr/bin/python3 双机协作/shot.py desk --save-only
/usr/bin/python3 双机协作/shot.py desk --bind F10
```

第一条只写入 `~/Pictures/RemoteShots/desk/`，不动剪贴板。第二条仅注册当前用户的 GNOME 快捷键，**不会测试实键**。脚本路径会写入快捷键，请保持仓库位置固定。已有 `shot3` 和 `shot3-hotkey` 能用的电脑无需重装。

## 双向传文字图片和文件

两个命令都在 **B 的本地桌面终端**运行。先在发送端按 Ctrl+C，运行对应命令，等终端提示完成后再在接收端粘贴。普通终端粘贴用 Ctrl+Shift+V。

| 发送方向 | B 上的命令 | 接收端的文件目录 |
| --- | --- | --- |
| B 笔记本 → A 工作站 | `to3` | A 的 `~/Downloads/来自笔记本/` |
| A 工作站 → B 笔记本 | `from3` | B 的 `~/Downloads/来自3号台/` |

- **文字和图片**直接写进接收端剪贴板。复制截图后可直接在聊天窗口粘贴。`to3` 默认去掉文本末尾的换行，用 `to3 --exact` 保留。也可以用 `printf '测试文本' | to3 --stdin` 发送文字。
- **文件和文件夹**要在文件管理器里选中项目再复制，支持多选。复制路径字符串只会传文字。文件会先落盘，每批单独建目录。要放到其他位置，可到目标文件夹按 Ctrl+V。若桌面剪贴板不可用，直接打开终端输出的接收目录。
- **同名和链接**　不同批次互不覆盖。同一批中来自不同目录的同名项目需分开传。不要直接选符号链接。目录中指向传输范围外的链接会跳过。传输中断时，未完成的内容可能留在接收目录的隐藏子目录 `.part-*` 中。
- 只在运行命令时传输，剪切也按复制处理。发送前核对选择的内容，目录中的隐藏文件也会一起传输。X11 上会有进程持有剪贴板，下一次复制后退出。

### 安装和恢复

先按下文[确认连接](#2-在-b-确认连接)，确保 B 能通过 SSH 免交互登录 A 的桌面用户。示例中的 `desk` 换成实际 SSH 别名。两端均需登录图形桌面才能使用各自的剪贴板。

| 位置 | 所需 Ubuntu 软件包 |
| --- | --- |
| 两端 | `python3`、`rsync` |
| B / A | B 使用 `openssh-client`，A 使用已有 SSH 服务 |
| 使用 Wayland 的一端 | `wl-clipboard` |
| 使用 X11 的一端 | `python3-gi`、`gir1.2-gtk-3.0`、`gir1.2-gtk-4.0` |

在 B 上进入仓库根目录后执行。安装脚本只写入当前用户的 `~/.local/bin`，工作站无需安装脚本。SSH 别名只写入本地副本。下面的安装和帮助命令不会访问剪贴板。

```bash
bash 双机协作/install-clip3.sh desk
export PATH="$HOME/.local/bin:$PATH"
to3 --help
from3 --help
```

[安装脚本](install-clip3.sh)会保留已有同名命令并停止安装。新装的 [to3](to3) 是程序，`from3` 是指向它的相对符号链接。程序根据调用名决定方向。更换工作站或升级时，先核对 `ls -l ~/.local/bin/{to3,from3}`，把已有的两个入口一起移到单独的备份目录，再用新别名安装。回退时移走新版两个入口，把备份放回原处。接收的文件不会随命令移除。

### 验收

先保存两端待粘贴的内容。用无敏感信息的短句、截图和带中文空格的测试文件夹分别测试。先从 B 运行 `to3`，再在 A 复制刚收到的文件夹，回到 B 运行 `from3`。对比两端文件名、内容与子目录，另测一次重复发送。文件落盘和 Ctrl+V 粘贴分别核对。若 SSH 可用但无法读取剪贴板，确认登录用户、桌面会话及对应的剪贴板依赖。

## 首次配对

### 1. 准备 A 的截图目录和 SSH

- 在 A 当前登录用户的桌面上，按 Print 打开 [GNOME 截图界面](https://help.gnome.org/gnome-help/screen-shot-record.html)，完成一次截图。在「文件」中核实保存路径。使用 SSH 登录的用户应能读取这个目录。
- 想复现 A 的 F10，在「设置 → 键盘 → 查看及自定义快捷键 → 截图」找到「交互式截图」或「显示截图界面」。记下原键，再按 F10。已有其他用途时可保留 Print，接收端照样能工作。
- 如果机器还没有 SSH 服务，先确认允许在当前网络提供 SSH，再在 A 执行 `sudo apt install openssh-server`。正常使用已有服务时不必重启。可用 `systemctl status ssh.socket ssh.service` 查看状态。仅走已获准的局域网或私网连接，不需要把端口公开到互联网。

### 2. 在 B 确认连接

先用 `ssh -G desk` 核对解析出的主机名和登录用户。如果已有可用别名，直接复用。否则在 B 的 `~/.ssh/config` 中**追加单独的主机条目**，替换尖括号中的示例值。不要覆盖其他主机配置。

```sshconfig
Host desk
    HostName <A的主机名或私网地址>
    User <A的桌面用户名>
    Port 22
```

首次连接前在 A 查看 `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`，与 B 首次 `ssh desk` 提示的同类型指纹核对。按 [Ubuntu OpenSSH 指南](https://ubuntu.com/server/docs/how-to/security/openssh-server/) 配置公钥登录。已有可用密钥就复用，私钥只留在 B，带口令的密钥可交给桌面 SSH 代理。

```bash
# 在 B 测试。运行时应直接返回版本和路径，无密码提示。
ssh -T -x -o BatchMode=yes -o StrictHostKeyChecking=yes desk \
  '/usr/bin/python3 --version && xdg-user-dir PICTURES'
```

脚本也会使用 [BatchMode 和 StrictHostKeyChecking](https://man.openbsd.org/ssh_config.5)。如果只在终端能连，先排查桌面会话的 SSH 代理。A 没有 `xdg-user-dir` 时，脚本默认查找 `~/Pictures/Screenshots`。

### 3. 在 B 选择剪贴板工具

在图形桌面终端运行 `echo "$XDG_CURRENT_DESKTOP / $XDG_SESSION_TYPE"`。在 SSH 终端查到的会话类型可能与桌面不同。Ubuntu 24.04 GNOME 上只补缺少的软件。

```bash
sudo apt install openssh-client python3 python3-gi libnotify-bin
# Wayland 选这一条
sudo apt install wl-clipboard
# X11 选这一条
sudo apt install xclip
```

[shot.py](shot.py) 使用 B 的 `WAYLAND_DISPLAY` 或 `DISPLAY` 选择工具。非 GNOME 桌面可在系统的自定义快捷键里直接调用 `/usr/bin/python3 "/脚本绝对路径/shot.py" desk --notify`。无桌面时可用 `--save-only`。

### 4. 适配路径和笔记本键盘

**目录不同**时，把 `--source` 加到取图、绑键、解绑命令中，使用相对 A 家目录的路径，不带 `~/`。下面是另一套配置示例，两套选一套即可。

```bash
/usr/bin/python3 双机协作/shot.py desk --source '图片/截图' --save-only
/usr/bin/python3 双机协作/shot.py desk --source '图片/截图' --bind F10
```

**只有 Fn+F10 能用**时，先在 GNOME 录制快捷键界面单按 F10 看键名，再取消录制。标准 F10 和键帽上的特殊功能可能发出不同的信号。

本次 ThinkPad E14 Gen 7、Ubuntu 24.04 的实测中，Fn+F10 对应 `F10`，单按剪刀键通过系统映射对应 `XF86Launch2`。把两者都绑到同一命令后，单按 F10 成功。此前猜测的 `XF86SelectiveScreenshot` 在这台电脑上无效。**只在确认本机也是 Launch2 且没有冲突时**追加这一条。

```bash
/usr/bin/python3 双机协作/shot.py desk --bind XF86Launch2
```

其他型号应按实际键值选择。可在桌面设置中手工绑定，也可根据[联想键盘说明](https://download.lenovo.com/pccbbs/mobiles_pdf/tp_e14_gen7_e16_gen3_hmm_en.pdf#page=43)用 Fn+Esc 切换整排功能键，后者也会改变音量和亮度键的操作方式。

## 验收和排错

1. 在 A 打开空白文档，写上当前时间或一组独特数字，截取这一区域。确认新文件已经保存。
2. 在 B 按 F10，等通知后用 Ctrl+V 粘贴到支持图片的本地编辑器，核对标记。再改一次数字重复测试，排除粘贴了旧图的情况。
3. 只有两次都拿到正确图片，才算双机快捷键通过。记录 A 的截图键和目录、B 的按键和会话类型、测试结果。保留实际地址等信息在本机。

| 现象 | 先检查这里 |
| --- | --- |
| 按键没有通知 | 在 B 直接运行 `/usr/bin/python3 双机协作/shot.py desk`。若能复制，检查实键、快捷键冲突、脚本路径和通知开关 |
| 提示取图失败 | 去掉 `--notify` 重跑以查看具体错误。先测试 SSH，再确认 A 的桌面用户与目录 |
| 收到的图很旧 | 默认按修改时间取最新文件。超过 10 分钟仍会复制并提醒。核对两机时钟、截图是否确认保存、是否混入其他 PNG |
| 文件已保存但粘贴失败 | 检查 B 的桌面会话，Wayland 用 `wl-copy`，X11 用 `xclip`。确认粘贴目标支持图片 |
| 截图太大或未写完 | 单张限制 64 MiB。等保存结束后重试，必要时缩小截取区域 |

脚本只读指定目录第一层，忽略隐藏文件和软链接。它会检查 PNG 头尾及传输前后的 SHA-256，并按时间与摘要保存。相同版本重复取回不重复保存。截图留在两台机器上，清理时检查两端。**不应把截图目录、剪贴板内容、SSH 配置或凭据提交到仓库。**

## 迁移与撤销

- B 在原路径下用相同主机和目录参数执行 `--unbind F10`。另绑过剪刀键的再执行 `--unbind XF86Launch2`。解绑不会删除已保存图片。
- 更换 A、修改源目录或移动仓库前，先按原参数解绑，再用新参数注册。也可在 GNOME「自定义快捷键」中删除对应的「取回截图」条目。
- A 如修改过截图键，在设置中恢复原绑定。两台机器对调时也要对调 SSH 方向。双向使用时，每台机器可用 Print 截图、F10 取图，避免一个键同时触发两种操作。

[返回首页](../README.md) · [常用软件清单](../常用软件.md)
