import json
import re
from typing import Callable

from config.paths import DASHBOARD_MODELS_DIR
from controller.dashboard_controller import DashboardController
from model.database.banco import BancoOperacoes
from model.services.query_builder import QueryBuilder
from model.services.utilities import formatar_coluna_mes, formatar_moeda, formatar_numero
from view.components.charts import BarrasH, BarrasV, CardFiltro, CardKPI, LinhaDoTempo, Pizza


class DashboardBuilder:
    """
    Lê o template declarativo em `static/dashboard_models/<perfil>.json`,
    inspeciona o banco SQLite para resolver tabelas/colunas opcionais e fallbacks,
    instancia filtros, gráficos e QueryBuilders e os registra no DashboardController.
    """

    FALLBACK_PERFIL = "alto_giro"

    _PADRAO_RECEITA_BRUTA = re.compile(
        r"COALESCE\(NULLIF\(lp\.vl_unitario,\s*0\),\s*p\.vl_preco,\s*0\)"
        r"\s*\*\s*lp\.qt_produto",
        re.IGNORECASE,
    )
    _PADRAO_LUCRO_BRUTO = re.compile(
        r"\(\s*(COALESCE\(NULLIF\(lp\.vl_unitario,\s*0\),\s*p\.vl_preco,\s*0\))"
        r"\s*-\s*COALESCE\(p\.vl_custo,\s*0\)\s*\)\s*\*\s*lp\.qt_produto",
        re.IGNORECASE,
    )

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
        self.template = self._aplicar_receita_liquida(
            self._carregar_template(self.perfil_id)
        )

    @classmethod
    def _expressao_receita_liquida(cls) -> str:
        receita_bruta = "COALESCE(NULLIF(lp.vl_unitario, 0), p.vl_preco, 0) * lp.qt_produto"
        taxa_item = (
            "CASE "
            "WHEN lp.pc_desconto_unitario BETWEEN 0 AND 1 THEN lp.pc_desconto_unitario "
            "WHEN lp.pc_desconto_unitario > 1 AND lp.pc_desconto_unitario <= 100 "
            "THEN lp.pc_desconto_unitario / 100.0 ELSE 0 END"
        )
        return (
            "(CASE "
            f"WHEN lp.pc_desconto_unitario IS NOT NULL THEN "
            f"{receita_bruta} * (1 - ({taxa_item})) - COALESCE(v.vl_desconto, 0) "
            f"WHEN v.vl_desconto BETWEEN 0 AND 1 THEN {receita_bruta} * (1 - v.vl_desconto) "
            f"ELSE {receita_bruta} - COALESCE(v.vl_desconto, 0) END)"
        )

    @classmethod
    def _aplicar_receita_liquida(cls, valor):
        """Atualiza métricas de receita dos templates para considerar descontos."""
        marcador = "__PLOTTER_RECEITA_LIQUIDA__"
        if isinstance(valor, dict):
            return {chave: cls._aplicar_receita_liquida(item) for chave, item in valor.items()}
        if isinstance(valor, list):
            return [cls._aplicar_receita_liquida(item) for item in valor]
        if not isinstance(valor, str):
            return valor

        consulta = cls._PADRAO_LUCRO_BRUTO.sub(
            lambda match: f"({marcador} - COALESCE(p.vl_custo, 0) * lp.qt_produto)",
            valor,
        )
        consulta = cls._PADRAO_RECEITA_BRUTA.sub(marcador, consulta)
        return consulta.replace(marcador, cls._expressao_receita_liquida())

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
        """Ativa widgets disponíveis e preenche gráficos ausentes com outra dimensão."""
        widgets_ativos: list[dict] = []
        definicoes = self.template.get("widgets", [])
        alternativas = {item.get("fallback_para"): item for item in definicoes if item.get("fallback_para")}
        dimensoes_usadas: set[str] = set()
        for principal in (item for item in definicoes if not item.get("fallback_para")):
            requisito = principal.get("requer_tabela")
            if requisito is None or disponibilidade.get(requisito, False):
                widgets_ativos.append(principal)
                if requisito:
                    dimensoes_usadas.add(requisito)
                continue
            alternativa = alternativas.get(principal["id"])
            requisito_alternativa = alternativa.get("requer_tabela") if alternativa else None
            if alternativa and (
                requisito_alternativa is None
                or disponibilidade.get(requisito_alternativa, False)
            ):
                widgets_ativos.append(alternativa)
                dimensoes_usadas.add(alternativa.get("requer_tabela"))
                continue
            substituto = self._criar_grafico_dinamico(principal, disponibilidade, dimensoes_usadas)
            if substituto is not None:
                widgets_ativos.append(substituto)
                dimensoes_usadas.add(substituto["requer_tabela"])
        return widgets_ativos

    _DIMENSOES_GRAFICO = (
        ("forma_pagamento", "Forma de pagamento", "COALESCE(NULLIF(fp.nm_forma_pagamento, ''), 'Sem informação')", "LEFT JOIN forma_pagamento fp ON fp.cd_forma_pagamento = v.cd_forma_pagamento"),
        ("vendedor", "Vendedor", "COALESCE(NULLIF(vend.nm_vendedor, ''), 'Sem informação')", "LEFT JOIN vendedor vend ON vend.cd_vendedor = v.cd_vendedor"),
        ("localidade", "Localidade", "COALESCE(NULLIF(loc.nm_localidade, ''), 'Sem informação')", "LEFT JOIN localidade loc ON loc.cd_localidade = v.cd_localidade"),
        ("cliente", "Cliente", "COALESCE(NULLIF(v.nm_cliente, ''), 'Sem informação')", ""),
        ("produto", "Produto", "p.nm_produto", ""),
        ("categoria", "Categoria", "c.nm_categoria", "JOIN lista_categoria lc ON lc.cd_produto = p.cd_produto JOIN categoria c ON c.cd_categoria = lc.cd_categoria"),
    )

    def _criar_grafico_dinamico(self, widget_def: dict, disponibilidade: dict[str, bool], dimensoes_usadas: set[str]) -> dict | None:
        if widget_def.get("tipo") not in {"Pizza", "GraficoPizza", "BarrasH", "BarrasV"}:
            return None
        query = widget_def.get("query", {}).get("query_base", "")
        select = query.partition(" FROM ")[0]
        if not select.upper().startswith("SELECT "):
            return None
        campos = self._separar_expressoes_select(select[7:])
        if len(campos) < 2:
            return None
        metrica = campos[1]
        for chave, titulo, expressao, join in self._DIMENSOES_GRAFICO:
            if chave == widget_def.get("requer_tabela") or chave in dimensoes_usadas or not disponibilidade.get(chave, False):
                continue
            sql = (f"SELECT {expressao} AS dimensao, {metrica} FROM venda v "
                   "JOIN lista_produtos lp ON lp.cd_venda = v.cd_venda "
                   "JOIN produto p ON p.cd_produto = lp.cd_produto ")
            if join:
                sql += join + " "
            sql = self._definir_alias_total(sql)
            copia = dict(widget_def)
            titulo_base = str(widget_def.get("titulo", "Vendas")).partition(" por ")[0].strip()
            limite = widget_def.get("query", {}).get("limit")
            tem_top_dez = bool(re.search(r"\btop\s*10\b", titulo_base, re.IGNORECASE))
            if widget_def.get("tipo") == "BarrasH" and (
                tem_top_dez or (limite is not None and int(limite) >= 10)
            ):
                limite = 5
                titulo_base = re.sub(r"\btop\s*10\b", "Top 5", titulo_base, flags=re.IGNORECASE)
            copia["titulo"] = f"{titulo_base} por {titulo.lower()}"
            copia["requer_tabela"] = chave
            copia["query"] = dict(
                widget_def["query"],
                query_base=sql,
                group_by="dimensao",
                order_by="total DESC",
                limit=limite,
            )
            return copia
        return None

    @staticmethod
    def _separar_expressoes_select(texto: str) -> list[str]:
        partes: list[str] = []
        inicio = profundidade = 0
        aspas = None
        for indice, caractere in enumerate(texto):
            if aspas:
                if caractere == aspas:
                    aspas = None
            elif caractere in "'\"":
                aspas = caractere
            elif caractere == "(":
                profundidade += 1
            elif caractere == ")":
                profundidade -= 1
            elif caractere == "," and profundidade == 0:
                partes.append(texto[inicio:indice].strip())
                inicio = indice + 1
        partes.append(texto[inicio:].strip())
        return partes

    @classmethod
    def _definir_alias_total(cls, sql: str) -> str:
        inicio = len("SELECT ")
        fim = sql.index(" FROM ")
        campos = cls._separar_expressoes_select(sql[inicio:fim])
        metrica = campos[1]
        if " AS " in metrica.upper():
            trecho, _, alias = metrica.rpartition(" AS ")
            if alias.strip().strip('"`[]').lower() == "total":
                return sql
            metrica = trecho
        campos[1] = f"{metrica} AS total"
        return "SELECT " + ", ".join(campos) + sql[fim:]

    @staticmethod
    def _resolver_formatador(nome_formatador: str | None) -> Callable | None:
        if nome_formatador == "moeda":
            return formatar_moeda
        if nome_formatador == "inteiro":
            return lambda v: formatar_numero(int(round(float(v or 0))))
        if nome_formatador == "percentual":
            return lambda v: f"{formatar_numero(v, casas_decimais=1, agrupar_milhar=False)}%"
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
