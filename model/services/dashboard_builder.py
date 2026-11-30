import json
from typing import Callable

from config.paths import DASHBOARD_MODELS_DIR
from controller.dashboard_controller import DashboardController
from model.database.banco import BancoOperacoes
from model.services.query_builder import QueryBuilder
from model.services.utilities import formatar_coluna_mes, formatar_moeda_brl
from view.components.charts import BarrasH, BarrasV, CardFiltro, CardKPI, LinhaDoTempo, Pizza


class DashboardBuilder:
    """
    Lê o template declarativo em `static/dashboard_models/<perfil>.json`,
    inspeciona o banco SQLite para resolver tabelas/colunas opcionais e fallbacks,
    instancia filtros, gráficos e QueryBuilders e os registra no DashboardController.
    """

    FALLBACK_PERFIL = "alto_giro"

    _MAPA_WIDGETS = {
        "CardKPI": CardKPI,
        "LinhaDoTempo": LinhaDoTempo,
        "BarrasH": BarrasH,
        "BarrasV": BarrasV,
        "Pizza": Pizza,
        "GraficoPizza": Pizza,
    }

    _QUERIES_DISPONIBILIDADE = {
        "mes": "SELECT COUNT(*) FROM venda WHERE dt_venda IS NOT NULL AND TRIM(CAST(dt_venda AS TEXT)) != ''",
        "vendedor": "SELECT COUNT(*) FROM vendedor",
        "localidade": "SELECT COUNT(*) FROM localidade",
        "categoria": "SELECT COUNT(*) FROM categoria",
        "forma_pagamento": "SELECT COUNT(*) FROM forma_pagamento",
        "produto": "SELECT COUNT(*) FROM produto",
        "cliente": "SELECT COUNT(*) FROM venda WHERE nm_cliente IS NOT NULL AND TRIM(nm_cliente) != ''",
        "atributo_item_venda": "SELECT COUNT(*) FROM atributo_item_venda",
        "produto.vl_custo": "SELECT COUNT(*) FROM produto WHERE vl_custo IS NOT NULL AND vl_custo > 0",
        "venda.vl_desconto": "SELECT COUNT(*) FROM venda WHERE vl_desconto IS NOT NULL AND vl_desconto > 0",
    }

    _FILTROS_IA_DISPONIVEIS = (
        {"chave": "mes", "titulo": "Período", "requer_tabela": "mes"},
        {"chave": "categoria", "titulo": "Categoria", "requer_tabela": "categoria"},
        {"chave": "produto", "titulo": "Produto", "requer_tabela": "produto"},
        {"chave": "forma_pagamento", "titulo": "Forma de Pagamento", "requer_tabela": "forma_pagamento"},
        {"chave": "vendedor", "titulo": "Vendedor", "requer_tabela": "vendedor"},
        {"chave": "localidade", "titulo": "Localidade", "requer_tabela": "localidade"},
        {"chave": "cliente", "titulo": "Cliente", "requer_tabela": "cliente"},
    )

    def __init__(self, perfil_id: str, banco: BancoOperacoes):
        self.perfil_id = perfil_id or self.FALLBACK_PERFIL
        self.banco = banco
        self.template = self._carregar_template(self.perfil_id)

    def _carregar_template(self, perfil_id: str) -> dict:
        caminho = DASHBOARD_MODELS_DIR / f"{perfil_id}.json"
        if not caminho.exists():
            print(
                f"[DashboardBuilder] Template '{perfil_id}.json' não encontrado. "
                f"Usando fallback '{self.FALLBACK_PERFIL}'."
            )
            self.perfil_id = self.FALLBACK_PERFIL
            caminho = DASHBOARD_MODELS_DIR / f"{self.FALLBACK_PERFIL}.json"

        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)

    def _inspecionar_banco(self) -> dict[str, bool]:
        """Verifica quais tabelas/colunas opcionais possuem dados reais no .db."""
        disponibilidade: dict[str, bool] = {}
        self.banco.conectar()
        try:
            for chave, sql in self._QUERIES_DISPONIBILIDADE.items():
                try:
                    linhas = self.banco.executar_select(sql)
                    contagem = int(linhas[0][0]) if linhas and linhas[0] else 0
                    disponibilidade[chave] = contagem > 0
                except Exception:
                    disponibilidade[chave] = False
        finally:
            self.banco.desconectar()

        return disponibilidade

    def _resolver_widgets(self, disponibilidade: dict[str, bool]) -> list[dict]:
        """Ativa widgets principais disponíveis e substitui os indisponíveis por fallbacks."""
        widgets_ativos: list[dict] = []
        widgets_substituidos: set[str] = set()

        for widget_def in self.template.get("widgets", []):
            fallback_para = widget_def.get("fallback_para")
            requer = widget_def.get("requer_tabela")
            requisito_ok = requer is None or disponibilidade.get(requer, False)

            if fallback_para is None:
                if requisito_ok:
                    widgets_ativos.append(widget_def)
                else:
                    widgets_substituidos.add(widget_def["id"])
            elif fallback_para in widgets_substituidos:
                if requisito_ok:
                    widgets_ativos.append(widget_def)

        return widgets_ativos

    @staticmethod
    def _resolver_formatador(nome_formatador: str | None) -> Callable | None:
        if nome_formatador == "moeda":
            return formatar_moeda_brl
        if nome_formatador == "inteiro":
            return lambda v: f"{int(round(float(v or 0))):,}".replace(",", ".")
        if nome_formatador == "percentual":
            return lambda v: f"{float(v or 0):.1f}%".replace(".", ",")
        if nome_formatador == "ano_mes":
            return formatar_coluna_mes
        return None

    def _instanciar_e_registrar_filtro(
        self,
        controller: DashboardController,
        parent_view,
        titulo: str,
        chave: str,
        visivel: bool,
        filtros_visiveis: list[CardFiltro],
        filtros_ocultos: list[CardFiltro],
        chaves_registradas: set[str],
    ) -> None:
        if chave in chaves_registradas:
            return
        card_filtro = CardFiltro(
            parent=parent_view,
            titulo=titulo,
            chave_filtro=chave,
            oculto=not visivel,
        )
        controller.registrar_filtro(card_filtro)
        chaves_registradas.add(chave)
        if visivel:
            filtros_visiveis.append(card_filtro)
        else:
            # Mantém filtros acessíveis à IA sem exibi-los no layout do dashboard.
            card_filtro.hide()
            filtros_ocultos.append(card_filtro)

    def _registrar_atributos_item(
        self,
        controller: DashboardController,
        parent_view,
        visivel: bool,
        filtros_visiveis: list[CardFiltro],
        filtros_ocultos: list[CardFiltro],
        chaves_registradas: set[str],
    ) -> None:
        self.banco.conectar()
        try:
            atributos = self.banco.executar_select(
                """
                SELECT nm_atributo
                FROM atributo_item_venda
                GROUP BY nm_atributo
                HAVING COUNT(DISTINCT vl_atributo) BETWEEN 2 AND 150
                ORDER BY nm_atributo
                """
            ) or []
        finally:
            self.banco.desconectar()

        for (nome_atributo,) in atributos:
            chave = f"atributo:{nome_atributo}"
            titulo = str(nome_atributo).replace("_", " ").strip().title()
            self._instanciar_e_registrar_filtro(
                controller=controller,
                parent_view=parent_view,
                titulo=titulo,
                chave=chave,
                visivel=visivel,
                filtros_visiveis=filtros_visiveis,
                filtros_ocultos=filtros_ocultos,
                chaves_registradas=chaves_registradas,
            )

    def construir(self, controller: DashboardController, parent_view=None) -> dict:
        """Constrói filtros e widgets em memória, registra no controller e retorna o grid."""
        disponibilidade = self._inspecionar_banco()

        filtros_instanciados: list[CardFiltro] = []
        filtros_ocultos: list[CardFiltro] = []
        chaves_registradas: set[str] = set()
        atributos_registrados = False

        for filtro_def in self.template.get("filtros", []):
            requer = filtro_def.get("requer_tabela")
            if requer is not None and not disponibilidade.get(requer, False):
                continue

            visivel = filtro_def.get("visivel", True)
            if filtro_def.get("dinamico") == "atributos_item":
                atributos_registrados = True
                self._registrar_atributos_item(
                    controller=controller,
                    parent_view=parent_view,
                    visivel=visivel,
                    filtros_visiveis=filtros_instanciados,
                    filtros_ocultos=filtros_ocultos,
                    chaves_registradas=chaves_registradas,
                )
                continue

            self._instanciar_e_registrar_filtro(
                controller=controller,
                parent_view=parent_view,
                titulo=filtro_def["titulo"],
                chave=filtro_def["chave"],
                visivel=visivel,
                filtros_visiveis=filtros_instanciados,
                filtros_ocultos=filtros_ocultos,
                chaves_registradas=chaves_registradas,
            )

        # Registra como ocultas as demais dimensões com dados no .db para que o chat de IA
        # consiga filtrar por qualquer entidade da planilha sem alterar o layout visível.
        for filtro_ia in self._FILTROS_IA_DISPONIVEIS:
            chave = filtro_ia["chave"]
            if chave in chaves_registradas:
                continue
            requer = filtro_ia["requer_tabela"]
            if not disponibilidade.get(requer, False):
                continue
            self._instanciar_e_registrar_filtro(
                controller=controller,
                parent_view=parent_view,
                titulo=filtro_ia["titulo"],
                chave=chave,
                visivel=False,
                filtros_visiveis=filtros_instanciados,
                filtros_ocultos=filtros_ocultos,
                chaves_registradas=chaves_registradas,
            )

        if not atributos_registrados and disponibilidade.get("atributo_item_venda", False):
            self._registrar_atributos_item(
                controller=controller,
                parent_view=parent_view,
                visivel=False,
                filtros_visiveis=filtros_instanciados,
                filtros_ocultos=filtros_ocultos,
                chaves_registradas=chaves_registradas,
            )

        widgets_ativos = self._resolver_widgets(disponibilidade)
        itens_grid: list[dict] = []

        for widget_def in widgets_ativos:
            tipo = widget_def["tipo"]
            classe_widget = self._MAPA_WIDGETS.get(tipo)
            if classe_widget is None:
                raise ValueError(f"Tipo de widget desconhecido: '{tipo}'")

            widget = classe_widget(
                parent=parent_view,
                titulo=widget_def.get("titulo", ""),
                formatador=widget_def.get("formatador"),
            )

            q_def = widget_def["query"]
            qb = QueryBuilder(
                query_base=q_def["query_base"],
                group_by=q_def.get("group_by") or "",
                order_by=q_def.get("order_by") or "",
                limit=q_def.get("limit"),
            )

            fn_formatador = self._resolver_formatador(widget_def.get("formatador"))
            controller.registrar_grafico(widget, qb, formatador=fn_formatador)

            grid = widget_def["grid"]
            itens_grid.append(
                {
                    "widget": widget,
                    "row": grid["row"],
                    "col": grid["col"],
                    "rowspan": grid.get("rowspan", 1),
                    "colspan": grid.get("colspan", 1),
                }
            )

        return {
            "perfil": self.perfil_id,
            "filtros": filtros_instanciados,
            "filtros_ocultos": filtros_ocultos,
            "itens_grid": itens_grid,
        }
