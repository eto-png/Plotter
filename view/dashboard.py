import json
from PySide6 import QtCore, QtWidgets

from config.locales import languages, traduzir_rotulo_dashboard
from config.paths import SCHEMA_DIR
from controller.dashboard_controller import DashboardController
from model.database.banco import BancoOperacoes
from model.services.dashboard_builder import DashboardBuilder
from view.components.charts import BaseGrafico, CardFiltro, CardTitulo, CardKPI, LinhaDoTempo


class Dashboard(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()

        # Cria o conteudo da pagina
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)  # Faz com que o QSS seja aplicado nessa subclasse
        self.setObjectName("conteudo")

        self.banco: BancoOperacoes | None = None
        self.controller: DashboardController | None = None
        self.layout_data: dict | None = None
        self._filtros_ocultos: list[CardFiltro] = []
        self.nome_dashboard_atual: str | None = None
        self._lang_code = str(QtCore.QSettings("TCC", "Plotter").value("language", "pt_BR"))
        self._nome_exibicao_dashboard: str | None = None
        self._nome_perfil_dashboard = DashboardBuilder.FALLBACK_PERFIL
        self._card_titulo_dashboard: CardTitulo | None = None

        layout_raiz = QtWidgets.QVBoxLayout(self)
        layout_raiz.setContentsMargins(0, 0, 0, 0)
        layout_raiz.setSpacing(0)

        self.scroll_area = QtWidgets.QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.scroll_area.setStyleSheet("background: transparent;")

        self.container = QtWidgets.QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.grid_layout = QtWidgets.QGridLayout(self.container)
        self.grid_layout.setContentsMargins(16, 16, 16, 16)
        self.grid_layout.setHorizontalSpacing(16)
        self.grid_layout.setVerticalSpacing(12)
        # A área central ocupa aproximadamente dois terços da tela; a coluna
        # lateral fica reservada para filtros e KPIs.
        for coluna in range(12):
            self.grid_layout.setColumnStretch(coluna, 1)
            
        self.grid_layout.setRowStretch(1, 1)
        self.grid_layout.setRowStretch(2, 1)
        # A altura que sobrar na janela aumenta os gráficos inferiores,
        # sem criar espaços entre o cabeçalho e o gráfico principal.

        self.scroll_area.setWidget(self.container)
        layout_raiz.addWidget(self.scroll_area)

    @staticmethod
    def _ler_perfil_schema(nome_dashboard: str) -> str:
        schema_path = SCHEMA_DIR / f"{nome_dashboard}_schema.json"
        if schema_path.exists():
            try:
                conteudo = schema_path.read_text(encoding="utf-8").strip()
                if conteudo:
                    dados = json.loads(conteudo)
                    perfil = dados.get("perfil_dashboard")
                    if isinstance(perfil, str) and perfil:
                        return perfil
            except (OSError, json.JSONDecodeError):
                pass
        return DashboardBuilder.FALLBACK_PERFIL

    def _limpar_grid(self) -> None:
        for card_filtro in self._filtros_ocultos:
            card_filtro.deleteLater()
        self._filtros_ocultos.clear()

        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            sub_layout = item.layout()
            if sub_layout is not None:
                while sub_layout.count():
                    sub_item = sub_layout.takeAt(0)
                    sub_widget = sub_item.widget()
                    if sub_widget is not None:
                        sub_widget.setParent(None)
                        sub_widget.deleteLater()

    @staticmethod
    def _ler_nome_exibicao_schema(nome_dashboard: str) -> str | None:
        schema_path = SCHEMA_DIR / f"{nome_dashboard}_schema.json"
        if not schema_path.exists():
            return None
        try:
            dados = json.loads(schema_path.read_text(encoding="utf-8"))
            metadados = dados.get("metadados", {})
            nome = metadados.get("nome_exibicao")
            return nome if isinstance(nome, str) and nome.strip() else None
        except (OSError, json.JSONDecodeError):
            return None

    def carregar_dashboard(self, nome_dashboard: str) -> dict:
        self.nome_dashboard_atual = nome_dashboard
        perfil = self._ler_perfil_schema(nome_dashboard)
        self._limpar_grid()

        self.banco = BancoOperacoes(nome_dashboard)
        self.controller = DashboardController(self.banco)

        builder = DashboardBuilder(perfil, self.banco)
        self.layout_data = builder.construir(self.controller, parent_view=self.container)
        self._filtros_ocultos = self.layout_data["filtros_ocultos"]

        # Cabeçalho: título na área principal e filtros na coluna lateral.
        nome_exibicao = self._ler_nome_exibicao_schema(nome_dashboard)
        nome_perfil = builder.template.get("nome", perfil)
        self._nome_exibicao_dashboard = nome_exibicao
        self._nome_perfil_dashboard = nome_perfil
        card_titulo = CardTitulo(self.container, "")
        self._card_titulo_dashboard = card_titulo
        card_titulo.setMinimumHeight(86)
        card_titulo.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        filtros = self.layout_data["filtros"]
        largura_titulo = 6 if len(filtros) <= 3 else 4
        self.grid_layout.addWidget(
            card_titulo,
            0,
            0,
            1,
            largura_titulo,
            QtCore.Qt.AlignmentFlag.AlignTop,
        )

        if filtros:
            colunas_por_filtro = max(1, (12 - largura_titulo) // len(filtros))
            for indice, card_filtro in enumerate(filtros):
                card_filtro.setMinimumSize(0, 86)
                card_filtro.setMaximumHeight(86)
                coluna = largura_titulo + indice * colunas_por_filtro
                self.grid_layout.addWidget(card_filtro, 0, coluna, 1, colunas_por_filtro)
        itens = [item["widget"] for item in self.layout_data["itens_grid"]]
        kpis = [widget for widget in itens if isinstance(widget, CardKPI)]
        graficos = [widget for widget in itens if not isinstance(widget, CardKPI)]

        # O gráfico temporal ocupa a área principal; os KPIs ficam agrupados à direita.
        principal = next(
            (widget for widget in graficos if isinstance(widget, LinhaDoTempo)),
            graficos[0] if graficos else None,
        )
        if principal is not None:
            principal.setMinimumSize(0, 250)
            self.grid_layout.addWidget(principal, 1, 0, 1, 8)
            graficos.remove(principal)

        if kpis:
            coluna_kpis = QtWidgets.QWidget(self.container)
            layout_kpis = QtWidgets.QVBoxLayout(coluna_kpis)
            layout_kpis.setContentsMargins(0, 0, 0, 0)
            layout_kpis.setSpacing(10)
            for widget in kpis:
                widget.setMinimumSize(0, 0)
                layout_kpis.addWidget(widget, 1)
            self.grid_layout.addWidget(coluna_kpis, 1, 8, 1, 4)

        if graficos:
            qtd_graficos = len(graficos)
            for indice, widget in enumerate(graficos):
                widget.setMinimumSize(0, 280)
                coluna = indice * 12 // qtd_graficos
                proxima_coluna = (indice + 1) * 12 // qtd_graficos
                self.grid_layout.addWidget(widget, 2, coluna, 1, proxima_coluna - coluna)
        self.retranslate(self._lang_code)
        self.controller.carregar_dashboard()
        return self.layout_data

    def retranslate(self, lang_code: str) -> None:
        """Atualiza apenas os rótulos da interface, preservando os dados e filtros."""
        self._lang_code = lang_code
        for widget in self.container.findChildren(BaseGrafico):
            widget.atualizar_idioma(lang_code)

        if self._card_titulo_dashboard is not None:
            nome = self._nome_exibicao_dashboard or traduzir_rotulo_dashboard(
                self._nome_perfil_dashboard,
                lang_code,
            )
            prefixo = languages.get(lang_code, languages["pt_BR"])["dashboard_prefix"]
            self._card_titulo_dashboard.titulo_dashboard = f"{prefixo} {nome}"
            self._card_titulo_dashboard.update()
