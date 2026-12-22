"""Copy just the example outputs from a verified desktop release."""
from pathlib import Path
import argparse
import hashlib
import zipfile

APP = Path(__file__).resolve().parent / 'app'
PACKAGES = {
    '30d0a6c309d573e1806d7eb4b7dcd67cd8e506a6275b339c30a72f9154c3c70d': 'Rupture Studio.app/Contents/Resources/',
    'a266dc4854689286acfbab97045707c0f898870cac9763b8596975b174edd9c7': 'RuptureStudio/app/',
}
FOLDERS = ('demo/output/', 'demo/finite/output/')
EXTRA = ('samples/check43/mac/green_func/grn_d43', 'samples/check43/exe/green_func/grn_d43')


def digest(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def restore(filename):
    with open(filename, 'rb') as file:
        prefix = PACKAGES.get(digest(file))
        if not prefix:
            raise ValueError('压缩包的 SHA-256 与本版本不符，请核对平台和版本。')
        with zipfile.ZipFile(file) as archive:
            selected = {}
            for entry in archive.infolist():
                name = entry.filename
                if not name.startswith(prefix) or entry.is_dir():
                    continue
                tail = name[len(prefix):]
                if not (tail.startswith(FOLDERS) or tail in EXTRA):
                    continue
                target = APP / tail
                if not target.resolve().is_relative_to(APP.resolve()):
                    raise ValueError('算例文件路径越界')
                selected[target] = entry
            if len(selected) != 211:
                raise ValueError('算例文件数量与发行版不符')
            for path, entry in selected.items():
                if path.exists():
                    with path.open('rb') as current, archive.open(entry) as src:
                        if digest(current) != digest(src):
                            raise FileExistsError(f'保留已有文件，未覆盖 {path}')
            copied = 0
            for path, entry in selected.items():
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    data = archive.read(entry)
                    with path.open('xb') as dst:
                        dst.write(data)
                    copied += 1
            print(f'算例文件共 {len(selected)} 个，本次导入 {copied} 个。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='从本版本的桌面 ZIP 中导入算例，不安装运行环境。')
    parser.add_argument('zip', type=Path, help='下载的 Mac 或 Windows 发行包路径')
    restore(parser.parse_args().zip)
