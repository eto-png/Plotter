"""
Serviço de interpretação de filtros via IA local (Qwen 2.5 3B Instruct).

Recebe um texto em linguagem natural do usuário (ex: "mostra só o mês de outubro")
e, combinado com as opções disponíveis nos filtros do dashboard ativo, retorna
um dicionário indicando quais valores devem ser selecionados em cada filtro.

Formato de retorno:
  {
    "mes": ["out/2024"],          # None significa "todos"
    "categoria": None,
    "produto": None,
    "vendedor": None,
    "localidade": None,
    "atributo:ano_modelo": ["2021/2022"],
  }

Se a chave não aparecer no retorno da IA, o filtro correspondente não é alterado.
"""

from datetime import datetime
import json
import os
import re
import unicodedata
from pathlib import Path

from config.paths import AI_DIR


# Nomes de mês em português -> prefixo de 3 letras usado no formato "mmm/AAAA"
_MESES_PT = {
    "janeiro": "jan", "fevereiro": "fev", "março": "mar", "marco": "mar",
    "abril": "abr", "maio": "mai", "junho": "jun",
    "julho": "jul", "agosto": "ago", "setembro": "set",
    "outubro": "out", "novembro": "nov", "dezembro": "dez",
}

_ABREV_POR_NUM_MES = {
    1: "jan", 2: "fev", 3: "mar", 4: "abr",
    5: "mai", 6: "jun", 7: "jul", 8: "ago",
    9: "set", 10: "out", 11: "nov", 12: "dez",
}

_NUM_MES_POR_ABREV = {abrev: num for num, abrev in _ABREV_POR_NUM_MES.items()}


def _mes_ano_formatado(ano: int, mes: int) -> str:
    return f"{_ABREV_POR_NUM_MES[mes]}/{ano}"


def _parse_opcao_mes(opcao: str) -> tuple[int, int] | None:
    """Converte 'mmm/AAAA' (ex: 'out/2026') para (ano, mes) ordenável."""
    partes = _normalizar_mes(opcao).split("/")
    if len(partes) != 2:
        return None
    abrev, ano_str = partes
    num_mes = _NUM_MES_POR_ABREV.get(abrev)
    if num_mes is None or not ano_str.isdigit():
        return None
    return (int(ano_str), num_mes)


def _subtrair_meses(ano: int, mes: int, quantidade: int) -> tuple[int, int]:
    """Retorna (ano, mes) após retroceder `quantidade` meses."""
    total_meses = ano * 12 + (mes - 1) - quantidade
    novo_ano, novo_mes_zero = divmod(total_meses, 12)
    return (novo_ano, novo_mes_zero + 1)


