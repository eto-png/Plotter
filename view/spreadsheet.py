"""
Página interna (integrada ao QStackedWidget principal) para visualizar
a planilha utilizada no dashboard ativo em uma tabela somente leitura,
seguindo a mesma linguagem visual do Dashboard.
"""

import json
import sqlite3
from pathlib import Path

import pandas as pd
from PySide6 import QtCore, QtWidgets

from config.paths import DASHBOARDS_DIR, SCHEMA_DIR, SHEETS_DIR
from config.locales import languages
from view.components.colors import TemaClaro, TemaEscuro


def _formatar_celula(valor) -> str:
    if valor is None or pd.isna(valor):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _carregar_do_arquivo(caminho: Path) -> tuple[list[str], list[list[str]]]:
    sufixo = caminho.suffix.lower()
    if sufixo == ".csv":
        df = pd.read_csv(caminho)
    else:
        df = pd.read_excel(caminho)

    colunas = [str(col) for col in df.columns]
    linhas = [
        [_formatar_celula(val) for val in row]
        for row in df.itertuples(index=False, name=None)
    ]
    return colunas, linhas


def _carregar_do_sqlite(nome_dashboard: str) -> tuple[list[str], list[list[str]]]:
    db_path = DASHBOARDS_DIR / f"{nome_dashboard}.db"
    if not db_path.exists() or db_path.stat().st_size <= 0:
        raise FileNotFoundError(f"Banco de dados '{nome_dashboard}' não encontrado.")

    conn = sqlite3.connect(db_path)
    try:
        query = """
            SELECT
                v.dt_venda AS "Data",
                p.nm_produto AS "Produto",
                COALESCE(GROUP_CONCAT(DISTINCT c.nm_categoria), '') AS "Categoria",
                lp.qt_produto AS "Quantidade",
                lp.vl_unitario AS "Valor Unitário",
                v.vl_total AS "Valor Total",
                COALESCE(vend.nm_vendedor, '') AS "Vendedor",
                COALESCE(loc.nm_localidade, '') AS "Localidade"
            FROM venda v
            JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda
            JOIN produto p ON lp.cd_produto = p.cd_produto
            LEFT JOIN lista_categoria lc ON p.cd_produto = lc.cd_produto
            LEFT JOIN categoria c ON lc.cd_categoria = c.cd_categoria
            LEFT JOIN vendedor vend ON v.cd_vendedor = vend.cd_vendedor
            LEFT JOIN localidade loc ON v.cd_localidade = loc.cd_localidade
            GROUP BY v.cd_venda, lp.cd_produto
            ORDER BY v.dt_venda ASC
        """
        cursor = conn.execute(query)
        colunas = [desc[0] for desc in cursor.description]
        linhas = [["" if v is None else str(v) for v in row] for row in cursor.fetchall()]
        return colunas, linhas
    finally:
        conn.close()


def carregar_dados_planilha(nome_dashboard: str) -> tuple[str, list[str], list[list[str]]]:
    """
    Carrega a planilha original do dashboard (ou faz fallback para o SQLite).
    Retorna (titulo_exibicao, colunas, linhas).
    """
    arquivo_original = ""
    nome_exibicao = nome_dashboard

    schema_path = SCHEMA_DIR / f"{nome_dashboard}_schema.json"
    if schema_path.exists():
        try:
            conteudo = schema_path.read_text(encoding="utf-8").strip()
            if conteudo:
                dados = json.loads(conteudo)
                meta = dados.get("metadados") or {}
                arquivo_original = meta.get("arquivo_original") or ""
                nome_exibicao = meta.get("nome_exibicao") or nome_dashboard
        except (OSError, json.JSONDecodeError):
            pass

    if arquivo_original:
        candidatos = [
            Path(arquivo_original),
            SHEETS_DIR / Path(arquivo_original).name,
        ]
        for caminho in candidatos:
            if caminho.is_file():
                colunas, linhas = _carregar_do_arquivo(caminho)
                return caminho.name, colunas, linhas

    colunas, linhas = _carregar_do_sqlite(nome_dashboard)
    titulo = Path(arquivo_original).name if arquivo_original else nome_exibicao
    return titulo, colunas, linhas


