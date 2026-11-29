import re
import unicodedata
from datetime import date, datetime
import pandas as pd
from pathlib import Path
from openpyxl import load_workbook


_PADRAO_COLUNA_IDENTIFICADORA = re.compile(
    r"(?:^|_)(?:id|codigo|cod|sku|ean|isbn|serial|serie|"
    r"numero_de_serie|placa|chassi|vin|cpf|cnpj|rg|telefone|celular|"
    r"phone|mobile|email|e_mail)(?:_|$)",
    re.IGNORECASE,
)


class GenericDataSanitizer:
    """
    Higieniza e extrai dados de qualquer planilha por inferência dinâmica de tipos,
    independente do setor ou colunas da empresa.
    """

    @staticmethod
    def extract_from_file(file_path: Path) -> pd.DataFrame:
        """
        Extrai os dados de uma planilha (CSV ou Excel) e os carrega em um DataFrame.
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {path}")

        ext = path.suffix.lower()
        if ext == ".csv":
            try:
                return pd.read_csv(path, encoding="utf-8")
            except UnicodeDecodeError:
                return pd.read_csv(path, encoding="latin-1")
        elif ext in [".xlsx", ".xls"]:
            if ext == ".xls":
                return pd.read_excel(path)
            workbook = load_workbook(path, data_only=False, read_only=True)
            sheet = workbook[workbook.sheetnames[0]]
            linhas = [list(row) for row in sheet.iter_rows(values_only=True)]
            workbook.close()
            bruto = pd.DataFrame(linhas).dropna(how="all").reset_index(drop=True)
            if bruto.empty:
                return bruto

            candidatos_cabecalho = {
                "produto", "product", "item", "vendedor", "seller", "categoria",
                "category", "data_venda", "date", "quantidade", "quantity",
                "preco", "valor_total", "forma_pagamento", "payment_method",
            }
            for indice, linha in bruto.head(30).iterrows():
                nomes = {
                    GenericDataSanitizer._clean_column_name(str(valor))
                    for valor in linha.dropna()
                }
                if len(nomes & candidatos_cabecalho) >= 2:
                    bruto = bruto.iloc[indice + 1 :].copy()
                    bruto.columns = [
                        str(valor).strip() if pd.notna(valor) else f"coluna_{pos + 1}"
                        for pos, valor in enumerate(linha.tolist())
                    ]
                    return bruto.dropna(how="all").reset_index(drop=True)

            bruto.columns = [f"coluna_{pos + 1}" for pos in range(bruto.shape[1])]
            bruto = GenericDataSanitizer._inferir_colunas_sem_cabecalho(bruto)
            bruto.attrs["sem_cabecalho"] = True
            return bruto
        else:
            raise ValueError(f"Formato de arquivo não suportado: {ext}. Use .csv ou .xlsx")

    @staticmethod
    def sanitize(df: pd.DataFrame) -> pd.DataFrame:
        """
        Executa o pipeline completo de limpeza no DataFrame.
        """
        clean_df = df.copy()

        # 1. Normalização e desduplicação de cabeçalhos
        raw_cleaned_cols = [
            GenericDataSanitizer._clean_column_name(col) for col in clean_df.columns
        ]
        clean_df.columns = GenericDataSanitizer._make_columns_unique(raw_cleaned_cols)

        # 2. Sanitização de conteúdo coluna por coluna
        for col in clean_df.columns:
            if _PADRAO_COLUNA_IDENTIFICADORA.search(str(col)):
                clean_df[col] = clean_df[col].map(
                    lambda value: value.strip()
                    if isinstance(value, str)
                    else value
                )
                continue
            clean_df[col] = GenericDataSanitizer._sanitize_series(clean_df[col])

        quantidade = next((c for c in clean_df if c in {"quantidade", "qtd", "qtde"}), None)
        custo_total = next((c for c in clean_df if c in {"custo_total", "valor_custo_total"}), None)
        if quantidade and custo_total and "custo" not in clean_df:
            qtd = pd.to_numeric(clean_df[quantidade], errors="coerce").replace(0, pd.NA)
            custo = pd.to_numeric(clean_df[custo_total], errors="coerce")
            clean_df["custo"] = (custo / qtd).astype("float64")

        if quantidade:
            preco = next((c for c in clean_df if c in {"valor_unitario", "preco_unitario", "preco"}), None)
            desconto = next((c for c in clean_df if c in {"desconto", "valor_desconto"}), None)
            total = next((c for c in clean_df if c in {"valor_total", "total_venda"}), None)
            if preco:
                venda_calculada = (
                    pd.to_numeric(clean_df[quantidade], errors="coerce").fillna(1)
                    * pd.to_numeric(clean_df[preco], errors="coerce")
                    - (pd.to_numeric(clean_df[desconto], errors="coerce").fillna(0) if desconto else 0)
                ).round(2)
                if total:
                    clean_df[total] = pd.to_numeric(clean_df[total], errors="coerce").fillna(venda_calculada)
                else:
                    clean_df["valor_total"] = venda_calculada
                if custo_total:
                    clean_df["lucro_liquido"] = (
                        pd.to_numeric(clean_df["valor_total"], errors="coerce")
                        - pd.to_numeric(clean_df[custo_total], errors="coerce")
                    ).round(2)

        return clean_df

    @staticmethod
    def _inferir_colunas_sem_cabecalho(df: pd.DataFrame) -> pd.DataFrame:
        """Infere papéis de colunas sem cabeçalho usando tipos e padrões dos valores."""
        resultado = df.copy()
        nomes: dict[str, str] = {}
        usado: set[str] = set()
        dias = {"segunda-feira", "terca-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sabado", "domingo"}

        for coluna in resultado.columns:
            valores = resultado[coluna].dropna()
            amostra = valores.astype(str).str.strip()
            normalizada = amostra.str.lower().str.normalize("NFKD").str.encode("ascii", errors="ignore").str.decode("ascii")
            if not len(valores):
                continue
            if amostra.str.startswith("=").mean() > .7:
                papel = "valor_total" if "valor_total" not in nomes.values() else "lucro_liquido"
                resultado[coluna] = pd.NA
            elif normalizada.str.fullmatch(r"[a-z]{2,5}-\d{3,}").mean() > .7:
                papel = "id_venda"
            elif pd.api.types.is_datetime64_any_dtype(valores) or any(
                isinstance(v, (date, datetime, pd.Timestamp)) for v in valores
            ):
                papel = "data_venda"
            elif normalizada.isin(dias).mean() > .7:
                papel = "dia_da_semana"
            elif pd.api.types.is_numeric_dtype(valores):
                nums = pd.to_numeric(valores, errors="coerce").dropna()
                formato = "valor_unitario"
                if nums.empty:
                    continue
                if nums.between(1, 20).mean() > .8 and nums.nunique() <= 10:
                    formato = "quantidade"
                elif any(isinstance(v, str) and v.startswith("=") for v in valores):
                    formato = "valor_calculado"
                elif formato in usado:
                    formato = "desconto" if "desconto" not in usado else "custo_total"
                papel = formato
            else:
                texto = " ".join(normalizada.tolist())
                if re.search(r"pix|cartao|boleto|dinheiro|credito|debito", texto):
                    papel = "forma_pagamento"
                elif re.search(r"app mobile|e-commerce|marketplace|televendas|loja fisica", texto):
                    papel = "canal_venda"
                elif (
                    normalizada.str.split().str.len().mean() >= 3
                    or normalizada.str.contains(r"\d").mean() > .35
                ):
                    papel = "produto"
                elif normalizada.str.fullmatch(r"[a-z]+(?:-[a-z]+)?").mean() > .8 and normalizada.nunique() <= 7:
                    papel = "dia_da_semana"
                elif (
                    normalizada.nunique() <= max(15, len(normalizada) * .4)
                    and normalizada.str.fullmatch(r"[a-z]+\s+[a-z]+(?:\s+[a-z]+)?").mean() > .8
                    and normalizada.str.split().str.len().mean() <= 2.2
                    and "vendedor" not in usado
                ):
                    papel = "vendedor"
                elif normalizada.nunique() <= max(15, len(normalizada) * .4):
                    papel = "categoria"
                else:
                    papel = "produto"
            nomes[coluna] = papel
            usado.add(papel)

        # Fórmulas ausentes no cache do Excel ainda descrevem suas próprias dependências.
        for coluna in resultado.columns:
            if resultado[coluna].astype(str).str.startswith("=").any():
                indice = int(coluna.split("_")[-1]) - 1
                if indice < len(resultado.columns):
                    nomes[coluna] = "valor_total" if "valor_total" not in nomes.values() else "lucro_liquido"
                resultado[coluna] = pd.NA

        # Resolve preço, desconto e custo na amostra quando o arquivo usa fórmulas sem cache.
        numericas = [c for c in resultado if pd.api.types.is_numeric_dtype(resultado[c])]
        moeda = [c for c in numericas if resultado[c].notna().any() and resultado[c].nunique() > 10]
        for coluna in moeda:
            if coluna not in nomes:
                nomes[coluna] = "desconto" if "desconto" not in nomes.values() else "custo_total"
        return resultado.rename(columns=nomes)

    @staticmethod
    def _make_columns_unique(columns: list) -> list:
        """
        Garante que não existam colunas com nomes duplicados no DataFrame.
        Exemplo: ['comissao', 'comissao'] -> ['comissao', 'comissao_2']
        """
        seen = {}
        unique_cols = []
        for col in columns:
            if col in seen:
                seen[col] += 1
                unique_cols.append(f"{col}_{seen[col]}")
            else:
                seen[col] = 1
                unique_cols.append(col)
        return unique_cols

    @staticmethod
    def _clean_column_name(col_name: str) -> str:
        """
        Converte cabeçalhos para snake_case limpo.
        Exemplo: 'Preço Venda (R$)' -> 'preco_venda'
        """
        col = str(col_name).strip().lower()

        # Remove qualificadores/unidades entre parênteses
        col = re.sub(r'\s*\([^)]*\)', '', col)

        col = "".join(
            character
            for character in unicodedata.normalize("NFKD", col)
            if not unicodedata.combining(character)
        )

        # Substitui caracteres não alfanuméricos por underline
        col = re.sub(r'[^a-z0-9]', '_', col)

        # Remove underlines duplicados e das pontas
        return re.sub(r'_+', '_', col).strip('_')

    @staticmethod
    def _parse_numero_flexivel(valor: str) -> str:
        """Converte separadores numéricos comuns em PT-BR e inglês para ponto decimal."""
        texto = re.sub(r"(?i)R\$\s*|%", "", valor).strip().replace(" ", "")
        tem_ponto = "." in texto
        tem_virgula = "," in texto

        if tem_ponto and tem_virgula:
            if texto.rfind(",") > texto.rfind("."):
                return texto.replace(".", "").replace(",", ".")
            return texto.replace(",", "")

        if tem_virgula:
            if re.fullmatch(r"-?\d{1,3}(?:,\d{3})+", texto):
                return texto.replace(",", "")
            return texto.replace(",", ".")

        if tem_ponto and re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", texto):
            return texto.replace(".", "")

        return texto

    @staticmethod
    def _sanitize_series(s: pd.Series) -> pd.Series:
        """
        Inspeciona a amostra dos dados de uma coluna e aplica a conversão adequada.
        """
        if s.dropna().empty:
            return s

        sample = s.dropna().astype(str).str.strip()

        # A. Detecção de Moedas ou Percentuais (ex: 'R$ 1.200,50' ou '2,5%')
        is_currency_or_percent = sample.str.contains(r'R\$\s*[\d\.,]+|%').mean() > 0.3
        if is_currency_or_percent:
            cleaned_str = s.map(
                lambda value: GenericDataSanitizer._parse_numero_flexivel(str(value))
                if pd.notna(value)
                else value
            )
            return pd.to_numeric(cleaned_str, errors='coerce')

        # B. Detecção de Números Flutuantes em PT-BR sem prefixo R$ (ex: '120,50')
        is_br_float = sample.str.match(r'^-?\d+(\.\d+)*,\d+$').mean() > 0.5
        if is_br_float:
            cleaned_str = s.map(
                lambda value: GenericDataSanitizer._parse_numero_flexivel(str(value))
                if pd.notna(value)
                else value
            )
            return pd.to_numeric(cleaned_str, errors='coerce')

        # C. Detecção de Datas (Ex: '2023-10-01' ou '01/10/2023')
        is_br_date = sample.str.match(r'^\d{2}/\d{2}/\d{4}').mean() > 0.5
        if is_br_date:
            return pd.to_datetime(s, dayfirst=True, errors='coerce')

        is_iso_date = sample.str.match(r'^\d{4}-\d{2}-\d{2}').mean() > 0.5
        if is_iso_date:
            return pd.to_datetime(s, errors='coerce')

        return s
