# PyInstaller build for the single-file Windows app.
# Build: .venv\Scripts\pyinstaller --noconfirm Reflection.spec   ->  dist\Reflection.exe
a = Analysis(
    ["app/__main__.py"],
    pathex=["."],
    datas=[("app/assets", "app/assets")],
    hiddenimports=["app.ui.app_window"],
    excludes=["PIL", "pytest", "numpy", "unittest", "pydoc", "test"],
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
