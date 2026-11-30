# model/services/normalizer.py

import ast
import json
import os
import re
import unicodedata
from collections import Counter
import pandas as pd
from llama_cpp import Llama
from config.paths import ROOT_DIR


_PREPOSICOES_PT = {"de", "da", "do", "das", "dos", "e", "em", "no", "na", "para", "com"}


def _tem_acento(texto: str) -> bool:
    return any(unicodedata.combining(ch) for ch in unicodedata.normalize("NFKD", texto))


def _chave_sem_acento(texto: str) -> str:
    limpo = re.sub(r"\s+", " ", texto.strip()).lower()
    norm = unicodedata.normalize("NFKD", limpo)
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _chave_singular_pt(chave: str) -> str:
    """Reduz variações simples de plural em português para unificação."""
    if len(chave) < 5 or chave.endswith(("ss", "us", "is")):
        return chave
    if chave.endswith("oes"):
        return chave[:-3] + "ao"
    if chave.endswith("aes"):
        return chave[:-3] + "ao"
    # Ex.: monitores -> monitor, celulares -> celular
    match_consoante_es = re.fullmatch(r"(.{3,}[bcdfghjklmnpqrtvwxz])es", chave)
    if match_consoante_es:
        return match_consoante_es.group(1)
    if chave.endswith("s"):
        return chave[:-1]
    return chave


def _title_case_pt(texto: str) -> str:
    palavras = re.sub(r"\s+", " ", texto.strip()).split(" ")
    resultado = []
    for idx, palavra in enumerate(palavras):
        if not palavra:
            continue
        low = palavra.lower()
        if idx > 0 and low in _PREPOSICOES_PT:
            resultado.append(low)
        elif palavra.isupper() and len(palavra) <= 4:
            resultado.append(palavra)
        else:
            resultado.append(palavra[0].upper() + palavra[1:].lower())
    return " ".join(resultado)


def _escolher_melhor_rotulo(
    candidatos: list[str],
    contagem: Counter | None = None,
    normalizar_caixa: bool = True,
) -> str:
    """Escolhe a melhor grafia canônica priorizando acentuação, capitalização e frequência."""
    contagem = contagem or Counter()

    def pontuacao(texto: str) -> tuple:
        tem_acc = 1 if _tem_acento(texto) else 0
        e_title = 1 if (texto and texto[0].isupper() and not texto.isupper()) else 0
        freq = contagem.get(texto, 0)
        return (tem_acc, e_title, freq, len(texto))

    melhor = max(candidatos, key=pontuacao)
    if normalizar_caixa and (melhor.islower() or (melhor.isupper() and len(melhor) > 4)):
        return _title_case_pt(melhor)
    return melhor


