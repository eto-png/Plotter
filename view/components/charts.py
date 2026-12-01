import math

from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QRectF, QSettings, Property, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QLinearGradient, QFont, QPainterPath, QFontDatabase, QFontMetrics

from config.locales import languages, traduzir_rotulo_dashboard, traduzir_rotulo_mes
from view.components.colors import obter_tema
from view.components.interactives import DropdownMenu


from config.paths import FONTS_DIR
from model.services.utilities import (
    converter_valor_monetario,
    formatar_numero,
    obter_simbolo_moeda,
)


def _escala_fonte(widget: QWidget) -> float:
    """Escala a tipografia pela janela, mantendo limites legíveis."""
    janela = widget.window()
    largura = janela.width() or 1300
    altura = janela.height() or 750
    return max(0.95, min(1.3, min(largura / 1300, altura / 750)))


def _tamanho_fonte(widget: QWidget, base: int) -> int:
    return max(7, round(base * _escala_fonte(widget)))


def _fonte_que_cabe(texto: str, fonte: QFont, largura: float, altura: float) -> QFont:
    """Reduz a fonte até o texto caber na caixa disponível."""
    fonte_ajustada = QFont(fonte)
    while fonte_ajustada.pointSize() > 7:
        metricas = QFontMetrics(fonte_ajustada)
        if metricas.horizontalAdvance(texto) <= largura - 4 and metricas.height() <= altura:
            break
        fonte_ajustada.setPointSize(fonte_ajustada.pointSize() - 1)
    return fonte_ajustada


def _quebrar_rotulo_em_duas_linhas(texto: str, fonte: QFont, largura: float) -> list[str]:
    """Quebra o rótulo no melhor espaço entre palavras, medindo a largura em pixels."""
    palavras = texto.split()
    if not palavras:
        return [texto]

    metricas = QFontMetrics(fonte)
    texto_completo = " ".join(palavras)
    if metricas.horizontalAdvance(texto_completo) <= largura:
        return [texto_completo]
    if len(palavras) == 1:
        return palavras

    quebras = []
    for indice in range(1, len(palavras)):
        linha_1 = " ".join(palavras[:indice])
        linha_2 = " ".join(palavras[indice:])
        largura_1 = metricas.horizontalAdvance(linha_1)
        largura_2 = metricas.horizontalAdvance(linha_2)
        excedente = max(0, largura_1 - largura) + max(0, largura_2 - largura)
        quebras.append((excedente, max(largura_1, largura_2), abs(largura_1 - largura_2), linha_1, linha_2))

    _, _, _, linha_1, linha_2 = min(quebras)
    return [linha_1, linha_2]


def _moeda_abreviada(valor: float, lang_code: str) -> str:
    valor = converter_valor_monetario(valor)
    textos = languages.get(lang_code, languages["pt_BR"])
    if abs(valor) >= 1_000_000:
        numero = f"{formatar_numero(valor / 1_000_000, casas_decimais=2)} {textos['scale_million']}"
    elif abs(valor) >= 1_000:
        numero = f"{formatar_numero(valor / 1_000, casas_decimais=1)} {textos['scale_thousand']}"
    else:
        numero = formatar_numero(valor, casas_decimais=2)
    return f"{obter_simbolo_moeda()} {numero}"


def _rotulo_numerico(valor: float, monetario: bool, lang_code: str = "pt_BR") -> str:
    """Formata medidas monetárias com a moeda configurada e demais como números."""
    if monetario:
        return _moeda_abreviada(valor, lang_code)
    casas_decimais = 0 if float(valor).is_integer() else 2
    return formatar_numero(valor, casas_decimais=casas_decimais)

class BaseGrafico(QWidget):
    def __init__(self, parent=None, dados=None, titulo="", formatador=None):
        super().__init__(parent)
        self.settings = QSettings("TCC", "Plotter")
        self.tema = obter_tema(str(self.settings.value("theme", "dark")))
        self.lang_code = str(self.settings.value("language", "pt_BR"))
        self.titulo_original = str(titulo or "")
        self.titulo = traduzir_rotulo_dashboard(self.titulo_original, self.lang_code)
        self.fonte = "Poppins"
        self.dados = dados or []
        self.formatador = formatador
        self.monetario = formatador == "moeda"
        
        # Variável interna da animação (1.0 = Gráfico 100% desenhado)
        self._progress = 1.0  
        self.setMinimumSize(240, 180)

    def atualizar_cores_tema(self, nome_tema: str) -> None:
        self.tema = obter_tema(nome_tema)
        self.update()

    def atualizar_idioma(self, lang_code: str) -> None:
        self.lang_code = lang_code
        self.titulo = traduzir_rotulo_dashboard(self.titulo_original, lang_code)
        self.update()

    # --- DEFINIÇÃO DA PROPRIEDADE DE ANIMAÇÃO ---
    @Property(float)
    def progress(self):
        return self._progress

    @progress.setter
    def progress(self, value):
        self._progress = value
        self.update()  # Redesenha o gráfico a cada micro-passo da animação

    def atulizar_dados(self, dados_novos):
        self.dados = dados_novos
        
        # Cria e dispara a animação sempre que novos dados chegam
        self.animacao = QPropertyAnimation(self, b"progress")
        self.animacao.setDuration(800)  # Duração de 800ms
        self.animacao.setStartValue(0.0)
        self.animacao.setEndValue(1.0)
        # Curva de aceleração: começa rápido e desacelera suavemente no final
        self.animacao.setEasingCurve(QEasingCurve.Type.OutCubic) 
        self.animacao.start()

    def paintEvent(self, event):
        # Aquele mesmo código de fundo de card que você já tem...
        QFontDatabase.addApplicationFont(f"{FONTS_DIR}/Poppins-Regular.ttf")
        QFontDatabase.addApplicationFont(f"{FONTS_DIR}/Poppins-Bold.ttf")
        
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        card_rect = rect.adjusted(1, 1, -1, -1)
        tema = self.tema
        
        # Fundo do Card com cantos arredondados e borda sutil
        painter.setPen(QPen(QColor(0, 0, 0, 0), 1))
        painter.setBrush(QBrush(tema.FUNDO_PRINCIPAL))
        arred = 5
        painter.drawRoundedRect(card_rect, arred, arred)

        # Título do Card
        if self.titulo:
            caixa_label = QRectF(1, 0, rect.width() - 2, 28)
            metade_label = QRectF(1, 14, rect.width() - 2, 16)
            painter.setBrush(QBrush(tema.FUNDO_CARD))
            painter.drawRoundedRect(caixa_label, arred, arred)
            painter.fillRect(metade_label, tema.FUNDO_CARD)
            
            fonte_titulo = QFont(self.fonte, _tamanho_fonte(self, 11), QFont.Weight.Normal)
            painter.setFont(fonte_titulo)
            painter.setPen(tema.TEXTO_PRINCIPAL)
            painter.drawText(caixa_label, Qt.AlignmentFlag.AlignCenter, self.titulo)
            
        painter.end()

    def calcular_max_val_dinamico(self, valores: list) -> float:
            """
            Calcula o teto do eixo Y arredondando para a dezena, centena, milhar, etc.,
            mais próxima para cima, dependendo da ordem de grandeza do maior valor.
            """
            if not valores:
                return 10.0
    
            maior_valor = max(valores)
            if maior_valor <= 0:
                return 10.0
    
            # Quantidade de dígitos da parte inteira
            qtd_digitos = len(str(int(maior_valor)))
    
            # Define a base (2 dígitos -> 10, 3 dígitos -> 100, 4 dígitos -> 1000)
            base = 10 ** max(1, qtd_digitos - 1)
    
            # Arredonda para CIMA na base encontrada
            max_val = math.ceil(maior_valor / base) * base
    
            return float(max_val)

