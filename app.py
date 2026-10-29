import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import timedelta
from processador import (
    ler_dashboard, ler_99, ler_lalamove,
    filtrar_periodo, cruzar_99, cruzar_lalamove,
    resumo_por_ambiente, normalizar_endereco, MESES_PT
)

st.set_page_config(page_title="Conciliacao PSD - Ativmob", page_icon="📦", layout="wide")

# --- Session state para manter dados apos processar ---
if "carriers" not in st.session_state:
    st.session_state.carriers = {}
if "status" not in st.session_state:
    st.session_state.status = []
if "resultado_label" not in st.session_state:
    st.session_state.resultado_label = ""

def fmt_brl(v):
    try:
        return "R$ {:_.2f}".format(float(v)).replace("_", ".").replace(".", ",", 1).replace(",", ".", 1)
    except Exception:
        return "R$ 0,00"

def fmt_brl2(v):
    """Formata como R$ 1.234,56"""
    try:
        f = float(v)
        inteiro = int(abs(f))
        decimal = round(abs(f) - inteiro, 2)
        s_int = "{:,}".format(inteiro).replace(",", ".")
        s_dec = "{:02d}".format(round(decimal * 100))
        sinal = "-" if f < 0 else ""
        return f"{sinal}R$ {s_int},{s_dec}"
    except Exception:
        return "R$ 0,00"

# --- Sidebar ---
with st.sidebar:
    st.title("📦 Conciliacao PSD")
    st.caption("Ativmob")
    st.divider()
    st.subheader("Periodo")
    mes = st.text_input("Mes (AAAA-MM)", value=pd.Timestamp.now().strftime("%Y-%m"))
    quinzena = st.selectbox(
        "Quinzena",
        options=["both", "1", "2"],
        format_func=lambda x: {"both": "Ambas", "1": "1a (dias 1-15)", "2": "2a (dias 16-31)"}[x]
    )
    st.divider()
    st.subheader("Planilhas")
    f_dash = st.file_uploader("Dashboard Ativmob (.xlsx)", type=["xlsx","xls"])
    f_99   = st.file_uploader("99 Entregas (.csv)",        type=["csv"])
    f_lala = st.file_uploader("Lalamove (.xlsx)",          type=["xlsx","xls"])
    processar = st.button("Processar Conciliacao", use_container_width=True, type="primary")

# --- Processar ---
if processar:
    st.session_state.carriers = {}  # limpar dados anteriores
    if not f_dash:
        st.sidebar.error("Carregue o Dashboard primeiro.")
    else:
        with st.spinner("Processando..."):
            try:
                dash_full = ler_dashboard(f_dash)
                dash = filtrar_periodo(dash_full, mes, quinzena)
            except Exception as e:
                st.error(f"Erro ao ler Dashboard: {e}")
                st.stop()

            carriers = {}
            for nome, arquivo, fn_ler, fn_cruzar in [
                ("99 Entregas",   f_99,   ler_99,       cruzar_99),
                ("Lalamove",      f_lala, ler_lalamove, cruzar_lalamove),
            ]:
                if arquivo:
                    try:
                        carriers[nome] = fn_cruzar(dash, fn_ler(arquivo))
                    except Exception as e:
                        st.warning(f"Erro em {nome}: {e}")

            mes_label = MESES_PT.get(mes[5:7], mes[5:7])
            q_label = {"both":"Mes completo","1":"1a Quinzena","2":"2a Quinzena"}[quinzena]
            st.session_state.carriers = carriers
            status = []
            if not carriers:
                status.append(("warning", "Nenhuma transportadora processada. Carregue a planilha da 99 e/ou da Lalamove na barra lateral e clique em Processar de novo."))
            for nome_c, df_c in carriers.items():
                status.append(("success", f"{nome_c}: {len(df_c)} registros, {int(df_c['ENCONTRADO'].sum())} conciliados."))
            st.session_state.status = status
            st.session_state.resultado_label = f"{mes_label} {mes[:4]} - {q_label}"
            st.session_state.mes = mes
            st.session_state.quinzena = quinzena


