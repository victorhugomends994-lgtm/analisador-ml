#!/usr/bin/env python3
"""
Analisador de produtos do Mercado Livre com IA (foco: pesquisa para revenda).

Fluxo:
  1. Autentica na API oficial do Mercado Livre (OAuth, client_credentials)
  2. Busca anúncios para o termo informado
  3. Calcula estatísticas de preço, demanda, concorrência e margem
  4. (Opcional) Pede para o Claude escrever um relatório com recomendações
  5. Salva CSV + relatório em Markdown

Uso:
  python ml_analyzer.py "fone bluetooth" --custo 35
"""

import argparse
import csv
import json
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime

import requests

API = "https://api.mercadolibre.com"
MODELO_IA = "claude-sonnet-5-5"


# --------------------------------------------------------------------------
# Acesso à API do Mercado Livre
# --------------------------------------------------------------------------
def obter_token(app_id: str, client_secret: str) -> str:
    resp = requests.post(
        f"{API}/oauth/token",
        headers={"accept": "application/json", "content-type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "client_credentials",
            "client_id": app_id,
            "client_secret": client_secret,
        },
        timeout=30,
    )
    if resp.status_code != 200:
        sys.exit(f"Falha ao autenticar no Mercado Livre ({resp.status_code}): {resp.text}")
    return resp.json()["access_token"]


def buscar_anuncios(termo: str, token: str, site: str, maximo: int):
    """Retorna (lista_de_anuncios, total_de_resultados_no_site)."""
    headers = {"Authorization": f"Bearer {token}"}
    anuncios, total, offset = [], 0, 0
    while len(anuncios) < maximo:
        limite = min(50, maximo - len(anuncios))
        resp = requests.get(
            f"{API}/sites/{site}/search",
            headers=headers,
            params={"q": termo, "limit": limite, "offset": offset},
            timeout=30,
        )
        if resp.status_code == 403:
            sys.exit(
                "A API recusou a busca (403). Confira se o seu app no painel de "
                "desenvolvedores do Mercado Livre está ativo e com as permissões de leitura."
            )
        if resp.status_code != 200:
            sys.exit(f"Erro na busca ({resp.status_code}): {resp.text}")
        dados = resp.json()
        resultados = dados.get("results", [])
        total = dados.get("paging", {}).get("total", total)
        if not resultados:
            break
        anuncios.extend(resultados)
        offset += len(resultados)
    return anuncios[:maximo], total


def normalizar(item: dict) -> dict:
    vendedor = item.get("seller") or {}
    reputacao = (vendedor.get("seller_reputation") or {})
    envio = item.get("shipping") or {}
    return {
        "id": item.get("id"),
        "titulo": item.get("title"),
        "preco": float(item.get("price") or 0),
        "vendidos": int(item.get("sold_quantity") or 0),
        "disponivel": int(item.get("available_quantity") or 0),
        "condicao": item.get("condition"),
        "tipo_anuncio": item.get("listing_type_id"),
        "frete_gratis": bool(envio.get("free_shipping")),
        "loja_oficial": bool(item.get("official_store_id")),
        "vendedor_id": vendedor.get("id"),
        "vendedor": vendedor.get("nickname"),
        "nivel_vendedor": reputacao.get("power_seller_status"),
        "link": item.get("permalink"),
    }


# --------------------------------------------------------------------------
# Análise
# --------------------------------------------------------------------------
def calcular_margem(preco, custo, taxa_pct, taxa_fixa, frete):
    """Lucro unitário estimado ao vender por `preco`."""
    comissao = preco * taxa_pct / 100
    fixa = taxa_fixa if preco < 79 else 0.0  # tarifa fixa vale para itens baratos
    lucro = preco - comissao - fixa - frete - custo
    return lucro, (lucro / preco if preco else 0.0)


