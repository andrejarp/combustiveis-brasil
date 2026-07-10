import pandas as pd
import pytest

from transform.clean import (
    ler_arquivo_bruto,
    parse_decimal_br,
    parse_data_br,
    normalizar_categoria,
    limpar_dataframe,
)

# Amostra que replica exatamente as peculiaridades confirmadas no arquivo real:
# separador ';', decimal com vírgula, data dd/mm/yyyy, BOM, Valor de Compra vazio
AMOSTRA_CSV = (
    "\ufeffRegiao - Sigla;Estado - Sigla;Municipio;Revenda;CNPJ da Revenda;"
    "Nome da Rua;Numero Rua;Complemento;Bairro;Cep;Produto;Data da Coleta;"
    "Valor de Venda;Valor de Compra;Unidade de Medida;Bandeira\n"
    "CO;DF;BRASILIA;POSTO A;11.111.111/0001-11;SETOR X;100;;CENTRO;70000-000;"
    "GASOLINA;01/06/2026;6,29;;R$ / litro;IPIRANGA\n"
    "CO;DF;BRASILIA;POSTO B;22.222.222/0001-22;SETOR Y;200;;CENTRO;70000-000;"
    "ETANOL;01/06/2026;4,19;;R$ / litro;BRANCA\n"
    "SE;SP;SAO PAULO;POSTO C;33.333.333/0001-33;RUA Z;300;;JARDINS;01000-000;"
    "DIESEL S10;01/06/2026;;;R$ / litro;SHELL\n"  # sem valor_venda -> deve ser descartada
)


@pytest.fixture
def caminho_amostra(tmp_path):
    caminho = tmp_path / "amostra.csv"
    caminho.write_text(AMOSTRA_CSV, encoding="utf-8-sig")
    return str(caminho)


def test_ler_arquivo_bruto_reconhece_colunas(caminho_amostra):
    df = ler_arquivo_bruto(caminho_amostra)
    assert "Valor de Venda" in df.columns
    assert len(df) == 3


def test_ler_arquivo_bruto_detecta_schema_quebrado(tmp_path):
    caminho = tmp_path / "quebrado.csv"
    caminho.write_text("Coluna A;Coluna B\n1;2\n", encoding="utf-8-sig")
    with pytest.raises(ValueError, match="Schema mudou"):
        ler_arquivo_bruto(str(caminho))


def test_parse_decimal_br():
    serie = pd.Series(["6,29", "4,19", "", None])
    resultado = parse_decimal_br(serie)
    assert resultado[0] == 6.29
    assert resultado[1] == 4.19
    assert pd.isna(resultado[2])


def test_parse_data_br():
    serie = pd.Series(["01/06/2026"])
    resultado = parse_data_br(serie)
    assert resultado[0] == pd.Timestamp("2026-06-01")


def test_normalizar_categoria_reconhece_variantes():
    assert normalizar_categoria("GASOLINA ADITIVADA") == "GASOLINA"
    assert normalizar_categoria("DIESEL S10") == "DIESEL"


def test_normalizar_categoria_falha_para_produto_desconhecido():
    with pytest.raises(ValueError, match="não mapeado"):
        normalizar_categoria("QUEROSENE DE AVIACAO")


def test_normalizar_categoria_gnv_e_fora_de_escopo():
    from transform.clean import FORA_DE_ESCOPO
    assert normalizar_categoria("GNV") == FORA_DE_ESCOPO


def test_limpar_dataframe_descarta_gnv_sem_erro(tmp_path):
    csv_com_gnv = (
        "\ufeffRegiao - Sigla;Estado - Sigla;Municipio;Revenda;CNPJ da Revenda;"
        "Nome da Rua;Numero Rua;Complemento;Bairro;Cep;Produto;Data da Coleta;"
        "Valor de Venda;Valor de Compra;Unidade de Medida;Bandeira\n"
        "NE;PE;RECIFE;POSTO X;11.111.111/0001-11;RUA A;1;;CENTRO;50000-000;"
        "DIESEL S10;01/06/2024;5,99;;R$ / litro;VIBRA\n"
        "NE;PE;RECIFE;POSTO X;11.111.111/0001-11;RUA A;1;;CENTRO;50000-000;"
        "GNV;01/06/2024;4,50;;R$ / m³;VIBRA\n"
    )
    caminho = tmp_path / "com_gnv.csv"
    caminho.write_text(csv_com_gnv, encoding="utf-8-sig")
    df_bruto = ler_arquivo_bruto(str(caminho))
    df_limpo = limpar_dataframe(df_bruto)  # não deve levantar erro
    assert len(df_limpo) == 1
    assert df_limpo["categoria_combustivel"].tolist() == ["DIESEL"]


def test_limpar_dataframe_descarta_linha_sem_preco(caminho_amostra):
    df_bruto = ler_arquivo_bruto(caminho_amostra)
    df_limpo = limpar_dataframe(df_bruto)
    # a linha do POSTO C (diesel sem valor_venda) deve ser descartada
    assert len(df_limpo) == 2
    assert df_limpo["valor_venda"].tolist() == [6.29, 4.19]
    assert df_limpo["categoria_combustivel"].tolist() == ["GASOLINA", "ETANOL"]


def test_limpar_dataframe_preenche_numero_rua_ausente(tmp_path):
    csv_sem_numero = (
        "\ufeffRegiao - Sigla;Estado - Sigla;Municipio;Revenda;CNPJ da Revenda;"
        "Nome da Rua;Numero Rua;Complemento;Bairro;Cep;Produto;Data da Coleta;"
        "Valor de Venda;Valor de Compra;Unidade de Medida;Bandeira\n"
        "SE;MG;BELO HORIZONTE;POSTO RODOVIA;11.111.111/0001-11;RODOVIA MG 30 KM 18;;;"
        ";30000-000;DIESEL;01/06/2024;5,89;;R$ / litro;IPIRANGA\n"
    )
    caminho = tmp_path / "sem_numero.csv"
    caminho.write_text(csv_sem_numero, encoding="utf-8-sig")
    df_limpo = limpar_dataframe(ler_arquivo_bruto(str(caminho)))
    assert df_limpo["numero_rua"].tolist() == ["S/N"]
    assert not df_limpo["numero_rua"].isna().any()


def test_limpar_dataframe_descarta_produto_ausente(tmp_path):
    csv_sem_produto = (
        "\ufeffRegiao - Sigla;Estado - Sigla;Municipio;Revenda;CNPJ da Revenda;"
        "Nome da Rua;Numero Rua;Complemento;Bairro;Cep;Produto;Data da Coleta;"
        "Valor de Venda;Valor de Compra;Unidade de Medida;Bandeira\n"
        "NE;PE;RECIFE;POSTO X;11.111.111/0001-11;RUA A;1;;CENTRO;50000-000;"
        "DIESEL;01/01/2023;5,99;;R$ / litro;VIBRA\n"
        "NE;PE;RECIFE;POSTO Y;22.222.222/0001-22;RUA B;2;;CENTRO;50000-000;"
        ";01/01/2023;5,50;;R$ / litro;VIBRA\n"  # Produto vazio -- reproduz o bug real
    )
    caminho = tmp_path / "sem_produto.csv"
    caminho.write_text(csv_sem_produto, encoding="utf-8-sig")
    df_limpo = limpar_dataframe(ler_arquivo_bruto(str(caminho)))  # não deve levantar erro
    assert len(df_limpo) == 1
    assert df_limpo["categoria_combustivel"].tolist() == ["DIESEL"]
