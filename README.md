# 📊 Plotter

**Plotter** é uma aplicação desktop desenvolvida em Python para automatizar a geração de dashboards gerenciais a partir de planilhas de vendas (`.xlsx` e `.csv`), operando **100% offline** com o suporte de Inteligência Artificial local.

---

## 🎓 Trabalho de Conclusão de Curso (TCC)

Este repositório reúne o código-fonte do **Trabalho de Conclusão de Curso (TCC)** intitulado **Plotter**.

O sistema foi idealizado para atender micro, pequenas e médias empresas que não dispõem de analistas de dados ou equipes especializadas em *Business Intelligence* (BI). Diferente de plataformas tradicionais que exigem modelagem manual de dados, configuração de eixos e domínio técnico, o Plotter adota uma abordagem automatizada e *offline-first*: o usuário importa sua planilha de vendas bruta e o sistema higieniza os registros, interpreta o contexto do negócio localmente e constrói um dashboard interativo pronto para análise, preservando a privacidade total das informações comerciais.

---

## ✨ Principais Funcionalidades

* **Ingestão e Higienização Estrutural (`sanitizer.py`):** Leitura agnóstica de planilhas `.csv` (com *fallback* automático de codificação UTF-8/Latin-1) e `.xlsx`, padronizando cabeçalhos para `snake_case`, desduplicando colunas e convertendo moedas (`R$`), percentuais (`%`), números decimais no padrão brasileiro, datas ISO e valores booleanos.
* **Mapeamento e Normalização Semântica via IA Offline (`mapper.py`, `normalizer.py`):** Utilização de modelos LLM locais no formato **GGUF** (`llama-cpp-python` / Qwen 2.5) para mapear colunas dinâmicas ao esquema relacional oficial e consolidar variações ortográficas, siglas e erros de digitação sem conexão com a internet.
* **Classificação de Perfil e Dashboards Declarativos (`profile_classifier.py`, `dashboard_builder.py`):** A IA avalia a estrutura e as amostras da planilha importada para identificar o arquétipo do negócio (`alto_giro`, `atacado_pedidos`, `bens_unicos` ou `grade_variantes`) e montar dinamicamente os KPIs, filtros e gráficos a partir de templates JSON em `static/dashboard_models/`.
* **Consultas Dinâmicas e Filtros Assistidos por IA (`query_builder.py`, `ai_filter_interpreter.py`):** Construção parametrizada de queries SQL com filtros interativos em cascata e interpretação de filtros em linguagem natural executados em *threads* separadas para manter a interface fluida.
* **Persistência Isolada por Dashboard (`banco.py`, `repository.py`):** Adoção do padrão "Documento" no SQLite3, onde cada dashboard gera seu próprio arquivo `.db` relacional independente (`venda`, `produto`, `categoria`, `vendedor`, `localidade`, `lista_produtos` e `lista_categoria`), facilitando backups, portabilidade e isolamento de dados.
* **Interface Desktop Moderna, Exportação e Temas (`view/`, `dashboard_exporter.py`):** Desenvolvida em PySide6 com barra de título customizada, menu lateral retrátil, visualizador de planilhas, gráficos vetoriais próprios, exportação de dashboards, alternância entre temas claro/escuro (`dark.qss` / `light.qss`) e suporte a internacionalização (`locales.py`).

---

## 🏗️ Arquitetura do Sistema

O projeto segue o padrão arquitetural **MVC (Model-View-Controller)** combinado a uma camada de serviços especializados e execução assíncrona via `QThread`:

* **Model (`model/`):** Concentra toda a lógica de dados e regras de negócio sem nenhuma dependência com a interface gráfica, dividida entre persistência relacional (`model/database/banco.py`), entidades de mapeamento, normalização e repositório (`model/entities/`) e serviços de sanitização, classificação de perfil, construção de dashboards, queries e interpretação de filtros por IA (`model/services/`).
* **View (`view/`):** Camada visual construída em PySide6, composta pelas telas principais (`home.py`, `dashboard.py`, `spreadsheet.py`, `loading.py`, `settings.py`) e pelos widgets reutilizáveis em `view/components/` (`charts.py`, `interactives.py`, `sidebar.py`, `switch.py`, `titlebar.py`, `colors.py`).
* **Controller (`controller/`):** Atua como orquestrador entre a interface e o modelo (`dashboard_controller.py`, `ingestion_controller.py`), gerenciando o processamento pesado de ingestão e inferência de IA em segundo plano (`ingestion_thread.py`, `ai_filter_thread.py`).
* **Configurações e Modelos Estáticos (`config/`, `static/`):** Centraliza caminhos absolutos multiplataforma com `pathlib` (`config/paths.py`), dicionários de idiomas (`config/locales.py`) e os contratos JSON dos arquétipos de dashboards (`static/dashboard_models/`).

---

## 📂 Estrutura do Repositório

