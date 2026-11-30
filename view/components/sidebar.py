import json
from pathlib import Path
from config.paths import DASHBOARD_MODELS_DIR, DASHBOARDS_DIR, FONTS_DIR, IMAGES_DIR, SCHEMA_DIR, STYLE_PATH
from PySide6 import QtCore, QtGui, QtWidgets
from config.locales import languages

class ElidedButton(QtWidgets.QPushButton):
  """Botão que encurta visualmente textos longos sem perder o texto completo."""

  def __init__(self, text: str = "", parent=None):
    self._full_text = ""
    super().__init__(parent)
    self.setSizePolicy(
      QtWidgets.QSizePolicy.Policy.Ignored,
      QtWidgets.QSizePolicy.Policy.Preferred,
    )
    self.setText(text)

  def setText(self, text: str) -> None:
    self._full_text = text
    self.setToolTip(text)
    super().setText(text)

  def paintEvent(self, event: QtGui.QPaintEvent) -> None:
    option = QtWidgets.QStyleOptionButton()
    self.initStyleOption(option)
    option.text = self.fontMetrics().elidedText(
      self._full_text,
      QtCore.Qt.TextElideMode.ElideRight,
      max(0, self.contentsRect().width() - 24),
    )
    painter = QtWidgets.QStylePainter(self)
    painter.drawControl(QtWidgets.QStyle.ControlElement.CE_PushButton, option)