def _resolver_meses_relativos(
    texto_usuario: str,
    opcoes_mes: list[str],
    referencia: datetime | None = None,
) -> list[str] | None:
    """
    Resolve expressões temporais relativas de forma determinística contra `opcoes_mes`.

    Retorna:
    - list[str]: opções correspondentes quando uma expressão relativa é reconhecida.
    - None: quando o texto não contém expressão temporal relativa reconhecida.
    """
    if not opcoes_mes:
        return None

    opcoes_parseadas = [
        (opt, ym) for opt in opcoes_mes if (ym := _parse_opcao_mes(opt)) is not None
    ]
    if not opcoes_parseadas:
        return None

    texto = _normalizar_mes(texto_usuario)
    ref = referencia or datetime.now()
    ym_atual = (ref.year, ref.month)
    ym_passado = _subtrair_meses(ref.year, ref.month, 1)

    # 1. "até o mês passado" / "até último mês"
    if re.search(r"\bate\s+(?:o\s+)?(?:mes\s+passado|ultimo\s+mes)\b", texto):
        return [opt for opt, ym in opcoes_parseadas if ym <= ym_passado]

    # 2. "até esse mês" / "até este mês" / "até o mês atual" / "até hoje"
    if re.search(r"\bate\s+(?:o\s+)?(?:(?:esse|este)\s+mes|mes\s+atual|hoje)\b", texto):
        return [opt for opt, ym in opcoes_parseadas if ym <= ym_atual]

    # 3. "últimos N meses"
    match_ultimos = re.search(r"\bultimos?\s+(\d+)\s+mes(?:es)?\b", texto)
    if match_ultimos:
        n = max(1, int(match_ultimos.group(1)))
        ym_inicio = _subtrair_meses(ref.year, ref.month, n - 1)
        return [opt for opt, ym in opcoes_parseadas if ym_inicio <= ym <= ym_atual]

    # 4. "mês passado" / "último mês" (pontual)
    if re.search(r"\b(?:mes\s+passado|ultimo\s+mes)\b", texto):
        return [opt for opt, ym in opcoes_parseadas if ym == ym_passado]

    # 5. "esse mês" / "este mês" / "mês atual" (pontual)
    if re.search(r"\b(?:(?:esse|este)\s+mes|mes\s+atual)\b", texto):
        return [opt for opt, ym in opcoes_parseadas if ym == ym_atual]

    # 6. "até <nome_do_mes>" (ex: "até outubro", "até out/2026")
    match_ate_mes = re.search(r"\bate\s+(?:o\s+mes\s+de\s+)?([a-z]+)(?:/(\d{4}))?\b", texto)
    if match_ate_mes:
        token_mes = match_ate_mes.group(1)
        ano_str = match_ate_mes.group(2)
        num_mes = _NUM_MES_POR_ABREV.get(token_mes)
        if num_mes is None:
            abrev = _MESES_PT.get(token_mes)
            if abrev:
                num_mes = _NUM_MES_POR_ABREV.get(abrev)
        if num_mes is not None:
            ano_alvo = int(ano_str) if ano_str else ref.year
            ym_alvo = (ano_alvo, num_mes)
            return [opt for opt, ym in opcoes_parseadas if ym <= ym_alvo]

    return None


def _normalizar_mes(valor: str) -> str:
    """Converte um valor para letras minúsculas sem acento, para comparação."""
    texto = unicodedata.normalize("NFKD", valor.lower().strip())
    return "".join(ch for ch in texto if not unicodedata.combining(ch))


def _corresponde_mes(candidato: str, opcao: str) -> bool:
    """
    Verifica se 'candidato' (vindo da IA) bate com 'opcao' (vinda do filtro).

    Exemplos:
      candidato='out/2024', opcao='out/2024' -> True
      candidato='outubro',  opcao='out/2024' -> True
      candidato='outubro/2024', opcao='out/2024' -> True
    """
    cand = _normalizar_mes(candidato)
    opt = _normalizar_mes(opcao)

    if cand == opt:
        return True

    # Extrai o sufixo de ano da opção (ex: '/2024')
    sufixo_ano = ""
    if "/" in opt:
        sufixo_ano = "/" + opt.split("/")[-1]  # ex: '/2024'

    # Verifica se o candidato é um nome de mês por extenso
    for nome_completo, abrev in _MESES_PT.items():
        if cand.startswith(nome_completo) or cand == abrev:
            prefixo_abrev = abrev
            if opt.startswith(prefixo_abrev + "/"):
                # Se o candidato também tem um ano, ele deve bater
                if "/" in cand:
                    cand_ano = "/" + cand.split("/")[-1]
                    return cand_ano == sufixo_ano
                # Sem ano no candidato: aceita qualquer ano
                return True

    return False


def _casar_opcoes(candidatos: list[str] | None, opcoes_disponiveis: list[str]) -> list[str] | None:
    """
    Faz o match entre os valores retornados pela IA e as opções reais do filtro.
    Retorna:
    - None: apenas se `candidatos` for None (intenção explícita de mostrar todos).
    - list[str]: opções correspondentes encontradas (pode ser [] se nada casar).
    """
    if candidatos is None:
        return None  # Sem filtro (explícito)

    resultado = []
    for opt in opcoes_disponiveis:
        for cand in candidatos:
            if _corresponde_mes(cand, opt) or _normalizar_mes(cand) in _normalizar_mes(opt) or _normalizar_mes(opt) in _normalizar_mes(cand):
                resultado.append(opt)
                break

    return resultado


