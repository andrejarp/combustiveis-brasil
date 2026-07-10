-- Migração: corrige bandeira contaminada com sigla de estado.
-- Achado via Power BI (usuário notou "SP" no ranking de bandeiras) --
-- confirmado: 33 postos com bandeira='SP', nenhuma outra sigla de UF afetada.
-- Provável erro de cadastro na fonte ANP (alguém preencheu a sigla do estado
-- no campo bandeira, em vez de deixar em branco ou "BRANCA").
--
-- Setamos como NULL (não "BRANCA") porque não sabemos de fato se o posto é
-- independente ou se só o campo foi preenchido errado -- NULL representa
-- honestamente "não sabemos", e já é tratado da mesma forma que BRANCA em
-- toda a lógica de análise (bandeira_e_valida() em helpers.py).

UPDATE anp.dim_posto
SET bandeira = NULL
WHERE bandeira IN (
    'AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS','MG',
    'PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC','SP','SE','TO'
);
