import matplotlib
matplotlib.use("Agg")

import yfinance as yf
import pandas as pd
import matplotlib.pyplot as plt
import os
import math
import html as html_lib
from datetime import date, datetime, timedelta

# ==================================================
# CONFIGURAÇÃO
# ==================================================
arquivo_portfolio = "portfolio.xlsx"
short_window = 20
long_window = 50
pasta_plots = "plots"
arquivo_dashboard = "index.html"

# Simulação: R$ 1.000,00 independentes para cada ativo, nos últimos 12 meses.
capital_por_ativo = 1000.00
periodo_simulacao_anos = 1

# Custos proporcionais por operação. Ex.: 0.001 = 0,10% por compra/venda.
# Mantido em zero para mostrar inicialmente o resultado bruto.
custo_operacao = 0.0

# A compra/venda é executada na abertura do pregão seguinte ao sinal.
# São negociadas unidades inteiras; eventual saldo permanece em caixa sem rendimento.

os.makedirs(pasta_plots, exist_ok=True)


# ==================================================
def normalizar_ticker(ticker):
    ticker = str(ticker).strip().upper()
    if not ticker.endswith(".SA"):
        ticker += ".SA"
    return ticker


def preparar_colunas(df):
    """Normaliza as colunas retornadas pelo yfinance (inclusive MultiIndex)."""
    if isinstance(df.columns, pd.MultiIndex):
        # Em download de um único ticker, o campo OHLC costuma estar no primeiro nível.
        df.columns = df.columns.get_level_values(0)
    df = df.loc[:, ~df.columns.duplicated()]
    return df


def formatar_brl(valor):
    if valor is None or pd.isna(valor):
        return "—"
    texto = f"R$ {valor:,.2f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_pct(valor):
    if valor is None or pd.isna(valor):
        return "—"
    return f"{valor:.2f}%".replace(".", ",")


def calcular_drawdown(curva):
    if not curva:
        return 0.0
    serie = pd.Series(curva, dtype=float)
    picos = serie.cummax()
    drawdowns = (serie / picos - 1.0) * 100.0
    return float(drawdowns.min())


