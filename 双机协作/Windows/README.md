# Ubuntu 与 Windows 双向剪贴板

两条命令都在 Ubuntu 的桌面终端运行。只有执行命令或按快捷键时才传输，粘贴由你决定。

| 方向 | 复制后怎么做 | 目标端 |
| --- | --- | --- |
| Ubuntu → Windows | 在 Ubuntu **手打** `towin` 并回车，等成功提示 | Windows 按 Ctrl+V |
| Windows → Ubuntu | 在 Ubuntu 单按 **F11**，或手打 `fromwin`，等就绪通知 | Ubuntu 按 Ctrl+V，终端用 Ctrl+Shift+V |

复制命令本身会替换待传的内容。复制截图可在聊天框粘贴图片。在文件管理器复制图片文件，会按文件接收，需在目标文件夹粘贴。复制路径字符串只传文字。这里的 F11 会占用应用的全屏键。3 号台的 F10、`to3` 和 `from3` 保持独立。

- 支持纯文本、图片、多选文件和文件夹。与 `to3` 一样，`towin` 默认去掉文本末尾换行，`towin --exact` 保留。标准输入示例为 `printf '测试文本' | towin --stdin`。
- 文件先保存到接收机的独立子目录。Windows 用 `%USERPROFILE%\Downloads\来自Ubuntu\`，Ubuntu 用 `~/Downloads/来自Windows/`。剪切也按复制处理，不删除源文件。粘贴前保留接收副本。
- 每批最多 2 GiB、1 万个目录及文件。文字上限 32 MiB，图片上限 128 MiB、6400 万像素。合并打包需要临时空间。目录中的隐藏文件也会传输。含符号链接、网络盘、仅在线文件或 Windows 不支持的名称时，请先整理。多个同名项目请分批传输。
- Windows 需以同一 SSH 账户登录图形桌面。两端都无需常驻剪贴板监听。Windows 端每次只在已登录桌面执行一项临时任务，交互会话通过 [Windows 任务计划程序](https://learn.microsoft.com/en-us/windows/win32/taskschd/taskschedulerschema-logontype-simpletype) 选定。[写入剪贴板](https://learn.microsoft.com/en-us/dotnet/api/system.windows.forms.clipboard.setdataobject)时保留数据供任务结束后粘贴。

### 在 Ubuntu 查看 F11 取回进度

1. Windows 选中文件并按 Ctrl+C，Ubuntu 单按一次 F11。小任务直接提示结果。等待打包约 4 秒或收到大文件时，会显示进度窗口。打包期间还没有数据，暂时没有传输速度。
2. 进度条按压缩包中**当前文件**的字节计算。多个文件会分别计数。累计接收量包含压缩包开销，速度按最近约 5 秒估算。如果还不知道当前文件大小，窗口只显示阶段及已知数据。
3. 关闭进度窗口后仍会继续接收。运行 `fromwin --progress` 可查看当前状态，运行 `watch -n 1 fromwin --progress` 可每秒刷新。按 Ctrl+C 退出查看不会中断 F11。状态只包含阶段、计数和时间，结束后清除。
4. 等「已从 Windows 取回」通知后再按 Ctrl+V。文件会经过校验和解压。出错时请查看通知，避免连续按 F11。

F11 在持续收到数据时没有 15 分钟总时限。Ubuntu 最多等待 330 秒接收第一批数据，开始接收后连续 180 秒没有新增数据才触发接收超时。Windows 打包仍有约 290 秒的单独限制。SSH 断线可能更早结束传输，自动重连只恢复连接，需在恢复后重新按 F11。此调整不改变 `towin` 的发送超时。

### 判断文件是否发成功

1. 在 Ubuntu 文件管理器中选中文件或目录，按 Ctrl+C，再在终端手打 `towin` 并回车。
2. 终端显示打包状态、压缩包大小、接收进度和平均速度。进度按 Windows 报告的已接收字节数计算。看到「等待 Windows 确认」时，仍需等待完整性校验、解包和剪贴板写入完成。
3. 看到「已发送 … 项」和保存路径后，在 Windows 文件资源管理器的目标文件夹按 Ctrl+V。成功和失败都会尝试发送 Ubuntu 桌面通知，通知被免打扰模式隐藏时以终端为准。
4. 如果终端提示「文字已写入」，请确认复制的是文件本身。如果之后又复制了其他内容，可直接从 Windows 的接收目录找到已接收的文件。

Windows PowerShell 可以用以下命令查看接收目录。第一次接收真实文件时程序会创建目录，临时自测不创建它。未收到回执时先检查目录，避免重复发送。

```powershell
$inbox = Join-Path $env:USERPROFILE 'Downloads\来自Ubuntu'
if (Test-Path -LiteralPath $inbox -PathType Container) {
    Invoke-Item -LiteralPath $inbox
} else {
    Write-Output '尚未找到接收目录'
}
```

## 换机交给 AI 的指令

> 请按这份说明恢复 Ubuntu 和 Windows 的双向剪贴板。先确认两台设备、Windows 当前桌面账号、SSH 地址、主机指纹和 Ubuntu 桌面类型，保留现有 F10、to3、from3、音量及亮度键。使用安装脚本配置 towin 和 F11。只有本机 F11 确认是未映射的手机连接键才用 ThinkPad 脚本。若我要求长期自动重连，先确认允许向 Windows 管理员公钥文件添加受限专用公钥，再按下文安装，禁止保存登录密码或配置通用免密管理员终端。分别完成离线测试和双向样本测试。真实粘贴请让我使用无隐私的文字和图片验证。不要提交任何实际地址、账号、密钥、配置、截屏或传输数据。

## 安装到一台新 Ubuntu

适用于 Ubuntu 24.04 GNOME Wayland、Python 3.12 和已启用 OpenSSH 的 Windows 桌面。两台电脑应在可信网络或专用组网中相互可达，使用默认 SSH 端口 22。Ubuntu 需要 `openssh-client`、`wl-clipboard`、`python3-pil`、`python3-gi`、`libnotify-bin`、`gnome-terminal`。可选的 F11 进度窗口依赖 `gir1.2-gtk-3.0`。没有 GTK 时仍可用 `fromwin --progress`。Windows 使用自带的 Windows PowerShell 5.1、任务计划程序和 .NET。只安装本机缺少的依赖。

在 Windows 的 PowerShell 查看计算机名、桌面账号和 ED25519 主机指纹。指纹只复制以 `SHA256:` 开头的那一段。

```powershell
$env:COMPUTERNAME
$env:USERNAME
ssh-keygen -lf "$env:ProgramData\ssh\ssh_host_ed25519_key.pub"
```

在 Ubuntu 仓库根目录运行。将引号里的内容替换为对应值。脚本将核对主机密钥，不会自动信任陌生服务器。已有同一台机器的配置，需加 `--upgrade` 才会备份并更新本地命令。只想用命令时省略 `--bind-f11`。

```bash
cd 双机协作/Windows
/usr/bin/python3 install.py --host 'Windows 的 IP 或 DNS 名' --user 'Windows 账号' \
  --computer 'Windows 计算机名' --fingerprint 'SHA256:实际指纹' --bind-f11