class LinhaDoTempo(BaseGrafico):
    def __init__(self, parent=None, dados=None, titulo=None, formatador=None):
        #obrigatorio que os dados sejam uma coluna de data e outra de valor
        super().__init__(parent, dados, titulo, formatador)

        self.setMinimumSize(360, 220)
        self.resize(850,320)


    def paintEvent(self, event):

        super().paintEvent(event)

        tema = self.tema

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()

        fonte_principal = self.fonte
        

        #area de desenho do card
        margin_left = 100
        margin_right = 50
        margin_top = 65
        margin_bottom = 50

        plot_width = rect.width() - margin_left - margin_right #largura da tela desenhavel
        plot_height = rect.height() - margin_top - margin_bottom #altura da tela desenhavel
        y_baseline = rect.height() - margin_bottom #base da tela desenhavel

        valores = [val for _, val in self.dados]

        min_val = 0.0
        max_val = self.calcular_max_val_dinamico(valores)

        #linhas intermediarias
        num_linhas = 4  # Quantidade de divisões intermediárias
        passo_valor = (max_val - min_val) / num_linhas


        # Caneta pontilhada/traçada para as linhas de fundo
        pen_grid = QPen(QColor(tema.TEXTO_SECUNDARIO), 1, Qt.PenStyle.DotLine)
        font_y_labels = QFont(fonte_principal, _tamanho_fonte(self, 9))
        caixas_eixo_y = []

        for i in range(num_linhas + 1):
            valor_nivel = min_val + (i * passo_valor)
            
            # Calcula a posição Y em pixels exatamente com a mesma fórmula dos pontos
            y_linha = y_baseline - ((valor_nivel - min_val) / (max_val - min_val)) * plot_height

            # 1. Desenha a linha horizontal pontilhada de margem a margem
            painter.setPen(pen_grid)
            painter.drawLine(margin_left, y_linha, rect.width() - margin_right, y_linha)

            # 2. Escreve o valor numérico na margem esquerda (Eixo Y)
            painter.setFont(font_y_labels)
            painter.setPen(tema.TEXTO_SECUNDARIO)
            rotulo_y = _rotulo_numerico(valor_nivel, self.monetario, self.lang_code)
            box_rotulo_y = QRectF(4, y_linha - 10, margin_left - 14, 20)
            caixas_eixo_y.append(box_rotulo_y)
            painter.setFont(_fonte_que_cabe(rotulo_y, font_y_labels, box_rotulo_y.width(), box_rotulo_y.height()))
            painter.drawText(
                box_rotulo_y, 
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, 
                rotulo_y
            )
        
        #calculo das cordenadas dos pontos
        n_points = len(self.dados) # numero de pontos
        step_x = plot_width / (n_points - 1) if n_points > 1 else plot_width # tamanho do intervalo horizontal entre linhas

        points = []
        for i, (mes, val) in enumerate(self.dados):
            x = margin_left + i * step_x
            
            # MULTIPLICA A ALTURA PELO PROGRESSO (self.progress)
            altura = ((val - min_val) / (max_val - min_val)) * plot_height
            y = y_baseline - (altura * self.progress)
            
            points.append((x, y, mes, val))

        if not points:
            painter.setFont(QFont(fonte_principal, _tamanho_fonte(self, 10)))
            painter.setPen(tema.TEXTO_SECUNDARIO)
            painter.drawText(
                QRectF(margin_left, margin_top, plot_width, plot_height),
                Qt.AlignmentFlag.AlignCenter,
                languages.get(self.lang_code, languages["pt_BR"])["chart_no_data"],
            )
            painter.end()
            return
        
        #bolinhas nos pontos
        painter.setBrush(QBrush(tema.DESTAQUE_PRINCIPAL))
        raio_bolinha = 3.5  # Diâmetro total de 7px

        for x, y, _, _ in points:
            painter.drawEllipse(QRectF(x - raio_bolinha, y - raio_bolinha, raio_bolinha * 2, raio_bolinha * 2))

        #gradiente
        gradient = QLinearGradient(0, margin_top, 0, y_baseline)
        gradient.setColorAt(0.0, tema.DESTAQUE_PRINCIPAL)
        gradient.setColorAt(1.0, QColor(0, 0, 0, 0))

        path_area = QPainterPath()
        path_area.moveTo(points[0][0], y_baseline)
        for x, y, _, _ in points:
            path_area.lineTo(x, y)
        path_area.lineTo(points[-1][0], y_baseline)
        path_area.closeSubpath()

        painter.fillPath(path_area, QBrush(gradient))


        #linha
        path_line = QPainterPath()
        path_line.moveTo(points[0][0], points[0][1])
        for x, y, _, _ in points[1:]:
            path_line.lineTo(x, y)

        pen_line = QPen(tema.DESTAQUE_PRINCIPAL, 2)
        painter.setPen(pen_line)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path_line)

        #linha guia na base
        pen_axis = QPen(tema.FUNDO_PRINCIPAL, 1)
        painter.setPen(pen_axis)
        painter.drawLine(margin_left, y_baseline, rect.width() - margin_right, y_baseline)

        # Rótulos do eixo X: reduz a frequência quando não há largura para todos.
        font_labels = QFont(fonte_principal, min(_tamanho_fonte(self, 9), 10))
        font_values = QFont(fonte_principal, _tamanho_fonte(self, 9))
        metricas_meses = QFontMetrics(font_labels)
        rotulos_mes = []
        for _, _, mes, _ in points:
            partes_mes = traduzir_rotulo_mes(str(mes), self.lang_code).split("/", 1)
            if len(partes_mes) == 2:
                nome_mes, ano = partes_mes
                rotulos_mes.append(f"{nome_mes[:3]}\n{ano}")
            else:
                rotulos_mes.append(str(mes))
        largura_maxima_mes = max(
            (
                max(
                    metricas_meses.horizontalAdvance(linha)
                    for linha in (rotulo.splitlines() or [rotulo])
                )
                for rotulo in rotulos_mes
            ),
            default=0,
        )
        intervalo_meses = max(
            1,
            math.ceil((largura_maxima_mes + 10) / max(1.0, step_x)),
        )
        indices_meses = set(range(0, len(points), intervalo_meses))
        ultimo_indice = len(points) - 1
        if ultimo_indice not in indices_meses:
            indice_anterior = max(indices_meses)
            if (ultimo_indice - indice_anterior) * step_x < largura_maxima_mes + 10:
                indices_meses.remove(indice_anterior)
            indices_meses.add(ultimo_indice)

        painter.setFont(font_labels)
        painter.setPen(tema.TEXTO_PRINCIPAL)
        altura_linha_mes = metricas_meses.height()
        for indice in sorted(indices_meses):
            x = points[indice][0]
            linhas_rotulo = rotulos_mes[indice].splitlines() or [rotulos_mes[indice]]
            if len(linhas_rotulo) >= 2:
                painter.drawText(
                    QRectF(
                        x - largura_maxima_mes / 2,
                        y_baseline + 3,
                        largura_maxima_mes,
                        altura_linha_mes,
                    ),
                    Qt.AlignmentFlag.AlignCenter,
                    linhas_rotulo[0],
                )
                painter.drawText(
                    QRectF(
                        x - largura_maxima_mes / 2,
                        y_baseline + 3 + altura_linha_mes - 2,
                        largura_maxima_mes,
                        altura_linha_mes,
                    ),
                    Qt.AlignmentFlag.AlignCenter,
                    linhas_rotulo[1],
                )
            else:
                painter.drawText(
                    QRectF(x - largura_maxima_mes / 2, y_baseline + 3, largura_maxima_mes, altura_linha_mes),
                    Qt.AlignmentFlag.AlignCenter,
                    linhas_rotulo[0],
                )

        # Posiciona cada valor em uma área livre, evitando o eixo Y e os demais valores.
        caixas_ocupadas = list(caixas_eixo_y)
        for i, (x, y, _, val) in enumerate(points):
            proximo_mais_alto = (i < len(points) - 1) and (points[i + 1][3] > val)
            val_str = _rotulo_numerico(val, self.monetario, self.lang_code)
            largura_rotulo = min(120, max(64, step_x * 0.9))
            valor_quebrado = val_str.replace(" ", "\n", 1)
            largura_valor = QFontMetrics(font_values).horizontalAdvance(val_str)
            largura_segunda_linha = QFontMetrics(font_values).horizontalAdvance(valor_quebrado.splitlines()[-1])
            usar_quebra = (
                largura_valor > largura_rotulo
                and largura_segunda_linha <= largura_rotulo - 4
                and QFontMetrics(font_values).height() * 2 <= 30
            )
            altura_rotulo = 30 if usar_quebra else 20
            largura_rotulo = min(
                largura_rotulo,
                max(64, rect.width() - margin_left - margin_right),
            )
            fonte_valor = (
                font_values
                if usar_quebra
                else _fonte_que_cabe(val_str, font_values, largura_rotulo, altura_rotulo)
            )
            x_rotulo = max(
                margin_left + 2,
                min(x - largura_rotulo / 2, rect.width() - margin_right - largura_rotulo),
            )

            deslocamento = 5
            passo_vertical = altura_rotulo + 5
            candidatos_y = []
            if proximo_mais_alto:
                for nivel in range(8):
                    candidatos_y.extend((y + deslocamento + nivel * passo_vertical,
                                         y - deslocamento - altura_rotulo - nivel * passo_vertical))
            else:
                for nivel in range(8):
                    candidatos_y.extend((y - deslocamento - altura_rotulo - nivel * passo_vertical,
                                         y + deslocamento + nivel * passo_vertical))

            caixa_valor = None
            topo_minimo = margin_top + 1
            topo_maximo = y_baseline - altura_rotulo - 3
            for y_text in candidatos_y:
                if y_text < topo_minimo or y_text > topo_maximo:
                    continue
                candidata = QRectF(x_rotulo, y_text, largura_rotulo, altura_rotulo)
                expandida = candidata.adjusted(-2, -2, 2, 2)
                if any(expandida.intersects(ocupada) for ocupada in caixas_ocupadas):
                    continue
                caixa_valor = candidata
                break

            # Se o gráfico estiver tão denso que não há posição livre, omite este rótulo.
            if caixa_valor is None:
                continue

            caixas_ocupadas.append(caixa_valor.adjusted(-2, -2, 2, 2))
            painter.setPen(QPen(QColor(tema.DESTAQUE_PRINCIPAL), 1))
            alinhado_com_ponto = abs(caixa_valor.center().x() - x) <= 2
            if alinhado_com_ponto and caixa_valor.bottom() < y - 8:
                painter.drawLine(int(x), int(y - 4), int(x), int(caixa_valor.bottom()))
            elif alinhado_com_ponto and caixa_valor.top() > y + 8:
                painter.drawLine(int(x), int(y + 4), int(x), int(caixa_valor.top()))

            painter.setPen(tema.TEXTO_PRINCIPAL)
            painter.setFont(fonte_valor)
            if usar_quebra:
                painter.drawText(
                    caixa_valor,
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    valor_quebrado,
                )
            else:
                painter.drawText(caixa_valor, Qt.AlignmentFlag.AlignCenter, val_str)

        pen_axis = QPen(tema.TEXTO_PRINCIPAL)  # Cor sutil visível no tema escuro
        painter.setPen(pen_axis)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(margin_left, y_baseline, rect.width() - margin_right, y_baseline)