class SemanticNormalizer:
    """
    Normalizador Semântico Otimizado para Qwen 2.5 (Formato ChatML)
    com pré/pós-unificação determinística de acentos, caixa e plural.
    """

    BATCH_SIZE = 40

    def __init__(self, model_filename: str = "qwen2.5-3b-instruct-q4_k_m.gguf"):
        self.model_path = ROOT_DIR / "ai" / model_filename
        self._llm = None
        self.mappings = {}

    def _get_llm(self) -> Llama | None:
        if not self.model_path.exists():
            return None

        if self._llm is None:
            num_threads = max(1, os.cpu_count() or 4)
            self._llm = Llama(
                model_path=str(self.model_path),
                n_ctx=2048,
                n_threads=num_threads,
                verbose=False
            )
        return self._llm

    def normalize_column(self, df: pd.DataFrame, col_name: str) -> pd.DataFrame:
        if col_name not in df.columns:
            return df

        clean_df = df.copy()
        serie_limpa = clean_df[col_name].map(
            lambda value: re.sub(r"\s+", " ", str(value).strip()) if pd.notna(value) else value
        )
        valores_validos = [v for v in serie_limpa.dropna().tolist() if v != ""]
        if not valores_validos:
            clean_df[col_name] = serie_limpa
            return clean_df

        contagem = Counter(valores_validos)
        raw_values = list(dict.fromkeys(valores_validos))

        # 1. Pré-agrupamento determinístico (caixa + acentos) para reduzir ruído e tamanho dos lotes
        grupos_chave: dict[str, list[str]] = {}
        for val in raw_values:
            grupos_chave.setdefault(_chave_sem_acento(val), []).append(val)

        rep_por_original: dict[str, str] = {}
        representantes: list[str] = []
        contagem_rep: Counter = Counter()
        for vals_grupo in grupos_chave.values():
            rep = _escolher_melhor_rotulo(vals_grupo, contagem, normalizar_caixa=False)
            representantes.append(rep)
            for v in vals_grupo:
                rep_por_original[v] = rep
                contagem_rep[rep] += contagem[v]

        # 2. Normalização semântica via IA nos representantes únicos
        mapa_rep: dict[str, str] = {}
        if len(representantes) > 1:
            for inicio in range(0, len(representantes), self.BATCH_SIZE):
                lote = representantes[inicio:inicio + self.BATCH_SIZE]
                mapa_rep.update(self._process_with_ai(lote, col_name))
        elif representantes:
            mapa_rep[representantes[0]] = representantes[0]

        # 3. Pós-consolidação determinística (restaura acentos, unifica caixa e singular/plural)
        alvos_por_chave_singular: dict[str, list[str]] = {}
        contagem_alvo: Counter = Counter()
        for orig in raw_values:
            rep = rep_por_original[orig]
            alvo_bruto = re.sub(r"\s+", " ", str(mapa_rep.get(rep, rep)).strip()) or rep
            chave_sing = _chave_singular_pt(_chave_sem_acento(alvo_bruto))
            alvos_por_chave_singular.setdefault(chave_sing, [])
            # Inclui também o representante original para preservar acentuação (ex: 'Periféricos' vs 'Perifericos')
            alvos_por_chave_singular[chave_sing].append(alvo_bruto)
            alvos_por_chave_singular[chave_sing].append(rep)
            contagem_alvo[alvo_bruto] += contagem[orig]
            contagem_alvo[rep] += contagem[orig]

        canonico_por_chave_singular = {
            chave_sing: _escolher_melhor_rotulo(list(dict.fromkeys(cands)), contagem_alvo)
            for chave_sing, cands in alvos_por_chave_singular.items()
        }

        mapping: dict[str, str] = {}
        for orig in raw_values:
            rep = rep_por_original[orig]
            alvo_bruto = re.sub(r"\s+", " ", str(mapa_rep.get(rep, rep)).strip()) or rep
            chave_sing = _chave_singular_pt(_chave_sem_acento(alvo_bruto))
            mapping[orig] = canonico_por_chave_singular[chave_sing]

        self.mappings[col_name] = mapping

        clean_df[col_name] = serie_limpa.map(
            lambda v: mapping.get(v, v) if pd.notna(v) and v != "" else v
        )
        return clean_df

    @staticmethod
    def _decodificar_dicionario(raw_text: str) -> dict | None:
        try:
            dados = json.loads(raw_text)
            if isinstance(dados, dict):
                return dados
        except json.JSONDecodeError:
            pass

        try:
            dados = ast.literal_eval(raw_text)
            if isinstance(dados, dict):
                return dados
        except (ValueError, SyntaxError):
            pass

        return None

    def _process_with_ai(self, values: list[str], col_name: str) -> dict[str, str]:
        llm = self._get_llm()
        if llm is None:
            return {v: v for v in values}

        valores_json = json.dumps(values, ensure_ascii=False)

        # Prompt formatado estritamente com os marcadores ChatML do Qwen 2.5
        prompt = f"""<|im_start|>system
Você é um assistente especialista em sanitização e padronização de dados de vendas em português.
Sua tarefa é analisar uma lista de termos e agrupar erros de digitação, siglas, abreviações (ex: "note" -> "Notebooks"), variações de singular/plural (ex: "Notebook" e "Notebooks") e diferenças de maiúsculas/minúsculas sob um ÚNICO nome oficial padronizado em português (com acentuação correta e em Title Case).

Exemplo de Entrada:
Coluna: 'forma_de_pagamento'
Termos: ["CC", "cartao de credito", "Pix", "CD", "cartao debito"]

Exemplo de Saída JSON:
{{
  "CC": "Cartão de Crédito",
  "cartao de credito": "Cartão de Crédito",
  "Pix": "Pix",
  "CD": "Cartão de Débito",
  "cartao debito": "Cartão de Débito"
}}

Se houver abreviações informais na mesma lista (como "note" junto de "notebook"/"notebooks", ou "cel" junto de "celular"), agrupe-as sob o mesmo nome oficial completo.
<|im_end|>
<|im_start|>user
Coluna: '{col_name}'
Termos para padronizar: {valores_json}

Retorne EXCLUSIVAMENTE um objeto JSON válido com aspas duplas contendo o mapeamento de TODOS os termos originais da lista para seus respectivos nomes padronizados. Não escreva nenhuma explicação antes ou depois do JSON.
<|im_end|>
<|im_start|>assistant
{{"""

        output = llm(
            prompt,
            max_tokens=1024,
            temperature=0.0,
            stop=["<|im_end|>", "```"]
        )

        raw_text = "{" + output["choices"][0]["text"].strip()
        if raw_text.startswith("{{"):
            raw_text = raw_text[1:]

        if not raw_text.endswith("}"):
            match = re.search(r'\{.*\}', raw_text, re.DOTALL)
            if match:
                raw_text = match.group(0)
            else:
                raw_text += "\n}"

        parsed = self._decodificar_dicionario(raw_text)
        if parsed is not None:
            return {str(k): str(v) for k, v in parsed.items()}

        print(f"[AVISO] Falha no parse do JSON para a coluna '{col_name}'. Mantendo originais.")
        return {v: v for v in values}