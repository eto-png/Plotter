import sys
import random
from PySide6 import QtCore, QtWidgets, QtGui

from config.locales import languages


class StepLabel(QtWidgets.QLabel):
  """Rótulo de etapa capaz de animar o risco de conclusão."""

  def __init__(self, text: str):
    super().__init__(text)
    self._strike_progress = 0.0

  def get_strike_progress(self) -> float:
    return self._strike_progress

  def set_strike_progress(self, progress: float):
    self._strike_progress = max(0.0, min(1.0, progress))
    self.update()

  strike_progress = QtCore.Property(float, get_strike_progress, set_strike_progress)

  def paintEvent(self, event):
    super().paintEvent(event)
    if self._strike_progress <= 0:
      return

    painter = QtGui.QPainter(self)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtGui.QPen(self.palette().color(QtGui.QPalette.ColorRole.Text), 2))
    text_width = self.fontMetrics().horizontalAdvance(self.text())
    end_x = text_width * self._strike_progress
    y = (self.height() + self.fontMetrics().ascent() - self.fontMetrics().descent()) // 2
    painter.drawLine(0, y, end_x, y)
    painter.end()


class Loading(QtWidgets.QWidget):
  finished = QtCore.Signal(int)

  def __init__(self):
    super().__init__()

    self.steps_labels = []
    self.steps_indicators = []
    self.etapas_concluidas: set[int] = set()
    self.etapa_atual: int | None = None
    self._spinner_frames = ("◐", "◓", "◑", "◒")
    self._spinner_index = 0
    self._spinner_timer = QtCore.QTimer(self)
    self._spinner_timer.timeout.connect(self._animar_spinner)
    self._finalizacao_agendada = False

    #Cria o conteudo da pagina
    self.setAttribute(QtCore.Qt.WA_StyledBackground, True) #Faz com que o QSS seja aplicado nessa subclasse
    self.setObjectName("conteudo")

    layout_loading = QtWidgets.QVBoxLayout(self)
    layout_loading.setSpacing(0)
    layout_loading.addStretch()

    self.image_status = QtWidgets.QLabel()
    self.image_status.setObjectName("imgStatus")
    self.image_status.setScaledContents(True)
    self.set_status_image("chart")
    layout_loading.addWidget(self.image_status, alignment=QtCore.Qt.AlignCenter)

    self.label_title = QtWidgets.QLabel()
    self.label_title.setObjectName("loadingTitle")
    self.label_title.setAlignment(QtCore.Qt.AlignCenter)
    layout_loading.addWidget(self.label_title)

    self.progress_bar = QtWidgets.QProgressBar()
    self.progress_bar.setObjectName("progressBar")
    self.progress_bar.setFixedWidth(325)
    self.progress_bar.setFixedHeight(8)
    self.progress_bar.setTextVisible(False)
    self.progress_bar.setValue(0)
    self._progress_animation = QtCore.QPropertyAnimation(self.progress_bar, b"value", self)
    self._progress_animation.setEasingCurve(QtCore.QEasingCurve.Type.InOutCubic)
    layout_loading.addWidget(self.progress_bar, alignment=QtCore.Qt.AlignCenter)

    self.steps_container = QtWidgets.QVBoxLayout()
    self.steps_container.setSpacing(8)
    self.steps_container.setContentsMargins(0, 20, 0, 0)
    self.steps_container.setAlignment(QtCore.Qt.AlignCenter)
    layout_loading.addLayout(self.steps_container)

    layout_loading.addStretch()

  def set_status_image(self, state: str):
    self.image_status.setProperty("img", state)

    self.image_status.style().unpolish(self.image_status)
    self.image_status.style().polish(self.image_status)

  def reset(self):
    #Zera a barra e limpa o estilovermelho caso tenha dado erro
    self._progress_animation.stop()
    self.progress_bar.setValue(0)
    self.progress_bar.setStyleSheet("")
    self._spinner_timer.stop()
    self._spinner_index = 0
    self._finalizacao_agendada = False
    self.etapa_atual = None

    #Restaura a imagem padrão de gráfico e o título
    self.set_status_image("chart")
    self.retranslate(getattr(self, "current_lang", "pt_BR"))

    #Remove todos os QLabels antigos do layout
    while self.steps_container.count():
      item = self.steps_container.takeAt(0)
      widget = item.widget()
      if widget:
        widget.deleteLater()
      else:
        layout = item.layout()
        if layout:
          while layout.count():
            child = layout.takeAt(0)
            if child.widget():
              child.widget().deleteLater()
          layout.deleteLater()

    #Esvazia a lista
    self.steps_labels.clear()
    self.steps_indicators.clear()
    self.etapas_concluidas.clear()

  def setup_etapas(self, lista_etapas: list):
    self.reset()
    for texto in lista_etapas:
      linha = QtWidgets.QHBoxLayout()
      linha.setSpacing(10)
      linha.setContentsMargins(0, 0, 0, 0)

      indicador = QtWidgets.QLabel()
      indicador.setObjectName("stepIndicator")
      indicador.setFixedWidth(22)
      indicador.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

      lbl = StepLabel(texto)
      lbl.setObjectName("stepLabel")
      linha.addWidget(indicador)
      linha.addWidget(lbl)
      self.steps_container.addLayout(linha)
      self.steps_indicators.append(indicador)
      self.steps_labels.append(lbl)
    self._atualizar_indicadores()

  def on_step_changed(self, step: int, percentage: int, message: str):
    self._animar_progresso(percentage)

    for i in range(step):
      if 0 <= i < len(self.steps_labels):
        if i not in self.etapas_concluidas:
          self.etapas_concluidas.add(i)
          self._animar_conclusao(i)

    self.etapa_atual = None if percentage >= 100 else step
    if percentage < 100:
      self._spinner_timer.start(110)
    else:
      self._spinner_timer.stop()
      for i in range(len(self.steps_labels)):
        if i not in self.etapas_concluidas:
          self.etapas_concluidas.add(i)
          self._animar_conclusao(i)

    self._atualizar_indicadores()

    if percentage >= 100 and not self._finalizacao_agendada:
      self._finalizacao_agendada = True
      QtCore.QTimer.singleShot(450, lambda: self.finished.emit(3))

  def _animar_progresso(self, percentage: int):
    self._progress_animation.stop()
    self._progress_animation.setStartValue(self.progress_bar.value())
    self._progress_animation.setEndValue(max(0, min(100, percentage)))
    self._progress_animation.setDuration(350)
    self._progress_animation.start()

  def _animar_conclusao(self, indice: int):
    if not 0 <= indice < len(self.steps_labels):
      return
    animacao = QtCore.QPropertyAnimation(self.steps_labels[indice], b"strike_progress", self)
    animacao.setDuration(320)
    animacao.setStartValue(0.0)
    animacao.setEndValue(1.0)
    animacao.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
    animacao.finished.connect(animacao.deleteLater)
    animacao.start()
    self.steps_labels[indice]._strike_animation = animacao

  def _animar_spinner(self):
    if self.etapa_atual is None:
      return
    self._spinner_index = (self._spinner_index + 1) % len(self._spinner_frames)
    self._atualizar_indicadores()

  def _atualizar_indicadores(self):
    for indice, indicador in enumerate(self.steps_indicators):
      if indice in self.etapas_concluidas:
        indicador.setText("✓")
      elif indice == self.etapa_atual:
        indicador.setText(self._spinner_frames[self._spinner_index])
      else:
        indicador.clear()

  def reaplicar_estado_etapas(self):
    """Restaura os riscos após uma reaplicação de estilo da janela."""
    for indice, lbl in enumerate(self.steps_labels):
      lbl.set_strike_progress(1.0 if indice in self.etapas_concluidas else 0.0)
    self._atualizar_indicadores()

  def on_failed(self, index: int):
    self.set_status_image("error")

    self.retranslate(getattr(self, "current_lang", "pt_BR"))

    if 0 <= index < len(self.steps_labels):
      lbl_error = self.steps_labels[index]
      pb_error = self.progress_bar
      lbl_error.setStyleSheet("color: #FF5555")
      pb_error.setStyleSheet("#progressBar::chunk { background-color: #FF5555 }")

  def retranslate(self, lang_code: str):
    self.current_lang = lang_code

    texts = languages.get(lang_code, languages["pt_BR"])
    current_status = self.image_status.property("img")

    if current_status == "chart":
      self.label_title.setText(texts["loading_title"])
    else:
      self.label_title.setText(texts["loading_title_error"])
