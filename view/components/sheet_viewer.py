"""
Diálogo somente leitura para visualizar a planilha utilizada no dashboard ativo.
"""

import json
import sqlite3
from pathlib import Path

import pandas as pd
from PySide6 import QtCore, QtWidgets

from config.paths import DASHBOARDS_DIR, SCHEMA_DIR, SHEETS_DIR
from view.components.colors import TemaClaro, TemaEscuro

TipoAba = tuple[str, list[str], list[list[str]]]


def _formatar_celula(valor) -> str:
    if valor is None or pd.isna(valor):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _carregar_do_arquivo(caminho: Path) -> list[TipoAba]:
    sufixo = caminho.suffix.lower()
    if sufixo == ".csv":
        abas = [(caminho.stem, pd.read_csv(caminho))]
    else:
        abas = list(pd.read_excel(caminho, sheet_name=None).items())

    return [
        (
            str(nome_aba),
            [str(coluna) for coluna in df.columns],
            [
                [_formatar_celula(valor) for valor in linha]
                for linha in df.itertuples(index=False, name=None)
            ],
        )
        for nome_aba, df in abas
    ]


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


def carregar_dados_planilha(nome_dashboard: str) -> tuple[str, list[TipoAba]]:
    """
    Carrega todas as abas da planilha original (ou faz fallback para o SQLite).
    Retorna (titulo_exibicao, [(nome_aba, colunas, linhas), ...]).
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
                return caminho.name, _carregar_do_arquivo(caminho)

    colunas, linhas = _carregar_do_sqlite(nome_dashboard)
    titulo = Path(arquivo_original).name if arquivo_original else nome_exibicao
    return titulo, [("Vendas", colunas, linhas)]


class SheetViewerDialog(QtWidgets.QDialog):
    """Janela interna somente leitura para visualização da planilha."""

    def __init__(
        self,
        titulo_planilha: str,
        abas: list[TipoAba],
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"Planilha: {titulo_planilha}")
        self.resize(960, 600)
        self.setMinimumSize(640, 400)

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
            QDialog {{
                background-color: {bg};
                color: {txt};
                font-family: 'Poppins';
            }}
            QLabel#sheetTitle {{
                font-size: 16px;
                font-weight: bold;
                color: {txt};
            }}
            QLabel#sheetSubtitle {{
                font-size: 12px;
                color: {txt_sec};
            }}
            QTableWidget {{
                background-color: {card};
                alternate-background-color: {alt};
                color: {txt};
                gridline-color: {bg};
                border: 1px solid {alt};
                border-radius: 6px;
                font-size: 12px;
                selection-background-color: {destaque};
                selection-color: {card};
            }}
            QTabWidget::pane {{
                border: 1px solid {alt};
                border-radius: 6px;
            }}
            QTabBar::tab {{
                background-color: {card};
                color: {txt};
                padding: 6px 12px;
                border: 1px solid {alt};
            }}
            QTabBar::tab:selected {{
                background-color: {destaque};
            }}
            QHeaderView::section {{
                background-color: {alt};
                color: {txt};
                padding: 6px 10px;
                border: none;
                border-right: 1px solid {bg};
                border-bottom: 1px solid {bg};
                font-weight: bold;
                font-size: 12px;
            }}
            QPushButton#btnCloseSheet {{
                background-color: {card};
                color: {txt};
                border: 1px solid {txt_sec};
                border-radius: 6px;
                padding: 6px 18px;
                font-size: 12px;
            }}
            QPushButton#btnCloseSheet:hover {{
                border-color: {destaque};
            }}
        """)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header = QtWidgets.QHBoxLayout()
        lbl_titulo = QtWidgets.QLabel(titulo_planilha)
        lbl_titulo.setObjectName("sheetTitle")
        lbl_sub = QtWidgets.QLabel()
        lbl_sub.setObjectName("sheetSubtitle")
        header.addWidget(lbl_titulo)
        header.addStretch()
        header.addWidget(lbl_sub)
        layout.addLayout(header)

        self.lbl_subtitulo = lbl_sub
        self.abas = QtWidgets.QTabWidget(self)
        for nome_aba, colunas, linhas in abas:
            tabela = QtWidgets.QTableWidget(len(linhas), len(colunas), self.abas)
            tabela.setHorizontalHeaderLabels(colunas)
            tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
            tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            tabela.setAlternatingRowColors(True)
            tabela.setWordWrap(False)

            for r, linha in enumerate(linhas):
                for c, valor in enumerate(linha):
                    item = QtWidgets.QTableWidgetItem(valor)
                    item.setToolTip(valor)
                    tabela.setItem(r, c, item)

            header_h = tabela.horizontalHeader()
            header_h.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
            tabela.resizeColumnsToContents()
            for c in range(len(colunas)):
                largura = tabela.columnWidth(c)
                tabela.setColumnWidth(c, max(90, min(largura + 16, 280)))

            self.abas.addTab(tabela, nome_aba)

        def atualizar_subtitulo(indice: int) -> None:
            if 0 <= indice < len(abas):
                _, colunas, linhas = abas[indice]
                self.lbl_subtitulo.setText(f"{len(linhas)} linhas × {len(colunas)} colunas")

        self.abas.currentChanged.connect(atualizar_subtitulo)
        atualizar_subtitulo(self.abas.currentIndex())
        layout.addWidget(self.abas)

        rodape = QtWidgets.QHBoxLayout()
        rodape.addStretch()
        btn_fechar = QtWidgets.QPushButton("Fechar")
        btn_fechar.setObjectName("btnCloseSheet")
        btn_fechar.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_fechar.clicked.connect(self.accept)
        rodape.addWidget(btn_fechar)
        layout.addLayout(rodape)
