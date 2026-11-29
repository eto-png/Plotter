"""
Serviço responsável por exportar o conteúdo visual do Dashboard para .JPG ou .PDF.

Captura o container interno do Dashboard (incluindo áreas fora da dobra do
scroll) sobre um fundo sólido compatível com o tema ativo.
"""

from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets


def _cor_fundo_dashboard(dashboard: QtWidgets.QWidget) -> QtGui.QColor:
    """Obtém a cor de fundo do dashboard para evitar fundo preto/transparente no JPG."""
    paleta = dashboard.palette()
    cor = paleta.color(dashboard.backgroundRole())
    if cor.isValid() and cor.alpha() > 0:
        return cor
    # Fallback alinhado ao tema salvo em QSettings
    settings = QtCore.QSettings("TCC", "Plotter")
    tema = str(settings.value("theme", "dark")).lower()
    return QtGui.QColor("#1A1A2E") if tema == "dark" else QtGui.QColor("#F5F6FA")


def capturar_pixmap_dashboard(dashboard) -> QtGui.QPixmap:
    """
    Renderiza o container completo do dashboard em um QPixmap de alta resolução.
    """
    container = getattr(dashboard, "container", dashboard)
    container.adjustSize()

    tamanho = container.size()
    if tamanho.width() <= 0 or tamanho.height() <= 0:
        tamanho = container.sizeHint()

    pixmap = QtGui.QPixmap(tamanho)
    pixmap.fill(_cor_fundo_dashboard(dashboard))

    painter = QtGui.QPainter(pixmap)
    try:
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        container.render(painter, QtCore.QPoint(0, 0))
    finally:
        painter.end()
    return pixmap


def exportar_dashboard_jpg(dashboard, caminho_destino: str | Path) -> Path:
    """Exporta o dashboard renderizado para um arquivo .jpg."""
    destino = Path(caminho_destino)
    if destino.suffix.lower() not in {".jpg", ".jpeg"}:
        destino = destino.with_suffix(".jpg")

    pixmap = capturar_pixmap_dashboard(dashboard)
    if not pixmap.save(str(destino), "JPG", 95):
        raise RuntimeError(f"Não foi possível salvar a imagem em '{destino}'.")
    return destino


def exportar_dashboard_pdf(dashboard, caminho_destino: str | Path) -> Path:
    """Exporta o dashboard renderizado para um arquivo .pdf em A4 paisagem."""
    destino = Path(caminho_destino)
    if destino.suffix.lower() != ".pdf":
        destino = destino.with_suffix(".pdf")

    pixmap = capturar_pixmap_dashboard(dashboard)

    writer = QtGui.QPdfWriter(str(destino))
    writer.setResolution(150)
    writer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.PageSizeId.A4))
    writer.setPageOrientation(QtGui.QPageLayout.Orientation.Landscape)
    writer.setPageMargins(QtCore.QMarginsF(10, 10, 10, 10), QtGui.QPageLayout.Unit.Millimeter)

    painter = QtGui.QPainter(writer)
    try:
        area = painter.viewport()
        # Preenche o fundo da página com a mesma cor do dashboard
        painter.fillRect(area, _cor_fundo_dashboard(dashboard))

        escalado = pixmap.scaled(
            area.size(),
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        x = (area.width() - escalado.width()) // 2
        y = (area.height() - escalado.height()) // 2
        painter.drawPixmap(x, y, escalado)
    finally:
        painter.end()

    return destino
