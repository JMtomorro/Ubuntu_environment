#!/usr/bin/python3
"""Install the Ubuntu office font collection for one user, without sudo."""
from pathlib import Path
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess as sp
import tarfile
import tempfile
import urllib.request
import zipfile

root = Path(__file__).resolve().parent
archives = root / '字体包'
data = Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share') / 'fonts'
conf = Path(os.getenv('XDG_CONFIG_HOME') or Path.home()/'.config') / 'fontconfig/conf.d/65-officecommon-v1.conf'
configs = {'@config': conf, '@awards-config': conf.with_name('78-hust-awards.conf')}
awards_parts = []
receipt = conf.parent / 'officecommon-v1.receipt.json'
manifest = json.loads((root / 'files.json').read_text())
aptos_url = 'https://download.microsoft.com/download/8/6/0/860a94fa-7feb-44ef-ac79-c072d9113d69/Microsoft%20Aptos%20Fonts.zip'
aptos_sha = '6528fd120e719a9f985e94214eca6887d1653b88456916a792a630b02e95b025'

def digest(b):
    return hashlib.sha256(b).hexdigest()

def checksum(f):
    return digest(f.read_bytes())

def stop(reason):
    raise SystemExit(reason)

def safe_name(name):
    p = Path(name)
    if p.is_absolute() or '..' in p.parts or not p.name:
        stop('不安全的相对路径 ' + name)
    return p

def dest(name):
    if name in configs:
        return configs[name]
    p = safe_name(name)
    if p.suffix.lower() not in ('.ttf', '.otf', '.ttc'):
        stop('字体扩展名异常')
    if name.startswith('HUST-Awards/'):
        return data/p
    if name.startswith('prior/'):
        return data/'OfficePrior-v1'/p.relative_to('prior')
    return data/'OfficeCommon-v1'/p

def available():
    by_hash = {}
    paths = sp.check_output(['fc-list', '-f', '%{file}\\n'], text=True)
    wanted = {Path(n).name.lower() for n in manifest if n.startswith('prior/')}
    for path in set(paths.splitlines()):
        f = Path(path)
        if f.name.lower() in wanted and f.is_file():
            by_hash[checksum(f)] = f
    return by_hash

def needs(name):
    src = manifest[name]['source']
    if src == 'awards':
        return bool(args.awards_key)
    if src == 'core':
        return args.accept_core
    if src == 'aptos':
        return args.accept_aptos
    if src == 'local':
        return bool(args.local)
    return not (args.offline and src.startswith('apt/'))

def download_apt(temp, packages):
    sub = temp/'packages'
    sub.mkdir()
    sp.run(['apt-get','download',*sorted(packages)],cwd=sub,check=True)
    unpack = temp/'ubuntu'
    for deb in sub.glob('*.deb'):
        sp.run(['dpkg-deb','-x',str(deb),str(unpack)],check=True)
    return unpack

def extract_core(temp, unpack):
    tool = shutil.which('cabextract')
    env = os.environ.copy()
    if not tool:
        tool = str(unpack/'usr/bin/cabextract')
        env['LD_LIBRARY_PATH'] = str(next((unpack/'usr/lib').rglob('libmspack.so.0')).parent)
    output = temp/'core'
    output.mkdir()
    with zipfile.ZipFile(archives/'Microsoft-Core-original.zip') as z:
        checks = re.findall(r'/corefonts/([a-z0-9]+\.exe)\s+Sha256: (\w+)', z.read('ubuntu-checksums.txt').decode())
        if len(checks) != 11:
            stop('核心字体安装包清单不完整')
        for n,h in checks:
            blob = z.read(n)
            if digest(blob) != h:
                stop('核心字体安装包校验失败 ' + n)
            f = temp/n
            f.write_bytes(blob)
            sp.run([tool,'-q','-d',str(output),str(f)],env=env,check=True)
    return output

def open_aptos():
    if args.aptos_zip:
        buf = args.aptos_zip.read_bytes()
    else:
        if args.offline:
            stop('离线使用 Aptos 时请指定 --aptos-zip')
        with urllib.request.urlopen(aptos_url,timeout=60) as response:
            buf = response.read(10_000_000)
    if digest(buf) != aptos_sha:
        stop('Aptos 原包版本不同，请核对微软发布的版本')
    return zipfile.ZipFile(io.BytesIO(buf))