class Sidebar(QtWidgets.QFrame):
  animation_started = QtCore.Signal(bool)
  animation_finished = QtCore.Signal(bool)
  change_page = QtCore.Signal(int)
  ai_prompt = QtCore.Signal(str)
  dashboard_selected = QtCore.Signal(str)
  export_requested = QtCore.Signal(str)
  view_data_requested = QtCore.Signal()

  def __init__(self, parent=None):
    super().__init__(parent)
    self.setObjectName("sidebar")
    self.is_fixed = False
    self._lang_code = "pt_BR"
    self._dashboard_info_id: str | None = None

    self.main_layout = QtWidgets.QVBoxLayout(self)
    self.main_layout.setContentsMargins(12, 0, 12, 0)

    self.stack = QtWidgets.QStackedWidget()
    self.main_layout.addWidget(self.stack)

    # 1. Cria e adiciona as duas views no stack
    self.home_view = self.create_home_view()
    self.dashboard_view = self.create_dashboard_view()

    self.stack.addWidget(self.home_view)  # Índice 0
    self.stack.addWidget(self.dashboard_view)  # Índice 1
    self.atualizar_dashboards()

  def create_home_view(self) -> QtWidgets.QWidget:
    widget = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(widget)
    layout.setContentsMargins(0, 10, 0, 0)

    # Cabeçalho com botão de fechar
    header_layout = QtWidgets.QHBoxLayout()
    header_layout.setContentsMargins(0, 0, 0, 0)

    self.btnCloseSidebar = QtWidgets.QPushButton()
    self.btnCloseSidebar.setIcon(QtGui.QIcon())
    self.btnCloseSidebar.setObjectName("btnCloseSidebar")
    self.btnCloseSidebar.setFixedSize(30, 30)
    self.btnCloseSidebar.clicked.connect(self.toggle_menu)

    header_layout.addStretch()
    header_layout.addWidget(self.btnCloseSidebar)

    # Título "Outros dashboards"
    history_title, self.lblHistory = self.create_title("history")

    # Lista de dashboards salvos na Home
    self.home_scroll = QtWidgets.QScrollArea()
    self.home_scroll.setWidgetResizable(True)
    self.home_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    self.home_scroll.setMaximumHeight(200)
    self.home_scroll.setObjectName("scroll")

    self.home_scroll_content = QtWidgets.QWidget()
    self.home_scroll_content.setObjectName("scroll_content")
    self.home_dash_list = QtWidgets.QVBoxLayout(self.home_scroll_content)
    self.home_dash_list.setContentsMargins(0, 0, 0, 0)
    self.home_dash_list.addStretch()
    self.home_scroll.setWidget(self.home_scroll_content)

    # Botão "Configurações" da Home
    self.btnHomeConfig = QtWidgets.QPushButton()
    self.btnHomeConfig.setIcon(QtGui.QIcon())
    self.btnHomeConfig.setIconSize(QtCore.QSize(23, 23))
    self.btnHomeConfig.setObjectName("btnConfig")
    self.btnHomeConfig.clicked.connect(lambda: self.change_page.emit(1))
    self.btnHomeConfig.setCursor(QtCore.Qt.PointingHandCursor)

    # Montagem do layout
    layout.addLayout(header_layout)
    layout.addLayout(history_title)  # <- Corrigido (addLayout)
    layout.addWidget(self.home_scroll)
    layout.addWidget(self.create_divider())  # <- Linha criada pela função
    layout.addWidget(self.btnHomeConfig)
    layout.addStretch()

    return widget

  def create_dashboard_view(self) -> QtWidgets.QWidget:
    widget = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(widget)
    layout.setContentsMargins(0, 10, 0, 0)

    #Botão "Novo Dashboard"
    self.btnNewDash = QtWidgets.QPushButton()
    self.btnNewDash.setObjectName("btnNewDash")
    self.btnNewDash.setIcon(QtGui.QIcon())
    self.btnNewDash.setCursor(QtCore.Qt.PointingHandCursor)
    self.btnNewDash.clicked.connect(lambda: self.change_page.emit(0))

    #Categoria "Dashboards"
    dash_title, self.lblDash = self.create_title("dash")

    self.scroll = QtWidgets.QScrollArea()
    self.scroll.setWidgetResizable(True)
    self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    self.scroll.setMaximumHeight(150)
    self.scroll.setObjectName("scroll")

    self.scroll_content = QtWidgets.QWidget()
    self.scroll_content.setObjectName("scroll_content")
    self.dash_list = QtWidgets.QVBoxLayout(self.scroll_content)
    self.dash_list.setContentsMargins(0, 0, 0, 0)
    self.dash_list.addStretch()
    self.scroll.setWidget(self.scroll_content)

    #Categoria "Dados desse Dashboard"
    data_title, self.lblData = self.create_title("data")
    self.btnViewData = ElidedButton("Nenhuma planilha")
    self.btnViewData.setObjectName("btnDashItem")
    self.btnViewData.setCursor(QtCore.Qt.PointingHandCursor)
    self.btnViewData.setEnabled(False)
    self.btnViewData.clicked.connect(self.view_data_requested.emit)

    #Categoria "Exportar"
    export_title, self.lblExport = self.create_title("export")
    self.btnPDF = QtWidgets.QPushButton()
    #Botões de exportar
    self.btnPDF.setObjectName("btnPDF")
    self.btnPDF.setCursor(QtCore.Qt.PointingHandCursor)
    self.btnPDF.clicked.connect(lambda: self.export_requested.emit("pdf"))
    self.btnJPG = QtWidgets.QPushButton()
    self.btnJPG.setObjectName("btnJPG")
    self.btnJPG.setCursor(QtCore.Qt.PointingHandCursor)
    self.btnJPG.clicked.connect(lambda: self.export_requested.emit("jpg"))

    #Botão "Configurações"
    self.btnDashConfig = QtWidgets.QPushButton()
    self.btnDashConfig.setIcon(QtGui.QIcon())
    self.btnDashConfig.setIconSize(QtCore.QSize(23, 23))
    self.btnDashConfig.setObjectName("btnConfig")
    self.btnDashConfig.clicked.connect(lambda: self.change_page.emit(1))
    self.btnDashConfig.setCursor(QtCore.Qt.PointingHandCursor)

    self.ai_container = QtWidgets.QFrame()
    self.ai_container.setObjectName("aiContainer")
    self.ai_container.setFixedHeight(38)

    ai_layout = QtWidgets.QHBoxLayout(self.ai_container)
    ai_layout.setContentsMargins(0, 0, 0, 0)
    ai_layout.setSpacing(0)

    #Campo de texto
    self.inputAI = QtWidgets.QLineEdit()
    self.inputAI.setObjectName("inputAI")
    #self.inputAI.setPlaceholderText("Peça um filtro para a I.A.")
    self.inputAI.returnPressed.connect(self.send_ai_prompt)

    #Botão de enviar
    self.btnSendAI = QtWidgets.QPushButton()
    self.btnSendAI.setObjectName("btnSendAI")
    self.btnSendAI.setFixedSize(27, 27)
    self.btnSendAI.setCursor(QtCore.Qt.PointingHandCursor)
    self.btnSendAI.clicked.connect(self.send_ai_prompt)

    ai_layout.addWidget(self.inputAI)
    ai_layout.addWidget(self.btnSendAI)

    #Montagem do layout
    layout.addWidget(self.btnNewDash)
    layout.addWidget(self.create_divider())
    layout.addLayout(dash_title)
    layout.addWidget(self.scroll)
    layout.addWidget(self.create_divider())
    layout.addLayout(data_title)
    layout.addWidget(self.btnViewData)
    layout.addWidget(self.create_divider())
    layout.addLayout(export_title)
    layout.addWidget(self.btnPDF)
    layout.addWidget(self.btnJPG)
    layout.addWidget(self.create_divider())
    layout.addWidget(self.btnDashConfig)
    layout.addStretch()
    layout.addWidget(self.ai_container)
    layout.addWidget(self.create_divider())
    layout.addSpacing(15)

    return widget

  #Função auxiliar para criar linhas divisórias sem repetir código
  def create_divider(self) -> QtWidgets.QWidget:
    line = QtWidgets.QWidget()
    line.setFixedHeight(1)
    line.setObjectName("menuRow")
    return line

  #Função auxiliar para criar os títulos utilizados na sidebar
  def create_title(self, name: str) -> tuple[QtWidgets.QHBoxLayout, QtWidgets.QLabel]:
    title_layout = QtWidgets.QHBoxLayout()
    title_layout.setSpacing(5)

    lbl_icon = QtWidgets.QLabel()
    lbl_icon.setObjectName(f"sbOptIcon_{name}")
    lbl_icon.setFixedSize(23, 23)
    lbl_icon.setScaledContents(True)

    lbl_title = QtWidgets.QLabel()
    lbl_title.setObjectName("sbOptTitle")

    title_layout.addWidget(lbl_icon)
    title_layout.addWidget(lbl_title)
    title_layout.addStretch()

    return title_layout, lbl_title

  @staticmethod
  def listar_dashboards_disponiveis() -> list[dict[str, str]]:
    """
    Lê os bancos .db válidos (tamanho > 0) em DASHBOARDS_DIR e combina com
    os metadados de SCHEMA_DIR/<id>_schema.json.
    """
    dashboards: list[dict[str, str]] = []
    if not DASHBOARDS_DIR.exists():
      return dashboards

    for db_path in sorted(DASHBOARDS_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
      if db_path.stat().st_size <= 0:
        continue

      dash_id = db_path.stem
      nome_exibicao = dash_id
      schema_path = SCHEMA_DIR / f"{dash_id}_schema.json"
      if schema_path.exists():
        try:
          conteudo = schema_path.read_text(encoding="utf-8").strip()
          if conteudo:
            dados = json.loads(conteudo)
            nome_exibicao = (
              dados.get("metadados", {}).get("nome_exibicao")
              or dash_id
            )
        except (OSError, json.JSONDecodeError):
          pass

      dashboards.append({"id": dash_id, "nome": str(nome_exibicao)})

    return dashboards

  @staticmethod
  def _limpar_layout_dashboards(layout: QtWidgets.QVBoxLayout) -> None:
    while layout.count():
      item = layout.takeAt(0)
      widget = item.widget()
      if widget is not None:
        widget.setParent(None)
        widget.deleteLater()

  def _popular_lista_dashboards(
    self,
    layout: QtWidgets.QVBoxLayout,
    dashboards: list[dict[str, str]],
    ativo_id: str | None = None,
  ) -> None:
    self._limpar_layout_dashboards(layout)

    if not dashboards:
      lbl_vazio = QtWidgets.QLabel("Nenhum dashboard salvo")
      lbl_vazio.setStyleSheet("font-size: 11px; color: #9aa0a6; padding: 4px 6px;")
      layout.addWidget(lbl_vazio)
      layout.addStretch()
      return

    for dash in dashboards:
      dash_id = dash["id"]
      is_ativo = dash_id == ativo_id
      btn_item = ElidedButton(dash["nome"])
      btn_item.setCursor(QtCore.Qt.PointingHandCursor)
      btn_item.setObjectName("btnDashItem")
      btn_item.setToolTip(dash["nome"])
      btn_item.setProperty("dashboard_id", dash_id)
      btn_item.setCheckable(True)
      btn_item.setChecked(is_ativo)
      btn_item.clicked.connect(lambda _checked=False, d_id=dash_id: self.dashboard_selected.emit(d_id))
      layout.addWidget(btn_item)

    layout.addStretch()

  def atualizar_dashboards(
    self,
    ativo_id: str | None = None,
  ) -> None:
    """Recarrega a lista de dashboards reais nas views Home e Dashboard."""
    posicao_scroll_dashboards = self.scroll.verticalScrollBar().value()
    posicao_scroll_home = self.home_scroll.verticalScrollBar().value()
    dashboards = self.listar_dashboards_disponiveis()
    self._popular_lista_dashboards(self.dash_list, dashboards, ativo_id=ativo_id)
    self._popular_lista_dashboards(self.home_dash_list, dashboards, ativo_id=None)

    def restaurar_posicao_scroll(barra, posicao: int) -> None:
      barra.setValue(min(posicao, barra.maximum()))

    def revelar_dashboard_ativo() -> None:
      if ativo_id:
        self.dash_list.activate()
        self.scroll_content.adjustSize()
        self.scroll_content.updateGeometry()
        for indice in range(self.dash_list.count()):
          item = self.dash_list.itemAt(indice)
          botao = item.widget() if item else None
          if botao and botao.property("dashboard_id") == ativo_id:
            self.scroll.ensureWidgetVisible(botao, 0, 6)
            barra = self.scroll.verticalScrollBar()
            topo_botao = botao.mapTo(self.scroll_content, QtCore.QPoint(0, 0)).y()
            fim_botao = topo_botao + botao.height()
            topo_visivel = barra.value()
            fim_visivel = topo_visivel + self.scroll.viewport().height()
            if topo_botao < topo_visivel + 6:
              barra.setValue(max(barra.minimum(), topo_botao - 6))
            elif fim_botao > fim_visivel - 6:
              barra.setValue(min(
                barra.maximum(),
                fim_botao - self.scroll.viewport().height() + 6,
              ))
            return
      restaurar_posicao_scroll(
        self.scroll.verticalScrollBar(), posicao_scroll_dashboards
      )

    # Aguarda o layout recalcular a altura do conteúdo antes de ajustar a rolagem.
    QtCore.QTimer.singleShot(
      0,
      revelar_dashboard_ativo,
    )
    QtCore.QTimer.singleShot(
      0,
      lambda: restaurar_posicao_scroll(
        self.home_scroll.verticalScrollBar(), posicao_scroll_home
      ),
    )

  def set_dashboard_info(self, nome_dashboard: str | None) -> None:
    """Atualiza o botão da seção 'Dados desse Dashboard' com a planilha ativa."""
    texts = languages.get(self._lang_code, languages["pt_BR"])
    if not nome_dashboard:
      self._dashboard_info_id = None
      self.btnViewData.setText(texts["dashboard_info_empty"])
      self.btnViewData.setToolTip("")
      self.btnViewData.setEnabled(False)
      return

    self._dashboard_info_id = nome_dashboard
    arquivo_original = ""
    nome_exibicao = nome_dashboard

    schema_path = SCHEMA_DIR / f"{nome_dashboard}_schema.json"
    if schema_path.exists():
      try:
        conteudo = schema_path.read_text(encoding="utf-8").strip()
        if conteudo:
          dados = json.loads(conteudo)
          if isinstance(dados, dict):
            meta = dados.get("metadados")
            if not isinstance(meta, dict):
              meta = {}
            arquivo = meta.get("arquivo_original")
            exibicao = meta.get("nome_exibicao")
            arquivo_original = arquivo if isinstance(arquivo, str) else ""
            nome_exibicao = exibicao if isinstance(exibicao, str) and exibicao else nome_dashboard
      except (OSError, json.JSONDecodeError):
        pass

    if arquivo_original:
      nome_arquivo = Path(arquivo_original).name
      self.btnViewData.setText(nome_arquivo)
      self.btnViewData.setToolTip(arquivo_original)
    else:
      self.btnViewData.setText(nome_exibicao)
      self.btnViewData.setToolTip("")
    self.btnViewData.setEnabled(True)

  def set_mode(self, mode: str):
    self.setProperty("mode", mode)

    if mode == "home":
      self.is_fixed = False
      self.stack.setCurrentIndex(0)
      self.setMinimumWidth(0)
      self.setMaximumWidth(0)
      self.hide()
    elif mode == "dashboard":
      self.is_fixed = True
      self.stack.setCurrentIndex(1)
      self.setFixedWidth(225)
      self.show()

    self.style().unpolish(self)
    self.style().polish(self)

    for child in self.findChildren(QtWidgets.QWidget):
      child.setProperty("mode", mode)
      child.style().unpolish(child)
      child.style().polish(child)

    self.repaint()

  def send_ai_prompt(self):
    texto = self.inputAI.text().strip()
    if texto:
      self.ai_prompt.emit(texto)
      self.inputAI.clear()

  def set_ai_loading(self, loading: bool):
    """Bloqueia ou libera o campo de IA enquanto o modelo processa o comando."""
    self.inputAI.setEnabled(not loading)
    self.btnSendAI.setEnabled(not loading)
    if loading:
      self.inputAI.setPlaceholderText("Interpretando...")
    else:
      padrao = getattr(self, "_default_ai_placeholder", "Peça um filtro para a I.A.")
      self.inputAI.setPlaceholderText(padrao)

  def set_ai_feedback(self, mensagem: str):
    """Exibe feedback breve no campo de IA e restaura o placeholder padrão depois."""
    self.inputAI.setToolTip(mensagem)
    self.inputAI.setPlaceholderText(mensagem)
    QtCore.QTimer.singleShot(5000, self._restaurar_placeholder_ai)

  def _restaurar_placeholder_ai(self):
    if self.inputAI.isEnabled():
      padrao = getattr(self, "_default_ai_placeholder", "Peça um filtro para a I.A.")
      self.inputAI.setPlaceholderText(padrao)

  def retranslate(self, lang_code: str):
    self._lang_code = lang_code
    texts = languages.get(lang_code, languages["pt_BR"])

    self.lblHistory.setText(texts["menu_dashboard"])
    self.btnHomeConfig.setText(texts["menu_settings"])

    self.btnNewDash.setText(texts["menu_newdash"])
    self.lblDash.setText(texts["menu_dashboard"])
    self.lblData.setText(texts["menu_datadash"])
    self.lblExport.setText(texts["menu_export"])
    self.btnPDF.setText(texts["menu_pdf"])
    self.btnJPG.setText(texts["menu_jpg"])
    self.btnDashConfig.setText(texts["menu_settings"])
    self._default_ai_placeholder = texts["menu_placeholder"]
    self.inputAI.setPlaceholderText(self._default_ai_placeholder)
    self.set_dashboard_info(self._dashboard_info_id)

  def toggle_menu(self):
    if self.is_fixed:
      return

    if self.parent():
      self.setFixedHeight(self.parent().height() - 44)

    largura_atual = self.width()
    abrir = not self.isVisible() or largura_atual == 0
    largura_inicio, largura_fim = (0, 225) if abrir else (225, 0)

    self.animation_started.emit(abrir)

    if abrir:
      self.show()

    self.anim_min = QtCore.QPropertyAnimation(self, b"minimumWidth")
    self.anim_min.setDuration(250)
    self.anim_min.setStartValue(largura_inicio)
    self.anim_min.setEndValue(largura_fim)

    self.anim_max = QtCore.QPropertyAnimation(self, b"maximumWidth")
    self.anim_max.setDuration(250)
    self.anim_max.setStartValue(largura_inicio)
    self.anim_max.setEndValue(largura_fim)

    self.group = QtCore.QParallelAnimationGroup(self)
    self.group.addAnimation(self.anim_min)
    self.group.addAnimation(self.anim_max)

    def ao_terminar():
      if not abrir:
        self.hide()
      self.animation_finished.emit(abrir)

    self.group.finished.connect(ao_terminar)
    self.group.start()
