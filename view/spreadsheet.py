"""
Página interna (integrada ao QStackedWidget principal) para visualizar
a planilha utilizada no dashboard ativo em uma tabela somente leitura,
seguindo a mesma linguagem visual do Dashboard.
"""

import json
import sqlite3
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from PySide6 import QtCore, QtWidgets

from config.paths import DASHBOARDS_DIR, SCHEMA_DIR, SHEETS_DIR
from config.locales import languages
from model.services.spreadsheet_formula import FormulaEvaluator
from view.components.colors import TemaClaro, TemaEscuro


def _formatar_celula(valor) -> str:
    if valor is None or pd.isna(valor):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, float):
        return f"{valor:.2f}"
    return str(valor)


def _carregar_do_arquivo(caminho: Path) -> tuple[list[str], list[list[str]]]:
    sufixo = caminho.suffix.lower()
    if sufixo == ".csv":
        df = pd.read_csv(caminho)
    elif sufixo == ".xlsx":
        # Lê as células diretamente para não depender de resultados em cache,
        # que podem não existir no arquivo mesmo quando a fórmula está presente.
        workbook_formulas = load_workbook(caminho, data_only=False, read_only=False)
        workbook_cached = load_workbook(caminho, data_only=True, read_only=False)
        try:
            avaliador = FormulaEvaluator(workbook_formulas)
            worksheet = workbook_formulas.worksheets[0]
            cached_sheet = workbook_cached.worksheets[0]
            matriz = []
            for linha in worksheet.iter_rows():
                valores = []
                for celula in linha:
                    valor = celula.value
                    if isinstance(valor, str) and valor.startswith("="):
                        try:
                            valor = avaliador.avaliar(valor[1:], worksheet.title)
                        except (ArithmeticError, KeyError, TypeError, ValueError, SyntaxError):
                            valor = cached_sheet[celula.coordinate].value
                    valores.append(valor)
                matriz.append(valores)

            cabecalhos = matriz[0] if matriz else []
            nomes_colunas = []
            repeticoes = {}
            for indice, nome in enumerate(cabecalhos):
                nome = f"Unnamed: {indice}" if nome is None or str(nome).strip() == "" else str(nome)
                repeticao = repeticoes.get(nome, 0)
                repeticoes[nome] = repeticao + 1
                nomes_colunas.append(f"{nome}.{repeticao}" if repeticao else nome)
            df = pd.DataFrame(matriz[1:], columns=nomes_colunas)
        finally:
            workbook_formulas.close()
            workbook_cached.close()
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


class SpreadsheetLoadThread(QtCore.QThread):
    """Lê a planilha e calcula fórmulas sem bloquear a interface."""

    carregado = QtCore.Signal(int, str, list, list)
    falhou = QtCore.Signal(int, str)

    def __init__(self, requisicao: int, nome_dashboard: str, parent=None):
        super().__init__(parent)
        self.requisicao = requisicao
        self.nome_dashboard = nome_dashboard

    def run(self):
        try:
            titulo, colunas, linhas = carregar_dados_planilha(self.nome_dashboard)
            self.carregado.emit(self.requisicao, titulo, colunas, linhas)
        except Exception as exc:
            self.falhou.emit(self.requisicao, str(exc))


class SpreadsheetTableModel(QtCore.QAbstractTableModel):
    """Modelo leve para exibir muitas células sem criar um widget por célula."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colunas: list[str] = []
        self.linhas: list[list[str]] = []

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.linhas)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.colunas)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in (
            QtCore.Qt.ItemDataRole.DisplayRole,
            QtCore.Qt.ItemDataRole.ToolTipRole,
        ):
            return None
        return self.linhas[index.row()][index.column()]

    def flags(self, index):
        if not index.isValid():
            return QtCore.Qt.ItemFlag.NoItemFlags
        return QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role != QtCore.Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == QtCore.Qt.Orientation.Horizontal:
            return self.colunas[section] if section < len(self.colunas) else None
        return str(section + 1)

    def definir_dados(self, colunas: list[str], linhas: list[list[str]]) -> None:
        self.beginResetModel()
        self.colunas = colunas
        self.linhas = linhas
        self.endResetModel()


class SpreadsheetView(QtWidgets.QWidget):
    """Página do QStackedWidget para visualização da planilha em tabela."""

    back_to_dashboard = QtCore.Signal()
    load_failed = QtCore.Signal(str)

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
        self._load_request_id = 0
        self._load_threads: list[SpreadsheetLoadThread] = []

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

        self.tabela = QtWidgets.QTableView(self.table_card)
        self.tabela.setObjectName("sheetTable")
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.setWordWrap(False)
        self._table_model = SpreadsheetTableModel(self.tabela)
        self.tabela.setModel(self._table_model)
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
            QTableView#sheetTable {{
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
            QTableView#sheetTable QTableCornerButton::section {{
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
        """Inicia a leitura em segundo plano e deixa a interface livre."""
        self.aplicar_tema()
        self._load_request_id += 1
        requisicao = self._load_request_id
        self._table_model.definir_dados([], [])
        self._row_count = 0
        self._column_count = 0
        self.retranslate(self._lang_code)

        worker = SpreadsheetLoadThread(requisicao, nome_dashboard, parent=self)
        worker.carregado.connect(self._ao_carregar_planilha)
        worker.falhou.connect(self._ao_falhar_carregamento)
        worker.finished.connect(self._ao_finalizar_thread)
        self._load_threads.append(worker)
        worker.start()

    def aguardar_carregamentos(self) -> None:
        """Espera as leituras em andamento antes de destruir os QThreads."""
        for worker in list(self._load_threads):
            if worker.isRunning():
                worker.wait()

    @QtCore.Slot(int, str, list, list)
    def _ao_carregar_planilha(self, requisicao: int, titulo: str, colunas: list, linhas: list) -> None:
        if requisicao != self._load_request_id:
            return
        self.lbl_titulo.setText(titulo)
        self._row_count = len(linhas)
        self._column_count = len(colunas)
        self.retranslate(self._lang_code)
        self._table_model.definir_dados(colunas, linhas)

        header_h = self.tabela.horizontalHeader()
        header_h.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        for c in range(len(colunas)):
            conteudos = [colunas[c]]
            conteudos.extend(row[c] for row in linhas[:100] if c < len(row))
            largura = max(
                (self.tabela.fontMetrics().horizontalAdvance(str(valor)) for valor in conteudos),
                default=90,
            )
            self.tabela.setColumnWidth(c, max(90, min(largura + 24, 280)))

    @QtCore.Slot(int, str)
    def _ao_falhar_carregamento(self, requisicao: int, mensagem: str) -> None:
        if requisicao == self._load_request_id:
            self.load_failed.emit(mensagem)

    @QtCore.Slot()
    def _ao_finalizar_thread(self) -> None:
        worker = self.sender()
        if worker in self._load_threads:
            self._load_threads.remove(worker)
        if worker is not None:
            worker.deleteLater()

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
