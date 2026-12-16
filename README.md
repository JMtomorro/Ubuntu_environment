# Ubuntu_environment

Ubuntu 桌面环境的可复用配置。

## [WPS 办公字体](WPS字体/README.md)

适用于 Ubuntu 24.04。安装后同一用户可以长期使用，重新打开 WPS 即可生效。其他使用 Fontconfig 的应用也会读取这些字体。

```bash
git clone https://github.com/JMtomorro/Ubuntu_environment.git
cd Ubuntu_environment/WPS字体
/usr/bin/python3 install.py install
```

[安装说明](WPS字体/README.md) 包含微软字体的可选安装步骤、原有字体恢复、验证和卸载方法。[字体兼容对应表](WPS字体/字体兼容对应表.tsv) 列出文档字体名及对应的实际字形。

各字体的授权分别适用。仓库不包含个人文档或来自 Windows 系统的专有中文字体。
