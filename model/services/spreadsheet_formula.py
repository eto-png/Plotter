"""Avalia um conjunto comum de fórmulas quando o XLSX não salva resultados em cache."""

import ast
import operator
import re
from datetime import datetime

from openpyxl.utils.cell import range_boundaries
from openpyxl.utils.datetime import from_excel


_OPERADORES = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


class FormulaEvaluator:
    """Calcula fórmulas aritméticas e funções comuns de planilhas, em memória."""

    def __init__(self, workbook):
        self.workbook = workbook
        self._cache = {}
        self._em_avaliacao = set()

    @staticmethod
    def _referencias(expressao: str, aba_padrao: str) -> str:
        padrao = re.compile(
            r"(?:(?:'(?P<quoted>[^']+)'|(?P<sheet>[A-Za-z_][\w. ]*))!)?"
            r"(?P<start>\$?[A-Z]{1,3}\$?\d+)"
            r"(?::(?:(?:'(?P<quoted_end>[^']+)'|(?P<sheet_end>[A-Za-z_][\w. ]*))!)?"
            r"(?P<end>\$?[A-Z]{1,3}\$?\d+))?",
            re.IGNORECASE,
        )

        def substituir(match):
            nome_aba = match.group("quoted") or match.group("sheet")
            nome_aba_fim = match.group("quoted_end") or match.group("sheet_end")
            if nome_aba_fim and not nome_aba:
                nome_aba = nome_aba_fim
            nome_aba = nome_aba or aba_padrao
            inicio = match.group("start").replace("$", "").upper()
            fim = match.group("end")
            if fim:
                return f'RANGE("{nome_aba}","{inicio}","{fim.replace("$", "").upper()}")'
            return f'CELL("{nome_aba}","{inicio}")'

        # Não altera referências dentro de textos entre aspas.
        partes = re.split(r'("(?:[^"]|"")*")', expressao)
        for indice in range(0, len(partes), 2):
            partes[indice] = padrao.sub(substituir, partes[indice])
        return "".join(partes)

    def valor_celula(self, aba: str, referencia: str):
        chave = (aba, referencia.replace("$", ""))
        if chave in self._cache:
            return self._cache[chave]
        if chave in self._em_avaliacao:
            return None

        self._em_avaliacao.add(chave)
        try:
            celula = self.workbook[aba][chave[1]]
            valor = celula.value
            if isinstance(valor, str) and valor.startswith("="):
                valor = self.avaliar(valor[1:], aba)
            self._cache[chave] = valor
            return valor
        finally:
            self._em_avaliacao.discard(chave)

    def _intervalo(self, aba: str, endereco: str) -> list:
        limites = range_boundaries(endereco)
        min_col, min_row, max_col, max_row = limites
        return [
            self.valor_celula(aba, self.workbook[aba].cell(linha, coluna).coordinate)
            for linha in range(min_row, max_row + 1)
            for coluna in range(min_col, max_col + 1)
        ]

    @staticmethod
    def _numero(valor):
        if valor is None or valor == "":
            return 0
        if isinstance(valor, bool):
            return int(valor)
        return valor

    @staticmethod
    def _achatar(valores):
        for valor in valores:
            if isinstance(valor, list):
                yield from FormulaEvaluator._achatar(valor)
            else:
                yield valor

    def _chamada(self, nome: str, nos: list, aba: str):
        nome = nome.upper()
        if nome == "IF":
            condicao = self._avaliar_no(nos[0], aba)
            return self._avaliar_no(nos[1] if condicao else nos[2], aba)

        args = [self._avaliar_no(no, aba) for no in nos]
        if nome == "CELL":
            return self.valor_celula(args[0], args[1])
        if nome == "RANGE":
            return self._intervalo(args[0], f"{args[1]}:{args[2]}")
        if nome == "SUM":
            valores = self._achatar(args)
            return sum(
                self._numero(valor)
                for valor in valores
                if isinstance(valor, (int, float, bool)) or valor in (None, "")
            )
        if nome == "AVERAGE":
            nums = [v for v in self._achatar(args) if isinstance(v, (int, float)) and not isinstance(v, bool)]
            return sum(nums) / len(nums) if nums else 0
        if nome == "COUNTIF":
            faixa = list(self._achatar([args[0]]))
            criterio = str(args[1])
            comparador = re.match(r"^(<=|>=|<>|=|<|>)(.*)$", criterio)
            op, esperado = (comparador.groups() if comparador else ("=", criterio))
            comparacoes = {"=": operator.eq, "<>": operator.ne, "<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge}
            def conta(valor):
                alvo = esperado
                if isinstance(valor, (int, float)):
                    try:
                        alvo = float(esperado)
                    except ValueError:
                        return False
                return comparacoes[op](valor, alvo)
            return sum(1 for valor in faixa if valor is not None and conta(valor))
        if nome == "TEXT":
            valor, formato = args[0], str(args[1]).lower()
            if isinstance(valor, (int, float)) and any(ch in formato for ch in ("d", "y")):
                valor = from_excel(valor)
            if isinstance(valor, (datetime,)) and "y" in formato:
                return valor.strftime("%m/%Y") if "mm" in formato else valor.strftime("%Y")
            return str(valor)
        if nome == "IFERROR":
            return args[0] if args[0] is not None else args[1]
        raise ValueError(f"Função não suportada: {nome}")

    def _avaliar_no(self, no, aba: str):
        if isinstance(no, ast.Constant):
            return no.value
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Name):
            return self._chamada(no.func.id, no.args, aba)
        if isinstance(no, ast.BinOp) and type(no.op) in _OPERADORES:
            esquerda = self._numero(self._avaliar_no(no.left, aba))
            direita = self._numero(self._avaliar_no(no.right, aba))
            return _OPERADORES[type(no.op)](esquerda, direita)
        if isinstance(no, ast.UnaryOp) and type(no.op) in _OPERADORES:
            return _OPERADORES[type(no.op)](self._numero(self._avaliar_no(no.operand, aba)))
        if isinstance(no, ast.Compare):
            esquerda = self._avaliar_no(no.left, aba)
            for op, comp in zip(no.ops, no.comparators):
                direita = self._avaliar_no(comp, aba)
                if type(op) not in _OPERADORES or not _OPERADORES[type(op)](esquerda, direita):
                    return False
                esquerda = direita
            return True
        raise ValueError("Expressão de fórmula não suportada")

    def avaliar(self, formula: str, aba: str):
        expressao = self._referencias(formula, aba)
        expressao = expressao.replace("<>", "!=")
        expressao = re.sub(r"(?<![<>=!])=(?!=)", "==", expressao)
        expressao = expressao.replace("^", "**")
        arvore = ast.parse(expressao, mode="eval")
        return self._avaliar_no(arvore.body, aba)

