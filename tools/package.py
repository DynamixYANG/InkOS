"""Package explicitly supplied build directories; never traverse device backups."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ('InkOS.ino.bootloader.bin', 'InkOS.ino.partitions.bin', 'InkOS.ino.bin')
SKIP_SUFFIXES = {'.pdb', '.log', '.bin'}
SKIP_PARTS = {'.local', 'backups', 'private', 'obj'}

def source_version(path, pattern):
    match = re.search(pattern, (ROOT / path).read_text(encoding='utf-8'))
    if not match: raise SystemExit(f'Version not found in {path}')
    return match.group(1)

FIRMWARE_VERSION = source_version('firmware/InkOS/src/Ota.cpp', r'VERSION\[\]="([0-9.]+)"')
STUDIO_VERSION = source_version('desktop/InkOS.Studio/InkOS.Studio.csproj', r'<Version>([0-9.]+)</Version>')

def iter_studio_files(studio_dir: Path):
    for path in sorted(studio_dir.rglob('*')):
        if not path.is_file() or path.suffix.lower() in SKIP_SUFFIXES:
            continue
        if any(name in SKIP_PARTS for name in path.relative_to(studio_dir).parts):
            continue
        yield path

def package_studio_windows(studio_dir: Path, output_dir: Path, studio_version: str) -> Path:
    if not (studio_dir / 'InkOS Studio.exe').is_file():
        raise SystemExit('Windows Studio publish directory must contain InkOS Studio.exe')
    app = output_dir / f'InkOS-Studio-{studio_version}-Windows-x64.zip'
    with zipfile.ZipFile(app, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in iter_studio_files(studio_dir):
            z.write(path, Path('InkOS Studio') / path.relative_to(studio_dir))
        z.write(ROOT / 'LICENSE', 'InkOS Studio/InkOS-LICENSE.txt')
        z.writestr('README.txt',
                   'Extract the entire folder, then run InkOS Studio/InkOS Studio.exe.\n'
                   'The Windows x64 .NET runtime and notices are included. Keep all files together.\n'
                   'https://github.com/DynamixYANG/InkOS/blob/main/docs/CONFIGURATION.md\n')
    return app

def package_studio_unix(studio_dir: Path, output_dir: Path, studio_version: str, platform_label: str, readme_text: str) -> Path:
    binary = studio_dir / 'InkOS Studio'
    if not binary.is_file():
        raise SystemExit(f'{platform_label} Studio publish directory must contain InkOS Studio')
    app = output_dir / f'InkOS-Studio-{studio_version}-{platform_label}.tar.gz'
    with tarfile.open(app, 'w:gz', compresslevel=6) as t:
        for path in iter_studio_files(studio_dir):
            rel = path.relative_to(studio_dir)
            arcname = (Path('InkOS Studio') / rel).as_posix()
            info = t.gettarinfo(str(path), arcname=arcname)
            if rel.as_posix() == 'InkOS Studio':
                info.mode = 0o755
            elif info.mode & 0o111:
                info.mode = 0o755
            else:
                info.mode = 0o644
            with path.open('rb') as fh:
                t.addfile(info, fh)
        lic_info = t.gettarinfo(str(ROOT / 'LICENSE'), arcname='InkOS Studio/InkOS-LICENSE.txt')
        lic_info.mode = 0o644
        with (ROOT / 'LICENSE').open('rb') as fh:
            t.addfile(lic_info, fh)
        readme_bytes = readme_text.encode('utf-8')
        readme_info = tarfile.TarInfo(name='README.txt')
        readme_info.size = len(readme_bytes)
        readme_info.mode = 0o644
        t.addfile(readme_info, io.BytesIO(readme_bytes))
    return app

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firmware', type=Path)
    parser.add_argument('--studio', '--studio-win-x64', dest='studio_win_x64', type=Path, help='Windows x64 Studio publish directory')
    parser.add_argument('--studio-linux-x64', type=Path, help='Linux x64 Studio publish directory')
    parser.add_argument('--studio-osx-arm64', type=Path, help='macOS arm64 (Apple Silicon) Studio publish directory')
    parser.add_argument('--studio-osx-x64', type=Path, help='macOS x64 (Intel) Studio publish directory')
    parser.add_argument('--studio-only', action='store_true', help='Package only the supplied Studio directories without firmware')
    parser.add_argument('--bridge', type=Path, help='Compiled storage_bridge.ino.bin for one-time USB migration')
    parser.add_argument('--assets', type=Path, default=ROOT / 'out/assets')
    parser.add_argument('--output', type=Path, help='Default: out/release-<firmware version>')
    parser.add_argument('--version', default=FIRMWARE_VERSION, help='Firmware version (default: Ota.cpp)')
    parser.add_argument('--studio-version', default=STUDIO_VERSION, help='Studio version (default: csproj)')
    args = parser.parse_args()
    version = args.version
    args.output = args.output or ROOT / f'out/release-{version}'
    args.output.mkdir(parents=True, exist_ok=True)
    artifacts = []

    if not args.studio_only:
        if not args.firmware or not args.bridge:
            parser.error('--firmware and --bridge are required unless --studio-only is set')
        if not args.bridge.is_file():
            parser.error('Missing USB storage maintenance bridge')
        for name in FIRMWARE:
            if not (args.firmware / name).is_file():
                parser.error(f'Missing firmware image: {name}')
        from migrate_ota import validate_layout
        from ota import package
        validate_layout(args.firmware / 'InkOS.ino.partitions.bin')
        if not (args.assets / 'fonts.bin').is_file():
            parser.error('Run tools/generate_cjk_fonts.py first.')
        ota = args.output / f'InkOS-OTA-{version}.zip'
        package(args.firmware / 'InkOS.ino.bin', args.assets / 'manifest.json', ota, version=version)
        artifacts.append(ota)
        fw = args.output / f'InkOS-USB-Migration-{version}.zip'
        with zipfile.ZipFile(fw, 'w', zipfile.ZIP_DEFLATED) as z:
            for name in FIRMWARE:
                z.write(args.firmware / name, name)
            for name in ['fonts.bin', 'manifest.json']:
                z.write(args.assets / name, 'assets/' + name)
            z.write(args.bridge, 'storage_bridge.ino.bin')
            for relative in ['LICENSE', 'docs/OTA.md', 'tools/migrate_ota.py', 'tools/migrate_extfs.py', 'tools/external_flash.py', 'tools/ota.py', 'docs/HARDWARE.md', 'docs/BUILD.md', 'docs/THIRD_PARTY.md',
                             'assets/SunCalc-LICENSE', 'assets/opencc/LICENSE', 'assets/opencc/SOURCE.md', 'assets/fonts/license.txt', 'assets/icons/mdi/LICENSE', 'assets/icons/mdi/SOURCE.md', 'assets/icons/lucide/LICENSE', 'assets/icons/lucide/SOURCE.md', 'libraries/pugixml/LICENSE.md', 'libraries/pugixml/SOURCE.md', 'docs/ICLOUD.md',
                             'assets/licenses/LGPL-2.1.txt', 'assets/licenses/Apache-2.0.txt',
                             'assets/licenses/libb64-LICENSE.txt',
                             'assets/fonts/terminus/OFL.TXT', 'assets/fonts/source-han-sans/OFL.txt', 'assets/fonts/source-han-sans/SOURCE.md', 'libraries/uICAL/LICENSE', 'tools/flash.py']:
                z.write(ROOT / relative, relative)
            package_files = [(name, args.firmware / name) for name in FIRMWARE] + [('assets/' + name, args.assets / name) for name in ['fonts.bin', 'manifest.json']] + [('storage_bridge.ino.bin', args.bridge)]
            sums = ''.join(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + name + '\n' for name, path in package_files)
            z.writestr('SHA256SUMS', sums)
            z.writestr('README.txt', f'InkOS {version} / USB STORAGE MIGRATION / internal 5.9375 MiB A/B slots + fonts / external 4 MiB LittleFS\n'
                       f'Read docs/OTA.md before use. Keep previous app/font images and a private full internal backup.\n'
                       'Use tools/migrate_ota.py with explicit device MAC, paths and backups; never erase-flash or use a merged image.\n'
                       f'Normal future IP upgrades use the separate InkOS-OTA-{version}.zip (app-only).\n')
        artifacts.append(fw)

    if args.studio_win_x64:
        artifacts.append(package_studio_windows(args.studio_win_x64, args.output, args.studio_version))
    if args.studio_linux_x64:
        artifacts.append(package_studio_unix(
            args.studio_linux_x64, args.output, args.studio_version, 'Linux-x64',
            'Extract the entire folder, then run "./InkOS Studio/InkOS Studio".\n'
            'The Linux x64 .NET runtime and notices are included. Keep all files together.\n'
            'For USB serial access on Linux, ensure your user is in the dialout group.\n'
            'https://github.com/DynamixYANG/InkOS/blob/main/docs/CONFIGURATION.md\n'))
    if args.studio_osx_arm64:
        artifacts.append(package_studio_unix(
            args.studio_osx_arm64, args.output, args.studio_version, 'macOS-arm64',
            'Extract the entire folder, then run "./InkOS Studio/InkOS Studio" (Apple Silicon).\n'
            'If macOS Gatekeeper blocks the unsigned binary, run:\n'
            '  xattr -dr com.apple.quarantine "InkOS Studio"\n'
            'The macOS arm64 .NET runtime and notices are included. Keep all files together.\n'
            'https://github.com/DynamixYANG/InkOS/blob/main/docs/CONFIGURATION.md\n'))
    if args.studio_osx_x64:
        artifacts.append(package_studio_unix(
            args.studio_osx_x64, args.output, args.studio_version, 'macOS-x64',
            'Extract the entire folder, then run "./InkOS Studio/InkOS Studio" (Intel Mac).\n'
            'If macOS Gatekeeper blocks the unsigned binary, run:\n'
            '  xattr -dr com.apple.quarantine "InkOS Studio"\n'
            'The macOS x64 .NET runtime and notices are included. Keep all files together.\n'
            'https://github.com/DynamixYANG/InkOS/blob/main/docs/CONFIGURATION.md\n'))

    if not artifacts:
        parser.error('No artifacts requested.')

    sums = ''.join(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + path.name + '\n' for path in artifacts)
    (args.output / 'SHA256SUMS').write_text(sums, encoding='utf-8')
    for path in artifacts:
        print(f'{path.name}: {path.stat().st_size} bytes')

if __name__ == '__main__':
    main()