def simular_ativo(df, ticker):
    """Simula cruzamentos MM20/MM50 com execução na abertura seguinte."""
    capital_inicial = capital_por_ativo
    if df.empty or not {"Open", "Close"}.issubset(df.columns):
        return {
            "ticker": ticker, "capital": capital_inicial, "final": capital_inicial,
            "lucro": 0.0, "retorno": 0.0, "buyhold_final": capital_inicial,
            "buyhold_lucro": 0.0, "buyhold_retorno": 0.0,
            "compras": 0, "vendas": 0, "drawdown": 0.0,
            "situacao": "Sem dados suficientes"
        }

    ultimo_dia = df.index[-1]
    inicio = ultimo_dia - pd.DateOffset(years=periodo_simulacao_anos)
    inicio_pos = int(df.index.searchsorted(inicio))
    # Mantém um pregão anterior ao início apenas para identificar um cruzamento
    # ocorrido no primeiro dia do período. A carteira começa zerada no início.
    pos_base = max(0, inicio_pos - 1)
    periodo = df.iloc[pos_base:].copy()
    pos_inicio_periodo = inicio_pos - pos_base

    if len(periodo) - pos_inicio_periodo < 2:
        return {
            "ticker": ticker, "capital": capital_inicial, "final": capital_inicial,
            "lucro": 0.0, "retorno": 0.0, "buyhold_final": capital_inicial,
            "buyhold_lucro": 0.0, "buyhold_retorno": 0.0,
            "compras": 0, "vendas": 0, "drawdown": 0.0,
            "situacao": "Histórico insuficiente"
        }

    caixa = capital_inicial
    quantidade = 0
    compras = 0
    vendas = 0
    curva = [capital_inicial]

    # O sinal é conhecido no fechamento do pregão anterior e executado na abertura atual.
    # Só são considerados sinais cujo fechamento ocorreu dentro do período de 1 ano.
    for i in range(pos_inicio_periodo + 1, len(periodo)):
        if i < 2:
            # Não há dois fechamentos anteriores para confirmar um cruzamento.
            fechamento = float(periodo["Close"].iloc[i])
            curva.append(caixa + quantidade * fechamento)
            continue
        dia_anterior_ao_sinal = periodo.iloc[i - 2]
        dia_sinal = periodo.iloc[i - 1]
        dia_execucao = periodo.iloc[i]
        preco_abertura = float(dia_execucao["Open"])

        if pd.notna(preco_abertura) and preco_abertura > 0:
            mm20_anterior = float(dia_anterior_ao_sinal["MM20"])
            mm50_anterior = float(dia_anterior_ao_sinal["MM50"])
            mm20_sinal = float(dia_sinal["MM20"])
            mm50_sinal = float(dia_sinal["MM50"])
            compra = mm20_anterior <= mm50_anterior and mm20_sinal > mm50_sinal
            venda = mm20_anterior >= mm50_anterior and mm20_sinal < mm50_sinal

            if compra and quantidade == 0:
                preco_compra = preco_abertura * (1 + custo_operacao)
                unidades = math.floor(caixa / preco_compra)
                if unidades > 0:
                    quantidade = unidades
                    caixa -= unidades * preco_compra
                    compras += 1

            elif venda and quantidade > 0:
                preco_venda = preco_abertura * (1 - custo_operacao)
                caixa += quantidade * preco_venda
                quantidade = 0
                vendas += 1

        fechamento = float(dia_execucao["Close"])
        curva.append(caixa + quantidade * fechamento)

    preco_final = float(periodo["Close"].iloc[-1])
    patrimonio_final = caixa + quantidade * preco_final
    lucro = patrimonio_final - capital_inicial
    retorno = (lucro / capital_inicial) * 100.0

    # Referência Buy & Hold: compra no primeiro pregão do período e mantém até o fim.
    preco_entrada = float(periodo["Open"].iloc[pos_inicio_periodo])
    if pd.isna(preco_entrada) or preco_entrada <= 0:
        preco_entrada = float(periodo["Close"].iloc[pos_inicio_periodo])
    preco_entrada_com_custo = preco_entrada * (1 + custo_operacao)
    qtd_bh = math.floor(capital_inicial / preco_entrada_com_custo)
    caixa_bh = capital_inicial - qtd_bh * preco_entrada_com_custo
    valor_final_bh = caixa_bh + qtd_bh * preco_final * (1 - custo_operacao)
    lucro_bh = valor_final_bh - capital_inicial
    retorno_bh = (lucro_bh / capital_inicial) * 100.0

    return {
        "ticker": ticker,
        "capital": capital_inicial,
        "final": patrimonio_final,
        "lucro": lucro,
        "retorno": retorno,
        "buyhold_final": valor_final_bh,
        "buyhold_lucro": lucro_bh,
        "buyhold_retorno": retorno_bh,
        "compras": compras,
        "vendas": vendas,
        "drawdown": calcular_drawdown(curva),
        "situacao": "OK"
    }


# ==================================================
# LEITURA DA CARTEIRA
# ==================================================
portfolio = pd.read_excel(arquivo_portfolio)
if "ticker" not in portfolio.columns:
    raise ValueError("A planilha portfolio.xlsx precisa conter uma coluna chamada 'ticker'.")

portfolio["ticker"] = portfolio["ticker"].apply(normalizar_ticker)
portfolio = portfolio.dropna(subset=["ticker"]).drop_duplicates(subset=["ticker"])