def restore_awards(names, temp, save):
    """Decrypt in a private temporary directory. Only import verified fonts."""
    if not args.awards_key.is_file() or not args.awards_key.stat().st_size:
        stop('请用 --awards-key 指定备份时保存的密钥文件')
    if not shutil.which('gpg'):
        stop('恢复加密字体需要安装 gpg')
    home = temp/'gnupg'
    home.mkdir(mode=0o700)
    archive = temp/'awards.tar.xz'
    with tempfile.TemporaryFile() as encrypted:
        for part in awards_parts:
            with part.open('rb') as f:
                shutil.copyfileobj(f, encrypted)
        encrypted.seek(0)
        result = sp.run([
            'gpg', '--no-options', '--homedir', str(home), '--batch', '--no-tty',
            '--no-symkey-cache', '--pinentry-mode', 'loopback',
            '--passphrase-file', str(args.awards_key.resolve()), '--output', str(archive),
            '--decrypt'
        ], stdin=encrypted, stderr=sp.PIPE)
        if result.returncode:
            stop('表彰大会字体解密失败，请检查密钥和分卷完整性。未写入任何字体。')
    with tarfile.open(archive, 'r|xz') as tar:
        for item in tar:
            if item.name in names:
                if not item.isfile() or item.size != manifest[item.name]['size']:
                    stop('字体大小或类型异常 ' + item.name)
                save(item.name, tar.extractfile(item).read())

def fetch(todo, temp):
    wanted = {manifest[n]['source'] for n in todo}
    def save(n, b):
        if len(b) != manifest[n]['size'] or digest(b) != manifest[n]['sha256']:
            stop('字体版本或完整性校验失败 ' + n)
        path = temp/'stage'/safe_name(n)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b)
    packages = {s.split('/')[1] for s in wanted if s.startswith('apt/')}
    if 'core' in wanted and not shutil.which('cabextract'):
        if args.offline:
            stop('离线解压微软核心字体需要预装 cabextract')
        packages.update(['cabextract','libmspack0t64'])
    if packages:
        unpack = download_apt(temp,packages)
    else:
        unpack = None
    for src in sorted(wanted):
        names = {n for n in todo if manifest[n]['source']==src}
        if src == 'awards':
            restore_awards(names, temp, save)
        elif src.startswith('xz/'):
            parts = sorted(archives.glob(src[3:]+'.tar.xz.*'))
            with tempfile.TemporaryFile() as stream:
                for part in parts:
                    with part.open('rb') as f:
                        shutil.copyfileobj(f,stream)
                stream.seek(0)
                with tarfile.open(fileobj=stream,mode='r|xz') as tar:
                    for member in tar:
                        if member.name in names and member.isfile():
                            save(member.name,tar.extractfile(member).read())
        elif src.startswith('zip/') or src=='aptos':
            with (open_aptos() if src=='aptos' else zipfile.ZipFile(archives/src[4:])) as z:
                for n in names:
                    save(n,z.read(Path(n).name if src=='aptos' else n))
        else:
            folder = extract_core(temp,unpack) if src=='core' else args.local if src=='local' else unpack
            if not folder or not folder.is_dir():
                stop('找不到字体来源 ' + str(folder))
            lookup = {f.name.lower():f for f in folder.rglob('*') if f.is_file()}
            for n in names:
                f = lookup.get(Path(n).name.lower())
                if not f:
                    stop('缺少文件 ' + n)
                save(n,f.read_bytes())
    for n in todo:
        if not (temp/'stage'/n).is_file():
            stop('解包缺失 ' + n)

def refresh():
    data.mkdir(parents=True,exist_ok=True)
    sp.run(['fc-cache','-f',str(data)],check=True)