export PATH="$HOME/.local/bin:$PATH"
fromwin --connect
fromwin --check
```

初次密码认证在 Ubuntu 终端由 OpenSSH 提示。不要粘贴密码给 AI。默认临时连接在空闲两小时后断开。启用下节的自动连接后不再使用此临时会话。不要把 `~/.config/clipwin/`、`~/.local/state/clipwin/`、接收目录或 SSH 文件加入仓库。

### 可选的自动重连

仅适用于有权管理的 Windows、固定的 Ubuntu 源地址和默认管理员 SSH 公钥路径。Windows 的 SSH 服务必须允许受限公钥和执行本地受信任脚本。**这一步会在 Windows 持久添加一条授权**。按 [Microsoft 的管理员公钥文件说明](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)使用 `%ProgramData%\ssh\administrators_authorized_keys`。请先确认授权。不要为安装此功能关闭系统安全策略。

1. 先完成上面的密码登录和 `--check`。在 Windows 看见的 Ubuntu 地址应稳定，例如在同一专用网络里的 Ubuntu IP。可在 Ubuntu 执行 `ip route get Windows地址`，查看 `src` 后的值。脚本会与服务端实际来源核对。
2. 在同一目录运行下方命令。它只把新建的专用公钥和固定程序发到 Windows。私钥保存在本机 `~/.config/clipwin/id_ed25519`。公钥通过 [OpenSSH 的来源、命令与转发限制](https://man.openbsd.org/sshd.8#AUTHORIZED_KEYS_FILE_FORMAT) 绑定指定来源，服务端还会核对 Windows 用户 SID 和主机名。能用此密钥的程序可在该地址读写该桌面的剪贴板，请妥善保护密钥。

```bash
/usr/bin/python3 setup_auto.py --source-ip 'Ubuntu 的固定源 IP'
systemctl --user is-active clipwin.service
fromwin --status
```

3. 服务随 Ubuntu 用户会话启动。连接断开后，SSH 检测到故障并退出，systemd 等待 10 秒再尝试，实际恢复时间还包括断线检测和握手。后台连接只保持在线。每次传输使用独立的受限连接，避免 Windows 复用首条命令，双方都不自动同步或自动粘贴。Windows 离线时不缓存待发数据，请在恢复后重新执行。
4. Windows 专用程序位于 `%ProgramData%\ssh\ClipWin-<标记后缀>\`。标签见 Ubuntu 的 `~/.config/clipwin/key-label`。升级本地命令不会修改这份固定程序。若 Windows 已成功授权但服务初始化中断，可用原源 IP 重新执行 `setup_auto.py` 并加 `--verify-only`。更换电脑或密钥时，先撤销旧授权再重新配对。

### 升级旧版大文件接收程序

旧版用 `Console.OpenStandardInput()` 读取 SSH 重定向的数据。在部分 Windows PowerShell 5.1 环境里，小文件可以传完，大文件却会停在中途。新版 `stdin.ps1` 使用标准输入的文件句柄打开二进制流，按约定字节数读取，并保留 SHA-256 校验。接收端通过 SSH 的标准错误流报告已接收的字节数，标准输出只用于最终回执。

- 未启用自动重连时，按上方步骤在 Ubuntu 运行 `install.py --upgrade`，保留原目标和指纹参数。
- 已启用自动重连时，除了更新 Ubuntu，还需要用已有的管理员维护渠道更新 Windows 的固定程序。先核对本机 `key-label` 和目标目录，等待在途任务结束。在原受保护目录内备份旧脚本，写入 `stdin.ps1`，将 `desktop.ps1` 内单独一行的 `# WORKER` 替换为 `send.ps1` 全文生成 `push.ps1`，最后更新 `bridge.ps1`。PowerShell 脚本按 UTF-8 带 BOM 保存，保留目录访问控制、`rule.json` 和原授权。无需重新生成密钥。运行下方双向自测，测试失败时恢复原脚本。
- 如果 Windows 策略禁止 `Add-Type`，请联系管理员检查本地脚本策略。传输不需要修改全局执行策略。