resumo = []
resultados_simulacao = []
html = f"""
<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dashboard do Portfólio</title>
<style>
body {{ font-family: Arial, sans-serif; background:#f4f6f8; color:#222; margin:0; padding:12px; }}
h1, h2 {{ text-align:center; }}
.card {{ background:white; padding:20px; margin:20px auto; width:92%; border-radius:8px; box-shadow:0 2px 6px rgba(0,0,0,.12); overflow-x:auto; }}
.buy {{ color:#1b5e20; font-weight:bold; }}
.sell {{ color:#b71c1c; font-weight:bold; }}
.ok {{ color:#333; }}
table {{ border-collapse:collapse; width:96%; margin:20px auto; background:white; }}
th, td {{ padding:9px 8px; border:1px solid #ccc; text-align:center; white-space:nowrap; }}
th {{ background:#e0e0e0; }}
img {{ max-width:100%; height:auto; }}
.note {{ text-align:center; color:#555; font-size:13px; line-height:1.5; }}
.kpis {{ display:flex; flex-wrap:wrap; justify-content:center; gap:12px; margin:18px auto; width:96%; }}
.kpi {{ background:#fff; padding:14px 20px; border-radius:8px; box-shadow:0 2px 6px rgba(0,0,0,.10); min-width:170px; text-align:center; }}
.kpi strong {{ display:block; font-size:20px; margin-top:6px; }}
.positive {{ color:#1b5e20; }} .negative {{ color:#b71c1c; }}
@media (max-width:700px) {{ body {{ padding:4px; }} .card {{ width:96%; padding:10px; }} table {{ font-size:12px; }} th,td {{ padding:6px 4px; }} }}
</style>
</head>
<body>
<h1>📊 Dashboard do Portfólio</h1>
<p class="note">Atualizado em: {date.today().strftime('%d/%m/%Y')}</p>
"""

# ==================================================
# PROCESSAMENTO DOS ATIVOS
# ==================================================
for _, row in portfolio.iterrows():
    ticker = row["ticker"]
    ticker_html = html_lib.escape(ticker)

    try:
        # Mantém o histórico gráfico original desde 2018; a simulação usa somente o último ano.
        df = yf.download(
            ticker,
            start="2018-01-01",
            auto_adjust=True,
            progress=False,
            threads=False
        )
        df = preparar_colunas(df)

        if df.empty or not {"Close", "Open"}.issubset(df.columns):
            raise ValueError("Yahoo Finance não retornou dados OHLC suficientes.")

        df = df[["Open", "Close"]].copy().dropna()
        df = df[(df["Close"] > 0) & (df["Open"] > 0)]
        if len(df) < long_window + 10:
            raise ValueError("Histórico insuficiente para calcular MM20/MM50.")

        df["MM20"] = df["Close"].rolling(short_window).mean()
        df["MM50"] = df["Close"].rolling(long_window).mean()
        df.dropna(subset=["MM20", "MM50"], inplace=True)

        if len(df) < 2:
            raise ValueError("Não há dados suficientes após o cálculo das médias.")

        # Cruzamentos em todo o histórico baixado, preservando a lógica do dashboard original.
        buy_x, buy_y, sell_x, sell_y = [], [], [], []
        eventos = []
        for i in range(1, len(df)):
            mm20_ant = float(df["MM20"].iloc[i - 1])
            mm50_ant = float(df["MM50"].iloc[i - 1])
            mm20_atual = float(df["MM20"].iloc[i])
            mm50_atual = float(df["MM50"].iloc[i])
            preco_sinal = float(df["Close"].iloc[i])

            if mm20_ant <= mm50_ant and mm20_atual > mm50_atual:
                buy_x.append(df.index[i])
                buy_y.append(preco_sinal)
                eventos.append({"tipo": "COMPRA", "data": df.index[i], "preco": preco_sinal})
            elif mm20_ant >= mm50_ant and mm20_atual < mm50_atual:
                sell_x.append(df.index[i])
                sell_y.append(preco_sinal)
                eventos.append({"tipo": "VENDA", "data": df.index[i], "preco": preco_sinal})

        ultimo_alerta = eventos[-1] if eventos else None

        ontem = df.iloc[-2]
        hoje = df.iloc[-1]
        if ontem["MM20"] <= ontem["MM50"] and hoje["MM20"] > hoje["MM50"]:
            status = "🟢 COMPRA"
            classe = "buy"
        elif ontem["MM20"] >= ontem["MM50"] and hoje["MM20"] < hoje["MM50"]:
            status = "🔴 VENDA"
            classe = "sell"
        else:
            status = "⚪ NENHUMA AÇÃO"
            classe = "ok"

        preco_atual = float(hoje["Close"])
        if ultimo_alerta:
            alerta_tipo = ultimo_alerta["tipo"]
            alerta_data = pd.Timestamp(ultimo_alerta["data"]).strftime("%d/%m/%Y")
            alerta_preco = float(ultimo_alerta["preco"])
            alerta_preco_txt = formatar_brl(alerta_preco)
        else:
            alerta_tipo = "Nenhum"
            alerta_data = "—"
            alerta_preco = None
            alerta_preco_txt = "—"

        resumo.append({
            "ticker": ticker,
            "preco": preco_atual,
            "status": status,
            "classe": classe,
            "tendencia": "Alta" if hoje["MM20"] > hoje["MM50"] else "Baixa",
            "ultimo_alerta": alerta_tipo,
            "data_alerta": alerta_data,
            "preco_alerta": alerta_preco,
        })

        # Simulação individual: R$ 1.000 por ativo, últimos 12 meses.
        resultado = simular_ativo(df, ticker)
        resultados_simulacao.append(resultado)

        # Gráfico (mantém os marcadores de compra e venda do dashboard original).
        plt.figure(figsize=(12, 5))
        plt.plot(df.index, df["Close"], label="Preço", linewidth=2)
        plt.plot(df.index, df["MM20"], label="MM20", linestyle="--")
        plt.plot(df.index, df["MM50"], label="MM50", linestyle="--")
        plt.scatter(buy_x, buy_y, marker="^", color="green", s=120, label="Compra", zorder=5)
        plt.scatter(sell_x, sell_y, marker="v", color="red", s=120, label="Venda", zorder=5)
        plt.legend()
        plt.grid(True, alpha=0.3)
        plt.tight_layout()
        nome_plot = f"{ticker}.png"
        plt.savefig(os.path.join(pasta_plots, nome_plot), dpi=160)
        plt.close()

        html += f"""
        <div class="card">
          <h2>{ticker_html}</h2>
          <p>Valor mais recente: <strong>{formatar_brl(preco_atual)}</strong></p>
          <p class="{classe}">Sinal atual: {html_lib.escape(status)}</p>
          <p>Último alerta: <strong>{alerta_tipo}</strong> em {alerta_data} — preço no disparo: <strong>{alerta_preco_txt}</strong></p>
          <img src="{pasta_plots}/{html_lib.escape(nome_plot)}" alt="Gráfico de {ticker_html}">
        </div>
        """

    except Exception as erro:
        print(f"Erro ao processar {ticker}: {erro}")
        resumo.append({
            "ticker": ticker, "preco": None, "status": "⚠️ SEM DADOS",
            "classe": "ok", "tendencia": "—", "ultimo_alerta": "—",
            "data_alerta": "—", "preco_alerta": None,
        })
        resultados_simulacao.append({
            "ticker": ticker, "capital": capital_por_ativo, "final": capital_por_ativo,
            "lucro": 0.0, "retorno": 0.0, "buyhold_final": capital_por_ativo,
            "buyhold_lucro": 0.0, "buyhold_retorno": 0.0,
            "compras": 0, "vendas": 0, "drawdown": 0.0,
            "situacao": "Sem dados"
        })
        html += f"""
        <div class="card">
          <h2>{ticker_html}</h2>
          <p>Não foi possível obter dados suficientes para este ativo.</p>
        </div>
        """