```text
Plotter/
├── ai/                         # Diretório local para armazenamento dos modelos LLM (.gguf)
├── assets/                     # Recursos visuais e estilização da interface
│   ├── fonts/                  # Tipografia Poppins (Poppins-Regular.ttf, Poppins-Bold.ttf)
│   ├── images/                 # Ícones SVG e logotipos separados por tema (dark/ e light/)
│   └── style/                  # Folhas de estilo Qt (dark.qss, light.qss, style.qss)
├── config/                     # Configurações globais e mapeamento de diretórios
│   ├── __init__.py
│   ├── locales.py              # Dicionários de tradução e localização
│   └── paths.py                # Centralização de caminhos absolutos com pathlib
├── controller/                 # Controladores MVC e threads assíncronas (QThread)
│   ├── ai_filter_thread.py     # Execução em segundo plano dos filtros por IA
│   ├── dashboard_controller.py # Orquestração de eventos e atualização dos dashboards
│   ├── ingestion_controller.py # Controle do fluxo de importação de planilhas
│   └── ingestion_thread.py     # Processamento assíncrono de sanitização e carga no banco
├── model/                      # Camada de dados, IA local, regras de negócio e persistência
│   ├── database/
│   │   └── banco.py            # Gerenciamento de conexões e esquema relacional SQLite
│   ├── entities/
│   │   ├── __init__.py
│   │   ├── mapper.py           # Mapeamento semântico de colunas via IA local
│   │   ├── normalizer.py       # Padronização semântica de valores categóricos via IA
│   │   └── repository.py       # Persistência relacional dos dados no SQLite
│   └── services/
│       ├── ai_filter_interpreter.py # Interpretação de filtros em linguagem natural
│       ├── dashboard_builder.py     # Montagem dinâmica de KPIs, filtros e gráficos
│       ├── dashboard_exporter.py    # Exportação de dashboards gerados
│       ├── profile_classifier.py    # Classificação automática do perfil de negócio
│       ├── query_builder.py         # Construção dinâmica e segura de consultas SQL
│       ├── sanitizer.py             # Higienização estrutural e inferência de tipos
│       └── utilities.py             # Funções utilitárias de apoio aos serviços
├── static/                     # Recursos declarativos estáticos
│   └── dashboard_models/       # Templates JSON dos arquétipos de negócio
│       ├── alto_giro.json
│       ├── atacado_pedidos.json
│       ├── bens_unicos.json
│       └── grade_variantes.json
├── view/                       # Interfaces gráficas e componentes em PySide6
│   ├── components/
│   │   ├── charts.py           # Componentes gráficos customizados
│   │   ├── colors.py           # Paleta de cores dos temas e visualizações
│   │   ├── interactives.py     # Cards de filtros e controles interativos
│   │   ├── sidebar.py          # Barra lateral de navegação
│   │   ├── switch.py           # Componente visual de alternância (toggle)
│   │   └── titlebar.py         # Barra de título customizada da janela
│   ├── dashboard.py            # Tela de exibição e interação do dashboard
│   ├── home.py                 # Tela inicial e importação de arquivos
│   ├── loading.py              # Tela de carregamento durante o processamento
│   ├── settings.py             # Tela de configurações e preferências
│   ├── spreadsheet.py          # Visualizador tabular da planilha importada
│   └── testeIA.py              # Interface auxiliar de validação da IA local
├── .gitignore                  # Regras de exclusão (.venv, caches, bancos .db e modelos .gguf)
├── main.py                     # Ponto de entrada da aplicação desktop
├── requirements.txt            # Dependências Python do projeto
└── setup_ia.py                 # Script automatizado para download do modelo LLM (.gguf)
```

---

## 🛠️ Tecnologias Utilizadas

* **Linguagem:** Python 3.10+
* **Interface Gráfica (GUI):** PySide6 e `darkdetect`
* **Processamento de Dados:** Pandas e OpenPyXL
* **Banco de Dados:** SQLite3 (embutido no Python, com isolamento de um arquivo `.db` por dashboard)
* **Inteligência Artificial Local:** `llama-cpp-python` executando modelos quantizados no formato **GGUF** em CPU
* **Gerenciamento de Caminhos:** `pathlib`

---

## 🚀 Como Executar o Projeto

### 1. Pré-requisitos
Certifique-se de possuir o **Python 3.10** (ou superior) e o **Git** instalados no sistema.

### 2. Clonar o Repositório
```bash
git clone https://github.com/eto-png/Plotter.git
cd Plotter
```

### 3. Criar e Ativar o Ambiente Virtual
**Windows (PowerShell / CMD):**
```powershell
python -m venv .venv
.venv\Scripts\activate
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 4. Instalar as Dependências
Com o ambiente virtual ativado, instale as bibliotecas listadas no `requirements.txt`:
```bash
pip install -r requirements.txt
```

### 5. Baixar o Modelo de IA Offline
Como os arquivos de modelos de linguagem (`.gguf`) possuem tamanho elevado e não são versionados no Git, execute o script de configuração para baixá-lo automaticamente para a pasta `ai/`:
```bash
python setup_ia.py
```

### 6. Executar a Aplicação
```bash
python main.py
```