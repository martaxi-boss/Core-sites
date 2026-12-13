# Módulo universal de idioma por país

Opt-in, independente de infraestrutura, framework, fornecedor, catálogo e domínio.
O Core não instala nada num consumidor. Não faz pedidos externos durante visitas,
não guarda IPs, não cria cookies e não redireciona automaticamente.

## Configuração por consumidor

O objeto opcional `language_routing` pertence ao JSON externo do site. Exemplo
fictício (ver também o exemplo e os vetores comuns no repositório):

```json
{
  "enabled": true,
  "default_language": "en",
  "fallback_language": "en",
  "country_languages": {
    "GB": "en",
    "FR": "fr",
    "CA": "fr"
  },
  "locale_prefixes": {
    "/en/": "en",
    "/fr/": "fr"
  },
  "public_paths": [
    "/",
    "/catalog"
  ],
  "public_prefixes": [
    "/catalog/"
  ],
  "excluded_prefixes": [
    "/private/",
    "/purchase/"
  ],
  "localized_home_paths": {
    "/fr/": "/fr/accueil"
  }
}
```

- `enabled`: liga/desliga deteção geográfica. URLs de idioma explícitas
  continuam fixas, mesmo com o modo geográfico desligado.
- `default_language`: idioma das rotas públicas sem modo geográfico.
- `fallback_language`: idioma quando país desconhecido/não listado.
- `country_languages`: mapeamento ISO alfa-2 maiúsculo para idiomas existentes.
  Não se presume nenhum país nem preferência de mercado.
- `locale_prefixes`: prefixos públicos terminados em /, sem sobreposições,
  para todas as línguas explicitamente suportadas pelo consumidor. Cada língua
  predefinida/mapeada tem de existir nestes prefixos.
- `public_paths`, `public_prefixes`: allowlist de rotas base públicas.
  Prefixos de diretório terminam em /; não aceitar / como prefixo universal.
- `excluded_prefixes`: exclusões opcionais com limite de segmento, para
  administração, dados privados, compras ou outros caminhos; têm precedência.
- `localized_home_paths`: aliases opcionais explícitos para o início,
  por prefixo, sem colisão com uma rota pública normal.

Isto não substitui `locale_prefixes` SEO do perfil externo, hreflang, canonicals,
sitemap, foco editorial ou regras comerciais. Rotas indexáveis, mercados,
moeda, expedição e conteúdo traduzido são decisões independentes.

## Integração em qualquer tecnologia

1. Obter o país **no servidor** a partir do IP público, usando a base local do
   consumidor ou proxy controlado. Um código enviado pelo visitante não é prova.
   Autorizar exclusivamente peers exatos do proxy e garantir que este substitui
   os cabeçalhos de país/IP. Não confiar numa cadeia X-Forwarded-For arbitrária.
   O país de uma VPN é a estimativa do endereço de saída, não a localização real.
2. Chamar a política com o caminho normalizado do framework, sem query nem
   fragmento, e código de país confiável (ou null/None). Rejeitar caminhos com
   separadores codificados, segmentos . ou .. e URLs externos para fins de
   resolução. Fora da allowlist, `source=unmanaged` mantém o tratamento existente.
3. Aplicar `language`, `Content-Language`, HTML lang e traduções próprias.
   Quando o resultado pede `private, no-store`, respeitar isso no HTML e em
   qualquer API cujo conteúdo varie com o idioma. Não misturar caches por IP.
   Aplicar o contexto a pesquisa, paginação, API, detalhe e navegação. Preservar
   parâmetros permitidos separadamente da resolução de caminhos.
4. Testar com vetores sintéticos, origem e proxy de confiança, IPs/countries
   diferentes, rotas explícitas, conteúdo real, cache e regressões do consumidor.
   Não alterar outras aplicações, segredos ou proxies globais.

Python (biblioteca padrão):

```python
from growth_engine.language_policy import resolve_language, localized_path
from growth_engine.geo_country import public_client_ip, trusted_country

# policy vem da configuração externa; peer vem do socket do servidor.
country = trusted_country(peer, overwritten_country,
                          trusted_proxies=("127.0.0.1", "::1"))
result = resolve_language(policy, path, country)
```

JavaScript/TypeScript (ESM, sem dependências):

```js
import {resolveLanguage, localizedPath} from "./adapters/language-policy.mjs";
// trustedCountry vem de um adaptador servidor já validado, nunca do cliente.
const result = resolveLanguage(policy, normalizedPath, trustedCountry);
```

Os dois adaptadores partilham contrato e casos de regressão. Outros frameworks
podem implementar a mesma interface e validar os mesmos vetores.

## Fonte de geolocalização opcional

`CountryTable(rows, countries)` é uma implementação Python sem dependências,
que valida intervalos inclusivos IPv4 e IPv6 fornecidos pelo consumidor,
com ordenação por família, sem sobreposições, limites de tamanho e presença
dos países configurados. `lookup(ip)` não usa rede e recusa IPs privados,
multicast ou inválidos; `nginx_geo_lines()` devolve CIDRs validados, sem
escrever ou ativar configuração. Exemplo:

```python
import csv, gzip
from growth_engine.geo_country import CountryTable, public_client_ip

# Ficheiro externo e licenciado, nunca no checkout do Core.
with gzip.open(local_country_csv, "rt", encoding="ascii", newline="") as stream:
    table = CountryTable(csv.reader(stream), policy["country_languages"])
ip = public_client_ip(peer, overwritten_ip, trusted_proxies=("127.0.0.1", "::1"))
country = table.lookup(str(ip)) if ip else None
```

O consumidor pode usar MMDB, uma base licenciada ou outro adaptador local
em vez desta tabela. Verificar licença, atribuição exigida, proveniência,
limites de disco/memória, atualização e rollback da base fora do Core.
O exemplo não inclui o ficheiro nem descarrega base de terceiros.
A disponibilidade ou a precisão de uma base real não é demonstrada pelo CI.

## Conteúdo e SEO

Seleção de idioma não é tradução automática. O site fornece os próprios
dicionários e conteúdos. O módulo opcional [localização de conteúdos](CONTENT_LOCALIZATION.md)
partilha o contrato de texto, atualização incremental e fallback sem instalar modelos. Para catálogos: manter um único registo de origem,
localizar apenas os campos de texto autorizados, associar a tradução à
identidade e versão do texto, preservar marca, IDs, preços, moeda, imagens,
stock e URLs; fallback explícito e validação humana dos factos comerciais.
Não enviar o catálogo ou dados dos utilizadores para serviços externos
sem autorização. O Core não inclui modelos de tradução ou dados comerciais.

A geolocalização IP é aproximada. Manter versões explícitas para motores de
pesquisa quando apropriado; nunca confundir o idioma apresentado com país
de entrega, disponibilidade, identidade ou indexação confirmada. Adoção por
revisão imutável, testes isolados e validação operacional em cada consumidor.
