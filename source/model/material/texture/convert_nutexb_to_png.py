from sys import platform
from pathlib import Path
from subprocess import DEVNULL, PIPE, run
import subprocess

_ULTIMATE_TEX_PATH: Path | None = None
_SUBPROCESS_KWARGS = (
    {"creationflags": subprocess.CREATE_NO_WINDOW}
    if platform.startswith("win") and hasattr(subprocess, "CREATE_NO_WINDOW")
    else {}
)


def get_ultimate_tex_path() -> Path:
    global _ULTIMATE_TEX_PATH
    if _ULTIMATE_TEX_PATH is not None:
        return _ULTIMATE_TEX_PATH
    from ....core.bundled_tools import ensure_runnable, macos_arch_folder
    base_path = Path(__file__).parent.parent.parent.parent.parent / "dependencies" / "ultimate_tex"
    if platform.startswith('win'):
        resolved = base_path / "win" / "ultimate_tex_cli.exe"
    elif platform.startswith('lin'):
        resolved = base_path / "linux" / "ultimate_tex_cli"
    elif platform.startswith('dar'):
        resolved = base_path / "macos" / macos_arch_folder() / "ultimate_tex_cli"
    else:
        raise RuntimeError(f"Unknown platform `{platform}`")
    _ULTIMATE_TEX_PATH = ensure_runnable(resolved)
    return _ULTIMATE_TEX_PATH


# ultimate_tex_cli 0.3+ parses --format with image_dds 0.7 names and silently writes
# BC7Unorm for any name it doesn't know, so translate the nutexb-style names used here.
_CLI_FORMAT_NAMES = {
    'R8G8B8A8Unorm': 'Rgba8Unorm', 'R8G8B8A8Srgb': 'Rgba8UnormSrgb',
    'R32G32B32A32Float': 'Rgba32Float',
    'B8G8R8A8Unorm': 'Bgra8Unorm', 'B8G8R8A8Srgb': 'Bgra8UnormSrgb',
    'BC1Unorm': 'BC1RgbaUnorm', 'BC1Srgb': 'BC1RgbaUnormSrgb',
    'BC2Unorm': 'BC2RgbaUnorm', 'BC2Srgb': 'BC2RgbaUnormSrgb',
    'BC3Unorm': 'BC3RgbaUnorm', 'BC3Srgb': 'BC3RgbaUnormSrgb',
    'BC4Unorm': 'BC4RUnorm', 'BC4Snorm': 'BC4RSnorm',
    'BC5Unorm': 'BC5RgUnorm', 'BC5Snorm': 'BC5RgSnorm',
    'BC6Ufloat': 'BC6hRgbUfloat', 'BC6Sfloat': 'BC6hRgbSfloat',
    'BC7Unorm': 'BC7RgbaUnorm', 'BC7Srgb': 'BC7RgbaUnormSrgb',
}


def ultimate_tex_format(name: str) -> str:
    """The ultimate_tex_cli --format value for a nutexb format name (R8Unorm is unchanged)."""
    return _CLI_FORMAT_NAMES.get(name, name)


def convert_nutexb_to_png(nutexb_filepath: Path, output_filepath: Path):
    ultimate_tex_path = get_ultimate_tex_path()
    run(
        [ultimate_tex_path, str(nutexb_filepath), str(output_filepath)],
        stdout=DEVNULL,
        stderr=PIPE,
        check=True,
        **_SUBPROCESS_KWARGS,
    )

def batch_convert_nutexb_to_png(dir: Path):
    nutexb_paths: set[Path] = {path for path in dir.glob("*.nutexb")}

    for nutexb_path in nutexb_paths:
        out_path = nutexb_path.parent / (nutexb_path.stem + ".png")
        convert_nutexb_to_png(nutexb_path, out_path)

def main():
    test_path = Path(r"C:\Users\Carlos\Documents\Switch Modding\Mod Creation\Programs For Modding\ArcCross\root\fighter\captain\model\body\c00")
    batch_convert_nutexb_to_png(test_path)

if __name__ == '__main__':
    main()

