import re
import unicodedata
import csv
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

_PALAVRAS_CABECALHO = re.compile(
    r"\b(produto|item|venda|data|valor|preco|custo|desconto|quantidade|qtd|"
    r"cliente|categoria|marca|vendedor|cidade|estado|loja|filial|pagamento|"
    r"total|pedido|estoque|descricao|codigo|numero|forma|parcelas)\b",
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
                    with path.open("r", encoding=enc, newline="") as arquivo:
                        amostra = arquivo.read(8192)
                    try:
                        separador = csv.Sniffer().sniff(amostra, delimiters=",;\t|").delimiter
                    except csv.Error:
                        separador = max(",;\t|", key=lambda sep: amostra.count(sep))

                    with path.open("r", encoding=enc, newline="") as arquivo:
                        linhas_preview = [
                            linha for _, linha in zip(
                                range(10), csv.reader(arquivo, delimiter=separador)
                            )
                        ]
                    preview = pd.DataFrame(linhas_preview)
                    linha_cabecalho = GenericDataSanitizer._detectar_linha_cabecalho(preview)
                    return pd.read_csv(
                        path, encoding=enc, sep=separador, header=linha_cabecalho
                    )
                except UnicodeDecodeError:
                    continue
            raise ValueError("Não foi possível identificar a codificação do arquivo CSV.")
        elif ext in [".xlsx", ".xls"]:
            preview = pd.read_excel(path, header=None, nrows=10)
            linha_cabecalho = GenericDataSanitizer._detectar_linha_cabecalho(preview)
            return pd.read_excel(path, header=linha_cabecalho)
        else:
            raise ValueError(f"Formato de arquivo não suportado: {ext}. Use .csv ou .xlsx")

    @staticmethod
    def _detectar_linha_cabecalho(preview: pd.DataFrame) -> int:
        """Escolhe a linha mais parecida com cabeçalho entre as 10 primeiras."""
        melhor_indice = 0
        melhor_pontuacao = float("-inf")

        for indice, linha in preview.iterrows():
            valores = [str(valor).strip() for valor in linha.tolist() if pd.notna(valor) and str(valor).strip()]
            if not valores:
                continue

            normalizados = [
                "".join(
                    caractere
                    for caractere in unicodedata.normalize("NFKD", valor.lower())
                    if not unicodedata.combining(caractere)
                )
                for valor in valores
            ]
            quantidade = len(valores)
            texto = sum(any(caractere.isalpha() for caractere in valor) for valor in valores)
            numericos = quantidade - texto
            distintos = len(set(normalizados))
            conhecidos = sum(bool(_PALAVRAS_CABECALHO.search(valor)) for valor in normalizados)

            pontuacao = (
                min(quantidade, 12)
                + (texto / quantidade) * 1.5
                + (distintos / quantidade)
                + conhecidos * 2
                - (numericos / quantidade)
            )
            if quantidade == 1:
                pontuacao -= 2

            if pontuacao > melhor_pontuacao:
                melhor_indice = int(indice)
                melhor_pontuacao = pontuacao

        return melhor_indice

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
        cabecalho_original = str(col_name).strip().lower()
        tem_percentual = "%" in cabecalho_original or bool(
            re.search(r"\b(percentual|porcentagem|percent)\b", cabecalho_original)
        )
        col = cabecalho_original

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
        col = re.sub(r'_+', '_', col).strip('_')
        if tem_percentual and "desconto" in col and "percentual" not in col:
            col = f"{col}_percentual"
        return col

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
