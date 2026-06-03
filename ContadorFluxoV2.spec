# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_all


datas = [("config.json", "."), ("yolov8n.pt", "."), ("app_icon.ico", ".")]
binaries = []
hiddenimports = []
icon_path = "app_icon.ico"

excluded_modules = [
    "tensorflow",
    "keras",
    "tensorboard",
    "openvino",
    "onnx",
    "onnxruntime",
    "scipy",
    "sklearn",
    "pandas",
    "polars",
    "seaborn",
    "boto3",
    "botocore",
    "s3transfer",
    "grpc",
    "h5py",
    "IPython",
    "jupyter",
    "notebook",
    "tkinter",
    "PIL.ImageTk",
    "torchaudio",
]


def is_excluded(name):
    normalized = name.replace("\\", "/").lower()
    return any(part.lower() in normalized for part in excluded_modules)

for package in ("ultralytics", "torch", "cv2"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += [item for item in package_datas if not is_excluded(str(item[0])) and not is_excluded(str(item[1]))]
    binaries += [item for item in package_binaries if not is_excluded(str(item[0])) and not is_excluded(str(item[1]))]
    hiddenimports += [item for item in package_hiddenimports if not is_excluded(item)]


def build_analysis(script):
    return Analysis(
        [script],
        pathex=[],
        binaries=binaries,
        datas=datas,
        hiddenimports=hiddenimports,
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        excludes=excluded_modules,
        noarchive=False,
        optimize=0,
    )


a_main = build_analysis("main.py")
pyz_main = PYZ(a_main.pure)
exe_main = EXE(
    pyz_main,
    a_main.scripts,
    [],
    exclude_binaries=True,
    name="ContadorFluxoV2",
    icon=icon_path,
    console=True,
)

a_calibrador = build_analysis("calibrador.py")
pyz_calibrador = PYZ(a_calibrador.pure)
exe_calibrador = EXE(
    pyz_calibrador,
    a_calibrador.scripts,
    [],
    exclude_binaries=True,
    name="CalibradorFluxoV2",
    icon=icon_path,
    console=True,
)

a_tray = build_analysis("tray_app.py")
pyz_tray = PYZ(a_tray.pure)
exe_tray = EXE(
    pyz_tray,
    a_tray.scripts,
    [],
    exclude_binaries=True,
    name="ContadorFluxoV2Tray",
    icon=icon_path,
    console=False,
)

coll = COLLECT(
    exe_main,
    exe_calibrador,
    exe_tray,
    a_main.binaries,
    a_main.datas,
    a_calibrador.binaries,
    a_calibrador.datas,
    a_tray.binaries,
    a_tray.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="ContadorFluxoV2",
)
