import sys
import random
from PySide6 import QtCore, QtWidgets, QtGui
from view.components.switch import SwitchToggle
from config.locales import languages

from config.paths import IMAGES_DIR

class Settings(QtWidgets.QWidget):
    #Cria um sinal
    theme_changed = QtCore.Signal(str)
    language_changed = QtCore.Signal(str)
    decimal_separator_changed = QtCore.Signal(str)
    currency_changed = QtCore.Signal(str)
    back = QtCore.Signal()

    def __init__(self):
        super().__init__()

        #Cria o conteudo da pagina
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True) #Faz com que o QSS seja aplicado nessa subclasse
        self.setObjectName("conteudo")

        #Cria o layout principal da tela
        layout_settings = QtWidgets.QVBoxLayout(self)
        layout_settings.setSpacing(0)
        layout_settings.setContentsMargins(0, 0, 0, 0)

        #Cria o "titulo" da pagina
        self.label_title = QtWidgets.QLabel()
        self.label_title.setAlignment(QtCore.Qt.AlignCenter)
        self.label_title.setObjectName("settingsTitle")

        #Cria a "div" que contém os cards de opções
        settings_container = QtWidgets.QFrame()
        settings_container.setObjectName("settingsDiv")

        #Cria o layout da div
        layout_container = QtWidgets.QVBoxLayout(settings_container)
        layout_container.setContentsMargins(40, 30, 40, 15)
        layout_container.setSpacing(20)

        #Cria o layout de cada linha da div
        row1 = QtWidgets.QHBoxLayout()
        row2 = QtWidgets.QHBoxLayout()

        self.translatable_cards = [] #Cria uma lista para guardar as informações das labels dos cards que precisam de tradução

        #Cria o card da opção "Tema" e seus elementos
        card_tema, layout_tema = self.new_card(f"{IMAGES_DIR}/paint-brush.svg", "theme_title", "theme_txt")
        self.btnDark = QtWidgets.QPushButton() #Criação dos botões do "Tema"
        self.btnDark.setObjectName("btnDark")
        self.btnLight = QtWidgets.QPushButton()
        self.btnLight.setObjectName("btnLight")
        self.btnSystem = QtWidgets.QPushButton()
        self.btnSystem.setObjectName("btnSystem")

        #Faz os cliques enviarem um sinal com seu nome
        self.btnDark.clicked.connect(lambda: self.theme_changed.emit("dark"))
        self.btnLight.clicked.connect(lambda: self.theme_changed.emit("light"))
        self.btnSystem.clicked.connect(lambda: self.theme_changed.emit("system"))

        self.btnDark.setCheckable(True) #Permite os botões serem checaveis
        self.btnLight.setCheckable(True)
        self.btnSystem.setCheckable(True)

        group_tema = QtWidgets.QButtonGroup(self) #Criação do grupo de botões
        group_tema.setExclusive(True) #Permite exclusividade na seleção do botão, permitindo so 1 por vez

        group_tema.addButton(self.btnDark) #Adiciona os botões ao grupo
        group_tema.addButton(self.btnLight)
        group_tema.addButton(self.btnSystem)

        layout_btn_tema = QtWidgets.QHBoxLayout() #Cria o layout horizontal para os botões
        layout_btn_tema.addWidget(self.btnDark) #Adiciona os botões ao layout
        layout_btn_tema.addWidget(self.btnLight)
        layout_btn_tema.addWidget(self.btnSystem)

        layout_tema.addLayout(layout_btn_tema) #Adiciona o layout dos botões ao layout do card "Tema"
        row1.addWidget(card_tema) #Adiciona o card "Tema" na primeira linha


        #Criação do card "Separador"
        card_separador, layout_separador = self.new_card(f"{IMAGES_DIR}/file.svg", "separator_title", "separator_txt")
        
        self.btnComma = QtWidgets.QPushButton() #Cria os botões
        self.btnComma.setObjectName("btnComma")
        self.btnPoint = QtWidgets.QPushButton()
        self.btnPoint.setObjectName("btnPoint")
        
        self.btnComma.setCheckable(True) #Torna os botões checaveis
        self.btnPoint.setCheckable(True)
        self.btnComma.clicked.connect(lambda: self.decimal_separator_changed.emit("comma"))
        self.btnPoint.clicked.connect(lambda: self.decimal_separator_changed.emit("point"))
        
        group_separador = QtWidgets.QButtonGroup(self) #Cria o grupo dos botões
        group_separador.setExclusive(True) #Habilita a exclusividade de check nos botões do grupo
        
        group_separador.addButton(self.btnComma) #Adiciona os botões no grupo
        group_separador.addButton(self.btnPoint)
        
        self.btnComma.setChecked(True) #Faz o botão de virgula estar checado por padrao
        
        layout_btn_separador = QtWidgets.QHBoxLayout() #Cria o layout para os botões
        layout_btn_separador.addWidget(self.btnComma) #Adiciona os botões ao layout
        layout_btn_separador.addWidget(self.btnPoint)
        
        layout_separador.addLayout(layout_btn_separador) #Adiciona o layout dos botões no layout do card
        row1.addWidget(card_separador) #Adiciona o card na linha 3


        #Criação do card "Linguagem"
        card_linguagem, layout_linguagem = self.new_card(f"{IMAGES_DIR}/translate.svg", "language_title", "language_txt")

        self.combo_language = QtWidgets.QComboBox()
        self.combo_language.setFixedHeight(38)
        self.combo_language.addItems(["Português (Brasil)", "Inglês (US)"])

        self.lang_map = {
            "Português (Brasil)": "pt_BR",
            "Inglês (US)": "en_US",
            "Portuguese (Brazil)": "pt_BR",
            "English (US)": "en_US"
        }

        self.combo_language.currentTextChanged.connect(self._language_combo_changed)

        layout_linguagem.addWidget(self.combo_language)
        row2.addWidget(card_linguagem) #Adiciona o card na linha 2


        #Criação do card de moeda
        card_currency, layout_currency = self.new_card(
            f"{IMAGES_DIR}/currency.svg", "currency_title", "currency_txt"
        )
        self.combo_currency = QtWidgets.QComboBox()
        self.combo_currency.setFixedHeight(38)
        for label, code in (("BRL (R$)", "BRL"), ("USD (US$)", "USD"), ("EUR (€)", "EUR")):
            self.combo_currency.addItem(label, code)
        self.combo_currency.currentIndexChanged.connect(self._currency_combo_changed)
        layout_currency.addWidget(self.combo_currency)
        row2.addWidget(card_currency)


        self.btnBack = QtWidgets.QPushButton()
        self.btnBack.setFixedSize(120, 35)
        self.btnBack.setObjectName("btnBack")
        self.btnBack.clicked.connect(self.back.emit)


        layout_container.addLayout(row1) #Adiciona a primeira linha ao layout da div
        layout_container.addLayout(row2) #Adiciona a segunda linha ao layout da div
        layout_container.addWidget(self.btnBack, alignment= QtCore.Qt.AlignCenter)

        #Adiciona os elementos ao layout principal
        layout_settings.addWidget(self.label_title)
        layout_settings.addWidget(settings_container)
        layout_settings.addStretch()

        buttons = [self.btnDark, self.btnLight, self.btnSystem, self.combo_language, self.combo_currency, self.btnComma, self.btnPoint, self.btnBack]
        for btn in buttons:
            btn.setCursor(QtCore.Qt.PointingHandCursor)

    #Função que cria um card genérico para as opções
    def new_card(self, icon_path: str, title: str, desc: str) -> tuple[QtWidgets.QFrame, QtWidgets.QVBoxLayout]:
        card = QtWidgets.QFrame()
        card.setObjectName("cardSettings")

        layout_card = QtWidgets.QVBoxLayout(card)
        layout_card.setContentsMargins(20, 20, 20, 20)
        layout_card.setSpacing(10)

        layout_header = QtWidgets.QHBoxLayout()
        layout_header.setSpacing(10)

        card_icon = QtWidgets.QLabel()
        card_icon.setObjectName(f"cardIcon_{title}")
        card_icon.setFixedSize(20, 20)  # Trava o tamanho físico da label em 20x20
        card_icon.setScaledContents(True)

        card_title = QtWidgets.QLabel()
        card_title.setObjectName("cardTitle")

        layout_header.addWidget(card_icon)
        layout_header.addWidget(card_title)
        layout_header.addStretch()

        card_desc = QtWidgets.QLabel()
        card_desc.setObjectName("cardDesc")

        layout_card.addLayout(layout_header)
        layout_card.addWidget(card_desc)

        self.translatable_cards.append({
            "title_label": card_title,
            "title_key": title,
            "desc_label": card_desc,
            "desc_key": desc
        })

        return card, layout_card

    def sync_theme_buttons(self, current_theme: str):
        self.btnDark.blockSignals(True)
        self.btnLight.blockSignals(True)
        self.btnSystem.blockSignals(True)

        if current_theme == "dark":
            self.btnDark.setChecked(True)
        elif current_theme == "light":
            self.btnLight.setChecked(True)
        else:
            self.btnSystem.setChecked(True)

        self.btnDark.blockSignals(False)
        self.btnLight.blockSignals(False)
        self.btnSystem.blockSignals(False)

    def sync_decimal_separator_buttons(self, separator: str):
        self.btnComma.blockSignals(True)
        self.btnPoint.blockSignals(True)
        self.btnComma.setChecked(separator != "point")
        self.btnPoint.setChecked(separator == "point")
        self.btnComma.blockSignals(False)
        self.btnPoint.blockSignals(False)

    def sync_currency_selection(self, currency: str):
        indice = self.combo_currency.findData(currency)
        if indice < 0:
            indice = self.combo_currency.findData("BRL")
        self.combo_currency.blockSignals(True)
        self.combo_currency.setCurrentIndex(indice)
        self.combo_currency.blockSignals(False)

    #Função que emite o sinal do combo_language para a main
    def _language_combo_changed(self, text: str):
        lang_code = self.lang_map.get(text, "pt_BR")
        self.language_changed.emit(lang_code)

    def _currency_combo_changed(self, index: int):
        currency = self.combo_currency.itemData(index)
        if currency:
            self.currency_changed.emit(str(currency))

    #Função para fazer a mudança dos textos de acordo com o idioma escolhido
    def retranslate(self, lang_code: str):
        texts = languages.get(lang_code, languages["pt_BR"])

        self.label_title.setText(texts["settings_title"])

        for item in self.translatable_cards:
            title_text = texts.get(item["title_key"], "")
            desc_text = texts.get(item["desc_key"], "")

            item["title_label"].setText(title_text)
            item["desc_label"].setText(desc_text)

        self.btnDark.setText(texts["btn_dark"])
        self.btnLight.setText(texts["btn_light"])
        self.btnSystem.setText(texts["btn_system"])

        self.combo_language.blockSignals(True)
        if lang_code == "pt_BR":
            self.combo_language.setCurrentIndex(0)
        else:
            self.combo_language.setCurrentIndex(1)
        
        self.combo_language.setItemText(0, texts["language_ptbr"])
        self.combo_language.setItemText(1, texts["language_en"])
        self.combo_language.blockSignals(False)

        self.btnComma.setText(texts["btn_comma"])
        self.btnPoint.setText(texts["btn_point"])
        self.btnBack.setText(texts["btn_back"])
