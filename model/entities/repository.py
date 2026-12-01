import math
import pandas as pd
import re

from model.database.banco import BancoOperacoes
from model.services.profile_classifier import BusinessProfileClassifier
from model.services.sanitizer import GenericDataSanitizer


def _para_sql(valor):
    if valor is None or pd.isna(valor):
        return None
    if hasattr(valor, "item"):
        return valor.item()
    return valor


def _para_numero(valor) -> float | None:
    """Converte com segurança números nativos, numpy ou strings monetárias para float."""
    val = _para_sql(valor)
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        return num if math.isfinite(num) else None
    texto = str(val).strip()
    if not texto:
        return None
    try:
        num = float(GenericDataSanitizer._parse_numero_flexivel(texto))
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def _para_data_iso(valor) -> str | None:
    """Normaliza Timestamp, date ou string (BR/ISO) para 'YYYY-MM-DD'."""
    val = _para_sql(valor)
    if val is None:
        return None
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    texto = str(val).strip()
    if not texto:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", texto):
        return texto[:10]
    dayfirst = bool(re.match(r"^\d{2}[/-]\d{2}[/-]\d{2,4}", texto))
    dt = pd.to_datetime(texto, dayfirst=dayfirst, errors="coerce")
    if pd.isna(dt):
        return None
    return dt.strftime("%Y-%m-%d")


_PADRAO_VL_UNITARIO = re.compile(
    r"^(?:valor|val|vlr|vl|vr|preco)[\s_\-.]*(?:unitario|unit|unt|un)$|"
    r"^(?:vl_preco|preco_venda|preco_de_venda|preco|valor_unitario_produto)$",
    re.IGNORECASE,
)
_PADRAO_VL_TOTAL = re.compile(
    r"^(?:total|vl_total|valor_total|valor_total_venda|total_venda|total_da_venda|"
    r"valor_venda|valor_de_venda|valor_da_venda|vl_venda|subtotal|faturamento|receita|"
    r"(?:valor|preco)_(?:do_|da_)?(?:veiculo|carro|imovel|bem|item|material|servico|"
    r"negociado|final|liquido|bruto|pedido))$",
    re.IGNORECASE,
)
_PADRAO_VL_GENERICO = re.compile(
    r"^(?:valor|vlr|price|amount|value)$",
    re.IGNORECASE,
)
_PADRAO_VL_CUSTO = re.compile(
    r"^(?:(?:valor|val|vlr|vl|vr|preco)[\s_\-.]*(?:de_)?)?(?:custo|cst)(?:_.*)?$",
    re.IGNORECASE,
)
_PADRAO_DS_PRODUTO = re.compile(
    r"^(?:descricao|desc|ds_produto|descricao_produto)$",
    re.IGNORECASE,
)


def _identificar_colunas_transacao(df: pd.DataFrame) -> dict[str, str | None]:
    """Identifica colunas de data, quantidades, preços, totais, cliente e observações."""
    cols = {
        "dt_venda": None,
        "nr_parcelas": None,
        "vl_total": None,
        "vl_desconto": None,
        "ds_observacao": None,
        "ds_produto": None,
        "nm_cliente": None,
        "qt_produto": None,
        "vl_unitario": None,
        "vl_custo": None,
        "pc_desconto_unitario": None,
    }
    col_vl_generico = None

    for coluna in df.columns:
        nome_coluna = str(coluna).strip().lower()

        if cols["dt_venda"] is None and nome_coluna in {
            "data", "dt_venda", "data_venda", "data_da_venda", "datahora",
            "data_hora", "data_pedido", "dt_pedido", "dt",
            "data_negociacao", "data_compra", "data_emissao", "data_transacao",
        }:
            cols["dt_venda"] = coluna
            continue
        if cols["nr_parcelas"] is None and nome_coluna in {
            "parcelas", "nr_parcelas", "numero_parcelas", "qtd_parcelas", "qtde_parcelas",
        }:
            cols["nr_parcelas"] = coluna
            continue
        if cols["pc_desconto_unitario"] is None and nome_coluna in {
            "desconto_percentual", "percentual_desconto", "percent_desconto",
            "desconto_percent", "discount_percent", "discount_percentage",
            "desconto_pct", "pc_desconto", "pc_desconto_unitario",
            "desconto_unitario", "percentual_desconto_unitario",
        }:
            cols["pc_desconto_unitario"] = coluna
            continue
        if cols["vl_desconto"] is None and nome_coluna in {
            "desconto", "vl_desconto", "valor_desconto", "valor_do_desconto", "desconto_total",
        }:
            cols["vl_desconto"] = coluna
            continue
        if cols["ds_observacao"] is None and nome_coluna in {
            "observacao", "observacoes", "ds_observacao", "descricao_observacao", "obs",
        }:
            cols["ds_observacao"] = coluna
            continue
        if cols["ds_produto"] is None and _PADRAO_DS_PRODUTO.fullmatch(nome_coluna):
            cols["ds_produto"] = coluna
            continue
        if cols["nm_cliente"] is None and nome_coluna in {
            "cliente", "nm_cliente", "nome_cliente", "nome_do_cliente", "empresa", "comprador",
        }:
            cols["nm_cliente"] = coluna
            continue
        if cols["qt_produto"] is None and nome_coluna in {
            "quantidade", "qt_produto", "quantidade_produto", "qtd",
            "qtde", "qtd_produto", "quant", "unidades", "volume",
        }:
            cols["qt_produto"] = coluna
            continue
        if cols["vl_custo"] is None and _PADRAO_VL_CUSTO.fullmatch(nome_coluna):
            cols["vl_custo"] = coluna
            continue
        if cols["vl_unitario"] is None and _PADRAO_VL_UNITARIO.fullmatch(nome_coluna):
            cols["vl_unitario"] = coluna
            continue
        if cols["vl_total"] is None and _PADRAO_VL_TOTAL.fullmatch(nome_coluna):
            cols["vl_total"] = coluna
            continue
        if col_vl_generico is None and _PADRAO_VL_GENERICO.fullmatch(nome_coluna):
            col_vl_generico = coluna

    if col_vl_generico is not None:
        if cols["vl_unitario"] is None and cols["vl_total"] is None:
            cols["vl_unitario"] = col_vl_generico
        elif cols["vl_unitario"] is None:
            cols["vl_unitario"] = col_vl_generico
        elif cols["vl_total"] is None:
            cols["vl_total"] = col_vl_generico

    return cols


