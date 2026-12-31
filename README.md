# LLMs que contam histórias de Dwarf Fortress

Material para replicar o estudo **"Uma LLM consegue contar uma história de Dwarf Fortress?"**.
Três narradores (Claude Opus, GPT-6.3 Astra e Llama 3.1 8B local) escreveram 27 histórias sobre a
fortaleza Närastesh a partir de três entradas, e dois juízes LLM (Claude e GPT) avaliaram as histórias
às cegas, contra uma ficha de fatos montada a partir dos registros do jogo.

| Condição | Arquivo | O que é |
|---|---|---|
| A. Dados puros | `estudo/entrada-A.txt` | gamelog com linhas idênticas consecutivas condensadas (14.985 → 850 linhas) |
| B. Dados tratados pelo agente de extração | `estudo/entrada-B.md` | história extraída do save, com cada linha citando o evento ou aviso de origem |
| C. Dados tratados + story sifting | `estudo/entrada-C.md` | dossiê do sifter: três histórias em fatos atômicos com fonte |

## Estrutura

```
dados/                      registros do jogo (Dwarf Fortress v0.53.17)
  narastesh.gamelog.txt       gamelog bruto (cp437)
  narastesh.json              extração do save (tedfa-history.lua)
  narastesh.works.json        obras e imagens (tedfa-works.lua)
extracao/
  dfhack/                     scripts DFHack que leem o save
  tedfa/history.py            organiza a extração no relatório da condição B
  tedfa/sifting.py            story sifting (padrões no estilo Winnow, ordenação Select the Unexpected)
estudo/
  condensar_gamelog.py        gera a entrada A
  entrada-A.txt, entrada-B.md, entrada-C.md
  instrucao-narracao.md       prompt de sistema dos narradores
  instrucao-juiz.md           questionário dos juízes LLM
  montar_ficha.py             gera ficha-de-fatos.md (referência dos juízes)
  modelos.json                narradores e juízes (sem chaves)
  estudo_comum.py             chamadas aos modelos e registro de custos
  narrar.py                   gera historias/<narrador>-<condição>-<n>.md
  julgar.py                   sorteia os códigos cegos e roda os juízes
  analisar.py                 reproduz as tabelas e os testes
  historias/                  as 27 histórias
  cegas/, gabarito-codigos.json   histórias com código cego e o gabarito
  julgamentos/                respostas dos juízes (claude, gpt; llama falhou como juiz)
  custos.csv                  tokens, custo estimado e duração de cada chamada
  resultados/                 saída de analisar.py
  questionario-humano/        script do Google Forms e gabarito das versões
```

## Como replicar

Requisitos: Python 3.10+, `pip install -r requirements.txt`, e os narradores que quiser usar:
[Claude Code](https://docs.claude.com/en/docs/claude-code/overview) (`claude`), Codex CLI (`codex`) e
[LM Studio](https://lmstudio.ai) com Llama 3.1 8B Instruct Q4_K_M carregado com Context Length de 100000.
Nenhuma chave de API fica no repositório: os CLIs usam o login de cada um, e qualquer chave deve ir
numa variável de ambiente indicada em `chave_env` no `modelos.json`.

1. **Entradas** (já incluídas; para refazê-las):
   ```
   cd estudo
   python condensar_gamelog.py ../dados/narastesh.gamelog.txt entrada-A.txt
   cd ../extracao
   python -m tedfa.history ../dados/narastesh.json --gamelog ../dados/narastesh.gamelog.txt --works ../dados/narastesh.works.json --out ../estudo/entrada-B.md
   python -m tedfa.sifting ../dados/narastesh.json --out ../estudo/sifting   # gera sifting.md = entrada C
   cd ../estudo && python montar_ficha.py
   ```
2. **Narração:** `python narrar.py` (pula histórias que já existem; `--narradores`, `--condicoes`, `--amostras`).
3. **Julgamento:** `python julgar.py --cegar` e depois `python julgar.py --juizes claude gpt`.
4. **Análise:** `python analisar.py` grava `resultados/resumo.md`.

Para refazer do zero, apague `historias/`, `cegas/`, `julgamentos/` e `custos.csv` antes do passo 2.
Os modelos usam a temperatura padrão de cada provedor, então novas rodadas não repetem os textos palavra por palavra.

## Avaliação humana

Questionário aberto (anônimo, 6 histórias, as mesmas 12 afirmações Likert dos juízes), em duas versões com
as histórias em ordem invertida:

- Versão 1: https://docs.google.com/forms/d/1ViDHJI63_kwT8h4uRCnutnR0F0OgoM6ArNAz9YKFhFA/viewform
- Versão 2: https://docs.google.com/forms/d/1jVU1mn3Aj45TZPZ9606d9NbEba-omEAHW3OhILFa6wQ/viewform

`questionario-humano/criar_formularios.gs` recria os formulários no Google Apps Script, e
`gabarito-formulario.json` diz qual história está em cada posição de cada versão.

## Observações

- A condensação do gamelog na condição A foi um tratamento que se mostrou necessário (14.052 das 14.985 linhas eram a mesma mensagem) e é feita fora do pipeline de extração.
- O Gemini foi planejado como quarto narrador, mas ficou de fora por restrições de acesso durante o estudo.
- O Llama também foi testado como juiz, mas conferiu afirmações copiadas da ficha em vez da história e entrou em loop; ficou fora da análise (o julgamento está em `julgamentos/llama/`).
