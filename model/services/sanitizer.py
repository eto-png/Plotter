import re
import unicodedata
import pandas as pd
from pathlib import Path


_PADRAO_COLUNA_IDENTIFICADORA = re.compile(
    r"(?:^|_)(?:id|codigo|cod|sku|ean|isbn|serial|serie|"
    r"numero_de_serie|placa|chassi|vin|cpf|cnpj|rg|telefone|celular|"
    r"phone|mobile|email|e_mail|cep)(?:_|$)",
    re.IGNORECASE,
)

_PADRAO_COLUNA_NUMERICA = re.compile(
    r"(?:^|_)(?:valor|val|vlr|vl|vr|preco|total|subtotal|custo|cst|"
    r"desconto|comissao|frete|faturamento|receita|quantidade|qtd|qtde|"
    r"parcelas|taxa|imposto)(?:_|$)",
    re.IGNORECASE,
)

_PADRAO_VALOR_NUMERICO_FLEXIVEL = re.compile(
    r"^\s*(?:(?:R\$|RS|BRL|USD|US\$|\$|€)\s*)?"
    r"-?(?:\d+(?:[\s.]\d{3})*,\d+|\d+(?:,\d{3})+\.\d+|\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)"
    r"\s*%?\s*$",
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
            for enc in ("utf-8", "latin-1"):
                try:
                    df = pd.read_csv(path, encoding=enc)
                    if len(df.columns) == 1 and ";" in str(df.columns[0]):
                        df = pd.read_csv(path, encoding=enc, sep=";")
                    return df
                except UnicodeDecodeError:
                    continue
            return pd.read_csv(path, encoding="latin-1", sep=None, engine="python")
        elif ext in [".xlsx", ".xls"]:
            return pd.read_excel(path)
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
            clean_df[col] = GenericDataSanitizer._sanitize_series(clean_df[col], col_name=str(col))

        return clean_df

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
        texto = re.sub(r"(?i)(?:R\$|RS|BRL|USD|US\$|\$|€)\s*|%", "", valor).strip().replace(" ", "")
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
    def _sanitize_series(s: pd.Series, col_name: str = "") -> pd.Series:
        """
        Inspeciona a amostra dos dados de uma coluna e aplica a conversão adequada.
        """
        if s.dropna().empty:
            return s

        if (
            pd.api.types.is_numeric_dtype(s)
            or pd.api.types.is_bool_dtype(s)
            or pd.api.types.is_datetime64_any_dtype(s)
        ):
            return s

        sample = s.dropna().astype(str).str.strip()

        # A. Detecção de Datas antes de números (Ex: '2023-10-01', '01/10/2023' ou '01-10-2023')
        is_br_date = sample.str.match(r'^\d{2}[/-]\d{2}[/-]\d{2,4}(?:\s+\d{2}:\d{2}(?::\d{2})?)?$').mean() > 0.5
        if is_br_date:
            return pd.to_datetime(s, dayfirst=True, errors='coerce')

        is_iso_date = sample.str.match(r'^\d{4}[/-]\d{2}[/-]\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?)?$').mean() > 0.5
        if is_iso_date:
            return pd.to_datetime(s, errors='coerce')

        # B. Detecção de Moedas, Percentuais ou Números formatados (com ou sem R$)
        is_currency_or_percent = sample.str.contains(
            r'(?:R\$|BRL|USD|US\$|\$|€)\s*-?[\d\s.,]+|%',
            case=False,
            regex=True,
        ).mean() > 0.3
        is_flexible_number = sample.str.match(_PADRAO_VALOR_NUMERICO_FLEXIVEL).mean() > 0.5
        is_named_numeric_col = bool(col_name and _PADRAO_COLUNA_NUMERICA.search(col_name))
        has_mixed_numeric = (
            is_named_numeric_col
            and sample.str.match(_PADRAO_VALOR_NUMERICO_FLEXIVEL).mean() > 0.3
        )

        if is_currency_or_percent or is_flexible_number or has_mixed_numeric:
            cleaned_str = s.map(
                lambda value: GenericDataSanitizer._parse_numero_flexivel(str(value))
                if pd.notna(value)
                else value
            )
            converted = pd.to_numeric(cleaned_str, errors='coerce')
            if converted.notna().any():
                return converted

        return s