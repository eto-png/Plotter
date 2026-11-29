import pandas as pd
import re

from model.database.banco import BancoOperacoes
from model.services.profile_classifier import BusinessProfileClassifier


def _para_sql(valor):
    if valor is None or pd.isna(valor):
        return None
    if hasattr(valor, "item"):
        return valor.item()
    return valor


class GenericDatabaseRepository:
    def __init__(self, nome_dashboard):
        self.nome_dashboard = nome_dashboard
        self.banco = BancoOperacoes(nome_dashboard)

    def inserir_extremidades(self, df: pd.DataFrame, mapa: dict):

        self.banco.conectar()
        try:
            self.banco.inicializar_tabelas()

            for coluna, tabela in mapa.items():
                if tabela is None or coluna not in df.columns:
                    continue
                for valor in df[coluna].unique():
                    linha = _para_sql(valor)
                    if linha is None:
                        continue
                    nome = str(linha).strip()
                    if not nome:
                        continue

                    match tabela:
                        case "produto":
                            if self.banco.pegar_produto(nome):
                                continue
                            padrao_valor_unitario = r"(?i)\b(valor|val|vlr|vl|vr|pre[çc]o)[\s_\-\.]*(unit[aá]rio|unit|unt|un)\b"
                            padrao_valor_venda = r"(?i)\b(preco_venda|valor_venda|valor_de_venda|vl_preco)\b"
                            padrao_valor_custo = r"(?i)\b((valor|val|vlr|vl|vr|pre[çc]o)[\s_\-\.]*)?(custo|cst)\b"
                            padrao_obs_ds = r"(?i)\b(descri[çc][aã]o|desc|observa[çc][aã]o|obs)\b"
                            valor_unitario = None
                            valor_custo = None
                            ds_obs = None

                            for col in df.columns:
                                valor_coluna = _para_sql(df.loc[df[coluna] == valor, col].values[0])
                                if re.search(padrao_valor_unitario, col) or re.search(padrao_valor_venda, col):
                                    valor_unitario = valor_coluna
                                elif re.search(padrao_valor_custo, col):
                                    valor_custo = valor_coluna
                                elif re.search(padrao_obs_ds, col):
                                    ds_obs = valor_coluna

                            self.banco.inserir_produto(
                                nome,
                                str(ds_obs) if ds_obs is not None else "",
                                valor_unitario,
                                valor_custo,
                            )

                        case "categoria":
                            if not self.banco.pegar_categoria(nome):
                                self.banco.inserir_categoria(nome)

                        case "localidade":
                            if not self.banco.pegar_localidade(nome):
                                self.banco.inserir_localidade(nome)

                        case "vendedor":
                            if not self.banco.pegar_vendedor(nome):
                                self.banco.inserir_vendedor(nome)

                        case "forma_pagamento":
                            if not self.banco.pegar_forma_pagamento(nome):
                                self.banco.inserir_forma_pagamento(nome)
        finally:
            self.banco.desconectar()

    def inserir_vendas(self, df: pd.DataFrame, mapa: dict, salvar_schema: bool = True):
        
        self.banco.conectar()

        col_produto = None
        col_localidade = None
        col_vendedor = None
        col_forma_pagamento = None
        col_categorias = []
        col_atributos = []
        categorias_ligadas: set[tuple[int, int]] = set()

        for coluna, tabela in mapa.items():
            match tabela:
                case "produto":
                    if col_produto is None and coluna in df.columns:
                        col_produto = coluna
                case "localidade":
                    if col_localidade is None and coluna in df.columns:
                        col_localidade = coluna
                case "vendedor":
                    if col_vendedor is None and coluna in df.columns:
                        col_vendedor = coluna
                case "forma_pagamento":
                    if col_forma_pagamento is None and coluna in df.columns:
                        col_forma_pagamento = coluna
                case "categoria":
                    if coluna in df.columns:
                        col_categorias.append(coluna)
                case "atributo":
                    if coluna in df.columns:
                        col_atributos.append(coluna)

        #venda
        col_dt_venda = None
        col_nr_parcelas = None
        col_vl_total = None
        col_vl_desconto = None
        col_ds_observacao = None
        col_nm_cliente = None

        #lista_produtos
        col_qt_produto = None
        col_vl_unitario = None
        col_desconto_unitario = None

        for coluna in df.columns:
            nome_coluna = str(coluna).lower()
            #venda
            if nome_coluna in [
                "data", "dt_venda", "data_venda", "data_da_venda", "datahora",
                "data_hora", "data_pedido", "dt_pedido", "dt",
            ]:
                col_dt_venda = coluna ; continue
            if nome_coluna in ["parcelas", "nr_parcelas", "numero_parcelas"]:
                col_nr_parcelas = coluna ; continue 
            if nome_coluna in [
                "total", "vl_total", "valor_total", "valor_total_venda",
                "valor_de_venda", "vl_venda",
            ]:
                col_vl_total = coluna ; continue
            if nome_coluna in ["desconto", "vl_desconto", "valor_desconto"]:
                col_vl_desconto = coluna ; continue
            if nome_coluna in ["observacao", "ds_observacao", "descricao_observacao", "obs"]:
                col_ds_observacao = coluna ; continue
            if nome_coluna in ["cliente", "nm_cliente", "nome_cliente", "empresa"]:
                col_nm_cliente = coluna ; continue

            #lista_produtos
            if nome_coluna in [
                "quantidade", "qt_produto", "quantidade_produto", "qtd",
                "qtde", "qtd_produto", "quant",
            ]:
                col_qt_produto = coluna ; continue
            if nome_coluna in [
                "valor_unitario", "vl_unitario", "valor_unitario_produto",
                "preco_unitario", "preco", "preco_venda", "valor_venda",
                "valor_de_venda", "valor", "vl_preco",
            ]:
                col_vl_unitario = coluna ; continue
            if nome_coluna in [
                "desconto_unitario", "pc_desconto_unitario",
                "percentual_desconto_unitario",
            ]:
                col_desconto_unitario = coluna ; continue

        # Em planilhas de vendas, o valor da venda também é o preço unitário
        # quando cada linha representa uma única unidade/pedido.
        if col_vl_unitario is None and col_vl_total is not None:
            col_vl_unitario = col_vl_total

        try:
            for index, row in df.iterrows():
                nm_produto = _para_sql(row.get(col_produto, None)) if col_produto else None
                if nm_produto is None or not str(nm_produto).strip():
                    print(f"Produto não encontrado na linha {index + 1}. Pulando...")
                    continue

                nm_produto = str(nm_produto).strip()
                produto_info = self.banco.pegar_produto(nm_produto)
                if not produto_info:
                    continue
                cd_produto = produto_info["cd_produto"]

                val_loc = _para_sql(row.get(col_localidade, None)) if col_localidade else None
                cd_localidade = None
                if val_loc is not None:
                    localidade = self.banco.pegar_localidade(str(val_loc).strip())
                    if localidade:
                        cd_localidade = localidade["cd_localidade"]
                    elif isinstance(val_loc, (int, float)) and float(val_loc).is_integer():
                        cd_localidade = int(val_loc)

                nm_vendedor = _para_sql(row.get(col_vendedor, None)) if col_vendedor else None
                cd_vendedor = None
                if nm_vendedor is not None:
                    vend_info = self.banco.pegar_vendedor(str(nm_vendedor).strip())
                    if vend_info:
                        cd_vendedor = vend_info["cd_vendedor"]

                val_fp = _para_sql(row.get(col_forma_pagamento, None)) if col_forma_pagamento else None
                cd_forma_pagamento = None
                if val_fp is not None:
                    if (
                        isinstance(val_fp, (int, float))
                        and not isinstance(val_fp, bool)
                        and float(val_fp).is_integer()
                    ):
                        cd_forma_pagamento = int(val_fp)
                    else:
                        forma_pagamento = self.banco.pegar_forma_pagamento(str(val_fp).strip())
                        if forma_pagamento:
                            cd_forma_pagamento = forma_pagamento["cd_forma_pagamento"]

                dt_raw = _para_sql(row.get(col_dt_venda, None)) if col_dt_venda else None
                if dt_raw is not None:
                    dt_venda = dt_raw.strftime('%Y-%m-%d') if hasattr(dt_raw, "strftime") else str(dt_raw)[:10]
                else:
                    dt_venda = None

                nr_parcelas = _para_sql(row.get(col_nr_parcelas, None)) if col_nr_parcelas else None
                vl_total = _para_sql(row.get(col_vl_total, None)) if col_vl_total else None
                vl_desconto = _para_sql(row.get(col_vl_desconto, None)) if col_vl_desconto else None
                ds_observacao = _para_sql(row.get(col_ds_observacao, None)) if col_ds_observacao else None
                nm_cliente = _para_sql(row.get(col_nm_cliente, None)) if col_nm_cliente else None

                qt_produto = _para_sql(row.get(col_qt_produto, None)) if col_qt_produto else None
                if qt_produto is None:
                    qt_produto = 1
                vl_unitario = _para_sql(row.get(col_vl_unitario, None)) if col_vl_unitario else None
                if vl_unitario is None:
                    vl_unitario = produto_info.get("vl_preco")
                if (
                    (vl_total is None or vl_total == 0)
                    and isinstance(vl_unitario, (int, float))
                    and isinstance(qt_produto, (int, float))
                ):
                    vl_total = vl_unitario * qt_produto
                pc_desconto_unitario = _para_sql(
                    row.get(col_desconto_unitario, None)
                ) if col_desconto_unitario else None

                cd_venda = self.banco.inserir_venda(
                    cd_localidade,
                    cd_vendedor,
                    cd_forma_pagamento,
                    dt_venda,
                    nr_parcelas,
                    vl_total,
                    vl_desconto,
                    ds_observacao,
                    nm_cliente,
                )
                if cd_venda is None:
                    continue

                item_inserido = self.banco.inserir_lista_produtos(
                    cd_venda,
                    cd_produto,
                    qt_produto,
                    vl_unitario,
                    pc_desconto_unitario,
                )

                if item_inserido is not None:
                    for col_atributo in col_atributos:
                        valor_atributo = _para_sql(row.get(col_atributo, None))
                        if valor_atributo is None:
                            continue
                        valor_texto = str(valor_atributo).strip()
                        if valor_texto:
                            self.banco.inserir_atributo_item_venda(
                                cd_venda,
                                cd_produto,
                                str(col_atributo),
                                valor_texto,
                            )

                categorias_produto = set()
                for col_categoria in col_categorias:
                    nm_categoria = _para_sql(row.get(col_categoria, None))
                    if nm_categoria is None:
                        continue
                    cat_info = self.banco.pegar_categoria(str(nm_categoria).strip())
                    if cat_info:
                        categorias_produto.add(cat_info["cd_categoria"])
                for cd_categoria in categorias_produto:
                    categoria_produto = (cd_categoria, cd_produto)
                    if categoria_produto not in categorias_ligadas:
                        insercao = self.banco.inserir_lista_categoria(
                            cd_categoria,
                            cd_produto,
                        )
                        if insercao is not None:
                            categorias_ligadas.add(categoria_produto)
        finally:
            self.banco.desconectar()
        if salvar_schema:
            self.classificar_e_salvar_schema(df, mapa)

    def classificar_e_salvar_schema(
        self,
        df: pd.DataFrame,
        mapa: dict,
        classifier: BusinessProfileClassifier | None = None,
        nome_exibicao: str | None = None,
        arquivo_original: str | None = None,
        normalizacoes: dict | None = None,
    ) -> str:
        """Classifica o perfil do negócio e salva o _schema.json completo."""
        classificador = classifier or BusinessProfileClassifier()
        perfil, origem_classificacao = classificador.classificar_planilha_com_origem(df, mapa=mapa)
        classificador.salvar_perfil_schema(
            nome_dashboard=self.nome_dashboard,
            perfil=perfil,
            mapa=mapa,
            nome_exibicao=nome_exibicao,
            arquivo_original=arquivo_original,
            origem_classificacao=origem_classificacao,
            normalizacoes=normalizacoes,
        )
        return perfil
        