class SpreadsheetView(QtWidgets.QWidget):
    """Página do QStackedWidget para visualização da planilha em tabela."""

    back_to_dashboard = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setObjectName("conteudo")

        layout_raiz = QtWidgets.QVBoxLayout(self)
        layout_raiz.setContentsMargins(20, 20, 20, 20)
        layout_raiz.setSpacing(16)

        # Card de cabeçalho no mesmo estilo dos cards do Dashboard
        self.header_card = QtWidgets.QFrame()
        self.header_card.setObjectName("sheetHeaderCard")
        self.header_card.setFixedHeight(56)

        header_layout = QtWidgets.QHBoxLayout(self.header_card)
        header_layout.setContentsMargins(16, 8, 16, 8)
        header_layout.setSpacing(12)

        self.btn_voltar = QtWidgets.QPushButton("← Voltar ao Dashboard")
        self.btn_voltar.setObjectName("btnSheetBack")
        self.btn_voltar.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_voltar.clicked.connect(self.back_to_dashboard.emit)

        self.lbl_titulo = QtWidgets.QLabel("Planilha")
        self.lbl_titulo.setObjectName("sheetPageTitle")
        self.lbl_titulo.setAlignment(QtCore.Qt.AlignCenter)

        self.lbl_info = QtWidgets.QLabel("")
        self.lbl_info.setObjectName("sheetPageInfo")
        self.lbl_info.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self._lang_code = str(QtCore.QSettings("TCC", "Plotter").value("language", "pt_BR"))
        self._row_count = 0
        self._column_count = 0

        header_layout.addWidget(self.btn_voltar)
        header_layout.addStretch()
        header_layout.addWidget(self.lbl_titulo)
        header_layout.addStretch()
        header_layout.addWidget(self.lbl_info)

        # Card da tabela
        self.table_card = QtWidgets.QFrame()
        self.table_card.setObjectName("sheetTableCard")
        table_layout = QtWidgets.QVBoxLayout(self.table_card)
        table_layout.setContentsMargins(12, 12, 12, 12)

        self.tabela = QtWidgets.QTableWidget(self.table_card)
        self.tabela.setObjectName("sheetTable")
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.setWordWrap(False)
        table_layout.addWidget(self.tabela)

        layout_raiz.addWidget(self.header_card)
        layout_raiz.addWidget(self.table_card, 1)

        self.aplicar_tema()

    def aplicar_tema(self) -> None:
        settings = QtCore.QSettings("TCC", "Plotter")
        tema_pref = str(settings.value("theme", "dark")).lower()
        tema = TemaEscuro() if tema_pref == "dark" else TemaClaro()

        bg = tema.FUNDO_PRINCIPAL.name()
        card = tema.FUNDO_CARD.name()
        alt = tema.FUNDO_DROPDOWN.name()
        txt = tema.TEXTO_PRINCIPAL.name()
        txt_sec = tema.TEXTO_SECUNDARIO.name()
        destaque = tema.DESTAQUE_PRINCIPAL.name()

        self.setStyleSheet(f"""
            QFrame#sheetHeaderCard, QFrame#sheetTableCard {{
                background-color: {card};
                border-radius: 6px;
            }}
            QLabel#sheetPageTitle {{
                font-family: 'Poppins';
                font-size: 14px;
                font-weight: bold;
                color: {txt};
            }}
            QLabel#sheetPageInfo {{
                font-family: 'Poppins';
                font-size: 12px;
                color: {txt_sec};
            }}
            QPushButton#btnSheetBack {{
                font-family: 'Poppins';
                font-size: 12px;
                color: {txt};
                background-color: {alt};
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 6px 14px;
            }}
            QPushButton#btnSheetBack:hover {{
                border-color: {destaque};
            }}
            QTableWidget#sheetTable {{
                background-color: {bg};
                alternate-background-color: {alt};
                color: {txt};
                gridline-color: {card};
                border: none;
                border-radius: 4px;
                font-family: 'Poppins';
                font-size: 12px;
                selection-background-color: {destaque};
                selection-color: {card};
            }}
            QTableWidget#sheetTable QTableCornerButton::section {{
                background-color: {alt};
                border: none;
            }}
            QHeaderView::section {{
                background-color: {alt};
                color: {txt};
                padding: 6px 10px;
                border: none;
                border-right: 1px solid {card};
                border-bottom: 1px solid {card};
                font-family: 'Poppins';
                font-weight: bold;
                font-size: 12px;
            }}
        """)

    def carregar_planilha(self, nome_dashboard: str) -> None:
        self.aplicar_tema()
        titulo, colunas, linhas = carregar_dados_planilha(nome_dashboard)

        self.lbl_titulo.setText(titulo)
        self._row_count = len(linhas)
        self._column_count = len(colunas)
        self.retranslate(self._lang_code)

        self.tabela.clear()
        self.tabela.setRowCount(len(linhas))
        self.tabela.setColumnCount(len(colunas))
        self.tabela.setHorizontalHeaderLabels(colunas)

        for r, row in enumerate(linhas):
            for c, valor in enumerate(row):
                item = QtWidgets.QTableWidgetItem(valor)
                item.setToolTip(valor)
                self.tabela.setItem(r, c, item)

        header_h = self.tabela.horizontalHeader()
        header_h.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.tabela.resizeColumnsToContents()
        for c in range(len(colunas)):
            largura = self.tabela.columnWidth(c)
            self.tabela.setColumnWidth(c, max(90, min(largura + 16, 280)))

    def retranslate(self, lang_code: str) -> None:
        """Atualiza os textos da tela sem modificar os dados exibidos."""
        self._lang_code = lang_code if lang_code in languages else "pt_BR"
        textos = languages[self._lang_code]
        self.btn_voltar.setText(textos["sheet_back"])
        self.lbl_info.setText(
            textos["sheet_dimensions"].format(
                rows=self._row_count,
                columns=self._column_count,
            )
        )