class BarrasH(BaseGrafico):

    def __init__(self, parent=None, dados=None, titulo=None, max_h=0, max_w=0, formatador=None):
        super().__init__(parent, dados, titulo, formatador)
        self.setMinimumSize(320, 220)
        # self.resize(850, 320)

    def paintEvent(self, event):
        super().paintEvent(event)

        tema = self.tema
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        fonte_principal = self.fonte
        font_y_labels = QFont(fonte_principal, _tamanho_fonte(self, 9))

        # A área dos rótulos cresce com o cartão e acompanha o aumento da fonte em fullscreen.
        largura_rotulo = min(250, max(125, int(rect.width() * 0.35)))
        margin_left = largura_rotulo + 10
        margin_right = 50
        margin_top = 65
        margin_bottom = 45

        plot_width = rect.width() - margin_left - margin_right
        plot_height = rect.height() - margin_top - margin_bottom
        y_baseline = rect.height() - margin_bottom

        if not self.dados:
            painter.end()
            return

        valores = [val for _, val in self.dados]
        min_val = 0.0
        max_val = self.calcular_max_val_dinamico(valores)

        # --- Eixo X (Linhas Pontilhadas e Rótulos) ---
        num_linhas = 3
        passo_valor = (max_val - min_val) / num_linhas

        pen_grid = QPen(QColor(tema.TEXTO_SECUNDARIO), 1, Qt.PenStyle.DotLine)
        font_x_labels = QFont(fonte_principal, _tamanho_fonte(self, 9))
        painter.setFont(font_x_labels)

        for i in range(num_linhas + 1):
            valor_nivel = min_val + (i * passo_valor)
            x_linha = margin_left + ((valor_nivel - min_val) / (max_val - min_val)) * plot_width

            painter.setPen(pen_grid)
            painter.drawLine(x_linha, margin_top - 10, x_linha, y_baseline)

            painter.setPen(tema.TEXTO_SECUNDARIO)
            val_str = _rotulo_numerico(valor_nivel, self.monetario, self.lang_code)

            box_rotulo_x = QRectF(x_linha - 30, y_baseline + 5, 60, 20)
            painter.setFont(_fonte_que_cabe(val_str, font_x_labels, box_rotulo_x.width(), box_rotulo_x.height()))
            painter.drawText(box_rotulo_x, Qt.AlignmentFlag.AlignCenter, val_str)

        # Linha Base Eixo Y (Vertical)
        pen_axis = QPen(tema.TEXTO_PRINCIPAL, 1)
        painter.setPen(pen_axis)
        painter.drawLine(margin_left, margin_top - 10, margin_left, y_baseline + 5)

        # --- Desenho das Barras e Rótulos do Eixo Y ---
        n_barras = len(self.dados)
        espaco_entre_barras = 20
        altura_barra = (plot_height - (espaco_entre_barras * (n_barras - 1))) / n_barras

        font_valores_barra = QFont(fonte_principal, _tamanho_fonte(self, 10), QFont.Weight.Medium)

        for i, (categoria, val) in enumerate(self.dados):
            y = margin_top + (i * (altura_barra + espaco_entre_barras))
            
            # MULTIPLICA A LARGURA PELO PROGRESSO (self.progress)
            largura_total = ((val - min_val) / (max_val - min_val)) * plot_width
            largura = largura_total * self.progress

            # 1. Rótulos completos, quebrados em duas linhas conforme a largura real.
            painter.setPen(tema.TEXTO_PRINCIPAL)
            nome_cat = str(categoria)
            linhas_rotulo = _quebrar_rotulo_em_duas_linhas(
                nome_cat,
                font_y_labels,
                largura_rotulo,
            )
            fontes_linhas = [
                _fonte_que_cabe(
                    linha,
                    font_y_labels,
                    largura_rotulo,
                    QFontMetrics(font_y_labels).height(),
                )
                for linha in linhas_rotulo
            ]
            alturas_linhas = [QFontMetrics(fonte).height() for fonte in fontes_linhas]
            topo_rotulo = y + (altura_barra - sum(alturas_linhas)) / 2
            for linha, fonte, altura_linha in zip(linhas_rotulo, fontes_linhas, alturas_linhas):
                painter.setFont(fonte)
                caixa_rotulo = QRectF(0, topo_rotulo, largura_rotulo, altura_linha)
                painter.drawText(
                    caixa_rotulo,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    linha,
                )
                topo_rotulo += altura_linha

            #region Gradiente Horizontal
            gradient = QLinearGradient(margin_left, 0, margin_left + largura, 0)
            gradient.setColorAt(0.0, tema.DESTAQUE_PRINCIPAL)
            gradient.setColorAt(1.0, tema.DESTAQUE_SECUNDARIO)
            #endregion

            #region Retângulo da Barra
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(gradient))
            barra_rect = QRectF(margin_left, y, largura, altura_barra)
            painter.drawRect(barra_rect)
            #endregion

            #region Valor Numérico Dentro da Barra
            painter.setPen(QColor(255,255,255))
            
            val_barra_str = _rotulo_numerico(val, self.monetario, self.lang_code)
                
            box_valor_barra = QRectF(margin_left, y, max(0, largura - 10), altura_barra)
            if QFontMetrics(font_valores_barra).horizontalAdvance(val_barra_str) > box_valor_barra.width():
                inicio_externo = margin_left + largura + 6
                largura_externa = max(0, rect.width() - margin_right - inicio_externo)
                if largura_externa >= 30:
                    box_valor_barra = QRectF(inicio_externo, y, largura_externa, altura_barra)
                    painter.setPen(tema.TEXTO_PRINCIPAL)
            fonte_valor = _fonte_que_cabe(val_barra_str, font_valores_barra, box_valor_barra.width(), box_valor_barra.height())
            painter.setFont(fonte_valor)
            painter.drawText(box_valor_barra, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, val_barra_str)
            #endregion

        painter.end()

