import math

from model.services.utilities import converter_meses_para_iso

EstadoFiltros = dict[str, list[str] | dict[str, str | float] | None]


class QueryBuilder:
    """
    Serviço responsável por montar consultas SQL dinâmicas e seus parâmetros
    de forma segura, sem depender diretamente da camada de conexão com o banco.
    """

    MESES_PARA_NUM = {
        "jan": "01", "fev": "02", "mar": "03", "abr": "04",
        "mai": "05", "jun": "06", "jul": "07", "ago": "08",
        "set": "09", "out": "10", "nov": "11", "dez": "12"
    }

    def __init__(
        self,
        query_base: str,
        group_by: str = "",
        order_by: str = "",
        limit: int | None = None,
        base_params: list | tuple = (),
    ):
        self.query_base = query_base.strip()
        self.group_by = (group_by or "").strip()
        self.order_by = (order_by or "").strip()
        self.limit = limit
        self._base_params = tuple(base_params)
        self._condicoes: list[str] = []
        self._parametros: list = list(self._base_params)

    @classmethod
    def converter_meses_para_iso(cls, meses_exibicao: list[str]) -> list[str]:
        """Converte ['jan/2026', 'mar/2026'] para ['2026-01', '2026-03']."""
        datas_iso = []
        for item in meses_exibicao:
            partes = item.strip().lower().split("/")
            if len(partes) == 2 and partes[0] in cls.MESES_PARA_NUM:
                mes_num = cls.MESES_PARA_NUM[partes[0]]
                ano = partes[1]
                datas_iso.append(f"{ano}-{mes_num}")
        return datas_iso

    def limpar_filtros(self) -> "QueryBuilder":
        """Reseta todas as condições WHERE e parâmetros acumulados."""
        self._condicoes.clear()
        self._parametros = list(self._base_params)
        return self

    def adicionar_filtro_in(
        self,
        expressao_coluna: str,
        valores: list,
        ignorar_vazio: bool = False
    ) -> "QueryBuilder":
        if not valores:
            if not ignorar_vazio:
                self._condicoes.append("1 = 0")
            return self

        placeholders = ", ".join(["?"] * len(valores))
        self._condicoes.append(f"{expressao_coluna} IN ({placeholders})")
        self._parametros.extend(valores)
        return self

    def adicionar_filtro_categoria(
        self,
        categorias: list[str],
        ignorar_vazio: bool = False
    ) -> "QueryBuilder":
        if not categorias:
            if not ignorar_vazio:
                self._condicoes.append("1 = 0")
            return self

        placeholders = ", ".join(["?"] * len(categorias))
        condicao_exists = f"""EXISTS (
            SELECT 1
            FROM lista_categoria lc
            JOIN categoria c ON lc.cd_categoria = c.cd_categoria
            WHERE lc.cd_produto = p.cd_produto
              AND c.nm_categoria IN ({placeholders})
        )"""
        self._condicoes.append(condicao_exists)
        self._parametros.extend(categorias)
        return self

    def adicionar_filtro_forma_pagamento(
        self,
        formas: list[str],
        ignorar_vazio: bool = False,
    ) -> "QueryBuilder":
        if not formas:
            if not ignorar_vazio:
                self._condicoes.append("1 = 0")
            return self

        placeholders = ", ".join(["?"] * len(formas))
        self._condicoes.append(f"""EXISTS (
            SELECT 1
            FROM forma_pagamento fp_filtro
            WHERE fp_filtro.cd_forma_pagamento = v.cd_forma_pagamento
              AND fp_filtro.nm_forma_pagamento IN ({placeholders})
        )""")
        self._parametros.extend(formas)
        return self

    def adicionar_filtro_vendedor(
        self,
        vendedores: list[str],
        ignorar_vazio: bool = False,
    ) -> "QueryBuilder":
        if not vendedores:
            if not ignorar_vazio:
                self._condicoes.append("1 = 0")
            return self

        placeholders = ", ".join(["?"] * len(vendedores))
        self._condicoes.append(f"""EXISTS (
            SELECT 1
            FROM vendedor vend_filtro
            WHERE vend_filtro.cd_vendedor = v.cd_vendedor
              AND vend_filtro.nm_vendedor IN ({placeholders})
        )""")
        self._parametros.extend(vendedores)
        return self

    def adicionar_filtro_localidade(
        self,
        localidades: list[str],
        ignorar_vazio: bool = False,
    ) -> "QueryBuilder":
        if not localidades:
            if not ignorar_vazio:
                self._condicoes.append("1 = 0")
            return self

        placeholders = ", ".join(["?"] * len(localidades))
        self._condicoes.append(f"""EXISTS (
            SELECT 1
            FROM localidade loc_filtro
            WHERE loc_filtro.cd_localidade = v.cd_localidade
              AND loc_filtro.nm_localidade IN ({placeholders})
        )""")
        self._parametros.extend(localidades)
        return self

    def adicionar_filtro_cliente(
        self,
        clientes: list[str],
        ignorar_vazio: bool = False,
    ) -> "QueryBuilder":
        """Filtra vendas pelo nome do cliente armazenado em venda.nm_cliente."""
        return self.adicionar_filtro_in(
            "v.nm_cliente",
            clientes,
            ignorar_vazio=ignorar_vazio,
        )

    def adicionar_filtro_atributo_item(
        self,
        nome_atributo: str,
        valores: list[str],
        ignorar_vazio: bool = False,
    ) -> "QueryBuilder":
        if not valores:
            if not ignorar_vazio:
                self._condicoes.append("1 = 0")
            return self

        placeholders = ", ".join(["?"] * len(valores))
        self._condicoes.append(f"""EXISTS (
            SELECT 1
            FROM atributo_item_venda av_filtro
            WHERE av_filtro.cd_venda = v.cd_venda
              AND av_filtro.cd_produto = p.cd_produto
              AND av_filtro.nm_atributo = ?
              AND av_filtro.vl_atributo IN ({placeholders})
        )""")
        self._parametros.append(nome_atributo)
        self._parametros.extend(valores)
        return self

    def adicionar_filtro_customizado(self, condicao_sql: str, params: list = None) -> "QueryBuilder":
        """Adiciona uma condição SQL arbitrária e seus respectivos parâmetros."""
        if condicao_sql and condicao_sql.strip():
            self._condicoes.append(condicao_sql.strip())
            if params:
                self._parametros.extend(params)
        return self

    @staticmethod
    def _obter_lista_filtro(estado_filtros: EstadoFiltros, chave: str) -> list[str] | None:
        valores = estado_filtros.get(chave)
        if valores is None:
            return None
        if not isinstance(valores, list) or not all(isinstance(valor, str) for valor in valores):
            raise ValueError(f"Filtro '{chave}' inválido.")
        return valores

    def aplicar_filtros_dashboard(
        self,
        estado_filtros: EstadoFiltros,
        ignorar: str = "",
        modo_opcoes: bool = False
    ) -> "QueryBuilder":
        """
        - modo_opcoes=False (padrão, para gráficos): lista vazia [] injeta '1 = 0' e zera o gráfico.
        - modo_opcoes=True (para dropdowns): lista vazia [] é ignorada para não apagar as opções dos outros filtros.
        """
        self.limpar_filtros()

        meses = self._obter_lista_filtro(estado_filtros, "mes")
        if ignorar != "mes" and meses is not None:
            datas_iso = converter_meses_para_iso(meses)
            self.adicionar_filtro_in(
                "strftime('%Y-%m', v.dt_venda)",
                datas_iso,
                ignorar_vazio=modo_opcoes
            )

        produtos = self._obter_lista_filtro(estado_filtros, "produto")
        if ignorar != "produto" and produtos is not None:
            self.adicionar_filtro_in(
                "p.nm_produto",
                produtos,
                ignorar_vazio=modo_opcoes
            )

        categorias = self._obter_lista_filtro(estado_filtros, "categoria")
        if ignorar != "categoria" and categorias is not None:
            self.adicionar_filtro_categoria(
                categorias,
                ignorar_vazio=modo_opcoes
            )

        formas_pagamento = self._obter_lista_filtro(estado_filtros, "forma_pagamento")
        if ignorar != "forma_pagamento" and formas_pagamento is not None:
            self.adicionar_filtro_forma_pagamento(
                formas_pagamento,
                ignorar_vazio=modo_opcoes
            )

        vendedores = self._obter_lista_filtro(estado_filtros, "vendedor")
        if ignorar != "vendedor" and vendedores is not None:
            self.adicionar_filtro_vendedor(
                vendedores,
                ignorar_vazio=modo_opcoes
            )

        localidades = self._obter_lista_filtro(estado_filtros, "localidade")
        if ignorar != "localidade" and localidades is not None:
            self.adicionar_filtro_localidade(
                localidades,
                ignorar_vazio=modo_opcoes
            )

        clientes = self._obter_lista_filtro(estado_filtros, "cliente")
        if ignorar != "cliente" and clientes is not None:
            self.adicionar_filtro_cliente(
                clientes,
                ignorar_vazio=modo_opcoes
            )

        for chave in estado_filtros:
            if not chave.startswith("atributo:") or chave == ignorar:
                continue
            valores_atributo = self._obter_lista_filtro(estado_filtros, chave)
            if valores_atributo is None:
                continue
            nome_atributo = chave.partition(":")[2]
            if not nome_atributo:
                raise ValueError("Chave de filtro de atributo inválida.")
            self.adicionar_filtro_atributo_item(
                nome_atributo,
                valores_atributo,
                ignorar_vazio=modo_opcoes,
            )

        filtro_valor = estado_filtros.get("valor_venda")
        if ignorar != "valor_venda" and filtro_valor is not None:
            if not isinstance(filtro_valor, dict):
                raise ValueError("Filtro de valor de venda inválido.")

            operador = filtro_valor.get("operator")
            valor = filtro_valor.get("value")
            if (
                operador not in {"<", "<=", ">", ">="}
                or isinstance(valor, bool)
                or not isinstance(valor, (int, float))
                or not math.isfinite(valor)
            ):
                raise ValueError("Filtro de valor de venda inválido.")
            self.adicionar_filtro_customizado(f"v.vl_total {operador} ?", [valor])

        return self

    def construir(self) -> tuple[str, list]:
        """Retorna (query_sql_final, lista_de_parametros) pronta para o cursor.execute()."""
        partes = [self.query_base]

        if self._condicoes:
            conector = "AND " if "WHERE" in self.query_base.upper() else "WHERE "
            partes.append(conector + "\n  AND ".join(self._condicoes))

        if self.group_by:
            partes.append(f"GROUP BY {self.group_by}")

        if self.order_by:
            partes.append(f"ORDER BY {self.order_by}")

        if self.limit is not None:
            partes.append(f"LIMIT {int(self.limit)}")

        return "\n".join(partes), list(self._parametros)