# --- Dashboard Ativmob (independente da conciliacao) ---
if f_dash:
    try:
        f_dash.seek(0)
        dash_all = ler_dashboard(f_dash)
        dash_mes = filtrar_periodo(dash_all, mes, "both")
    except Exception as e:
        st.error(f"Erro ao exibir Dashboard: {e}")
        dash_mes = None

    if dash_mes is not None:
        st.header(f"Dashboard Ativmob — {MESES_PT.get(mes[5:7], mes[5:7])} {mes[:4]}")
        if dash_mes.empty:
            st.info(f"Nenhum registro do dashboard em {mes}.")
        else:
            # Valores das duas quinzenas (mes inteiro, independe do filtro de quinzena)
            d1 = dash_mes[dash_mes["DATA SOLICITACAO"].dt.day <= 15]
            d2 = dash_mes[dash_mes["DATA SOLICITACAO"].dt.day > 15]
            cq1, cq2 = st.columns(2)
            for col, sub, titulo in [(cq1, d1, "1a Quinzena (dias 1 a 15)"),
                                     (cq2, d2, "2a Quinzena (dias 16 a 31)")]:
                with col:
                    st.subheader(titulo)
                    m1, m2 = st.columns(2)
                    m1.metric("Registros", len(sub))
                    m2.metric("Valor Dashboard", fmt_brl2(sub["VALOR_DASH"].sum()))

            # Selecao de periodo para verificacao
            datas = dash_mes["DATA SOLICITACAO"].dropna().dt.date
            dmin, dmax = datas.min(), datas.max()
            padrao = (dmin, dmax)  # periodo total da planilha
            periodo = st.date_input(
                "Periodo para visualizar",
                value=padrao, min_value=dmin, max_value=dmax,
                format="DD/MM/YYYY", key=f"dash_periodo_{dmin}_{dmax}",
            )
            if isinstance(periodo, (tuple, list)):
                if len(periodo) == 2:
                    ini, fim = periodo
                elif len(periodo) == 1:
                    ini = fim = periodo[0]
                else:
                    ini, fim = padrao
            else:
                ini = fim = periodo

            sel = dash_mes[(dash_mes["DATA SOLICITACAO"].dt.date >= ini) &
                           (dash_mes["DATA SOLICITACAO"].dt.date <= fim)].copy()

            s1, s2 = st.columns(2)
            s1.metric("Registros no periodo", len(sel))
            s2.metric("Valor no periodo", fmt_brl2(sel["VALOR_DASH"].sum()))

            aba_det, aba_res = st.tabs(["Detalhe do periodo", "Resumo por ambiente e transportadora"])

            with aba_res:
                agrupar = st.radio("Agrupar por", ["1 dia", "2 dias"], horizontal=True, key="dash_agr")
                passo = 1 if agrupar == "1 dia" else 2
                tmp = sel.copy()
                tmp["TRANSP"] = tmp["TRANSPORTADORA"].astype(str).str.upper().str.strip()
                tmp["CANC"] = tmp["SITUAÇÃO"].astype(str).str.upper().str.contains("CANCELADO")
                tmp["DATA_D"] = tmp["DATA SOLICITACAO"].dt.normalize()

                if tmp.empty:
                    st.info("Nenhum registro no periodo selecionado.")
                else:
                    base = tmp["DATA_D"].min()
                    fim_geral = tmp["DATA_D"].max()
                    tmp["BLOCO_INI"] = base + pd.to_timedelta(
                        ((tmp["DATA_D"] - base).dt.days // passo) * passo, unit="D")
                    tmp["BLOCO_FIM"] = (tmp["BLOCO_INI"] + pd.to_timedelta(passo - 1, unit="D")).clip(upper=fim_geral)
                    ini_txt = tmp["BLOCO_INI"].dt.strftime("%d/%m/%Y")
                    fim_txt = tmp["BLOCO_FIM"].dt.strftime("%d/%m/%Y")
                    tmp["PERIODO"] = ini_txt if passo == 1 else ini_txt + " a " + fim_txt

                    resumo_p = (
                        tmp.groupby(["BLOCO_INI", "PERIODO", "AMBIENTE", "TRANSP"], dropna=False)
                           .agg(Acionamentos=("VALOR_DASH", "size"),
                                Cancelados=("CANC", "sum"),
                                Valor=("VALOR_DASH", "sum"))
                           .reset_index()
                           .sort_values(["BLOCO_INI", "AMBIENTE", "TRANSP"])
                    )
                    resumo_p["Cancelados"] = resumo_p["Cancelados"].astype(int)

                    partes = []
                    for (_, rotulo), g in resumo_p.groupby(["BLOCO_INI", "PERIODO"], sort=True):
                        g = g.drop(columns=["BLOCO_INI"]).rename(columns={"AMBIENTE": "Ambiente", "TRANSP": "Transportadora"})
                        partes.append(g)
                        partes.append(pd.DataFrame([{
                            "PERIODO": rotulo, "Ambiente": "SUBTOTAL", "Transportadora": "",
                            "Acionamentos": int(g["Acionamentos"].sum()),
                            "Cancelados": int(g["Cancelados"].sum()),
                            "Valor": float(g["Valor"].sum()),
                        }]))
                    partes.append(pd.DataFrame([{
                        "PERIODO": "TOTAL", "Ambiente": "", "Transportadora": "",
                        "Acionamentos": int(resumo_p["Acionamentos"].sum()),
                        "Cancelados": int(resumo_p["Cancelados"].sum()),
                        "Valor": float(resumo_p["Valor"].sum()),
                    }]))
                    exportar = pd.concat(partes, ignore_index=True).rename(columns={"PERIODO": "Periodo"})
                    exibir = exportar.copy()
                    exibir["Valor"] = exibir["Valor"].apply(fmt_brl2)
                    st.dataframe(exibir, use_container_width=True, hide_index=True)
                    st.download_button(
                        "Exportar Resumo do periodo CSV",
                        exportar.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
                        f"resumo_dashboard_{agrupar.replace(' ', '')}_{ini}_{fim}.csv",
                        key="dl_resumo_dash",
                    )

            with aba_det:
                mapa = {
                    "AMBIENTE": "Ambiente",
                    "TRANSPORTADORA": "Transportadora",
                    "N° Sol. PSD": "N Sol PSD",
                    "DATA SOLICITACAO": "Data",
                    "SITUAÇÃO": "Situacao",
                }
                cols_ok = [c for c in mapa if c in sel.columns]
                tabela = sel[cols_ok].rename(columns=mapa).copy()
                tabela["Valor Dashboard"] = sel["VALOR_DASH"].apply(fmt_brl2)
                if "Data" in tabela.columns:
                    tabela["Data"] = tabela["Data"].dt.strftime("%d/%m/%Y")
                st.dataframe(tabela, use_container_width=True, hide_index=True)
                st.caption(f"{len(sel)} registros exibidos")
                st.download_button(
                    "Exportar Dashboard do periodo CSV",
                    tabela.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
                    f"dashboard_{ini}_{fim}.csv",
                    key="dl_dash_periodo",
                )
            st.divider()

# --- Exibir resultados (persiste mesmo sem reprocessar) ---
CARRIERS = st.session_state.carriers

for tipo_s, msg_s in st.session_state.get("status", []):
    if tipo_s == "success":
        st.success(msg_s)
    else:
        st.warning(msg_s)

if not CARRIERS:
    st.title("📦 Conciliacao PSD — Ativmob")
    st.info("Carregue as planilhas na barra lateral e clique em **Processar Conciliacao**.")
    st.stop()

st.title(f"Conciliacao PSD — {st.session_state.resultado_label}")

# Metricas gerais
total_reg = sum(len(df) for df in CARRIERS.values())
total_enc = sum(int(df["ENCONTRADO"].sum()) for df in CARRIERS.values())
total_div = sum(int((df["ENCONTRADO"] & (df["DIVERGENCIA"].abs() > 0.01)).sum()) for df in CARRIERS.values())
total_val = sum(df["VALOR_DASH"].sum() if "VALOR_DASH" in df.columns else df["TOTAL FINAL (R$)"].sum() for df in CARRIERS.values())

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total registros",  total_reg)
c2.metric("Conciliados",      total_enc, f"{int(total_enc/total_reg*100)}%" if total_reg else "0%")
c3.metric("Nao encontrados",  total_reg - total_enc)
c4.metric("Com divergencia",  total_div)
c5.metric("Total dashboard",  fmt_brl2(total_val))
st.divider()

# Abas por transportadora
abas = st.tabs(list(CARRIERS.keys()))
for aba, (nome, df) in zip(abas, CARRIERS.items()):
    with aba:
        tab_concil, tab_analise = st.tabs(["Conciliacao", "Analise"])

        # --- ABA CONCILIACAO ---
        with tab_concil:
            q1 = df[df["QUINZENA"] == "1a"]
            q2 = df[df["QUINZENA"] == "2a"]

            col1, col2 = st.columns(2)
            for col, qdf, qtitle in [(col1, q1, "1a Quinzena - dias 1 a 15"),
                                      (col2, q2, "2a Quinzena - dias 16 a 31")]:
                with col:
                    st.markdown(f"**{qtitle}**")
                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Acionamentos", len(qdf))
                    m2.metric("Finalizados",  int(qdf["SITUAÇÃO"].astype(str).str.upper().str.contains("FINALIZADO").sum()))
                    m3.metric("Cancelados",   int(qdf["CANCELADO"].sum()))
                    m4.metric("Canc c/ taxa", int(qdf["CANCELADO_TAXA"].sum()))
                    st.metric("Valor Dashboard", fmt_brl2(qdf["VALOR_DASH"].sum() if "VALOR_DASH" in qdf.columns else qdf["TOTAL FINAL (R$)"].sum()))
                    if qdf["VALOR_TRANSP"].sum() > 0:
                        st.metric("Valor Transportadora", fmt_brl2(qdf["VALOR_TRANSP"].sum()))

            st.divider()

            # Resumo por ambiente
            st.markdown("#### Resumo por Ambiente")
            resumo = resumo_por_ambiente(df)

            # Formatar colunas de valor para exibicao
            resumo_display = resumo.copy()
            for col in ["Valor Portal","Valor Transp","1a Quinzena","2a Quinzena","Divergencia"]:
                if col in resumo_display.columns:
                    resumo_display[col] = resumo_display[col].apply(fmt_brl2)

            st.dataframe(resumo_display, use_container_width=True, hide_index=True)
            st.download_button(
                "Exportar Resumo CSV",
                resumo.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
                f"resumo_{nome.replace(' ','_')}_{st.session_state.get('mes','')}.csv",
                key=f"dl_resumo_{nome}"
            )

            st.divider()

            # Detalhamento com filtros
            st.markdown("#### Detalhamento por Pedido")
            with st.expander("Filtros", expanded=True):
                col_a, col_b, col_c, col_d = st.columns(4)
                ambientes = ["Todos"] + sorted(df["AMBIENTE"].dropna().unique().tolist())
                f_amb = col_a.selectbox("Ambiente", ambientes, key=f"amb_{nome}")
                f_d1  = col_b.date_input("Data inicio", value=None, key=f"d1_{nome}")
                f_d2  = col_c.date_input("Data fim",    value=None, key=f"d2_{nome}")
                f_sit = col_d.selectbox("Situacao",
                    ["Todas","Finalizados","Cancelados","Canc com taxa","Nao encontrados"],
                    key=f"sit_{nome}"
                )

            det = df.copy()
            if f_amb != "Todos":
                det = det[det["AMBIENTE"] == f_amb]
            col_data_det = "DATA SOLICITACAO" if "DATA SOLICITACAO" in det.columns else "DATA SOLICITAÇÃO"
            if f_d1:
                det = det[det[col_data_det].dt.date >= f_d1]
            if f_d2:
                det = det[det[col_data_det].dt.date <= f_d2]
            if f_sit == "Finalizados":
                det = det[det["SITUAÇÃO"].astype(str).str.upper().str.contains("FINALIZADO")]
            elif f_sit == "Cancelados":
                det = det[det["CANCELADO"]]
            elif f_sit == "Canc com taxa":
                det = det[det["CANCELADO_TAXA"]]
            elif f_sit == "Nao encontrados":
                det = det[~det["ENCONTRADO"]]

            # Selecionar e renomear colunas para exibicao
            col_data_key = "DATA SOLICITACAO" if "DATA SOLICITACAO" in det.columns else "DATA SOLICITAÇÃO"
            colunas_map = {
                "N° Sol. PSD":  "N Sol PSD",
                "AMBIENTE":     "Ambiente",
                col_data_key:   "Data",
                "QUINZENA":     "Quinzena",
                "SITUAÇÃO":     "Situacao",
                "VALOR_DASH":   "Valor Dashboard",
                "VALOR_TRANSP": "Valor Transp",
                "DIVERGENCIA":  "Divergencia",
                "ENCONTRADO":   "Encontrado",
            }
            colunas_ok = {k:v for k,v in colunas_map.items() if k in det.columns}
            det_display = det[list(colunas_ok.keys())].rename(columns=colunas_ok).copy()
            for col in ["Valor Dashboard","Valor Transp","Divergencia"]:
                if col in det_display.columns:
                    det_display[col] = det_display[col].apply(fmt_brl2)

            st.dataframe(det_display, use_container_width=True, hide_index=True)
            st.caption(f"{len(det)} registros exibidos")
            st.download_button(
                "Exportar Detalhes CSV",
                det[list(colunas_ok.keys())].rename(columns=colunas_ok).to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
                f"detalhes_{nome.replace(' ','_')}_{st.session_state.get('mes','')}.csv",
                key=f"dl_det_{nome}"
            )

        # --- ABA ANALISE ---
        with tab_analise:
            resumo_g = resumo_por_ambiente(df).head(15)
            metrica = st.selectbox(
                "Exibir no grafico",
                ["Acionamentos","Finalizados","Cancelados","Valor Portal"],
                key=f"met_{nome}"
            )
            if metrica in resumo_g.columns:
                fig_amb = px.bar(
                    resumo_g, x="AMBIENTE", y=metrica,
                    color=metrica, color_continuous_scale="Blues",
                    title=f"Acionamentos por Ambiente - {nome} (Top 15)"
                )
                fig_amb.update_layout(showlegend=False, xaxis_tickangle=-35,
                                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_amb, use_container_width=True)

            col_g1, col_g2 = st.columns(2)
            with col_g1:
                df_day = df.copy()
                df_day["DIA"] = df_day["DATA SOLICITACAO"] if "DATA SOLICITACAO" in df_day.columns else df_day["DATA SOLICITAÇÃO"].dt.strftime("%d/%m")
                evolucao = df_day.groupby("DIA").agg(
                    Total=("N° Sol. PSD","count"),
                    Cancelados=("CANCELADO","sum")
                ).reset_index()
                fig_day = px.line(evolucao, x="DIA", y=["Total","Cancelados"],
                                  title="Evolucao Diaria", markers=True)
                fig_day.update_layout(plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_day, use_container_width=True)

            with col_g2:
                sit_counts = df["SITUAÇÃO"].value_counts().reset_index()
                sit_counts.columns = ["Situacao","Quantidade"]
                fig_sit = px.pie(sit_counts, names="Situacao", values="Quantidade",
                                 title="Distribuicao por Situacao", hole=0.4)
                fig_sit.update_layout(paper_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_sit, use_container_width=True)

            col_e1, col_e2 = st.columns(2)
            for col, campo, cor, titulo in [
                (col_e1, "ENDERECO_COLETA",  "Blues",  "Coletas mais frequentes"),
                (col_e2, "ENDERECO_ENTREGA", "Greens", "Entregas mais frequentes"),
            ]:
                if campo in df.columns:
                    freq = (
                        df[campo].dropna()
                        .apply(normalizar_endereco)
                        .replace("", pd.NA).dropna()
                        .value_counts().head(10).reset_index()
                    )
                    freq.columns = ["Endereco","Pedidos"]
                    if not freq.empty:
                        fig = px.bar(freq, x="Pedidos", y="Endereco", orientation="h",
                                     color="Pedidos", color_continuous_scale=cor, title=titulo)
                        fig.update_layout(yaxis={"categoryorder":"total ascending"},
                                          plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                                          showlegend=False)
                        col.plotly_chart(fig, use_container_width=True)