# ==================================================
# RESUMO EXECUTIVO
# ==================================================
ordem_status = {"🔴 VENDA": 0, "🟢 COMPRA": 1, "⚪ NENHUMA AÇÃO": 2}
resumo.sort(key=lambda x: ordem_status.get(x["status"], 99))

tabela_resumo = """
<div class="card">
<h2>📌 Resumo Executivo</h2>
<table>
<tr>
  <th>Ticker</th>
  <th>Valor mais recente do ativo</th>
  <th>Sinal atual</th>
  <th>Tendência</th>
  <th>Último alerta</th>
  <th>Data do alerta</th>
  <th>Valor no disparo do alerta</th>
</tr>
"""

for r in resumo:
    tabela_resumo += f"""
    <tr>
      <td>{html_lib.escape(r['ticker'])}</td>
      <td>{formatar_brl(r['preco'])}</td>
      <td class="{r['classe']}">{html_lib.escape(r['status'])}</td>
      <td>{html_lib.escape(r['tendencia'])}</td>
      <td>{html_lib.escape(r['ultimo_alerta'])}</td>
      <td>{html_lib.escape(r['data_alerta'])}</td>
      <td>{formatar_brl(r['preco_alerta'])}</td>
    </tr>
    """

tabela_resumo += "</table></div>"
html = html.replace("</h1>", "</h1>" + tabela_resumo, 1)