def _resolver_filtro_produto(
    texto_usuario: str,
    opcoes_produto: list[str],
) -> list[str] | None:
    palavras_ignoradas = {
        "apenas", "somente", "so", "marca", "fabricante", "montadora",
        "carro", "carros", "veiculo", "veiculos", "filtra", "filtrar",
        "filtro", "mostra", "mostrar", "quero", "de", "da", "do", "das",
        "dos", "com", "por", "para", "os", "as", "um", "uma",
    }
    palavras_pedido = {
        palavra
        for palavra in re.findall(r"[a-z]{2,}", _normalizar_mes(texto_usuario))
        if palavra not in palavras_ignoradas
    }
    palavras_por_opcao = {
        opcao: set(re.findall(r"[a-z]{2,}", _normalizar_mes(opcao)))
        for opcao in opcoes_produto
    }
    palavras_existentes = (
        set().union(*palavras_por_opcao.values()) if palavras_por_opcao else set()
    )
    palavras_relevantes = palavras_pedido.intersection(palavras_existentes)
    if not palavras_relevantes:
        return None

    correspondencias = [
        opcao
        for opcao, palavras in palavras_por_opcao.items()
        if palavras_relevantes.issubset(palavras)
    ]
    return correspondencias or None


def _resolver_filtro_ano_modelo(
    texto_usuario: str,
    opcoes_por_filtro: dict[str, list[str]],
) -> dict[str, list[str]] | None:
    texto = _normalizar_mes(texto_usuario)
    if not re.search(
        r"\b(?:ano|modelo|fabricacao|fabricad[oa]s?)\b",
        texto,
    ):
        return None

    anos_solicitados = set(re.findall(r"\b(?:19|20)\d{2}\b", texto))
    if not anos_solicitados:
        return None

    filtros_ano_modelo = {}
    for chave, opcoes in opcoes_por_filtro.items():
        if chave != "categoria" and not (
            chave.startswith("atributo:")
            and re.search(r"ano|modelo|year|fabricacao", chave)
        ):
            continue

        correspondencias = []
        for opcao in opcoes:
            anos_opcao = set(re.findall(r"\b(?:19|20)\d{2}\b", opcao))
            if anos_solicitados.issubset(anos_opcao):
                correspondencias.append(opcao)
        if correspondencias:
            filtros_ano_modelo[chave] = correspondencias
    return filtros_ano_modelo or None


_STOPWORDS_FILTRO = {
    "apenas", "somente", "so", "filtra", "filtrar", "filtro", "filtros",
    "mostra", "mostrar", "exibe", "exibir", "quero", "ver", "traz", "trazer",
    "de", "da", "do", "das", "dos", "na", "no", "nas", "nos", "em", "com",
    "sem", "por", "para", "entre", "ate", "os", "as", "um", "uma", "uns",
    "umas", "que", "qual", "quais", "esse", "este", "essa", "esta",
    "venda", "vendas", "compra", "compras", "item", "itens",
    "produto", "produtos", "categoria", "categorias", "marca", "marcas",
    "fabricante", "montadora", "carro", "carros", "veiculo", "veiculos",
    "vendedor", "vendedores", "vendedora", "vendedoras",
    "localidade", "localidades", "cidade", "cidades", "loja", "lojas",
    "filial", "filiais", "regiao", "regioes",
    "cliente", "clientes", "comprador", "compradores",
    "forma", "formas", "meio", "meios", "metodo", "metodos",
    "pagamento", "pagamentos", "status", "situacao", "atributo", "atributos",
    "valor", "preco", "total", "mes", "meses", "ano", "anos",
    "acima", "abaixo", "maior", "menor", "minimo", "maximo",
    "passado", "atual", "ultimo", "ultima", "ultimos", "ultimas", "hoje",
}

_MAX_OPCOES_POR_FILTRO_LLM = 25
_MAX_CHARS_OPCOES_LLM = 3000


def _normalizar_token_pt(token: str) -> str:
    if len(token) >= 5 and token.endswith("s"):
        return token[:-1]
    return token


def _extrair_tokens_relevantes(texto: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]{2,}", _normalizar_mes(texto))
    return {
        _normalizar_token_pt(tok)
        for tok in tokens
        if tok not in _STOPWORDS_FILTRO
        and tok not in _MESES_PT
        and not (tok.isdigit() and len(tok) < 4)
    }


