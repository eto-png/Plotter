import sys
import random
import darkdetect
from PySide6 import QtCore, QtWidgets, QtGui

from config.locales import languages
from view.home import Home
from view.settings import Settings
from view.loading import Loading
from controller.dashboard_controller import DashboardController
from controller.ingestion_controller import IngestionController
from controller.ingestion_thread import IngestionThread
from model.database.banco import BancoOperacoes
from model.services.dashboard_builder import DashboardBuilder
from view.dashboard import Dashboard
from view.spreadsheet import SpreadsheetView
from view.components.sidebar import Sidebar
from view.components.titlebar import Titlebar

from config.paths import ICON_PATH, IMAGES_DIR, FONTS_DIR, STYLE_PATH
from controller.ai_filter_thread import AIFilterThread
from model.services.ai_filter_interpreter import AIFilterInterpreter
from model.services.utilities import formatar_moeda
from model.services.dashboard_exporter import (
    exportar_dashboard_jpg,
    exportar_dashboard_pdf,
)

from setup_ia import setup_ia


def configure_windows_app_id():
    """Define a identidade usada pelo Windows para agrupar a aplicação na barra."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "TCC.Plotter"
        )


class Window(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("mainWindow")
        self.setWindowTitle("Plotter")
        self.setWindowIcon(QtGui.QIcon(str(ICON_PATH)))

        # Instância única do interpreter de IA (mantém o modelo em memória entre chamadas)
        self._ai_interpreter = AIFilterInterpreter()
        # Referência à thread em andamento (evita garbage collection prematura)
        self._ai_thread: AIFilterThread | None = None

        #Instancia o QSettings
        self.settings = QtCore.QSettings("TCC", "Plotter")

        #Cria o stack de paginas
        self.stack = QtWidgets.QStackedWidget()
        self.stack.setSizePolicy(
            QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored
        )
        #Instancia as outras telas
        self.homePage = Home()
        self.settingsPage = Settings()
        self.loadingPage = Loading()
        self.dashboardPage = Dashboard()
        self.spreadsheetPage = SpreadsheetView()

        #Esconde a barra de título e cria uma variavel pra armazenar a posição do mouse
        self.setWindowFlags(QtCore.Qt.FramelessWindowHint)
        self.old_pos = None

        #Cria o layout principal da janela
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        #Instancia a barra de titulo
        self.titlebar = Titlebar(self)
        
        #Adiciona a barra e o conteudo ao layout principal
        self.main_layout.addWidget(self.titlebar)

        #Criação do botão do menu lateral
        self.btnMenu = QtWidgets.QPushButton(self)
        self.btnMenu.setIcon(QtGui.QIcon(f"{IMAGES_DIR}/menu-burger.svg"))
        self.btnMenu.setObjectName("btnMenu")
        self.btnMenu.setFixedSize(50, 45)
        self.btnMenu.move(10, 54)
        self.btnMenu.setCursor(QtCore.Qt.PointingHandCursor)

        #Instancia o menu lateral
        self.sidebar = Sidebar(self)
        self.sidebar.setGeometry(0, 44, 0, self.height() - 44)
        
        #Conecta os botões e sinais às respectivas funções
        self.btnMenu.clicked.connect(self.sidebar.toggle_menu)
        self.sidebar.animation_started.connect(self.on_sidebar_started)
        self.sidebar.animation_finished.connect(self.on_sidebar_finished)
        self.sidebar.change_page.connect(self.change_screen)
        self.sidebar.ai_prompt.connect(self.on_ai_prompt)
        self.sidebar.dashboard_selected.connect(self.open_dashboard)
        self.sidebar.export_requested.connect(self.exportar_dashboard)
        self.sidebar.view_data_requested.connect(self.abrir_planilha_dashboard)

        #Adiciona as paginas ao stack
        self.stack.addWidget(self.homePage)
        self.stack.addWidget(self.settingsPage)
        self.stack.addWidget(self.loadingPage)
        self.stack.addWidget(self.dashboardPage)
        self.stack.addWidget(self.spreadsheetPage)

        #Adiciona o stack ao layout da main
        self.main_layout.addWidget(self.stack)

        #Empurra o elemento pra camada mais alta. Como o sidebar e o botão menu são elementos flutuantes (não estão em um layout), é necessario empurra-los para frente
        self.sidebar.raise_()
        self.btnMenu.raise_()

        #Recebe o sinal do arquivo "settings" e conecta à função de mundaça de tema
        self.settingsPage.theme_changed.connect(self.apply_theme)
        self.settingsPage.decimal_separator_changed.connect(self.apply_decimal_separator)
        self.settingsPage.currency_changed.connect(self.apply_currency)
        #Recebe o sinal do "settings" e conecta à função de mudar idioma
        self.settingsPage.language_changed.connect(self.on_language_change)
        #Recebe o sinal do "settings" para mudar a tela de volta à home
        self.settingsPage.back.connect(self.change_screen)
        #Recebe o sinal do "home" e conecta à função de começar o loading
        self.homePage.file_selected.connect(self.start_loading)
        #Recebe o sinal do "loading" e conecta à função de mudar de pagina
        self.loadingPage.finished.connect(self.change_screen)
        #Volta da página da planilha para o dashboard
        self.spreadsheetPage.back_to_dashboard.connect(lambda: self.change_screen(3))
        self.spreadsheetPage.load_failed.connect(self.on_spreadsheet_load_failed)

        #Criação de uma variável para guardar a tela anterior
        self.previous_screen = 0

        saved_theme = self.settings.value("theme", "dark")
        self.apply_decimal_separator(str(self.settings.value("decimal_separator", "comma")))
        self.apply_currency(str(self.settings.value("currency", "BRL")))
        self.apply_theme(saved_theme)
        self.load_initial_language()


    #Função para recalcular e reajustar layouts, tamanho e posições de elementos que não estão em um layout
    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        if hasattr(self, "sidebar"):
            self.sidebar.setFixedHeight(self.height() - 44)

        self.update_qss()

    #Função para atualizar o qss de acordo com o tamanho da tela
    def update_qss(self):
        mode = "maximized" if self.isMaximized() else "normal"
        self.setProperty("mode", mode)
    
        app = QtWidgets.QApplication.instance()
        if app:
            app.style().unpolish(app)
            app.style().polish(app)

        for child in self.findChildren(QtWidgets.QWidget):
            child.style().unpolish(child)
            child.style().polish(child)

        if hasattr(self, "stack") and self.stack.currentWidget():
            layout = self.stack.currentWidget().layout()
            if layout:
                layout.invalidate()
                layout.activate()

        if hasattr(self, "loadingPage"):
            self.loadingPage.reaplicar_estado_etapas()

    #Funções para mostrar e esconder o botão do menu lateral
    def on_sidebar_started(self, abrir: bool):
        if abrir:
            self.btnMenu.hide()

    def on_sidebar_finished(self, abrir: bool):
        if not abrir and self.tela_permite_abrir_menu():
            self.btnMenu.show()
            self.btnMenu.raise_()

    #Função para mudar a tela
    def change_screen(self, indice: int = None):
        if indice is None:
            indice = self.previous_screen

        if indice == 1: #Settings
            self.previous_screen = self.stack.currentIndex()

        self.stack.setCurrentIndex(indice)

        if indice == 0:  #Home
            self.sidebar.set_mode("home")
            self.sidebar.atualizar_dashboards(ativo_id=self.dashboardPage.nome_dashboard_atual)
            self.stack.setContentsMargins(0, 0, 0, 0)
            self.btnMenu.show()
            self.btnMenu.raise_()

        elif indice in (3, 4):  #Dashboard ou Planilha
            self.btnMenu.hide()
            self.sidebar.set_mode("dashboard")
            self.sidebar.atualizar_dashboards(ativo_id=self.dashboardPage.nome_dashboard_atual)
            self.sidebar.set_dashboard_info(self.dashboardPage.nome_dashboard_atual)
            self.sidebar.setGeometry(0, 44, 225, self.height() - 44)
            #Empurra o QStackedWidget 240px para a direita para a sidebar não cobrir o dashboard
            self.stack.setContentsMargins(225, 0, 0, 0)

        else:  #Settings ou Loading
            self.sidebar.hide()
            self.btnMenu.hide()
            self.stack.setContentsMargins(0, 0, 0, 0)

    #Função para mudar o tema do aplicativo
    def apply_theme(self, theme: str):
        self.settings.setValue("theme", theme)
        app = QtWidgets.QApplication.instance()

        if theme == "system":
            theme_real = "dark" if darkdetect.isDark() else "light"
        else:
            theme_real = theme

        theme_name = (f"{STYLE_PATH}/dark.qss" if theme_real == "dark" else f"{STYLE_PATH}/light.qss")

        with open(f"{STYLE_PATH}/style.qss", "r") as f:
            base_style = f.read()
        with open(theme_name, "r") as f:
            theme_style = f.read()

        #Concatenação dos arquivos .qss
        app.setStyleSheet(base_style + "\n" + theme_style)

        for widget in self.findChildren(QtWidgets.QWidget):
            atualizar_cores = getattr(widget, "atualizar_cores_tema", None)
            if callable(atualizar_cores):
                atualizar_cores(theme_real)

        if hasattr(self, "settingsPage"):
            self.settingsPage.sync_theme_buttons(theme)

        if hasattr(self, "spreadsheetPage"):
            self.spreadsheetPage.aplicar_tema()

        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    #Funções para alterar o idioma do aplicativo
    def load_initial_language(self):
        saved_lang = self.settings.value("language", "pt_BR")
        self.apply_language(saved_lang)

    def on_language_change(self, lang_code: str):
        self.settings.setValue("language", lang_code)
        self.apply_language(lang_code)

    def apply_language(self, lang_code: str):
        self.sidebar.retranslate(lang_code)
        self.settingsPage.retranslate(lang_code)
        self.homePage.retranslate(lang_code)
        self.loadingPage.retranslate(lang_code)
        self.dashboardPage.retranslate(lang_code)
        self.spreadsheetPage.retranslate(lang_code)

    def apply_decimal_separator(self, separator: str):
        """Persiste o separador numérico e redesenha o dashboard ativo."""
        separator = "point" if separator == "point" else "comma"
        self.settings.setValue("decimal_separator", separator)
        self.settingsPage.sync_decimal_separator_buttons(separator)

        controller = self.dashboardPage.controller
        if controller is not None:
            controller.atualizar_por_filtros()

    def apply_currency(self, currency: str):
        """Persiste a moeda global e atualiza os valores monetários exibidos."""
        currency = currency.upper()
        if currency not in {"BRL", "USD", "EUR"}:
            currency = "BRL"
        self.settings.setValue("currency", currency)
        self.settingsPage.sync_currency_selection(currency)

        controller = self.dashboardPage.controller
        if controller is not None:
            controller.atualizar_por_filtros()

    def start_loading(self, file_path: str):
        print(f"[App] Planilha selecionada: {file_path}")
        self.loadingPage.reset()
        self.change_screen(2)

        current_lang = self.settings.value("language", "pt_BR")

        self.ingestion_thread = IngestionThread(file_path, current_lang, parent=self)
        self.ingestion_thread.started_steps.connect(self.loadingPage.setup_etapas)
        self.ingestion_thread.step_changed.connect(self.loadingPage.on_step_changed)
        self.ingestion_thread.finished_success.connect(self.on_ingestion_finished)
        self.ingestion_thread.failed.connect(self.loadingPage.on_failed)
        self.ingestion_thread.failed.connect(self.on_ingestion_failed)
        self.ingestion_thread.start()

    def on_ingestion_failed(self, _index: int):
        """Reexibe o acesso ao menu salvo na tela de erro da ingestão."""
        if self.stack.currentIndex() == 2:
            self.btnMenu.show()
            self.btnMenu.raise_()

    def tela_permite_abrir_menu(self) -> bool:
        """O botão do menu fica disponível na Home e após uma falha de upload."""
        tela_home = self.stack.currentIndex() == 0
        erro_upload = (
            self.stack.currentIndex() == 2
            and self.loadingPage.image_status.property("img") == "error"
        )
        return tela_home or erro_upload

    def on_ingestion_finished(self, dashboard_id: str):
        schema = IngestionController.carregar_schema(dashboard_id) or {}
        perfil = schema.get("perfil_dashboard") or DashboardBuilder.FALLBACK_PERFIL
        print(f"[App] Carregando dashboard '{dashboard_id}' em memória (perfil='{perfil}')...")

        # Carrega os widgets na mesma pagina que esta adicionada ao stack.
        # Construir um DashboardBuilder separado apenas deixava os widgets
        # fora da tela visivel.
        self.dashboard_layout_data = self.dashboardPage.carregar_dashboard(dashboard_id)
        self.dashboard_controller = self.dashboardPage.controller
        print(
            f"[App] Dashboard '{dashboard_id}' pronto em memória "
            f"({len(self.dashboard_layout_data['filtros'])} filtros, "
            f"{len(self.dashboard_layout_data['itens_grid'])} widgets)."
        )

    # -------------------------------------------------------------------------
    # Interpretação de filtros por IA
    # -------------------------------------------------------------------------

    def on_ai_prompt(self, texto: str):
        """
        Disparado quando o usuário envia um comando para a IA na sidebar.
        Coleta as opções disponíveis nos filtros do dashboard ativo e
        delega a interpretação para AIFilterThread (roda no background).
        """
        # Só funciona quando o dashboard está ativo e carregado
        if self.stack.currentIndex() != 3:
            return
        if self.dashboardPage.controller is None:
            return

        controller = self.dashboardPage.controller

        # Monta o dicionário de opções disponíveis em cada filtro (visíveis e ocultos)
        opcoes_por_filtro: dict[str, list[str]] = {}
        for chave, (card_filtro, _) in controller._filtros.items():
            # obter_selecionados() retorna None (todos) ou lista; precisamos
            # das opções completas, não das selecionadas. CardFiltro expõe
            # o dropdown interno com as opções através de obter_todas_opcoes().
            opcoes = card_filtro.obter_todas_opcoes()
            if opcoes:
                opcoes_por_filtro[chave] = opcoes

        if not opcoes_por_filtro:
            if not controller._filtros and controller._filtro_valor_venda is None:
                self.sidebar.set_ai_feedback("Nenhum filtro disponível no dashboard.")
                return
            opcoes_por_filtro = {chave: [] for chave in controller._filtros}

        if self._ai_thread is not None and self._ai_thread.isRunning():
            return

        # Bloqueia o campo de IA para evitar envios duplos
        self.sidebar.set_ai_loading(True)

        # Cria e inicia a thread
        self._ai_thread = AIFilterThread(
            texto=texto,
            opcoes_por_filtro=opcoes_por_filtro,
            interpreter=self._ai_interpreter,
            parent=self,
        )
        self._ai_thread.concluido.connect(self._on_ai_concluido)
        self._ai_thread.falhou.connect(self._on_ai_falhou)
        self._ai_thread.start()

    def _on_ai_concluido(self, resultado: dict):
        """
        Aplica os filtros interpretados pela IA ao dashboard ativo.
        'resultado' é um dicionário {chave: lista_de_valores | None}.
        """
        self.sidebar.set_ai_loading(False)

        if self.dashboardPage.controller is None:
            return

        controller = self.dashboardPage.controller
        filtros = controller._filtros
        alguma_alteracao = False

        for chave, valores in resultado.items():
            if chave == "valor_venda":
                controller.definir_filtro_valor_venda(valores)
                alguma_alteracao = True
                continue

            if chave not in filtros:
                continue
            card_filtro, _ = filtros[chave]
            card_filtro.definir_selecao(valores)
            alguma_alteracao = True

        if alguma_alteracao:
            controller.atualizar_por_filtros()

        # Feedback textual resumido
        if resultado:
            if all(valor is None for valor in resultado.values()):
                self.sidebar.set_ai_feedback("Filtros limpos.")
                return

            nomes_filtros = {
                "mes": "Período",
                "categoria": "Categoria",
                "produto": "Produto",
                "forma_pagamento": "Pagamento",
                "vendedor": "Vendedor",
                "localidade": "Localidade",
                "cliente": "Cliente",
            }
            partes = []
            for chave, valores in resultado.items():
                if chave == "valor_venda":
                    if isinstance(valores, dict):
                        operador = valores.get("operator", "")
                        valor = valores.get("value", 0)
                        operador_texto = {
                            "<": "abaixo de",
                            "<=": "até",
                            ">": "acima de",
                            ">=": "a partir de",
                        }.get(operador, operador)
                        valor_formatado = formatar_moeda(float(valor))
                        partes.append(f"Valor de venda {operador_texto} {valor_formatado}")
                    else:
                        partes.append("Filtro de valor de venda removido")
                    continue

                nome_filtro = (
                    chave.partition(":")[2].replace("_", " ").title()
                    if chave.startswith("atributo:")
                    else nomes_filtros.get(chave, chave)
                )
                if valores is None:
                    partes.append(f"{nome_filtro}: todos")
                else:
                    partes.append(f"{nome_filtro}: {', '.join(valores)}")
            self.sidebar.set_ai_feedback(" | ".join(partes))
        else:
            self.sidebar.set_ai_feedback("Nenhum filtro correspondente encontrado.")

    def _on_ai_falhou(self, mensagem: str):
        """Exibe uma mensagem de erro amigável na sidebar quando a IA falha."""
        self.sidebar.set_ai_loading(False)
        print(f"[AIFilter] Erro: {mensagem}")
        if "não encontrado" in mensagem.lower() or "filenotfounderror" in mensagem.lower():
            self.sidebar.set_ai_feedback("Modelo de IA não encontrado.")
        elif "importerror" in mensagem.lower():
            self.sidebar.set_ai_feedback("llama-cpp-python não instalado.")
        else:
            self.sidebar.set_ai_feedback("Não entendi o filtro. Tente novamente.")

    # -------------------------------------------------------------------------
    # Sidebar: abrir dashboard salvo e exportar
    # -------------------------------------------------------------------------

    def open_dashboard(self, dashboard_id: str):
        """Carrega um dashboard salvo a partir da lista da sidebar."""
        try:
            self.dashboardPage.carregar_dashboard(dashboard_id)
            self.change_screen(3)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(
                self,
                "Erro ao abrir dashboard",
                f"Não foi possível carregar o dashboard '{dashboard_id}':\n{exc}",
            )

    def exportar_dashboard(self, formato: str):
        """Exporta o dashboard atualmente exibido para PDF ou JPG."""
        if self.stack.currentIndex() != 3 or self.dashboardPage.controller is None:
            QtWidgets.QMessageBox.information(
                self,
                "Exportar dashboard",
                "Abra um dashboard antes de exportar.",
            )
            return

        nome_base = self.dashboardPage.nome_dashboard_atual or "dashboard"
        formato = formato.lower().strip()

        if formato == "pdf":
            filtro = "Arquivos PDF (*.pdf)"
            sugestao = f"{nome_base}.pdf"
        elif formato == "jpg":
            filtro = "Imagens JPEG (*.jpg *.jpeg)"
            sugestao = f"{nome_base}.jpg"
        else:
            return

        caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Salvar dashboard",
            sugestao,
            filtro,
        )
        if not caminho:
            return

        try:
            if formato == "pdf":
                arquivo_salvo = exportar_dashboard_pdf(self.dashboardPage, caminho)
            else:
                arquivo_salvo = exportar_dashboard_jpg(self.dashboardPage, caminho)

            QtWidgets.QMessageBox.information(
                self,
                "Exportação concluída",
                f"Dashboard exportado com sucesso em:\n{arquivo_salvo}",
            )
        except Exception as exc:
            QtWidgets.QMessageBox.warning(
                self,
                "Erro na exportação",
                f"Não foi possível exportar o dashboard:\n{exc}",
            )

    def abrir_planilha_dashboard(self):
        """Abre a planilha do dashboard ativo em uma tabela somente leitura."""
        nome_dashboard = self.dashboardPage.nome_dashboard_atual
        if not nome_dashboard:
            QtWidgets.QMessageBox.information(
                self,
                "Dados do dashboard",
                "Nenhum dashboard carregado no momento.",
            )
            return

        try:
            self.spreadsheetPage.carregar_planilha(nome_dashboard)
            self.change_screen(4)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(
                self,
                "Erro ao abrir planilha",
                f"Não foi possível carregar os dados da planilha:\n{exc}",
            )

    def on_spreadsheet_load_failed(self, mensagem: str):
        QtWidgets.QMessageBox.warning(
            self,
            "Erro ao abrir planilha",
            f"Não foi possível carregar os dados da planilha:\n{mensagem}",
        )

    def closeEvent(self, event):
        self.spreadsheetPage.aguardar_carregamentos()
        super().closeEvent(event)


if __name__ == "__main__":
    setup_ia()

    configure_windows_app_id()
    app = QtWidgets.QApplication([])
    app.setWindowIcon(QtGui.QIcon(str(ICON_PATH)))
    QtGui.QFontDatabase.addApplicationFont(f"{FONTS_DIR}/Poppins-Regular.ttf")
    QtGui.QFontDatabase.addApplicationFont(f"{FONTS_DIR}/Poppins-Bold.ttf")

    widget = Window()
    widget.resize(1200, 750)
    widget.show()

    sys.exit(app.exec())
