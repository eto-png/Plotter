import sys
from pathlib import Path

if getattr(sys, 'frozen', False):
    # Caminho da pasta onde o Plotter.exe está localizado
    ROOT_DIR = Path(sys.executable).resolve().parent
else:
    # Caminho raiz no modo desenvolvimento (VS Code)
    ROOT_DIR = Path(__file__).resolve().parent.parent

# visuais
ASSETS_DIR = ROOT_DIR / "assets"
IMAGES_DIR = ASSETS_DIR / "images"
ICON_PATH = IMAGES_DIR / "icon plotter.png"
FONTS_DIR = ASSETS_DIR / "fonts"
STYLE_PATH = ASSETS_DIR / "style"

# dados
DATA_DIR = ROOT_DIR / "data"
DASHBOARDS_DIR = DATA_DIR / "dashboards"
SCHEMA_DIR = DATA_DIR / "schema"
SHEETS_DIR = DATA_DIR / "sheets"

#ia
AI_DIR = ROOT_DIR / "ai"

# estáticos
STATIC_DIR = ROOT_DIR / "static"
DASHBOARD_MODELS_DIR = STATIC_DIR / "dashboard_models"