def analisar(itens, total_site, args):
    precos = [i["preco"] for i in itens if i["preco"] > 0]
    if not precos:
        sys.exit("Nenhum anúncio com preço válido foi encontrado.")

    vendidos_total = sum(i["vendidos"] for i in itens)
    faturamento = sum(i["preco"] * i["vendidos"] for i in itens)

    por_vendedor = defaultdict(lambda: {"anuncios": 0, "vendidos": 0, "faturamento": 0.0})
    for i in itens:
        chave = i["vendedor"] or str(i["vendedor_id"])
        por_vendedor[chave]["anuncios"] += 1
        por_vendedor[chave]["vendidos"] += i["vendidos"]
        por_vendedor[chave]["faturamento"] += i["preco"] * i["vendidos"]
    ranking = sorted(por_vendedor.items(), key=lambda kv: kv[1]["faturamento"], reverse=True)
    top3_fat = sum(v["faturamento"] for _, v in ranking[:3])
    concentracao_top3 = top3_fat / faturamento if faturamento else 0.0

    n = len(itens)
    qs = statistics.quantiles(precos, n=4) if len(precos) >= 4 else [min(precos), statistics.median(precos), max(precos)]
    stats = {
        "termo": args.termo,
        "anuncios_analisados": n,
        "total_resultados_no_site": total_site,
        "preco_min": min(precos),
        "preco_q1": qs[0],
        "preco_mediana": statistics.median(precos),
        "preco_q3": qs[-1],
        "preco_max": max(precos),
        "preco_medio": statistics.mean(precos),
        "unidades_vendidas_amostra": vendidos_total,
        "faturamento_estimado_amostra": faturamento,
        "pct_frete_gratis": sum(i["frete_gratis"] for i in itens) / n,
        "pct_loja_oficial": sum(i["loja_oficial"] for i in itens) / n,
        "pct_novos": sum(i["condicao"] == "new" for i in itens) / n,
        "vendedores_distintos": len(por_vendedor),
        "concentracao_top3_vendedores": concentracao_top3,
        "top_vendedores": [
            {"vendedor": nome, **dados} for nome, dados in ranking[:5]
        ],
    }

    # Margem no preço-alvo (mediana por padrão)
    preco_alvo = args.preco or stats["preco_mediana"]
    stats["preco_alvo"] = preco_alvo
    if args.custo is not None:
        lucro, margem = calcular_margem(preco_alvo, args.custo, args.taxa_ml, args.taxa_fixa, args.frete)
        stats["custo_informado"] = args.custo
        stats["lucro_unitario_estimado"] = lucro
        stats["margem_estimada"] = margem

    stats["pontuacao_oportunidade"] = pontuar(stats)
    return stats


def pontuar(s):
    """Heurística 0-100: demanda (40) + concorrência (30) + margem (30)."""
    demanda = min(s["unidades_vendidas_amostra"] / 5000, 1.0) * 40
    concorrencia = (1 - s["concentracao_top3_vendedores"]) * 30
    if "margem_estimada" in s:
        margem = max(0.0, min(s["margem_estimada"] / 0.30, 1.0)) * 30
    else:
        margem = 15.0  # neutro quando o custo não foi informado
    return round(demanda + concorrencia + margem, 1)


# --------------------------------------------------------------------------
# Saídas
# --------------------------------------------------------------------------
def brl(v):
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def imprimir_resumo(s):
    print("\n" + "=" * 60)
    print(f" Análise: {s['termo']}")
    print("=" * 60)
    print(f" Anúncios analisados : {s['anuncios_analisados']} (de {s['total_resultados_no_site']} no site)")
    print(f" Preço mín / mediana / máx : {brl(s['preco_min'])} / {brl(s['preco_mediana'])} / {brl(s['preco_max'])}")
    print(f" Unidades vendidas (amostra): {s['unidades_vendidas_amostra']}")
    print(f" Faturamento estimado       : {brl(s['faturamento_estimado_amostra'])}")
    print(f" Vendedores distintos       : {s['vendedores_distintos']}")
    print(f" Concentração top 3         : {s['concentracao_top3_vendedores']:.0%}")
    print(f" Frete grátis               : {s['pct_frete_gratis']:.0%}")
    print(f" Lojas oficiais             : {s['pct_loja_oficial']:.0%}")
    if "margem_estimada" in s:
        print(f" Preço-alvo                 : {brl(s['preco_alvo'])}")
        print(f" Lucro unitário estimado    : {brl(s['lucro_unitario_estimado'])} ({s['margem_estimada']:.0%})")
    print(f" PONTUAÇÃO DE OPORTUNIDADE  : {s['pontuacao_oportunidade']}/100")
    print("=" * 60)