class BarrasV(BaseGrafico):
    def __init__(self, parent=None, dados=None, titulo="", formatador=None):
        super().__init__(parent, dados, titulo, formatador)
        self.setMinimumSize(260, 220)

    def paintEvent(self, event):
        # 1. Pinta o card base e o título
        super().paintEvent(event)

        tema = self.tema
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        fonte_principal = self.fonte

        # --- ÁREA DE DESENHO DO CARD ---
        margin_left = 95
        margin_right = 40
        margin_top = 70
        margin_bottom = 65  # Espaço maior na base para textos com quebra de linha

        plot_width = rect.width() - margin_left - margin_right
        plot_height = rect.height() - margin_top - margin_bottom
        y_baseline = rect.height() - margin_bottom

        if not self.dados:
            painter.end()
            return

        valores = [val for _, val in self.dados]
        min_val = 0.0
        max_val = self.calcular_max_val_dinamico(valores)

        # --- EIXO Y (Linhas Horizontais de Grade) ---
        num_linhas = 4
        passo_valor = (max_val - min_val) / num_linhas

        pen_grid = QPen(QColor(tema.TEXTO_SECUNDARIO), 1, Qt.PenStyle.DotLine)
        font_y_labels = QFont(fonte_principal, _tamanho_fonte(self, 9))
        painter.setFont(font_y_labels)

        for i in range(num_linhas + 1):
            valor_nivel = min_val + (i * passo_valor)
            y_linha = y_baseline - ((valor_nivel - min_val) / (max_val - min_val)) * plot_height

            # Linha de grade horizontal
            painter.setPen(pen_grid)
            painter.drawLine(margin_left, y_linha, rect.width() - margin_right, y_linha)

            # Rótulo de Valor
            painter.setPen(tema.TEXTO_SECUNDARIO)
            val_y_str = _rotulo_numerico(valor_nivel, self.monetario, self.lang_code)
            box_rotulo_y = QRectF(4, y_linha - 10, margin_left - 16, 20)
            painter.setFont(_fonte_que_cabe(val_y_str, font_y_labels, box_rotulo_y.width(), box_rotulo_y.height()))
            painter.drawText(box_rotulo_y, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, val_y_str)

        # --- LINHA BASE DO EIXO X ---
        pen_axis = QPen(tema.TEXTO_PRINCIPAL, 1)
        painter.setPen(pen_axis)
        painter.drawLine(margin_left, y_baseline, rect.width() - margin_right, y_baseline)

        # --- CÁLCULO E DESENHO DAS BARRAS VERTICAIS ---
        n_barras = len(self.dados)
        espaco_entre_barras = 35

        # Calcula a largura disponível por barra; se houver muitas barras, reduz o espaçamento
        if n_barras > 1:
            largura_calculada = (plot_width - (espaco_entre_barras * (n_barras - 1))) / n_barras
            if largura_calculada < 16:
                espaco_entre_barras = max(12.0, (plot_width * 0.35) / (n_barras - 1))
                largura_calculada = (plot_width - (espaco_entre_barras * (n_barras - 1))) / n_barras
        else:
            largura_calculada = plot_width

        # Limita a 75px de largura para manter proporção elegante com poucas barras
        largura_barra = max(8.0, min(largura_calculada, 75.0))
        
        # Recalcula o deslocamento inicial (offset) para centralizar o bloco de barras no meio da tela
        largura_total_real = (largura_barra * n_barras) + (espaco_entre_barras * (n_barras - 1))
        offset_x = margin_left + (plot_width - largura_total_real) / 2

        font_x_labels = QFont(fonte_principal, _tamanho_fonte(self, 9))
        font_valores_barra = QFont(fonte_principal, _tamanho_fonte(self, 9), QFont.Weight.Bold)

        for i, (categoria, val) in enumerate(self.dados):
            x = offset_x + i * (largura_barra + espaco_entre_barras)
            
            # CÁLCULO ANIMADO DA ALTURA (self.progress)
            altura_total = ((val - min_val) / (max_val - min_val)) * plot_height
            altura_barra_atual = altura_total * self.progress
            y_topo = y_baseline - altura_barra_atual
            altura_barra = y_baseline - y_topo

            # 1. Gradiente Vertical da Barra (Verde Claro no topo, Escuro na base)
            gradient = QLinearGradient(0, y_topo, 0, y_baseline)
            gradient.setColorAt(0.0, tema.DESTAQUE_PRINCIPAL)
            gradient.setColorAt(1.0, QColor(0, 0, 0, 0))

            # 2. Desenho do Retângulo
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(gradient))
            barra_rect = QRectF(x, y_topo, largura_barra, altura_barra)
            painter.drawRect(barra_rect)

            # 3. Rótulo Eixo X (quebra em até duas linhas conforme a largura real do slot)
            painter.setPen(tema.TEXTO_PRINCIPAL)

            nome_cat = str(categoria)
            largura_rotulo = max(24.0, largura_barra + espaco_entre_barras - 8)
            x_rotulo = x + (largura_barra - largura_rotulo) / 2
            altura_disponivel_rotulo = max(24.0, margin_bottom - 14)

            linhas_rotulo = _quebrar_rotulo_em_duas_linhas(
                nome_cat,
                font_x_labels,
                largura_rotulo - 4,
            )

            altura_max_linha = altura_disponivel_rotulo / max(1, len(linhas_rotulo))
            fonte_rotulo = QFont(font_x_labels)
            for linha in linhas_rotulo:
                candidata = _fonte_que_cabe(linha, fonte_rotulo, largura_rotulo, altura_max_linha)
                if candidata.pointSize() < fonte_rotulo.pointSize():
                    fonte_rotulo = candidata

            metricas_rotulo = QFontMetrics(fonte_rotulo)
            altura_linha = metricas_rotulo.height()
            painter.setFont(fonte_rotulo)

            y_texto = y_baseline + 8
            for linha in linhas_rotulo:
                linha_visivel = metricas_rotulo.elidedText(
                    linha,
                    Qt.TextElideMode.ElideRight,
                    max(1, int(largura_rotulo - 4)),
                )
                caixa_rotulo = QRectF(x_rotulo, y_texto, largura_rotulo, altura_linha)
                painter.drawText(
                    caixa_rotulo,
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                    linha_visivel,
                )
                y_texto += altura_linha

            # 4. Valor Numérico no Topo da Barra
            painter.setFont(font_valores_barra)
            painter.setPen(tema.TEXTO_PRINCIPAL)
            
            # Abrevia valores altos para caber esteticamente sobre a barra vertical
            val_barra_str = _rotulo_numerico(val, self.monetario, self.lang_code)
                
            # Caixa de texto logo acima da barra (y_topo - 25)
            box_valor_barra = QRectF(x - 15, y_topo - 25, largura_barra + 30, 22)
            fonte_valor = _fonte_que_cabe(val_barra_str, font_valores_barra, box_valor_barra.width(), box_valor_barra.height())
            painter.setFont(fonte_valor)
            painter.drawText(box_valor_barra, Qt.AlignmentFlag.AlignCenter, val_barra_str)

        painter.end()