class GenericDatabaseRepository:
    def __init__(self, nome_dashboard):
        self.nome_dashboard = nome_dashboard
        self.banco = BancoOperacoes(nome_dashboard)

    def inserir_extremidades(self, df: pd.DataFrame, mapa: dict):
        cols_transacao = _identificar_colunas_transacao(df)
        col_vl_unitario = cols_transacao["vl_unitario"]
        col_vl_total = cols_transacao["vl_total"]
        col_qt_produto = cols_transacao["qt_produto"]
        col_vl_custo = cols_transacao["vl_custo"]
        col_ds_produto = cols_transacao["ds_produto"] or cols_transacao["ds_observacao"]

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
                            primeira_linha = df.loc[df[coluna] == valor].iloc[0]

                            valor_unitario = (
                                _para_numero(primeira_linha[col_vl_unitario])
                                if col_vl_unitario
                                else None
                            )
                            if valor_unitario is None and col_vl_total:
                                valor_total = _para_numero(primeira_linha[col_vl_total])
                                qtd = (
                                    _para_numero(primeira_linha[col_qt_produto])
                                    if col_qt_produto
                                    else None
                                )
                                if valor_total is not None:
                                    if qtd is not None and qtd > 0:
                                        valor_unitario = valor_total / qtd
                                    else:
                                        valor_unitario = valor_total

                            valor_custo = (
                                _para_numero(primeira_linha[col_vl_custo])
                                if col_vl_custo
                                else None
                            )
                            ds_obs = (
                                _para_sql(primeira_linha[col_ds_produto])
                                if col_ds_produto
                                else None
                            )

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

        cols_transacao = _identificar_colunas_transacao(df)
        col_dt_venda = cols_transacao["dt_venda"]
        col_nr_parcelas = cols_transacao["nr_parcelas"]
        col_vl_total = cols_transacao["vl_total"]
        col_vl_desconto = cols_transacao["vl_desconto"]
        col_ds_observacao = cols_transacao["ds_observacao"]
        col_nm_cliente = cols_transacao["nm_cliente"]
        col_qt_produto = cols_transacao["qt_produto"]
        col_vl_unitario = cols_transacao["vl_unitario"]
        col_desconto_unitario = cols_transacao["pc_desconto_unitario"]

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

                dt_venda = _para_data_iso(row.get(col_dt_venda, None)) if col_dt_venda else None

                nr_parcelas = _para_numero(row.get(col_nr_parcelas, None)) if col_nr_parcelas else None
                if nr_parcelas is not None:
                    nr_parcelas = int(round(nr_parcelas))
                vl_total = _para_numero(row.get(col_vl_total, None)) if col_vl_total else None
                vl_desconto = _para_numero(row.get(col_vl_desconto, None)) if col_vl_desconto else None
                ds_observacao = _para_sql(row.get(col_ds_observacao, None)) if col_ds_observacao else None
                nm_cliente = _para_sql(row.get(col_nm_cliente, None)) if col_nm_cliente else None

                qt_produto = _para_numero(row.get(col_qt_produto, None)) if col_qt_produto else None
                if qt_produto is None:
                    qt_produto = 1

                vl_unitario = _para_numero(row.get(col_vl_unitario, None)) if col_vl_unitario else None
                if vl_unitario is None and vl_total is not None:
                    vl_unitario = (vl_total / qt_produto) if qt_produto > 0 else vl_total
                if vl_unitario is None:
                    vl_unitario = _para_numero(produto_info.get("vl_preco"))
                pc_desconto_unitario = _para_numero(
                    row.get(col_desconto_unitario, None)
                ) if col_desconto_unitario else None
                if (
                    (vl_total is None or vl_total == 0)
                    and isinstance(vl_unitario, (int, float))
                    and isinstance(qt_produto, (int, float))
                ):
                    vl_total_bruto = vl_unitario * qt_produto
                    taxa_desconto = 0.0
                    if pc_desconto_unitario is not None and 0 <= pc_desconto_unitario <= 100:
                        taxa_desconto = (
                            pc_desconto_unitario / 100
                            if pc_desconto_unitario > 1
                            else pc_desconto_unitario
                        )
                    vl_total = vl_total_bruto * (1 - taxa_desconto)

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
        
