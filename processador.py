import pandas as pd
import re

MESES_PT = {
    "01":"Janeiro","02":"Fevereiro","03":"Marco","04":"Abril",
    "05":"Maio","06":"Junho","07":"Julho","08":"Agosto",
    "09":"Setembro","10":"Outubro","11":"Novembro","12":"Dezembro"
}

def _parse_valor(serie):
    """Converte valores monetarios brasileiros (virgula decimal) ou americanos (ponto decimal) para float."""
    def converter(v):
        if pd.isna(v) or str(v).strip() in ("", "nan", "-"):
            return 0.0
        s = str(v).strip()
        s = s.replace("R$", "").replace(" ", "")
        # Formato brasileiro: 1.234,56
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".")
        # Apenas virgula: 17,57 -> 17.57
        elif "," in s:
            s = s.replace(",", ".")
        # Apenas ponto: ja esta correto (9.9)
        try:
            return abs(float(s))
        except Exception:
            return 0.0
    return serie.apply(converter)

def normalizar_endereco(s):
    if not s or str(s).strip() in ("", "nan"):
        return ""
    s = str(s).split(",")[0].strip().upper()
    s = re.sub(r"^(RUA|AV\.?|AVENIDA|R\.|AL\.?|ALAMEDA)\s+", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()

# --- Leitura ---

def ler_dashboard(arquivo):
    df = pd.read_excel(arquivo, header=4)
    df = df[df["TRANSPORTADORA"].notna() & (df["LOJA"] != "LOJA")].copy()
    df["DATA SOLICITACAO"] = pd.to_datetime(df["DATA SOLICITAÇÃO"], dayfirst=True, errors="coerce")
    df["VALOR_DASH"] = _parse_valor(df["TOTAL FINAL (R$)"])
    return df

def ler_99(arquivo):
    return pd.read_csv(arquivo, dtype=str)


def ler_lalamove(arquivo):
    df = pd.read_excel(arquivo, header=9, dtype=str)
    df = df[df["ORDER ID"].notna() & (df["ORDER ID"] != "ORDER ID")].copy()
    return df


# --- Filtro ---

def filtrar_periodo(df, mes, quinzena):
    yyyy, mm = int(mes[:4]), int(mes[5:7])
    df = df[
        (df["DATA SOLICITACAO"].dt.year == yyyy) &
        (df["DATA SOLICITACAO"].dt.month == mm)
    ].copy()
    if quinzena == "1":
        df = df[df["DATA SOLICITACAO"].dt.day <= 15]
    elif quinzena == "2":
        df = df[df["DATA SOLICITACAO"].dt.day > 15]
    return df

# --- Cruzamentos ---

def cruzar_99(dash, df99):
    dash = dash[dash["TRANSPORTADORA"].astype(str).str.upper().str.strip().isin(["99 ENTREGAS", "99 POP"])].copy()
    df99 = df99.copy()
    df99["VALOR_TRANSP"] = _parse_valor(df99.get("Preco", df99.get("Preço", pd.Series(dtype=str))))
    cols = ["ID do pedido externo", "VALOR_TRANSP"]
    for c in ["Endereco de coleta", "Endereco de entrega", "Endereço de coleta", "Endereço de entrega"]:
        if c in df99.columns:
            cols.append(c)
    # Remove linhas sem chave de cruzamento: sem isso, o merge casa NaN com NaN
    # (toda linha do dash sem N° Sol. PSD com toda linha do 99 sem ID do pedido
    # externo), multiplicando o total cobrado por dezenas de vezes.
    chave99 = df99[list(dict.fromkeys(cols))]
    chave99 = chave99[chave99["ID do pedido externo"].notna() & (chave99["ID do pedido externo"].str.strip() != "")]
    merged = dash.merge(chave99, left_on="N° Sol. PSD", right_on="ID do pedido externo", how="left", validate="many_to_one")
    merged["ENDERECO_COLETA"]  = merged.get("Endereço de coleta", merged.get("Endereco de coleta", ""))
    merged["ENDERECO_ENTREGA"] = merged.get("Endereço de entrega", merged.get("Endereco de entrega", ""))
    return _calcular(merged)


def cruzar_lalamove(dash, dflala):
    dash = dash[dash["TRANSPORTADORA"].astype(str).str.upper().str.strip() == "LALAMOVE"].copy()
    dflala = dflala.copy()
    dflala["VALOR_TRANSP"] = _parse_valor(dflala.get("FINAL CHARGE", pd.Series(dtype=str)))
    cols = ["ORDER ID", "VALOR_TRANSP"]
    for c in ["PICK-UP ADDRESSES", "MID-STOP / DROP-OFF ADDRESS"]:
        if c in dflala.columns:
            cols.append(c)
    # Mesma correção aplicada em cruzar_99: evita casar linhas sem ORDER ID
    # com linhas sem N° Sol. PSD e inflar o valor cobrado.
    chavelala = dflala[list(dict.fromkeys(cols))]
    chavelala = chavelala[chavelala["ORDER ID"].notna() & (chavelala["ORDER ID"].str.strip() != "")]
    merged = dash.merge(chavelala, left_on="N° Sol. PSD", right_on="ORDER ID", how="left", validate="many_to_one")
    merged["ENDERECO_COLETA"]  = merged.get("PICK-UP ADDRESSES", "")
    merged["ENDERECO_ENTREGA"] = merged.get("MID-STOP / DROP-OFF ADDRESS", "")
    return _calcular(merged)


# --- Calculo ---

def _calcular(df):
    df = df.copy()
    df["VALOR_TRANSP"]   = df["VALOR_TRANSP"].fillna(0.0)
    df["ENCONTRADO"]     = df["VALOR_TRANSP"] > 0
    df["DIVERGENCIA"]    = (df["VALOR_DASH"] - df["VALOR_TRANSP"]).round(2)
    sit = df["SITUAÇÃO"].astype(str).str.upper()
    df["CANCELADO"]      = sit.str.contains("CANCELADO")
    df["CANCELADO_TAXA"] = df["CANCELADO"] & (df["VALOR_DASH"] > 0)
    df["QUINZENA"]       = df["DATA SOLICITACAO"].dt.day.apply(lambda d: "1a" if d <= 15 else "2a")
    return df

# --- Resumo ---

def resumo_por_ambiente(df):
    ambientes = df["AMBIENTE"].dropna().unique()
    registros = []
    for amb in ambientes:
        sub = df[df["AMBIENTE"] == amb]
        q1  = sub[sub["QUINZENA"] == "1a"]
        q2  = sub[sub["QUINZENA"] == "2a"]
        val_portal = round(sub["VALOR_DASH"].sum(), 2)
        val_transp = round(sub["VALOR_TRANSP"].sum(), 2)
        registros.append({
            "AMBIENTE":      amb,
            "Acionamentos":  len(sub),
            "Finalizados":   int(sub["SITUAÇÃO"].astype(str).str.upper().str.contains("FINALIZADO").sum()),
            "Cancelados":    int(sub["CANCELADO"].sum()),
            "Canc com Taxa": int(sub["CANCELADO_TAXA"].sum()),
            "Valor Portal":  val_portal,
            "Valor Transp":  val_transp,
            "1a Quinzena":   round(q1["VALOR_DASH"].sum(), 2),
            "Sol 1a Q":      len(q1),
            "2a Quinzena":   round(q2["VALOR_DASH"].sum(), 2),
            "Sol 2a Q":      len(q2),
            "Divergencia":   round(val_portal - val_transp, 2),
        })
    resumo = pd.DataFrame(registros)
    return resumo.sort_values("Acionamentos", ascending=False).reset_index(drop=True)
