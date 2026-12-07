# PyInstaller build for the single-file Windows app.
# Build: .venv\Scripts\pyinstaller --noconfirm Reflection.spec   ->  dist\Reflection.exe
#
# Dictation bundles its native parts: PortAudio (sounddevice), CTranslate2 and the Silero VAD model
# (faster-whisper, onnxruntime) and PyAV. The Whisper model itself is not bundled: the user downloads it once
# from Settings -> Dictation into the app's data folder.
from PyInstaller.utils.hooks import collect_all

datas = [("app/assets", "app/assets")]
binaries = []
hiddenimports = ["app.ui.app_window"]
for package in ("faster_whisper", "ctranslate2", "sounddevice", "_sounddevice_data", "onnxruntime", "tokenizers",
                "av"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["app/__main__.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["PIL", "pytest", "unittest", "pydoc", "test", "torch", "tensorflow", "matplotlib", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Reflection",
    icon="app/assets/app.ico",
    console=False,
    upx=False,
    disable_windowed_traceback=False,
)
