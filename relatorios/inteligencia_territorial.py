"""Bases territoriais oficiais do ABIR TI: SINESP VDE e Atlas Digital de Desastres.

O módulo mantém uma base SQLite local para que os relatórios não dependam de
consultas externas durante a geração do DOCX. Execute:
    python -m relatorios.inteligencia_territorial --atualizar
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import shutil
import re
import sqlite3
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "relatorios" / "dados_territoriais"
DB_PATH = ROOT / "relatorios" / "base_inteligencia_territorial.db"
DB_GZ_PATH = ROOT / "relatorios" / "base_inteligencia_territorial.db.gz"
ATLAS_DOWNLOADS = "https://atlasdigital.mdr.gov.br/paginas/downloads.xhtml"
SINESP_LISTA = "https://www.gov.br/mj/pt-br/assuntos/sua-seguranca/seguranca-publica/estatistica/download/dnsp-base-de-dados"
SINESP_TEMPLATE = "https://www.gov.br/mj/pt-br/assuntos/sua-seguranca/seguranca-publica/estatistica/download/dnsp-base-de-dados/bancovde-{ano}.xlsx/@@download/file"
USER_AGENT = "ABIR-TI/1.0 (base estatistica territorial; contato institucional)"

def _norm(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")

def _numero(valor):
    if valor is None or str(valor).strip() in ("", "-", "nan", "None"):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip().replace("\u00a0", "").replace("R$", "").replace(" ", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None

def _get_colunas(headers):
    return {_norm(h): h for h in headers}

def _achar(colunas, *termos):
    for termo in termos:
        for normalizado, original in colunas.items():
            if termo in normalizado:
                return original
    return None

def _preparar_banco():
    """Restaura a base compactada do repositório quando necessário."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not DB_PATH.exists() and DB_GZ_PATH.exists():
        with gzip.open(DB_GZ_PATH, "rb") as origem, DB_PATH.open("wb") as destino:
            shutil.copyfileobj(origem, destino, length=1024 * 1024)