class CardKPI(BaseGrafico):
    def __init__(self, parent=None, dados=None, titulo=None, texto_kpi="", formatador=None):
        super().__init__(parent, dados, titulo, formatador)
        self.texto_kpi = texto_kpi
        self.setMinimumSize(200, 120)
        self.resize(250, 120)

    def set_texto_kpi(self, novo_texto: str):
        self.texto_kpi = novo_texto
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        rect = self.rect()
        tema = self.tema
        
        # 1. Definição da área útil (com margens internas para o texto não colar nas bordas)
        altura_titulo = 28
        margem_interna = 10
        caixa_valor = QRectF(
            margem_interna, 
            altura_titulo + margem_interna, 
            rect.width() - (margem_interna * 2), 
            rect.height() - altura_titulo - (margem_interna * 2)
        )
        
        # 2. Configurações iniciais da fonte e flags de alinhamento
        escala = _escala_fonte(self)
        tamanho_fonte = round(22 * escala)
        tamanho_fonte_minimo = max(9, round(10 * escala))
        fonte_valor = QFont(self.fonte, tamanho_fonte, QFont.Weight.Medium)
        
        # A mágica da quebra de linha acontece combinando essas duas flags
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        
        # 3. Lógica de Redução Automática (Shrink to fit)
        # Tenta diminuir o tamanho da fonte até um limite legível (ex: 10) se não couber na caixa
        while tamanho_fonte > tamanho_fonte_minimo:
            fonte_valor.setPointSize(tamanho_fonte)
            metrics = QFontMetrics(fonte_valor)
            
            # Calcula a "caixa teórica" que o texto vai ocupar com a fonte atual
            rect_necessario = metrics.boundingRect(caixa_valor.toRect(), flags, str(self.texto_kpi))
            
            # Se a caixa teórica for menor que o nosso espaço disponível, a fonte está perfeita!
            if rect_necessario.width() <= caixa_valor.width() and rect_necessario.height() <= caixa_valor.height():
                break
                
            tamanho_fonte -= 1  # Se for maior, reduz 1 ponto e tenta novamente
        
        # 4. Desenho final com a fonte e alinhamento ajustados
        painter.setFont(fonte_valor)
        painter.setPen(tema.TEXTO_PRINCIPAL)
        painter.drawText(caixa_valor, flags, str(self.texto_kpi))
        
        painter.end()

