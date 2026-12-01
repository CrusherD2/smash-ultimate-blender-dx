from sys import platform
from platform import processor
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
    base_path = Path(__file__).parent.parent.parent.parent.parent / "dependencies" / "ultimate_tex"
    if platform.startswith('win'):
        resolved = base_path / "win" / "ultimate_tex_cli.exe"
    elif platform.startswith('lin'):
        resolved = base_path / "linux" / "ultimate_tex_cli"
    elif platform.startswith('dar'):
        if processor() == "arm":
            resolved = base_path / "macos"/ "arm64" / "ultimate_tex_cli"
        elif processor() == "i386":
            resolved = base_path / "macos"/ "x86" / "ultimate_tex_cli"
        else:
            raise RuntimeError(f"On macos but with unknown processor{processor()}")
    else:
        raise RuntimeError(f"Unknown platform `{platform}`")
    _ULTIMATE_TEX_PATH = resolved
    return resolved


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