### ThinkPad 单按 F11

先测标准 F11。仅在 F11 印有手机连接图标、Fn+F11 能用、单按映射为 Linux `KEY_LINK_PHONE` 且桌面缺少键码 455 时使用。硬件功能见 [ThinkPad E14 Gen 7 手册](https://download.lenovo.com/pccbbs/mobiles_pdf/tp_e14_gen7_e16_gen3_hmm_en.pdf#page=43)。

```bash
/usr/bin/python3 thinkpad_f11.py
```

脚本使用[用户级 XKB 选项](https://xkbcommon.org/doc/current/custom-configuration.html)将手机连接键映射到 F35，再把它绑定到同一个取回命令。它不切换 Fn 锁，也不改 F10、音量或亮度。若已有冲突的 XKB 文件会停止。用 `/usr/bin/python3 thinkpad_f11.py --remove` 单独撤销这项适配。

## 验收和排障

```bash
/usr/bin/python3 -B -m unittest -v test_clipwin
fromwin --check
towin --self-test
fromwin --self-test
```

第一条离线测试打包、路径校验、进度、超时和回执。后面三条需要 Windows 在线，使用合成样本，不读写真实剪贴板。`towin --self-test` 会在小样本后再发送约 2.17 MiB 的随机文件，验证 Windows 能完整接收、校验并解压。真实使用请分别复制新的文字、截图、多选文件和空目录，检查实际粘贴结果。

| 现象 | 排查方法 |
| --- | --- |
| F11 没有通知 | 在 Ubuntu 手打 `fromwin`。检查 `~/.config/clipwin/last-key` 和 `last-phone-key` 的时间及退出码。记录不包含内容。 |
| SSH 离线 | 查看 `systemctl --user status clipwin.service`，核对网络、主机指纹和授权源 IP。 |
| 连接在线但无法传输 | 看 `fromwin --check`，确认 Windows 同一账号已登录桌面、任务计划程序可用。 |
| 传了文件但聊天框无法粘贴 | 到文件管理器粘贴，或从接收目录选择文件。复制截图时应在支持图片的应用粘贴。 |

**停用与撤销**　`fromwin --disconnect` 暂停连接，下一次显式使用可重新连接。长期停用先执行 `systemctl --user disable --now clipwin.service`，并停止使用这两个命令。在 Windows 管理员公钥文件中只移除与本机 `key-label` 对应的完整行，保留其他授权。确认没有在途任务后只移除对应的 `ClipWin-<标记后缀>` 目录。清理本地时先撤销可选键位，在 GNOME 删除本工具的 F11 快捷键，再移除 `~/.local/bin/{fromwin,towin}`、`~/.local/share/clipwin/`、`~/.config/clipwin/` 和 `~/.config/systemd/user/clipwin.service`，执行 `systemctl --user daemon-reload`。已接收的文件保留。

[返回仓库首页](../../README.md) · [两台 Ubuntu 的 to3、from3 和 F10](../README.md)