class Pizza(BaseGrafico):

    def __init__(self, parent=None, dados=None, titulo=None, formatador=None):
        super().__init__(parent, dados, titulo, formatador)
        # Um pouco mais largo que os KPIs para acomodar a pizza à esquerda e a legenda à direita
        self.setMinimumSize(280, 220)
        self.resize(500, 320)
        self.setMouseTracking(True)
        self._deslocamento_legenda = 0.0
        self._viewport_legenda = QRectF()
        self._trilho_legenda = QRectF()
        self._thumb_legenda = QRectF()
        self._max_scroll_legenda = 0.0
        self._arrastando_scroll_legenda = False
        self._posicao_arrasto_legenda = 0.0

    def wheelEvent(self, event):
        if (
            self._max_scroll_legenda > 0
            and self._viewport_legenda.contains(event.position())
        ):
            delta = event.angleDelta().y()
            if delta:
                self._deslocamento_legenda = min(
                    self._max_scroll_legenda,
                    max(0.0, self._deslocamento_legenda - (delta / 120) * 28),
                )
                self.update()
                event.accept()
                return
        super().wheelEvent(event)

    def mousePressEvent(self, event):
        posicao = event.position()
        if event.button() == Qt.MouseButton.LeftButton and self._max_scroll_legenda > 0:
            if self._thumb_legenda.contains(posicao):
                self._arrastando_scroll_legenda = True
                self._posicao_arrasto_legenda = posicao.y() - self._thumb_legenda.top()
                event.accept()
                return
            if self._trilho_legenda.contains(posicao):
                altura_util = max(1.0, self._trilho_legenda.height() - self._thumb_legenda.height())
                proporcao = (posicao.y() - self._trilho_legenda.top() - self._thumb_legenda.height() / 2) / altura_util
                self._deslocamento_legenda = min(
                    self._max_scroll_legenda,
                    max(0.0, proporcao * self._max_scroll_legenda),
                )
                self.update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._arrastando_scroll_legenda and self._max_scroll_legenda > 0:
            altura_util = max(1.0, self._trilho_legenda.height() - self._thumb_legenda.height())
            topo_thumb = event.position().y() - self._posicao_arrasto_legenda
            proporcao = (topo_thumb - self._trilho_legenda.top()) / altura_util
            self._deslocamento_legenda = min(
                self._max_scroll_legenda,
                max(0.0, proporcao * self._max_scroll_legenda),
            )
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._arrastando_scroll_legenda:
            self._arrastando_scroll_legenda = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        # 1. Pinta o card escuro com bordas arredondadas e o título (Herdado do BaseGrafico)
        super().paintEvent(event)

        if not self.dados:
            self._deslocamento_legenda = 0.0
            self._viewport_legenda = QRectF()
            self._trilho_legenda = QRectF()
            self._thumb_legenda = QRectF()
            self._max_scroll_legenda = 0.0
            return

        tema = self.tema
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        fonte_principal = self.fonte

        # --- ÁREA DE DESENHO DO CARD ---
        margin_top = 65
        margin_bottom = 30
        margin_left = 30
        # Reserva espaço para a legenda sem deixar o gráfico espremido em cards
        # menores. A largura da legenda também se adapta ao card.
        margin_right = min(200, max(135, int(rect.width() * 0.36)))

        plot_width = rect.width() - margin_left - margin_right
        plot_height = rect.height() - margin_top - margin_bottom
        
        # Garante que a pizza seja um círculo perfeito utilizando o menor lado disponível
        pie_size = min(plot_width, plot_height)
        
        # Centraliza o círculo no espaço restante
        x_offset = margin_left + (plot_width - pie_size) / 2
        y_offset = margin_top + (plot_height - pie_size) / 2
        pie_rect = QRectF(x_offset, y_offset, pie_size, pie_size)

        total = sum(val for _, val in self.dados)
        if total <= 0:
            self._deslocamento_legenda = 0.0
            self._viewport_legenda = QRectF()
            self._trilho_legenda = QRectF()
            self._thumb_legenda = QRectF()
            self._max_scroll_legenda = 0.0
            painter.end()
            return

        # --- ANIMAÇÃO DE DESENROLAR (SWEEP) ---
        # self.progress vai de 0.0 a 1.0. 
        # No Qt, 1 grau = 16 unidades de ângulo. 360 graus = 360 * 16.
        max_angle_total = int(360 * 16 * self.progress)
        
        start_angle = 90 * 16  # Começa no topo exato (12 horas)
        current_drawn = 0

        # --- GERAÇÃO DA PALETA DINÂMICA ---
        base_color = tema.DESTAQUE_PRINCIPAL
        h, s, l, a = base_color.getHsl()

        # Configurações de Legenda
        legend_x = pie_rect.right() + 20
        limite_superior_legenda = margin_top + 15
        limite_inferior_legenda = rect.height() - margin_bottom - 15
        altura_conteudo_legenda = max(0, (len(self.dados) - 1) * 28 + 15)
        altura_disponivel_legenda = max(
            0,
            limite_inferior_legenda - limite_superior_legenda,
        )
        centro_pizza_y = pie_rect.center().y()
        if altura_conteudo_legenda <= altura_disponivel_legenda:
            legend_y_start = min(
                limite_inferior_legenda - altura_conteudo_legenda,
                max(
                    limite_superior_legenda,
                    centro_pizza_y - altura_conteudo_legenda / 2,
                ),
            )
        else:
            legend_y_start = limite_superior_legenda
        font_legend = QFont(fonte_principal, _tamanho_fonte(self, 10))
        font_legend_bold = QFont(fonte_principal, _tamanho_fonte(self, 10), QFont.Weight.Bold)
        largura_percentual = 54
        margem_direita_legenda = 12
        x_percentual = rect.right() - margem_direita_legenda - largura_percentual
        x_nome = legend_x + 20
        largura_nome = max(0, x_percentual - x_nome - 8)

        self._viewport_legenda = QRectF(
            legend_x,
            limite_superior_legenda,
            max(0, rect.right() - legend_x - 4),
            altura_disponivel_legenda,
        )
        self._max_scroll_legenda = max(
            0.0,
            altura_conteudo_legenda - self._viewport_legenda.height(),
        )
        self._deslocamento_legenda = min(
            self._deslocamento_legenda,
            self._max_scroll_legenda,
        )

        if self._max_scroll_legenda > 0:
            self._trilho_legenda = QRectF(
                rect.right() - 8,
                self._viewport_legenda.top(),
                4,
                self._viewport_legenda.height(),
            )
            altura_thumb = max(
                24.0,
                self._trilho_legenda.height()
                * self._viewport_legenda.height()
                / altura_conteudo_legenda,
            )
            altura_thumb = min(altura_thumb, self._trilho_legenda.height())
            altura_util = max(0.0, self._trilho_legenda.height() - altura_thumb)
            topo_thumb = self._trilho_legenda.top() + (
                altura_util * self._deslocamento_legenda / self._max_scroll_legenda
            )
            self._thumb_legenda = QRectF(
                self._trilho_legenda.left(),
                topo_thumb,
                self._trilho_legenda.width(),
                altura_thumb,
            )
            largura_nome = max(0, largura_nome - 8)
        else:
            self._trilho_legenda = QRectF()
            self._thumb_legenda = QRectF()

        for i, (categoria, val) in enumerate(self.dados):
            # 1. Cor Dinâmica: Desloca a matiz (Hue) em 18 graus e escurece a luminosidade gradativamente
            novo_h = (h - i * 18) % 360
            novo_l = max(30, l - (i * 8))  # Limite máximo de escurecimento para não ficar preto
            cor_fatia = QColor.fromHsl(novo_h, s, novo_l, a)

            # 2. Cálculo do Ângulo da Fatia
            # Em Qt, ângulos negativos giram no sentido horário (comum em Dashboards)
            span_angle_abs = int((val / total) * 360 * 16)

            # Se a fatia ultrapassar o limite atual da animação, ela é cortada na ponta
            if current_drawn + span_angle_abs > max_angle_total:
                span_angle_abs = max_angle_total - current_drawn
            
            span_angle = -span_angle_abs

            # 3. Desenho da Fatia
            if span_angle_abs > 0:
                # Usa a cor de fundo do card como borda para criar um "gap" visível entre as fatias
                painter.setPen(QPen(tema.FUNDO_CARD, 2.5)) 
                painter.setBrush(QBrush(cor_fatia))
                painter.drawPie(pie_rect, start_angle, span_angle)

            start_angle += span_angle
            current_drawn += span_angle_abs

            # 4. Desenho da Legenda (Efeito de Fade-In após 30% da animação)
            ly = legend_y_start + i * 28 - self._deslocamento_legenda
            if (
                self.progress > 0.3
                and ly + 15 >= self._viewport_legenda.top()
                and ly <= self._viewport_legenda.bottom()
            ):
                opacity = min(1.0, (self.progress - 0.3) * 1.5)
                painter.setOpacity(opacity)
                painter.save()
                painter.setClipRect(self._viewport_legenda)

                # Quadrado colorido da legenda
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(cor_fatia))
                painter.drawRoundedRect(legend_x, ly, 12, 12, 3, 3)

                # Elide pelo espaço em pixels disponível para não invadir o percentual.
                painter.setPen(tema.TEXTO_PRINCIPAL)
                painter.setFont(font_legend)
                nome_cat = str(categoria)
                nome_cat = painter.fontMetrics().elidedText(
                    nome_cat,
                    Qt.TextElideMode.ElideRight,
                    largura_nome,
                )
                painter.drawText(
                    QRectF(x_nome, ly, largura_nome, 15),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    nome_cat,
                )

                # Porcentagem em Negrito (ex: 45.2%)
                painter.setFont(font_legend_bold)
                percent = (val / total) * 100
                val_str = f"{formatar_numero(percent, casas_decimais=1, agrupar_milhar=False)}%"
                painter.drawText(
                    QRectF(x_percentual, ly, largura_percentual, 15),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    val_str,
                )

                painter.restore()
                painter.setOpacity(1.0) # Restaura opacidade original

            # Quebra o laço se já atingiu o máximo do ângulo animado no quadro atual
            if current_drawn >= max_angle_total:
                break

        if self._max_scroll_legenda > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tema.FUNDO_CARD))
            painter.drawRoundedRect(self._trilho_legenda, 2, 2)
            painter.setBrush(tema.DESTAQUE_PRINCIPAL)
            painter.drawRoundedRect(self._thumb_legenda, 2, 2)

        painter.end()