# ==================================================
# RESULTADO CONSOLIDADO DA SIMULAÇÃO
# ==================================================
capital_total = sum(r["capital"] for r in resultados_simulacao)
patrimonio_total = sum(r["final"] for r in resultados_simulacao)
lucro_total = patrimonio_total - capital_total
retorno_total = (lucro_total / capital_total * 100.0) if capital_total else 0.0
buyhold_total = sum(r["buyhold_final"] for r in resultados_simulacao)
lucro_buyhold_total = buyhold_total - capital_total
retorno_buyhold_total = (lucro_buyhold_total / capital_total * 100.0) if capital_total else 0.0

classe_lucro = "positive" if lucro_total >= 0 else "negative"
classe_bh = "positive" if lucro_buyhold_total >= 0 else "negative"

html += f"""
<div class="card">
<h2>📈 Simulação da estratégia — últimos 12 meses</h2>
<p class="note">Capital inicial de {formatar_brl(capital_por_ativo)} por ativo, total de {formatar_brl(capital_total)} para {len(resultados_simulacao)} ativos. Sinais MM20/MM50 executados na abertura do pregão seguinte. Unidades inteiras; saldo em caixa sem rendimento; custos configurados em {formatar_pct(custo_operacao * 100)} por operação.</p>
<div class="kpis">
  <div class="kpi">Capital inicial<strong>{formatar_brl(capital_total)}</strong></div>
  <div class="kpi">Patrimônio final — estratégia<strong>{formatar_brl(patrimonio_total)}</strong></div>
  <div class="kpi">Lucro/prejuízo — estratégia<strong class="{classe_lucro}">{formatar_brl(lucro_total)} ({formatar_pct(retorno_total)})</strong></div>
  <div class="kpi">Lucro/prejuízo — Buy & Hold<strong class="{classe_bh}">{formatar_brl(lucro_buyhold_total)} ({formatar_pct(retorno_buyhold_total)})</strong></div>
</div>
<table>
<tr>
  <th>Ativo</th>
  <th>Capital inicial</th>
  <th>Patrimônio final</th>
  <th>Lucro/prejuízo</th>
  <th>Retorno</th>
  <th>Buy & Hold — final</th>
  <th>Buy & Hold — retorno</th>
  <th>Compras</th>
  <th>Vendas</th>
  <th>Drawdown máximo</th>
  <th>Situação</th>
</tr>
"""

for r in resultados_simulacao:
    classe = "positive" if r["lucro"] >= 0 else "negative"
    html += f"""
    <tr>
      <td>{html_lib.escape(r['ticker'])}</td>
      <td>{formatar_brl(r['capital'])}</td>
      <td>{formatar_brl(r['final'])}</td>
      <td class="{classe}">{formatar_brl(r['lucro'])}</td>
      <td class="{classe}">{formatar_pct(r['retorno'])}</td>
      <td>{formatar_brl(r['buyhold_final'])}</td>
      <td>{formatar_pct(r['buyhold_retorno'])}</td>
      <td>{r['compras']}</td>
      <td>{r['vendas']}</td>
      <td>{formatar_pct(r['drawdown'])}</td>
      <td>{html_lib.escape(r['situacao'])}</td>
    </tr>
    """

html += """
</table>
<p class="note"><strong>Como interpretar:</strong> o valor no disparo do alerta é o fechamento do pregão em que MM20 cruzou MM50. Na simulação, a ordem só é executada na abertura do pregão seguinte. O valor mais recente é o último fechamento retornado pelo Yahoo Finance, não uma cotação em tempo real.</p>
<p class="note">A comparação Buy & Hold compra no primeiro pregão do período e mantém o ativo até o último fechamento. O drawdown é calculado sobre o patrimônio diário da estratégia, incluindo posições e caixa.</p>
</div>
</body>
</html>
"""

with open(arquivo_dashboard, "w", encoding="utf-8") as f:
    f.write(html)

print("Dashboard gerado com sucesso.")
print(f"Capital inicial simulado: {formatar_brl(capital_total)}")
print(f"Patrimônio final da estratégia: {formatar_brl(patrimonio_total)}")
print(f"Resultado da estratégia: {formatar_brl(lucro_total)} ({formatar_pct(retorno_total)})")