def show():
    present = available()
    missing = []
    count = 0
    for n,v in manifest.items():
        f = dest(n)
        if f.is_file() and checksum(f)==v['sha256'] or n.startswith('prior/') and v['sha256'] in present:
            count += 1
        elif needs(n):
            missing.append(n)
    print('本机匹配清单',count,'/',len(manifest),'，本次所选缺少',len(missing))
    families = ['宋体','仿宋','楷体','黑体','微软雅黑','等线','Calibri','Cambria','Arial','Times New Roman','Aptos','Aptos Display','Wingdings']
    if args.awards_key:
        families.extend(['华文中宋','方正小标宋简体','优设标题黑','演示创黑FLY Heavy','汉仪尚巍手书W',
                         '汉仪颜楷简','汉仪书魂体简','演示镇魂行楷','演示流云楷','禹卫书法行书简体'])
    for fam in families:
        f = sp.check_output(['fc-match','-f','%{file}',fam],text=True)
        print(fam,'→',Path(f).name)
    for f in selected_configs.values():
        if not f.is_file() or checksum(f)!=checksum(root/f.name):
            missing.append(f.name)
    if missing:
        stop('需要检查 '+', '.join(missing))

def main():
    if os.geteuid()==0:
        stop('请以日常用户身份运行，无需 sudo')
    for row in (root/'SHA256SUMS').read_text().splitlines():
        h,n = row.split('  ',1)
        if n.startswith('字体包/HUST-Awards.tar.xz.gpg.'):
            if not args.awards_key or args.action != 'install':
                continue
            awards_parts.append(root/safe_name(n))
        if not (root/safe_name(n)).is_file() or checksum(root/safe_name(n))!=h:
            stop('仓库校验失败 '+n)
    if args.action=='verify':
        return show()
    if receipt.is_symlink():
        stop('请检查安装记录的符号链接')
    owned = json.loads(receipt.read_text()) if receipt.exists() else {}
    if args.action=='uninstall':
        if not owned:
            print('没有由本脚本写入的文件，保留原有安装。')
            return
        for n,h in list(owned.items()):
            if n not in configs and n not in manifest:
                stop('安装记录异常')
            f = dest(n)
            if f.is_file() and not f.is_symlink() and checksum(f)==h:
                f.unlink()
            elif f.exists():
                print('保留已修改文件', f)
        receipt.unlink()
        refresh()
        print('已卸载本脚本安装的文件，请重启 WPS。')
        return
    prior = available()
    todo = []
    for n,v in manifest.items():
        if not needs(n):
            continue
        f = dest(n)
        if f.is_symlink() or (f.exists() and checksum(f)!=v['sha256']):
            stop('保留已有的不同版本 '+str(f))
        if f.exists() or (n.startswith('prior/') and v['sha256'] in prior):
            continue
        todo.append(n)
    for f in selected_configs.values():
        if f.is_symlink() or (f.exists() and checksum(f)!=checksum(root/f.name)):
            stop('请先检查本地的不同版本配置 '+str(f))
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        fetch(todo,temp)
        pairs = [(n,temp/'stage'/n) for n in todo]
        for key,f in selected_configs.items():
            if not f.exists():
                pairs.append((key,root/f.name))
        created = []
        try:
            for n,src in pairs:
                f = dest(n)
                f.parent.mkdir(parents=True,exist_ok=True)
                with f.open('xb') as output:
                    created.append(f)
                    with src.open('rb') as inp:
                        shutil.copyfileobj(inp,output)
                f.chmod(0o600)
                owned[n]=checksum(src)
            if created:
                with tempfile.NamedTemporaryFile(dir=conf.parent,mode='w',delete=False) as t:
                    json.dump(owned,t,indent=2)
                os.replace(t.name,receipt)
        except BaseException:
            for f in created:
                f.unlink(missing_ok=True)
            raise
    print('本次新增字体文件',len(todo))
    refresh()
    show()
    print('请保存文件后完全退出并重新打开 WPS。')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['install','verify','uninstall'])
    parser.add_argument('--offline',action='store_true',help='跳过需要在线获取的 Ubuntu 字体软件包')
    parser.add_argument('--accept-core',action='store_true',help='已阅读并接受微软核心字体许可，提取原始包')
    parser.add_argument('--accept-aptos',action='store_true',help='已阅读并接受 Aptos 许可，从微软获取')
    parser.add_argument('--aptos-zip',type=Path,help='可选的微软原始 Aptos 压缩包路径')
    parser.add_argument('--local',type=Path,help='个人此前加装备份目录，仅限有权使用的字体')
    parser.add_argument('--awards-key',type=Path,metavar='FILE',help='使用单独保管的密钥恢复表彰大会 25 个演示字体文件及中文匹配配置')
    args=parser.parse_args()
    selected_configs = configs if args.awards_key else {'@config': conf}
    main()