class CardFiltro(BaseGrafico):
    """
    Card estilizado dedicado a exibir um filtro dropdown genérico
    (Mês, Categoria, Produto, Vendedor, Localidade, Cliente ou atributo do item).
    """
    def __init__(
        self,
        parent=None,
        dados=None,
        titulo="Filtro: Mês",
        chave_filtro: str = "mes",
        oculto: bool = False,
    ):
        super().__init__(parent, dados, titulo)
        self.chave_filtro = chave_filtro
        self.oculto = oculto
        if self.chave_filtro.startswith("atributo:"):
            self.titulo = self.titulo_original

        self.setMinimumSize(250, 110)
        self.resize(260, 120)

        self.btn_filtro = DropdownMenu(self, oculto=oculto)
        self.btn_filtro.chave_filtro = chave_filtro

    def popular_filtro(self, lista_opcoes: list[str], manter_selecao: list[str] | None = None):
        """Popula ou atualiza as opções do dropdown preservando seleções no cascateamento."""
        self.btn_filtro.adicionar_opcoes(lista_opcoes, manter_selecao=manter_selecao)

    def obter_selecionados(self) -> list[str]:
        """Retorna as opções atualmente selecionadas neste card."""
        return self.btn_filtro.obter_selecionados()

    def obter_todas_opcoes(self) -> list[str]:
        """Retorna todas as opções disponíveis neste card de filtro."""
        return self.btn_filtro.obter_todas_opcoes()

    def definir_selecao(self, valores: list[str] | None) -> None:
        """Define os valores selecionados programaticamente (ex: via IA)."""
        self.btn_filtro.definir_selecao(valores)

    def conectar_acao_filtro(self, funcao_callback):
        """Conecta o sinal de alteração do dropdown ao handler do Controller."""
        self.btn_filtro.selecao_alterada.connect(funcao_callback)

    def resizeEvent(self, event):
        super().resizeEvent(event)

        altura_titulo = 30
        espaco_livre_altura = self.height() - altura_titulo

        largura_botao = max(1, min(180, self.width() - 16))
        self.btn_filtro.setFixedSize(largura_botao, 36)

        x_center = (self.width() - self.btn_filtro.width()) // 2
        y_center = altura_titulo + ((espaco_livre_altura - self.btn_filtro.height()) // 2)

        self.btn_filtro.move(x_center, y_center)

    def paintEvent(self, event):
        super().paintEvent(event)

    def atualizar_idioma(self, lang_code: str) -> None:
        if self.chave_filtro.startswith("atributo:"):
            self.lang_code = lang_code
            self.update()
        else:
            super().atualizar_idioma(lang_code)
        self.btn_filtro.atualizar_idioma(lang_code)


class CardTitulo(QWidget):
    """Banner de título do dashboard — ocupa largura total (colspan 3) e exibe
    apenas o nome do dashboard centralizado, sem barra de título interna."""

    def __init__(self, parent=None, titulo_dashboard: str = ""):
        super().__init__(parent)
        self.settings = QSettings("TCC", "Plotter")
        self.tema = obter_tema(str(self.settings.value("theme", "dark")))
        self.titulo_dashboard = titulo_dashboard
        self.fonte = "Poppins"
        self.setMinimumHeight(52)

    def atualizar_cores_tema(self, nome_tema: str) -> None:
        self.tema = obter_tema(nome_tema)
        self.update()

    # ------------------------------------------------------------------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Fundo arredondado
        cor_fundo = QColor(self.tema.FUNDO_CARD)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 6, 6)
        painter.fillPath(path, QBrush(cor_fundo))

        # Texto centrado
        font = QFont(self.fonte, _tamanho_fonte(self, 12), QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(self.tema.TEXTO_PRINCIPAL))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.titulo_dashboard)

        painter.end()