def _resolver_opcoes_mencionadas(
    texto_usuario: str,
    opcoes_disponiveis: list[str],
    permitir_token_unico: bool = False,
) -> list[str] | None:
    if not opcoes_disponiveis:
        return None

    texto = _normalizar_mes(texto_usuario)
    correspondencias = []
    for opcao in opcoes_disponiveis:
        valor = _normalizar_mes(opcao)
        if len(valor) >= 2 and re.search(rf"(?<!\w){re.escape(valor)}(?!\w)", texto):
            correspondencias.append(opcao)

    if correspondencias or not permitir_token_unico:
        return correspondencias or None

    tokens_usuario = {
        tok
        for tok in _extrair_tokens_relevantes(texto)
        if len(tok) >= 4
    }
    if not tokens_usuario:
        return None

    correspondencias_token = []
    for opcao in opcoes_disponiveis:
        palavras_opcao = {
            _normalizar_token_pt(p)
            for p in re.findall(r"[a-z0-9]{2,}", _normalizar_mes(opcao))
            if p not in _STOPWORDS_FILTRO
        }
        if tokens_usuario.intersection(palavras_opcao):
            correspondencias_token.append(opcao)

    return correspondencias_token or None


def _resolver_filtros_atributo(
    texto_usuario: str,
    opcoes_por_filtro: dict[str, list[str]],
) -> dict[str, list[str]]:
    texto = _normalizar_mes(texto_usuario)
    resultado = {}
    for chave, opcoes in opcoes_por_filtro.items():
        if not chave.startswith("atributo:"):
            continue
        correspondencias = (
            _resolver_opcoes_mencionadas(texto, opcoes, permitir_token_unico=True)
            or []
        )
        if correspondencias:
            resultado[chave] = correspondencias
    return resultado