def conectar():
    _preparar_banco()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS seguranca_municipio (
            uf TEXT NOT NULL, municipio TEXT NOT NULL, periodo TEXT NOT NULL,
            evento TEXT NOT NULL, total_ocorrencias REAL, total_vitimas REAL,
            abrangencia TEXT, fonte TEXT NOT NULL, url_fonte TEXT NOT NULL,
            coletado_em TEXT NOT NULL,
            PRIMARY KEY (uf, municipio, periodo, evento, fonte)
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS desastres_municipio (
            uf TEXT NOT NULL, municipio TEXT NOT NULL, ano INTEGER NOT NULL,
            tipo_desastre TEXT, mortos REAL, feridos REAL, enfermos REAL,
            desabrigados REAL, desalojados REAL, outros_afetados REAL,
            valor_danos REAL, fonte TEXT NOT NULL, url_fonte TEXT NOT NULL,
            coletado_em TEXT NOT NULL
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS atualizacoes_fontes (
            fonte TEXT PRIMARY KEY, url_fonte TEXT, periodo TEXT,
            registros INTEGER, atualizado_em TEXT, status TEXT, detalhe TEXT
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_seg_municipio ON seguranca_municipio(uf, municipio)")
    # Migração compatível: mantém bancos já existentes e acrescenta o código IBGE.
    colunas_desastres = {r[1] for r in con.execute("PRAGMA table_info(desastres_municipio)")}
    if "codigo_ibge" not in colunas_desastres:
        con.execute("ALTER TABLE desastres_municipio ADD COLUMN codigo_ibge TEXT")
    con.execute("CREATE INDEX IF NOT EXISTS idx_des_municipio ON desastres_municipio(uf, municipio, ano)")
    con.commit()
    return con

def _baixar(url, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    resposta = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(30, 300))
    resposta.raise_for_status()
    if len(resposta.content) < 1000:
        raise RuntimeError("O servidor retornou um arquivo vazio ou uma página de erro.")
    destino.write_bytes(resposta.content)
    return len(resposta.content)

def _registrar(con, fonte, url, periodo, registros, status="OK", detalhe=""):
    con.execute("""
        INSERT INTO atualizacoes_fontes
        (fonte,url_fonte,periodo,registros,atualizado_em,status,detalhe)
        VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(fonte) DO UPDATE SET
        url_fonte=excluded.url_fonte, periodo=excluded.periodo,
        registros=excluded.registros, atualizado_em=excluded.atualizado_em,
        status=excluded.status, detalhe=excluded.detalhe
    """, (fonte, url, periodo, registros, datetime.now().isoformat(timespec="seconds"), status, detalhe))

def importar_sinesp(arquivo: Path, ano: int):
    """Importa o BancoVDE anual do MJSP, preservando ocorrências e vítimas."""
    df = pd.read_excel(arquivo, dtype=str)
    if df.empty:
        raise RuntimeError(f"BancoVDE {ano}: planilha sem registros.")
    col = _get_colunas(df.columns)
    c_uf = _achar(col, "uf")
    c_municipio = _achar(col, "municipio")
    c_evento = _achar(col, "evento", "indicador")
    c_data = _achar(col, "data_referencia", "periodo", "mes")
    c_ocorr = _achar(col, "total_ocorrencia", "total")
    c_vit = _achar(col, "total_vitima", "vitima")
    c_abrang = _achar(col, "abrangencia")
    if not all((c_uf, c_municipio, c_evento)):
        raise RuntimeError("Estrutura do BancoVDE diferente do esperado. Colunas: " + ", ".join(map(str, df.columns)))
    agora = datetime.now().isoformat(timespec="seconds")
    fonte = "MJSP/SINESP VDE"
    url = SINESP_TEMPLATE.format(ano=ano)
    registros = []
    for _, row in df.iterrows():
        municipio = str(row.get(c_municipio, "") or "").strip()
        uf = str(row.get(c_uf, "") or "").strip().upper()
        evento = str(row.get(c_evento, "") or "").strip()
        if not municipio or municipio.lower() in ("nan", "não informado", "nao informado") or not uf or not evento:
            continue
        periodo_raw = row.get(c_data, "")
        periodo = str(periodo_raw)[:10]
        if isinstance(periodo_raw, (datetime, pd.Timestamp)):
            periodo = periodo_raw.strftime("%Y-%m")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", periodo):
            periodo = periodo[:7]
        ocorrencias = _numero(row.get(c_ocorr)) if c_ocorr else None
        vitimas = _numero(row.get(c_vit)) if c_vit else None
        abrangencia = str(row.get(c_abrang, "") or "").strip() if c_abrang else ""
        registros.append((uf, municipio, periodo, evento, ocorrencias, vitimas, abrangencia, fonte, url, agora))
    if not registros:
        raise RuntimeError("Nenhum registro municipal válido encontrado no BancoVDE.")
    con = conectar()
    try:
        con.execute("DELETE FROM seguranca_municipio WHERE fonte=? AND periodo LIKE ?", (fonte, f"{ano}%"))
        con.executemany("""
            INSERT OR REPLACE INTO seguranca_municipio
            (uf,municipio,periodo,evento,total_ocorrencias,total_vitimas,abrangencia,fonte,url_fonte,coletado_em)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, registros)
        _registrar(con, fonte, url, str(ano), len(registros), detalhe="Arquivo anual BancoVDE do MJSP; valores municipais preservados sem imputação.")
        con.commit()
    finally:
        con.close()
    return len(registros)

def _col_val(row, cols, *terms):
    c = _achar(cols, *terms)
    return row.get(c) if c else None

def _data_atlas(valor):
    """Converte datas do Atlas (dd/mm/aaaa ou ISO) em ano inteiro."""
    if valor is None or str(valor).strip() in ("", "nan", "None"):
        return None
    data = pd.to_datetime(str(valor).strip(), dayfirst=True, errors="coerce")
    if pd.isna(data):
        return None
    ano = int(data.year)
    return ano if 1991 <= ano <= 2100 else None

def _numero_atlas(valor):
    """Lê números brasileiros e números decimais sem multiplicar por 100."""
    if valor is None:
        return None
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if texto.lower() in ("", "-", "nan", "none", "null"):
        return None
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None

def importar_atlas(arquivo: Path):
    """Importa o CSV consolidado oficial do Atlas (valores corrigidos)."""
    agora = datetime.now().isoformat(timespec="seconds")
    fonte = "MIDR/Atlas Digital de Desastres"
    url = ATLAS_DOWNLOADS
    con = conectar()
    inseridos = 0
    try:
        erro_cabecalho = None
        for encoding in ("utf-8-sig", "latin1"):
            try:
                with arquivo.open("r", encoding=encoding, newline="") as f:
                    amostra = f.read(16384)
                    f.seek(0)
                    delimitador = ";" if amostra.count(";") >= amostra.count(",") else ","
                    leitor = csv.DictReader(f, delimiter=delimitador)
                    if not leitor.fieldnames:
                        raise RuntimeError("CSV do Atlas sem cabeçalho.")
                    cols = _get_colunas(leitor.fieldnames)

                    # Nomes publicados na base consolidada 2026 do MIDR.
                    c_mun = _achar(cols, "nome_municipio", "municipio")
                    c_uf = _achar(cols, "sigla_uf", "uf")
                    c_ibge = _achar(cols, "cod_ibge_mun", "codigo_ibge", "cod_ibge", "ibge")
                    c_data = _achar(cols, "data_evento", "data")
                    c_tipo = _achar(cols, "descricao_tipologia", "tipo_desastre", "desastre")
                    c_mortos = _achar(cols, "dh_mortos", "mortos", "obitos")
                    c_feridos = _achar(cols, "dh_feridos", "feridos")
                    c_enfermos = _achar(cols, "dh_enfermos", "enfermos")
                    c_desabrigados = _achar(cols, "dh_desabrigados", "desabrigados")
                    c_desalojados = _achar(cols, "dh_desalojados", "desalojados")
                    c_afetados = _achar(cols, "dh_outros_afetados", "outros_afetados", "afetados")
                    c_danos = _achar(cols, "dm_valor_danos_materiais", "valor_danos_materiais", "danos_materiais", "valor_danos")
                    if not all((c_mun, c_uf, c_data)):
                        raise RuntimeError(
                            "Cabeçalho do Atlas não reconhecido. Colunas recebidas: "
                            + ", ".join(map(str, leitor.fieldnames))
                        )

                    # Só substitui os dados antigos depois que o novo CSV foi
                    # aberto e teve o cabeçalho validado. Tudo ocorre na mesma
                    # transação, para permitir rollback em caso de falha.
                    con.execute("DELETE FROM desastres_municipio WHERE fonte=?", (fonte,))
                    lote = []
                    for row in leitor:
                        municipio = str(row.get(c_mun, "") or "").strip()
                        uf = str(row.get(c_uf, "") or "").strip().upper()
                        ano = _data_atlas(row.get(c_data))
                        if not municipio or municipio.lower() in ("nan", "não informado", "nao informado") or len(uf) != 2 or not ano:
                            continue

                        def num(col):
                            return _numero_atlas(row.get(col)) if col else None

                        codigo_raw = str(row.get(c_ibge, "") or "").strip() if c_ibge else ""
                        codigo_ibge = re.sub(r"\D", "", codigo_raw) or None
                        tipo = str(row.get(c_tipo, "") or "").strip() if c_tipo else ""
                        lote.append((
                            uf, municipio, ano, tipo, num(c_mortos), num(c_feridos),
                            num(c_enfermos), num(c_desabrigados), num(c_desalojados),
                            num(c_afetados), num(c_danos), fonte, url, agora, codigo_ibge
                        ))
                        if len(lote) >= 5000:
                            con.executemany("""
                                INSERT INTO desastres_municipio
                                (uf,municipio,ano,tipo_desastre,mortos,feridos,enfermos,
                                 desabrigados,desalojados,outros_afetados,valor_danos,
                                 fonte,url_fonte,coletado_em,codigo_ibge)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                            """, lote)
                            inseridos += len(lote)
                            lote.clear()
                    if lote:
                        con.executemany("""
                            INSERT INTO desastres_municipio
                            (uf,municipio,ano,tipo_desastre,mortos,feridos,enfermos,
                             desabrigados,desalojados,outros_afetados,valor_danos,
                             fonte,url_fonte,coletado_em,codigo_ibge)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """, lote)
                        inseridos += len(lote)
                    break
            except UnicodeDecodeError as exc:
                erro_cabecalho = exc
                continue

        if not inseridos:
            raise RuntimeError(
                "O CSV foi lido, mas nenhum registro municipal válido foi importado. "
                "Verifique Data_Evento, Nome_Municipio e Sigla_UF."
            )
        _registrar(
            con, fonte, url, "1991-2025 (base consolidada MIDR)",
            inseridos,
            detalhe=(
                "CSV oficial de valores corrigidos; ano extraído de Data_Evento; "
                "município identificado por nome, UF e código IBGE quando disponível."
            )
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return inseridos

def atualizar_bases(anos_sinesp=(2026,), incluir_atlas=True):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    resultados = {}
    for ano in anos_sinesp:
        url = SINESP_TEMPLATE.format(ano=ano)
        destino = DATA_DIR / f"bancovde_{ano}.xlsx"
        try:
            _baixar(url, destino)
            resultados[f"SINESP {ano}"] = importar_sinesp(destino, ano)
        except Exception as exc:
            resultados[f"SINESP {ano}"] = f"ERRO: {exc}"
        finally:
            destino.unlink(missing_ok=True)
    if incluir_atlas:
        destino = DATA_DIR / "atlas_desastres.csv"
        try:
            pagina = requests.get(ATLAS_DOWNLOADS, headers={"User-Agent": USER_AGENT}, timeout=60)
            pagina.raise_for_status()
            padrao_link = r"""href=["']([^"']*BD_Atlas_[^"']*_Consolidado\.csv)["']"""
            links = re.findall(padrao_link, pagina.text, flags=re.I)
            if not links:
                raise RuntimeError("Não foi localizado o link CSV da base consolidada na página oficial do Atlas.")
            url = urljoin(ATLAS_DOWNLOADS, links[-1])
            _baixar(url, destino)
            resultados["Atlas Digital"] = importar_atlas(destino)
        except Exception as exc:
            resultados["Atlas Digital"] = f"ERRO: {exc}"
        finally:
            destino.unlink(missing_ok=True)
    return resultados

def consultar_municipio(municipio: str, uf: str):
    """Retorna indicadores de segurança e desastres com comparação sem acentos."""
    con = conectar()
    try:
        # As bases oficiais podem registrar municípios sem acentos ou com
        # pequenas diferenças de grafia. Normaliza somente a chave de busca;
        # preserva os nomes originais exibidos no relatório.
        con.create_function("abir_norm", 1, _norm)
        seguranca = pd.read_sql_query("""
            SELECT periodo, evento, total_ocorrencias, total_vitimas, abrangencia, fonte, url_fonte
            FROM seguranca_municipio
            WHERE upper(trim(uf))=upper(trim(?))
              AND abir_norm(municipio)=abir_norm(?)
            ORDER BY periodo DESC, evento
        """, con, params=(uf, municipio))
        desastres = pd.read_sql_query("""
            SELECT ano, tipo_desastre, mortos, feridos, enfermos, desabrigados,
                   desalojados, outros_afetados, valor_danos, fonte, url_fonte
            FROM desastres_municipio
            WHERE upper(trim(uf))=upper(trim(?))
              AND abir_norm(municipio)=abir_norm(?)
            ORDER BY ano DESC
        """, con, params=(uf, municipio))
        fontes = pd.read_sql_query("SELECT fonte,periodo,registros,atualizado_em,status,detalhe,url_fonte FROM atualizacoes_fontes", con)
        return seguranca, desastres, fontes
    finally:
        con.close()

def adicionar_indicadores_territoriais(doc, imovel: dict):
    """Apresenta estatísticas oficiais agregadas no município, sem atribuí-las ao endereço."""
    municipio = str(imovel.get("Municipio") or "").strip()
    uf = str(imovel.get("Estado") or "").strip().upper()
    doc.add_heading("Segurança pública e Defesa Civil — dados municipais", level=3)
    if not municipio or not uf:
        doc.add_paragraph("Dados municipais indisponíveis: município ou UF não identificado.")
        return
    try:
        seguranca, desastres, fontes = consultar_municipio(municipio, uf)
        doc.add_paragraph(
            f"Abrangência: município de {municipio}/{uf}. "
            "Os registros abaixo são totais municipais e não indicam ocorrências próximas ao imóvel."
        )
        if not seguranca.empty:
            doc.add_paragraph("Segurança pública — registros disponíveis mais recentes:")
            recentes = seguranca.sort_values("periodo", ascending=False).head(8)
            for _, item in recentes.iterrows():
                ocorr = "não informado" if pd.isna(item["total_ocorrencias"]) else f"{item['total_ocorrencias']:,.0f}".replace(",", ".")
                vit = "não informado" if pd.isna(item["total_vitimas"]) else f"{item['total_vitimas']:,.0f}".replace(",", ".")
                doc.add_paragraph(
                    f"{item['periodo']} — {item['evento']}: {ocorr} ocorrências; {vit} vítimas. "
                    f"Fonte: {item['fonte']}.", style="List Bullet"
                )
        else:
            doc.add_paragraph("Não há registros de segurança pública deste município na base local integrada.")
        if not desastres.empty:
            doc.add_paragraph("Defesa Civil — ocorrências municipais:")
            recentes_d = desastres.sort_values("ano", ascending=False).head(8)
            for _, item in recentes_d.iterrows():
                partes = []
                for coluna, rotulo in (("mortos","mortos"),("feridos","feridos"),("desabrigados","desabrigados"),("desalojados","desalojados")):
                    valor = item.get(coluna)
                    if pd.notna(valor) and float(valor) != 0:
                        partes.append(f"{rotulo}: {float(valor):,.0f}".replace(",", "."))
                resumo = "; ".join(partes) if partes else "sem quantitativos de vítimas informados"
                doc.add_paragraph(
                    f"{int(item['ano'])} — {item.get('tipo_desastre') or 'Desastre não especificado'}: {resumo}.",
                    style="List Bullet"
                )
        else:
            doc.add_paragraph("Não há registros de desastres deste município na base local integrada.")
        if not fontes.empty:
            fontes_txt = "; ".join(
                f"{r['fonte']} ({r['periodo']})" for _, r in fontes.iterrows()
                if str(r.get("status", "")).upper() == "OK"
            )
            if fontes_txt:
                doc.add_paragraph("Bases locais disponíveis: " + fontes_txt + ".")
        doc.add_paragraph(
            "Atenção: estatísticas municipais servem como contexto geral e não permitem concluir "
            "o nível de segurança da rua, do bairro ou do entorno imediato do imóvel."
        )
    except Exception as erro:
        doc.add_paragraph("Dados municipais de segurança/Defesa Civil indisponíveis nesta instalação.")

def main():
    parser = argparse.ArgumentParser(description="Atualiza as bases municipais de segurança e Defesa Civil do ABIR TI.")
    parser.add_argument("--atualizar", action="store_true")
    parser.add_argument("--anos", default="2026", help="Anos BancoVDE separados por vírgula (ex.: 2024,2025,2026).")
    parser.add_argument("--sem-atlas", action="store_true")
    args = parser.parse_args()
    if args.atualizar:
        anos = tuple(int(x) for x in args.anos.split(",") if x.strip())
        print(json.dumps(atualizar_bases(anos, not args.sem_atlas), ensure_ascii=False, indent=2))
    else:
        con = conectar()
        print("Banco:", DB_PATH)
        for tabela in ("seguranca_municipio", "desastres_municipio", "atualizacoes_fontes"):
            print(tabela, con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0])
        con.close()

if __name__ == "__main__":
    main()