def salvar_csv(itens, caminho):
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(itens[0].keys()))
        w.writeheader()
        w.writerows(itens)


def analise_ia(stats, itens, chave_api):
    try:
        import anthropic
    except ImportError:
        return "_Pacote `anthropic` não instalado; análise de IA ignorada._"

    top = sorted(itens, key=lambda i: i["vendidos"], reverse=True)[:15]
    amostra = [
        {k: i[k] for k in ("titulo", "preco", "vendidos", "frete_gratis", "loja_oficial", "vendedor")}
        for i in top
    ]
    prompt = f"""Você é um consultor especialista em e-commerce e revenda no Mercado Livre Brasil.
Analise os dados abaixo (coletados da API oficial) para alguém que quer REVENDER este produto.

ESTATÍSTICAS:
{json.dumps(stats, ensure_ascii=False, indent=2)}

15 ANÚNCIOS MAIS VENDIDOS:
{json.dumps(amostra, ensure_ascii=False, indent=2)}

Escreva um relatório em português do Brasil, em Markdown, com estas seções:
1. Veredito (vale a pena entrar? sim / não / depende) em 2-3 frases
2. Demanda e concorrência
3. Estratégia de preço sugerida (faixa e por quê)
4. Riscos (margem apertada, domínio de poucos vendedores, lojas oficiais, etc.)
5. Próximos passos práticos (3 a 5 itens)

Seja direto, use só os números fornecidos e deixe claro quando algo é estimativa.
Lembre que "vendidos" é um acumulado histórico do anúncio, não vendas mensais."""

    cliente = anthropic.Anthropic(api_key=chave_api)
    resp = cliente.messages.create(
        model=MODELO_IA,
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.content[0].text



# --------------------------------------------------------------------------
# Configuração e modo interativo (para uso com duplo clique / .exe)
# --------------------------------------------------------------------------
def pasta_do_app():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_PATH = os.path.join(pasta_do_app(), "config.json")
CHAVES = ("ML_APP_ID", "ML_CLIENT_SECRET", "ANTHROPIC_API_KEY")


def carregar_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            for k, v in json.load(f).items():
                if v:
                    os.environ.setdefault(k, v)
    except (FileNotFoundError, json.JSONDecodeError):
        pass


def salvar_config(novos):
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            atual = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        atual = {}
    atual.update({k: v for k, v in novos.items() if v})
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(atual, f, indent=2)


def perguntar(texto, tipo=str, padrao=None):
    while True:
        sufixo = f" [{padrao}]" if padrao is not None else ""
        r = input(f"{texto}{sufixo}: ").strip()
        if not r:
            return padrao
        try:
            return tipo(r.replace(",", ".")) if tipo is float else tipo(r)
        except ValueError:
            print("  Valor inválido, tente de novo.")


def modo_interativo(args):
    print("=" * 60)
    print("  Analisador do Mercado Livre com IA")
    print("=" * 60)
    novos = {}
    if not os.environ.get("ML_APP_ID"):
        print("\nPrimeira vez: informe suas credenciais (ficam salvas em config.json).")
        novos["ML_APP_ID"] = perguntar("App ID do Mercado Livre")
        novos["ML_CLIENT_SECRET"] = perguntar("Secret Key do Mercado Livre")
    if not os.environ.get("ANTHROPIC_API_KEY") and "ANTHROPIC_API_KEY" not in novos:
        k = perguntar("Chave da Anthropic para análise com IA (Enter para pular)")
        novos["ANTHROPIC_API_KEY"] = k
    for k, v in novos.items():
        if v:
            os.environ[k] = v
    if novos:
        salvar_config(novos)

    args.termo = perguntar("\nO que você quer pesquisar? (ex.: fone bluetooth)")
    while not args.termo:
        args.termo = perguntar("Digite um produto ou nicho")
    args.custo = perguntar("Seu custo por unidade em R$ (Enter para pular)", float)
    if args.custo is not None:
        args.frete = perguntar("Frete por sua conta em R$", float, 0.0)
        args.preco = perguntar("Preço de venda planejado (Enter = mediana do mercado)", float)
    args.maximo = perguntar("Quantos anúncios analisar", int, 100)
    print()
    return args

# --------------------------------------------------------------------------
# Programa principal
# --------------------------------------------------------------------------
def executar():
    p = argparse.ArgumentParser(description="Analisa um nicho/produto no Mercado Livre para revenda.")
    p.add_argument("termo", nargs="?", help="produto ou nicho a pesquisar, ex.: 'fone bluetooth'")
    p.add_argument("--maximo", type=int, default=100, help="máximo de anúncios a analisar (padrão 100)")
    p.add_argument("--site", default="MLB", help="site do Mercado Livre (padrão MLB = Brasil)")
    p.add_argument("--custo", type=float, help="seu custo por unidade (R$) para calcular a margem")
    p.add_argument("--preco", type=float, help="preço de venda planejado (padrão: mediana do mercado)")
    p.add_argument("--taxa-ml", type=float, default=14.0, help="comissão do ML em %% (padrão 14, confira a sua categoria)")
    p.add_argument("--taxa-fixa", type=float, default=6.5, help="tarifa fixa para itens < R$79 (padrão 6,50; confira)")
    p.add_argument("--frete", type=float, default=0.0, help="custo de frete por sua conta (R$)")
    p.add_argument("--sem-ia", action="store_true", help="não gerar o relatório com IA")
    p.add_argument("--saida", default="relatorios", help="pasta de saída (padrão: relatorios)")
    args = p.parse_args()

    carregar_config()
    interativo = not args.termo
    if interativo:
        args = modo_interativo(args)

    app_id = os.environ.get("ML_APP_ID")
    secret = os.environ.get("ML_CLIENT_SECRET")
    if not app_id or not secret:
        sys.exit("Defina as variáveis de ambiente ML_APP_ID e ML_CLIENT_SECRET (veja o README).")

    print("Autenticando no Mercado Livre...")
    token = obter_token(app_id, secret)

    print(f"Buscando até {args.maximo} anúncios para '{args.termo}'...")
    brutos, total = buscar_anuncios(args.termo, token, args.site, args.maximo)
    if not brutos:
        sys.exit("Nenhum anúncio encontrado para esse termo.")
    itens = [normalizar(i) for i in brutos]

    stats = analisar(itens, total, args)
    imprimir_resumo(stats)

    os.makedirs(args.saida, exist_ok=True)
    base = f"{args.termo.strip().replace(' ', '_')[:40]}_{datetime.now():%Y%m%d_%H%M}"
    caminho_csv = os.path.join(args.saida, f"{base}.csv")
    salvar_csv(itens, caminho_csv)

    relatorio = f"# Análise: {args.termo}\n\n_Gerado em {datetime.now():%d/%m/%Y %H:%M}_\n\n"
    relatorio += "## Números\n\n```json\n" + json.dumps(stats, ensure_ascii=False, indent=2) + "\n```\n\n"

    chave_ia = os.environ.get("ANTHROPIC_API_KEY")
    if not args.sem_ia and chave_ia:
        print("Gerando análise com IA...")
        texto = analise_ia(stats, itens, chave_ia)
        relatorio += "## Análise da IA\n\n" + texto + "\n"
        print("\n" + texto)
    elif not args.sem_ia:
        print("\n(ANTHROPIC_API_KEY não definida: pulando a análise de IA.)")

    caminho_md = os.path.join(args.saida, f"{base}.md")
    with open(caminho_md, "w", encoding="utf-8") as f:
        f.write(relatorio)
    print(f"\nArquivos salvos em: {caminho_csv} e {caminho_md}")


def main():
    try:
        executar()
    except SystemExit as e:
        if e.code not in (0, None):
            print(f"\nERRO: {e.code}")
        _pausar()
        sys.exit(e.code if isinstance(e.code, int) else 1)
    except Exception as e:  # noqa: BLE001
        print(f"\nErro inesperado: {e}")
        _pausar()
        sys.exit(1)
    _pausar()


def _pausar():
    """Mantém a janela aberta quando iniciado por duplo clique."""
    if getattr(sys, "frozen", False) or len(sys.argv) == 1:
        try:
            input("\nPressione Enter para sair...")
        except EOFError:
            pass


if __name__ == "__main__":
    main()
