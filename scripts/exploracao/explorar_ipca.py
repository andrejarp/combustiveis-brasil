"""
Descoberta dos códigos de classificação do agregado 7060 (IPCA) na API do IBGE.
Não assume nenhum código de antemão -- consulta a API e procura pelo nome.
"""
import requests
import json

AGREGADO = 7060

print("=== Metadados do agregado 7060 (resposta completa) ===")
resp = requests.get(f"https://servicodados.ibge.gov.br/api/v3/agregados/{AGREGADO}/metadados")
print(f"Status: {resp.status_code}")
meta = resp.json()
print(f"Chaves disponíveis no JSON: {list(meta.keys())}")

print(f"\nNome: {meta.get('nome')}")
print(f"Variáveis disponíveis:")
for v in meta.get("variaveis", []):
    print(f"  id={v['id']}  nome={v['nome']}")

print("\n=== Classificações (dentro do próprio metadados) ===")
classificacoes = meta.get("classificacoes", [])
if not classificacoes:
    print("Chave 'classificacoes' vazia ou ausente -- vou imprimir o JSON inteiro pra investigar:")
    print(json.dumps(meta, ensure_ascii=False, indent=2)[:3000])
else:
    TERMOS = ["geral", "gasolina", "etanol", "álcool", "diesel", "combustí"]
    for c in classificacoes:
        print(f"\nClassificação id={c['id']} nome={c['nome']}")
        for cat in c.get("categorias", []):
            nome_lower = cat["nome"].lower()
            if any(termo in nome_lower for termo in TERMOS):
                print(f"  -> id={cat['id']}  nome={cat['nome']}")