def _preparar_opcoes_para_llm(
    texto_usuario: str,
    opcoes_por_filtro: dict[str, list[str]],
) -> dict[str, list[str]]:
    """
    Compacta `opcoes_por_filtro` para caber com folga na janela de contexto
    do modelo local (2048 tokens) mesmo quando há colunas com muitas opções.
    """
    tokens_usuario = _extrair_tokens_relevantes(texto_usuario)
    selecionadas: dict[str, list[str]] = {}

    for chave, opcoes in opcoes_por_filtro.items():
        if not opcoes:
            continue
        if len(opcoes) <= _MAX_OPCOES_POR_FILTRO_LLM:
            selecionadas[chave] = list(opcoes)
            continue

        ranqueadas = []
        for idx, opcao in enumerate(opcoes):
            palavras_op = {
                _normalizar_token_pt(p)
                for p in re.findall(r"[a-z0-9]{2,}", _normalizar_mes(opcao))
            }
            score = len(tokens_usuario.intersection(palavras_op)) if tokens_usuario else 0
            ranqueadas.append((score, -idx, opcao))

        ranqueadas.sort(reverse=True)
        com_match = [op for score, _, op in ranqueadas if score > 0][:_MAX_OPCOES_POR_FILTRO_LLM]
        if com_match:
            selecionadas[chave] = com_match
        else:
            selecionadas[chave] = list(opcoes[:6])

    while len(json.dumps(selecionadas, ensure_ascii=False, separators=(",", ":"))) > _MAX_CHARS_OPCOES_LLM:
        maior_chave = max(selecionadas, key=lambda k: len(selecionadas[k]), default=None)
        if maior_chave is None or len(selecionadas[maior_chave]) <= 4:
            break
        novo_limite = max(4, len(selecionadas[maior_chave]) // 2)
        selecionadas[maior_chave] = selecionadas[maior_chave][:novo_limite]

    return selecionadas


def _parse_valor_monetario(valor: str, escala: str | None) -> float | None:
    numero = valor.replace(" ", "")
    if "." in numero and "," in numero:
        numero = numero.replace(".", "").replace(",", ".")
    elif "," in numero:
        partes = numero.split(",")
        numero = "".join(partes) if len(partes[-1]) == 3 else ".".join(partes)
    elif "." in numero:
        partes = numero.split(".")
        numero = "".join(partes) if len(partes[-1]) == 3 else numero

    try:
        resultado = float(numero)
    except ValueError:
        return None

    multiplicadores = {
        "k": 1_000,
        "mil": 1_000,
        "milhao": 1_000_000,
        "milhoes": 1_000_000,
        "bilhao": 1_000_000_000,
        "bilhoes": 1_000_000_000,
    }
    if escala in multiplicadores:
        resultado *= multiplicadores[escala]
    return resultado


def _resolver_filtro_valor_venda(texto_usuario: str) -> dict[str, str | float] | None:
    texto = _normalizar_mes(texto_usuario)
    tem_contexto_valor = re.search(r"\b(?:valor|preco)\b", texto)
    tem_moeda = re.search(r"\br\$", texto)
    tem_contexto_comercial = re.search(r"\b(?:venda|vendas|veiculo|carro)\b", texto)
    tem_escala_monetaria = re.search(
        r"\b(?:mil|k|milhao|milhoes|bilhao|bilhoes)\b",
        texto,
    )
    if not (tem_contexto_valor or tem_moeda or (tem_contexto_comercial and tem_escala_monetaria)):
        return None

    expressoes_operador = (
        (r"\b(?:ate|no maximo|maximo de|limite de)\b", "<="),
        (r"\b(?:abaixo de|menor que|inferior a|menos de)\b", "<"),
        (r"\b(?:acima de|maior que|superior a|mais de)\b", ">"),
        (r"\b(?:no minimo|minimo de|a partir de)\b", ">="),
    )
    operador = None
    posicao_valor = None
    for expressao, operador_candidato in expressoes_operador:
        match = re.search(expressao, texto)
        if match:
            operador = operador_candidato
            posicao_valor = match.end()
            break
    if operador is None or posicao_valor is None:
        return None

    match_valor = re.match(
        r"\s*(?:r\$\s*)?(?P<valor>\d+(?:[.,]\d{3})*(?:,\d{1,2})?)"
        r"(?:\s*(?P<escala>bilh(?:ao|oes)|milh(?:ao|oes)|mil|k))?",
        texto[posicao_valor:],
    )
    if not match_valor:
        return None

    valor = _parse_valor_monetario(
        match_valor.group("valor"),
        match_valor.group("escala"),
    )
    if valor is None:
        return None
    return {"operator": operador, "value": valor}


def _solicitou_limpar_filtros(texto_usuario: str) -> bool:
    texto = _normalizar_mes(texto_usuario)
    return bool(
        re.search(
            r"\b(?:limpa|limpar|limpe|remove|remover|remova|apaga|apagar|"
            r"zera|zerar)\s+(?:todos?\s+os?\s+)?filtros?\b",
            texto,
        )
    )


class AIFilterInterpreter:
    """
    Interpreta um comando de filtro em linguagem natural usando o modelo Qwen local.
    """

    MODEL_FILENAME = "qwen2.5-3b-instruct-q4_k_m.gguf"

    def __init__(self):
        self.model_path = AI_DIR / self.MODEL_FILENAME
        self._llm = None

    def _get_llm(self):
        """Carrega o modelo na primeira chamada (lazy loading)."""
        if self._llm is not None:
            return self._llm

        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Modelo de IA não encontrado em: {self.model_path}"
            )

        try:
            from llama_cpp import Llama
        except ImportError:
            raise ImportError(
                "llama-cpp-python não está instalado. "
                "Execute: pip install llama-cpp-python"
            )

        num_threads = max(1, os.cpu_count() or 4)
        self._llm = Llama(
            model_path=str(self.model_path),
            n_ctx=2048,
            n_threads=num_threads,
            verbose=False,
        )
        return self._llm

    def interpretar(
        self,
        texto_usuario: str,
        opcoes_por_filtro: dict[str, list[str]],
    ) -> dict[str, list[str] | dict[str, str | float] | None]:
        """
        Interpreta o texto do usuário e retorna o estado de filtros desejado.

        Parâmetros:
            texto_usuario:    O que o usuário digitou na barra de IA.
            opcoes_por_filtro: Dicionário {chave: [opcao1, opcao2, ...]} com as
                               opções atualmente disponíveis em cada filtro do
                               dashboard (ex: {"mes": ["jan/2024", "fev/2024"], ...}).

        Retorno:
            Dicionário {chave: lista_selecionada | None}.
            - None significa "sem filtro nessa chave" (seleciona tudo).
            - Uma lista significa que somente esses valores devem ser selecionados.
            - Um objeto em `valor_venda` representa um limite numérico da venda.
            Chaves ausentes no retorno = filtro não alterado.

        Lança:
            FileNotFoundError: se o modelo não existir.
            ImportError: se llama-cpp-python não estiver instalado.
            RuntimeError: se o modelo retornar uma resposta inválida.
        """
        if _solicitou_limpar_filtros(texto_usuario):
            return {**{chave: None for chave in opcoes_por_filtro}, "valor_venda": None}

        agora = datetime.now()
        meses_deterministicos = (
            _resolver_meses_relativos(
                texto_usuario,
                opcoes_por_filtro.get("mes", []),
                referencia=agora,
            )
            if "mes" in opcoes_por_filtro
            else None
        )

        resultado_deterministico: dict[
            str,
            list[str] | dict[str, str | float] | None,
        ] = {}

        filtro_valor = _resolver_filtro_valor_venda(texto_usuario)
        if filtro_valor is not None:
            resultado_deterministico["valor_venda"] = filtro_valor

        filtro_produtos = _resolver_filtro_produto(
            texto_usuario,
            opcoes_por_filtro.get("produto", []),
        )
        if filtro_produtos:
            resultado_deterministico["produto"] = filtro_produtos

        for chave_entidade in ("categoria", "vendedor", "localidade", "forma_pagamento", "cliente"):
            opcoes_entidade = opcoes_por_filtro.get(chave_entidade, [])
            if not opcoes_entidade:
                continue
            correspondencias = _resolver_opcoes_mencionadas(
                texto_usuario,
                opcoes_entidade,
                permitir_token_unico=True,
            )
            if correspondencias:
                resultado_deterministico[chave_entidade] = correspondencias

        resultado_deterministico.update(
            _resolver_filtros_atributo(texto_usuario, opcoes_por_filtro)
        )

        filtros_ano_modelo = _resolver_filtro_ano_modelo(
            texto_usuario,
            opcoes_por_filtro,
        )
        if filtros_ano_modelo:
            resultado_deterministico.update(filtros_ano_modelo)

        if resultado_deterministico:
            if meses_deterministicos is not None:
                resultado_deterministico["mes"] = meses_deterministicos
            return resultado_deterministico

        llm = self._get_llm()

        # Monta a representação compacta das opções disponíveis e contexto temporal para o prompt
        opcoes_compactas = _preparar_opcoes_para_llm(texto_usuario, opcoes_por_filtro)
        opcoes_str = json.dumps(opcoes_compactas, ensure_ascii=False, separators=(",", ":"))

        mes_atual_fmt = _mes_ano_formatado(agora.year, agora.month)
        if agora.month == 1:
            mes_passado_fmt = _mes_ano_formatado(agora.year - 1, 12)
        else:
            mes_passado_fmt = _mes_ano_formatado(agora.year, agora.month - 1)
        data_atual_str = agora.strftime("%d/%m/%Y")

        prompt = f"""<|im_start|>system
Você é um assistente especializado em filtros de dashboard de vendas.

Contexto temporal atual:
- Data de hoje: {data_atual_str}
- Mês atual: {mes_atual_fmt}
- Mês passado: {mes_passado_fmt}

O dashboard possui os seguintes filtros e suas opções disponíveis:
{opcoes_str}

Sua tarefa: interpretar o comando do usuário e retornar um JSON indicando quais valores selecionar em cada filtro.

REGRAS:
1. Retorne APENAS um objeto JSON válido, sem texto adicional.
2. Inclua apenas as chaves que o usuário quer alterar.
3. Use null SOMENTE quando o usuário pedir explicitamente para mostrar tudo ou limpar/remover o filtro.
4. Use uma lista de strings para selecionar valores específicos ou intervalos (ex: "até o mês passado" deve listar todos os meses disponíveis até {mes_passado_fmt}).
5. Os valores da lista devem ser EXATAMENTE como aparecem nas opções disponíveis acima.
6. Se o usuário pedir para limpar todos os filtros, retorne null para todas as chaves de filtro disponíveis, incluindo "valor_venda".
7. Para meses, use o formato exato das opções (ex: "jan/2026"), nunca invente valores fora da lista.
8. Para limite numérico do valor da venda, use "valor_venda" como um objeto com "operator" (<, <=, > ou >=) e "value" numérico.
9. Se o usuário pedir uma marca, use "categoria" quando ela aparecer nessa lista; se a marca estiver nos nomes, selecione todos os produtos correspondentes.
10. Para características do item, use a chave "atributo:<nome>" correspondente (por exemplo, "atributo:ano_modelo" ou "atributo:status").
11. Se o usuário pedir ano/modelo ou ano de fabricação, filtre a característica de ano/modelo correspondente.
12. Para vendedor, localidade, forma de pagamento ou cliente específico, use as chaves "vendedor", "localidade", "forma_pagamento" ou "cliente" com o valor exato da lista. Se o usuário não pedir vários, selecione somente o citado.

EXEMPLOS:
Usuário: "mostra só o mês de outubro"
Resposta: {{"mes": ["out/2026"]}}

Usuário: "mostra só o mês passado"
Resposta: {{"mes": ["{mes_passado_fmt}"]}}

Usuário: "filtra as vendas até o mês passado" (com opções de jan/2026 a nov/2026 e mês passado out/2026)
Resposta: {{"mes": ["jan/2026", "fev/2026", "mar/2026", "abr/2026", "mai/2026", "jun/2026", "jul/2026", "ago/2026", "set/2026", "out/2026"]}}

Usuário: "vendas de março até junho"
Resposta: {{"mes": ["mar/2026", "abr/2026", "mai/2026", "jun/2026"]}}

Usuário: "filtra por categoria Construção"
Resposta: {{"categoria": ["Construcao"]}}

Usuário: "limpa todos os filtros"
Resposta: {{"mes": null, "categoria": null, "produto": null, "vendedor": null, "localidade": null}}
<|im_end|>
<|im_start|>user
{texto_usuario}
<|im_end|>
<|im_start|>assistant
"""

        output = llm(
            prompt,
            max_tokens=512,
            temperature=0.0,
            stop=["<|im_end|>", "```"],
        )

        raw_text = output["choices"][0]["text"].strip()

        # Extrai o JSON da resposta (pode vir com texto antes/depois)
        match = re.search(r"\{.*\}", raw_text, re.DOTALL)
        if not match:
            if meses_deterministicos:
                return {"mes": meses_deterministicos}
            raise RuntimeError(
                f"IA não retornou um JSON válido. Resposta recebida: {raw_text!r}"
            )

        try:
            resultado_bruto: dict = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            if meses_deterministicos:
                return {"mes": meses_deterministicos}
            raise RuntimeError(
                f"JSON inválido na resposta da IA: {exc}. Resposta: {raw_text!r}"
            ) from exc

        # Valida e faz o match das opções reais
        resultado_final: dict[str, list[str] | dict[str, str | float] | None] = {}
        chaves_validas = set(opcoes_por_filtro.keys()) | {"valor_venda"}

        for chave, valor in resultado_bruto.items():
            if chave not in chaves_validas:
                continue  # Ignora chaves desconhecidas

            if valor is None:
                resultado_final[chave] = None
            elif isinstance(valor, list):
                opcoes = opcoes_por_filtro.get(chave, [])
                casados = _casar_opcoes([str(v) for v in valor], opcoes)
                # Se nenhuma opção real correspondeu, não converte em None (que apagaria o filtro)
                if casados:
                    resultado_final[chave] = casados
            elif chave == "valor_venda" and isinstance(valor, dict):
                operador = valor.get("operator")
                limite = valor.get("value")
                if (
                    operador in {"<", "<=", ">", ">="}
                    and not isinstance(limite, bool)
                    and isinstance(limite, (int, float))
                ):
                    resultado_final[chave] = {
                        "operator": operador,
                        "value": float(limite),
                    }
            # Ignora tipos inesperados

        # Regras temporais determinísticas têm prioridade sobre a interpretação de 'mes' do modelo
        if meses_deterministicos is not None:
            if meses_deterministicos:
                resultado_final["mes"] = meses_deterministicos
            else:
                resultado_final.pop("mes", None)

        return resultado_final
