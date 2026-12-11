# Analisador de produtos do Mercado Livre com IA

App de linha de comando que pesquisa um produto/nicho no Mercado Livre pela **API oficial**, calcula preço, demanda, concorrência e margem de revenda, e gera um relatório com recomendações escrito pelo Claude.

## Atalho rápido (Windows)

- **`iniciar.bat`**: duplo clique. Instala as dependências na primeira vez e abre o app com perguntas na tela. Suas chaves ficam salvas em `config.json`.
- **`gerar_exe.bat`**: duplo clique para criar o `AnalisadorML.exe` (usa o PyInstaller). Depois é só abrir o `.exe`, sem precisar do Python. O `config.json` fica ao lado dele.

Se você abrir o app sem informar o produto, ele entra no modo interativo e pergunta tudo. Os comandos abaixo continuam funcionando para uso avançado.

## 1. Instalar

```bash
pip install -r requirements.txt
```

## 2. Credenciais

**Mercado Livre** (obrigatório): crie um app em https://developers.mercadolivre.com.br/ (painel "Minhas aplicações") e copie o App ID e a Secret Key.

**Claude** (opcional, para o relatório com IA): crie uma chave em https://console.anthropic.com/.

```bash
# Linux / macOS
export ML_APP_ID="seu_app_id"
export ML_CLIENT_SECRET="sua_secret"
export ANTHROPIC_API_KEY="sua_chave"

# Windows (PowerShell)
$env:ML_APP_ID="seu_app_id"
$env:ML_CLIENT_SECRET="sua_secret"
$env:ANTHROPIC_API_KEY="sua_chave"
```

## 3. Usar

```bash
# análise básica
python ml_analyzer.py "fone bluetooth"

# com seu custo, para calcular lucro e margem
python ml_analyzer.py "fone bluetooth" --custo 35

# preço de venda planejado, frete por sua conta e mais anúncios
python ml_analyzer.py "garrafa térmica" --custo 28 --preco 89.90 --frete 12 --maximo 200

# sem IA (só números)
python ml_analyzer.py "mouse gamer" --sem-ia
```

Os resultados vão para a pasta `relatorios/`: um `.csv` com todos os anúncios e um `.md` com números + análise da IA.

## O que ele calcula

- Preço mínimo, quartis, mediana e máximo
- Unidades vendidas e faturamento estimado da amostra
- Concentração das vendas nos 3 maiores vendedores (concorrência)
- % de frete grátis e de lojas oficiais
- Lucro e margem por unidade (se você informar `--custo`)
- **Pontuação de oportunidade (0-100)**: heurística simples = demanda (40) + concorrência (30) + margem (30)

## Avisos importantes

- `--taxa-ml` (14%) e `--taxa-fixa` (R$ 6,50) são valores **aproximados**. A comissão varia por categoria e tipo de anúncio; confira a tabela atual do Mercado Livre e ajuste.
- `sold_quantity` é o acumulado histórico do anúncio, não as vendas do mês. Trate o faturamento como ordem de grandeza.
- A API pode limitar ou omitir alguns campos dependendo das permissões do seu app. Se a busca retornar erro 403, revise o status e as permissões do app no painel de desenvolvedores.
- Use apenas a API oficial e respeite os termos de uso do Mercado Livre.
