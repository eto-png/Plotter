# model/services/schema_mapper.py

import json
import re
import pandas as pd
from llama_cpp import Llama
from config.paths import ROOT_DIR

class SchemaMapper:
    """
    Mapeia colunas para entidades de venda ou atributos descritivos dos itens.
    """
    
    DESTINOS_MAPEAMENTO = {
        "produto": "Representa o item, veículo, mercadoria ou serviço vendido.",
        "categoria": "Representa a marca ou categoria comercial do produto.",
        "vendedor": "Representa o funcionário, atendente ou responsável pela venda.",
        "localidade": "Representa a loja, filial, cidade ou ponto de venda.",
        "forma_pagamento": "Representa a forma de pagamento utilizada na transação.",
        "atributo": "Característica descritiva do item vendido, como ano/modelo, cor, material, tamanho ou condição."
    }
    PADROES_MAPEAMENTO_CONHECIDOS = (
        (
            re.compile(
                r"^(?:(?:nome|name|titulo|title|descricao|description)_"
                r"(?:do_)?(?:produto|item|bem|artigo|material|servico)|"
                r"nome|name|titulo|title|descricao|description|"
                r"(?:produto|product|item|artigo|article|bem|good|asset)"
                r"(?:_vendido|_sold|_name|_description|_servico|_material)?|"
                r"material_(?:de_)?construcao|produto_ou_servico|"
                r"mercadoria|veiculo|vehicle|carro|automovel|imovel|casa|"
                r"livro|jogo|brinquedo|roupa|eletronico|eletrodomestico|peca|"
                r"servico|insumo|equipamento)$",
                re.IGNORECASE,
            ),
            "produto",
        ),
        (
            re.compile(
                r"^(?:(?:marca|brand|fabricante|manufacturer)(?:_.*)?|"
                r"categoria|category|grupo|group|familia|family|"
                r"linha|product_line|colecao|collection|departamento|secao|setor)$",
                re.IGNORECASE,
            ),
            "categoria",
        ),
        (
            re.compile(
                r"^(?:vendedor|vendedora|seller|salesperson|sales_rep|"
                r"representante|consultor|atendente|corretor|"
                r"nome_(?:do_)?vendedor)(?:_.*)?$",
                re.IGNORECASE,
            ),
            "vendedor",
        ),
        (
            re.compile(
                r"^(?:localidade|local|location|cidade|city|regiao|region|"
                r"loja|store|filial|branch)(?:_.*)?$",
                re.IGNORECASE,
            ),
            "localidade",
        ),
        (
            re.compile(
                r"^(?:forma_de_pagamento|forma_pagamento|meio_de_pagamento|"
                r"metodo_de_pagamento|metodo_pagamento|tipo_de_pagamento|"
                r"forma_pagto|payment|payment_method|payment_type|payment_mode)$",
                re.IGNORECASE,
            ),
            "forma_pagamento",
        ),
    )
    PADRAO_FORA_ITEM = re.compile(
        r"(?:^|_)(?:id|codigo|cod|sku|ean|isbn|serial|serie|"
        r"numero_de_serie|placa|chassi|vin|cpf|cnpj|rg|telefone|celular|"
        r"phone|mobile|email|e_mail|endereco|address|cep|zip_code|"
        r"cliente|comprador|consumidor|customer|buyer|"
        r"observacao|observacoes|obs|nota|notes|comentario|comment|"
        r"data|date|dt|hora|hour|timestamp|"
        r"quantidade|qtd|qtde|quantity|valor|preco|price|amount|total|"
        r"subtotal|custo|cost|desconto|discount|comissao|commission|"
        r"imposto|tax|taxa|parcelas|installments|pedido|order|"
        r"frete|shipping)(?:_|$)",
        re.IGNORECASE,
    )
    PADRAO_ATRIBUTO_ITEM = re.compile(
        r"^(?:ano(?:_de)?_modelo(?:_de_fabricacao)?|"
        r"ano(?:_de)?_fabricacao|model_year|year_model|"
        r"genero(?:_.*)?|gender(?:_.*)?|sexo|publico_alvo|"
        r"tipo_de_construcao|tipo_construcao|construction_type|construcao|"
        r"modelo|model|versao|version|estado|state|"
        r"condicao|estado_de_conservacao|cor|color|tamanho|size|"
        r"material|composicao|quilometragem|km_rodados|"
        r"voltagem|tensao|voltage|potencia|capacidade|"
        r"plataforma|platform|console|classificacao_indicativa|"
        r"autor|editora|idioma|edicao|faixa_etaria|idade_recomendada|"
        r"area|quartos|dormitorios|banheiros|acabamento|"
        r"memoria_ram|armazenamento|processador|sistema_operacional)$",
        re.IGNORECASE,
    )

    _PADRAO_MARCA = re.compile(
        r"^(?:marca|brand|fabricante|manufacturer)(?:_.*)?$",
        re.IGNORECASE,
    )
    _PADRAO_CATEGORIA_EXPLICITA = re.compile(
        r"^(?:categoria|category|grupo|group|familia|family|"
        r"linha|product_line|colecao|collection|departamento|secao|setor)$",
        re.IGNORECASE,
    )
    _PADRAO_PRODUTO_FALLBACK = re.compile(
        r"^(?:material|materiais|insumo|insumos|servico|servicos|"
        r"equipamento|equipamentos|peca|pecas)$",
        re.IGNORECASE,
    )

    def __init__(self, model_filename: str = "qwen2.5-3b-instruct-q4_k_m.gguf"):
        self.model_path = ROOT_DIR / "ai" / model_filename
        self._llm = None
        self.valid_targets = list(self.DESTINOS_MAPEAMENTO.keys())

    @classmethod
    def _mapear_colunas_conhecidas(
        cls,
        colunas: list[str] | pd.Index,
        mapeamento_existente: dict[str, str | None] | None = None,
    ) -> dict[str, str | None]:
        mapeamento = {}
        for coluna in colunas:
            nome = str(coluna).strip()
            if cls.PADRAO_FORA_ITEM.search(nome):
                mapeamento[nome] = None
                continue

            destino = next(
                (
                    destino
                    for padrao, destino in cls.PADROES_MAPEAMENTO_CONHECIDOS
                    if padrao.fullmatch(nome)
                ),
                None,
            )
            if destino is not None:
                mapeamento[nome] = destino
            elif cls.PADRAO_ATRIBUTO_ITEM.fullmatch(nome):
                mapeamento[nome] = "atributo"
            elif (
                mapeamento_existente
                and mapeamento_existente.get(nome) in cls.DESTINOS_MAPEAMENTO
            ):
                mapeamento[nome] = mapeamento_existente[nome]
            else:
                mapeamento[nome] = "atributo"

        # Evita misturar Marca e Categoria na tabela `categoria` (o que duplica faturamento nos gráficos):
        # se houver uma coluna explícita de categoria, rebaixa marca/fabricante para atributo.
        tem_categoria_explicita = any(
            dest == "categoria" and cls._PADRAO_CATEGORIA_EXPLICITA.fullmatch(col)
            for col, dest in mapeamento.items()
        )
        if tem_categoria_explicita:
            for col, dest in list(mapeamento.items()):
                if dest == "categoria" and cls._PADRAO_MARCA.fullmatch(col):
                    mapeamento[col] = "atributo"

        # Garante que colunas como "Material" ou "Modelo" virem "produto" caso nenhuma coluna
        # tenha sido mapeada como produto (evita descartar todas as linhas no repositório).
        if "produto" not in mapeamento.values():
            candidato_produto = next(
                (
                    col
                    for col in mapeamento
                    if not cls.PADRAO_FORA_ITEM.search(col)
                    and cls._PADRAO_PRODUTO_FALLBACK.fullmatch(col)
                ),
                None,
            )
            if candidato_produto is None and mapeamento_existente:
                candidato_produto = next(
                    (
                        col
                        for col, dest in mapeamento_existente.items()
                        if dest == "produto"
                        and col in mapeamento
                        and not cls.PADRAO_FORA_ITEM.search(col)
                    ),
                    None,
                )
            if candidato_produto is None:
                candidato_produto = next(
                    (
                        col
                        for col in mapeamento
                        if re.fullmatch(r"modelo|model", col, re.IGNORECASE)
                    ),
                    None,
                )
            if candidato_produto is not None:
                mapeamento[candidato_produto] = "produto"

        return mapeamento

    def _get_llm(self) -> Llama | None:
        if self._llm is None and self.model_path.exists():
            self._llm = Llama(model_path=str(self.model_path), n_ctx=2048, verbose=False)
        return self._llm

    def extrair_amostras(self, df: pd.DataFrame) -> dict:
        """Extrai os cabeçalhos e até 2 valores de exemplo para contexto."""
        return {
            col: df[col].dropna().astype(str).unique()[:2].tolist() 
            for col in df.columns if not df[col].dropna().empty
        }

    def mapear_entidades(self, df: pd.DataFrame) -> dict:
        llm = self._get_llm()
        if not llm:
            return self._mapear_colunas_conhecidas(df.columns)

        amostras_planilha = self.extrair_amostras(df)
        
        prompt = f"""<|im_start|>system
Você é um Arquiteto de Dados mapeando colunas de uma planilha para tabelas de um banco de dados.

TABELAS DE ENTIDADES ÚNICAS DISPONÍVEIS:
{json.dumps(self.DESTINOS_MAPEAMENTO, ensure_ascii=False, indent=2)}

REGRAS:
1. Mapeie marca/fabricante para "categoria"; vendedor/atendente para "vendedor"; loja/filial/cidade para "localidade"; meio de pagamento para "forma_pagamento".
2. Mapeie o nome ou descrição do bem vendido (carro, roupa, jogo, livro, eletrônico, imóvel, peça etc.) para "produto".
3. Mapeie características descritivas do bem para "atributo", mesmo quando o setor ou o nome do cabeçalho não estiver nos exemplos. Isso inclui gênero, público-alvo, tipo, construção, material, tamanho, cor, voltagem, condição e quaisquer especificações semelhantes.
4. Atributos da transação (data, quantidade, valor, custo, descontos, comissão, frete), dados de cliente/contato, observações e identificadores únicos (SKU, série, placa, CPF, telefone, e-mail) DEVEM ser mapeados como null.
5. Avalie cada coluna individualmente; várias colunas podem ser mapeadas para "atributo".
6. Não descarte uma coluna apenas por ser desconhecida: se ela descreve o bem vendido, use "atributo".
7. Retorne EXCLUSIVAMENTE um objeto JSON onde a CHAVE é o nome da coluna da planilha e o VALOR é o destino exato ou null.
<|im_end|>
<|im_start|>user
COLUNAS DA PLANILHA (Nome -> Amostras):
{json.dumps(amostras_planilha, ensure_ascii=False, indent=2)}
<|im_end|>
<|im_start|>assistant
{{"""

        output = llm(
            prompt,
            max_tokens=1024,
            temperature=0.0,
            stop=["<|im_end|>", "```"],
            stream=False,
        )
        if not isinstance(output, dict):
            print("[SchemaMapper] O modelo retornou uma resposta em streaming inesperada.")
            return self._mapear_colunas_conhecidas(df.columns)

        raw_text = "{" + output['choices'][0]['text'].strip()
        if raw_text.startswith("{{"):
            raw_text = raw_text[1:]
        
        if not raw_text.endswith("}"):
            match = re.search(r'\{.*\}', raw_text, re.DOTALL)
            raw_text = match.group(0) if match else raw_text + "\n}"

        try:
            mapeamento_bruto = json.loads(raw_text)
            
            # Aceita apenas destinos conhecidos antes de aplicar os fallbacks.
            mapeamento_limpo = {}
            for col_planilha in df.columns:
                destino = mapeamento_bruto.get(col_planilha)
                if destino in self.valid_targets:
                    mapeamento_limpo[col_planilha] = destino
                else:
                    mapeamento_limpo[col_planilha] = None

            mapeamento_limpo = self._mapear_colunas_conhecidas(
                df.columns,
                mapeamento_limpo,
            )
                    
            return mapeamento_limpo
        except json.JSONDecodeError:
            print("[SchemaMapper] Erro ao decodificar JSON.")
            return self._mapear_colunas_conhecidas(df.columns)