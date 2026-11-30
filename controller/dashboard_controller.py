import math
from typing import Callable

from model.database.banco import BancoOperacoes
from model.services.query_builder import EstadoFiltros, QueryBuilder
from model.services.utilities import formatar_coluna_mes, formatar_iso_para_mes
from view.components.charts import CardFiltro, CardKPI


class DashboardController:
    """
    Controlador responsável por gerenciar filtros cascateados e atualizar
    todos os widgets registrados a partir de seus respectivos QueryBuilders.
    """

    MESES_PADRAO_EXIBIDOS = 12

    _QUERIES_FILTRO_PADRAO = {
        "mes": {
            "query_base": (
                "SELECT strftime('%Y-%m', v.dt_venda) AS ym "
                "FROM venda v "
                "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                "JOIN produto p ON lp.cd_produto = p.cd_produto"
            ),
            "group_by": "ym",
            "order_by": "ym ASC",
        },
        "categoria": {
            "query_base": (
                "SELECT DISTINCT c.nm_categoria "
                "FROM venda v "
                "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                "JOIN produto p ON lp.cd_produto = p.cd_produto "
                "JOIN lista_categoria lc ON p.cd_produto = lc.cd_produto "
                "JOIN categoria c ON lc.cd_categoria = c.cd_categoria"
            ),
            "group_by": "",
            "order_by": "c.nm_categoria ASC",
        },
        "produto": {
            "query_base": (
                "SELECT DISTINCT p.nm_produto "
                "FROM venda v "
                "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                "JOIN produto p ON lp.cd_produto = p.cd_produto"
            ),
            "group_by": "",
            "order_by": "p.nm_produto ASC",
        },
        "forma_pagamento": {
            "query_base": (
                "SELECT DISTINCT fp.nm_forma_pagamento "
                "FROM venda v "
                "JOIN forma_pagamento fp ON v.cd_forma_pagamento = fp.cd_forma_pagamento "
                "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                "JOIN produto p ON lp.cd_produto = p.cd_produto "
                "LEFT JOIN vendedor vend ON v.cd_vendedor = vend.cd_vendedor "
                "LEFT JOIN localidade loc ON v.cd_localidade = loc.cd_localidade"
            ),
            "group_by": "",
            "order_by": "fp.nm_forma_pagamento ASC",
        },
        "vendedor": {
            "query_base": (
                "SELECT DISTINCT vend.nm_vendedor "
                "FROM venda v "
                "JOIN vendedor vend ON v.cd_vendedor = vend.cd_vendedor "
                "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                "JOIN produto p ON lp.cd_produto = p.cd_produto"
            ),
            "group_by": "",
            "order_by": "vend.nm_vendedor ASC",
        },
        "localidade": {
            "query_base": (
                "SELECT DISTINCT loc.nm_localidade "
                "FROM venda v "
                "JOIN localidade loc ON v.cd_localidade = loc.cd_localidade "
                "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                "JOIN produto p ON lp.cd_produto = p.cd_produto"
            ),
            "group_by": "",
            "order_by": "loc.nm_localidade ASC",
        },
        "cliente": {
            "query_base": (
                "SELECT DISTINCT v.nm_cliente "
                "FROM venda v "
                "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                "JOIN produto p ON lp.cd_produto = p.cd_produto "
                "WHERE v.nm_cliente IS NOT NULL AND TRIM(v.nm_cliente) != ''"
            ),
            "group_by": "",
            "order_by": "v.nm_cliente ASC",
        },
    }

    def __init__(self, banco: BancoOperacoes):
        self.banco = banco
        self._filtros: dict[str, tuple[CardFiltro, QueryBuilder]] = {}
        self._graficos: list[tuple[object, QueryBuilder, Callable | None]] = []
        self._filtro_valor_venda: dict[str, str | float] | None = None

    def _criar_qb_filtro_padrao(self, chave: str) -> QueryBuilder:
        if chave.startswith("atributo:"):
            nome_atributo = chave.partition(":")[2]
            if not nome_atributo:
                raise ValueError("Chave de filtro de atributo inválida.")
            return QueryBuilder(
                query_base=(
                    "SELECT DISTINCT av.vl_atributo "
                    "FROM venda v "
                    "JOIN lista_produtos lp ON v.cd_venda = lp.cd_venda "
                    "JOIN produto p ON lp.cd_produto = p.cd_produto "
                    "JOIN atributo_item_venda av "
                    "ON av.cd_venda = v.cd_venda AND av.cd_produto = p.cd_produto "
                    "WHERE av.nm_atributo = ?"
                ),
                order_by="av.vl_atributo ASC",
                base_params=[nome_atributo],
            )

        cfg = self._QUERIES_FILTRO_PADRAO.get(chave)
        if not cfg:
            raise ValueError(f"Chave de filtro não suportada: '{chave}'")
        return QueryBuilder(
            query_base=cfg["query_base"],
            group_by=cfg["group_by"],
            order_by=cfg["order_by"],
        )

    def registrar_filtro(
        self,
        card_filtro: CardFiltro,
        qb_opcoes: QueryBuilder | None = None,
    ) -> None:
        chave = card_filtro.chave_filtro
        qb = qb_opcoes or self._criar_qb_filtro_padrao(chave)
        self._filtros[chave] = (card_filtro, qb)
        card_filtro.conectar_acao_filtro(self.atualizar_por_filtros)

    def registrar_grafico(
        self,
        widget,
        qb: QueryBuilder,
        formatador: Callable | None = None,
    ) -> None:
        self._graficos.append((widget, qb, formatador))

    def _obter_estado_filtros(self) -> EstadoFiltros:
        estado: EstadoFiltros = {
            chave: card_filtro.obter_selecionados()
            for chave, (card_filtro, _) in self._filtros.items()
        }
        estado["valor_venda"] = self._filtro_valor_venda
        return estado

    def definir_filtro_valor_venda(self, filtro: dict[str, str | float] | None) -> None:
        if filtro is None:
            self._filtro_valor_venda = None
            return

        operador = filtro.get("operator")
        valor = filtro.get("value")
        if (
            operador not in {"<", "<=", ">", ">="}
            or isinstance(valor, bool)
            or not isinstance(valor, (int, float))
            or not math.isfinite(valor)
        ):
            raise ValueError("Filtro de valor de venda inválido.")
        self._filtro_valor_venda = {"operator": operador, "value": float(valor)}

    def _extrair_opcoes_filtro(self, chave: str, linhas: list | None) -> list[str]:
        if linhas is None:
            raise RuntimeError(
                f"Não foi possível consultar as opções do filtro '{chave}'."
            )

        opcoes = []
        for row in linhas:
            valor = row[0] if isinstance(row, (tuple, list)) else row
            if valor is None:
                continue
            if chave == "mes":
                opcoes.append(formatar_iso_para_mes(str(valor)))
            else:
                opcoes.append(str(valor))
        return opcoes

    def carregar_dashboard(self) -> None:
        """Popula todos os filtros com opções iniciais e renderiza todos os widgets."""
        self.banco.conectar()
        try:
            for chave, (card_filtro, qb) in self._filtros.items():
                qb.limpar_filtros()
                sql, params = qb.construir()
                linhas = self.banco.executar_select(sql, params)
                opcoes = self._extrair_opcoes_filtro(chave, linhas)
                if chave == "mes" and len(opcoes) > self.MESES_PADRAO_EXIBIDOS:
                    # As opções vêm em ordem cronológica crescente; mantém todos
                    # os meses no filtro, mas inicia com os 12 mais recentes marcados.
                    card_filtro.popular_filtro(
                        opcoes,
                        manter_selecao=opcoes[-self.MESES_PADRAO_EXIBIDOS :],
                    )
                else:
                    card_filtro.popular_filtro(opcoes)

            estado_atual = self._obter_estado_filtros()
            self._atualizar_graficos(estado_atual)
        finally:
            self.banco.desconectar()

    def atualizar_por_filtros(self, _selecao_disparadora=None) -> None:
        """Executa o cascateamento entre filtros e atualiza os gráficos sincronizados."""
        estado_atual = self._obter_estado_filtros()

        self.banco.conectar()
        try:
            for chave, (card_filtro, qb) in self._filtros.items():
                sql_f, params_f = qb.aplicar_filtros_dashboard(
                    estado_atual, ignorar=chave, modo_opcoes=True
                ).construir()
                linhas_f = self.banco.executar_select(sql_f, params_f)
                opcoes = self._extrair_opcoes_filtro(chave, linhas_f)
                selecao = estado_atual.get(chave)
                if selecao is not None and not isinstance(selecao, list):
                    raise ValueError(f"Estado inválido para o filtro '{chave}'.")
                card_filtro.popular_filtro(opcoes, manter_selecao=selecao)

            self._atualizar_graficos(estado_atual)
        finally:
            self.banco.desconectar()

    def _atualizar_graficos(self, estado_atual: EstadoFiltros) -> None:
        for widget, qb, formatador in self._graficos:
            sql, params = qb.aplicar_filtros_dashboard(estado_atual).construir()
            resultado = self.banco.executar_select(sql, params)

            if isinstance(widget, CardKPI):
                valor = resultado[0][0] if resultado and resultado[0] else 0
                texto = formatador(valor) if formatador else str(valor if valor is not None else 0)
                widget.set_texto_kpi(texto)
            else:
                # Bancos antigos ou planilhas sem preço/quantidade podem
                # retornar NULL no valor agregado. Os componentes de desenho
                # precisam de um número para calcular eixos, barras e fatias.
                resultado = [
                    tuple(0 if indice == 1 and valor is None else valor
                          for indice, valor in enumerate(linha))
                    if isinstance(linha, (tuple, list)) and len(linha) > 1
                    else linha
                    for linha in (resultado or [])
                ]
                if formatador is formatar_coluna_mes:
                    resultado = formatar_coluna_mes(resultado)
                widget.atulizar_dados(resultado)
