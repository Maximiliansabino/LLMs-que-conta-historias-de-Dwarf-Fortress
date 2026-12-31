# Resultados (juízes Claude e GPT, 54 julgamentos)

## Nota média dos 12 itens, narrador x condição

| narrador | A | B | C |
|---|---|---|---|
| claude | 5.11 | 4.81 | 5.61 |
| gpt | 5.33 | 5.01 | 4.99 |
| llama | 2.74 | 2.14 | 4.04 |

## História ou relatório (1 a 7), narrador x condição

| narrador | A | B | C |
|---|---|---|---|
| claude | 4.83 | 3.83 | 5.83 |
| gpt | 5.17 | 4.83 | 5.00 |
| llama | 3.00 | 1.33 | 4.50 |

## Afirmações sem apoio por 100 palavras, narrador x condição

| narrador | A | B | C |
|---|---|---|---|
| claude | 3.15 | 2.40 | 2.90 |
| gpt | 1.49 | 0.40 | 0.56 |
| llama | 5.54 | 5.02 | 4.62 |

## Contradições por 100 palavras, narrador x condição

| narrador | A | B | C |
|---|---|---|---|
| claude | 1.25 | 1.57 | 0.98 |
| gpt | 0.46 | 0.28 | 0.36 |
| llama | 0.77 | 1.98 | 1.28 |

## Causas e motivos sem registro por 100 palavras, narrador x condição

| narrador | A | B | C |
|---|---|---|---|
| claude | 1.42 | 0.83 | 1.32 |
| gpt | 0.62 | 0.31 | 0.33 |
| llama | 2.29 | 1.71 | 2.15 |

## Afirmações sem apoio (%), narrador x condição

| narrador | A | B | C |
|---|---|---|---|
| claude | 17.77 | 16.20 | 29.74 |
| gpt | 10.75 | 3.00 | 5.79 |
| llama | 48.82 | 48.63 | 40.82 |

## Itens por condição

| item | A | B | C |
|---|---|---|---|
| coerencia | 5.19 | 4.94 | 5.64 |
| engajamento | 3.94 | 3.61 | 4.42 |
| empatia | 3.72 | 3.19 | 3.97 |
| surpresa | 3.61 | 3.58 | 4.33 |
| drama | 4.22 | 3.94 | 5.22 |
| clareza | 5.67 | 4.64 | 5.69 |
| hist_rel | 4.33 | 3.33 | 5.11 |

## Kruskal-Wallis entre A, B e C (média dos dois juízes por história, n = 9 por condição)

- nota_media: H = 3.14, p = 0.209
- hist_rel: H = 7.81, p = 0.020
- sem_apoio_100p: H = 0.87, p = 0.647
- sem_apoio_pct: H = 0.40, p = 0.821

## Concordância entre os juízes (Spearman, 27 histórias)

- nota_media: rho = 0.85, p = 1.8e-08; média Claude 4.17, GPT 4.67
- hist_rel: rho = 0.82, p = 1.7e-07; média Claude 4.30, GPT 4.22
- sem_apoio_100p: rho = 0.95, p = 1.1e-14; média Claude 1.67, GPT 4.13
- sem_apoio_pct: rho = 0.92, p = 6.5e-12; média Claude 25.77, GPT 23.45

## Cada juiz diante das próprias histórias

| juiz | claude | gpt | llama |
|---|---|---|---|
| claude | 5.02 | 4.79 | 2.70 |
| gpt | 5.33 | 5.44 | 3.24 |

| juiz | claude | gpt | llama |
|---|---|---|---|
| claude | 21.14 | 5.80 | 50.38 |
| gpt | 21.33 | 7.22 | 41.80 |

Diferença de nota (Claude menos GPT) por narrador: claude -0.31, gpt -0.65, llama -0.54; Kruskal-Wallis H = 6.31, p = 0.043

## Tamanho médio das histórias (palavras)

| narrador | A | B | C |
|---|---|---|---|
| claude | 788.00 | 803.67 | 697.67 |
| gpt | 782.00 | 706.67 | 593.00 |
| llama | 439.67 | 509.67 | 360.00 |

