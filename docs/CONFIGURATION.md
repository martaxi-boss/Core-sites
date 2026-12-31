# Contrato de configuração externo

O JSON fornecido pelo consumidor contém `sites`, com 1 a 8 entradas. Cada entrada tem um identificador único (`id`), origem HTTPS canónica (`home`) e sitemap XML (`sitemap`). Apenas sites autorizados e controlados pelo proprietário devem ser configurados.

| Campo | Função |
|---|---|
| max_pages | Limite de 1 a 500 páginas (180 por omissão); cobertura parcial nunca é sucesso integral. |
| sitemap_readiness | text_sitemap opcional, até três xml_aliases, advertised_xml esperado; todos na mesma origem. Sem TXT, valida-se XML sem presumir paridade. |
| focus_path_contains | Segmentos comerciais/editoriais a rever. |
| category_path_prefixes | Prioridade opcional de categorias. |
| preferred_path_prefixes | Ordem preferida para sugestões, sem preferência geográfica implícita. |
| editorial_path_prefixes | Lista opcional e estrita de diretórios públicos elegíveis para briefings e sugestões de ligações editoriais, por exemplo `/en/`. Sem fallback para outros idiomas. Não restringe sitemap, rastreamento, indexação, auditoria técnica ou revisão de preços. Omitir para manter todas as rotas elegíveis. |
| gsc_country | País ativo para análise de pesquisa conjunta e totais da propriedade (preferir ISO alfa-3 minúsculo, por exemplo `gbr`). Linhas de outros países ou sem país não alimentam briefings. Não é uma configuração do Google nem um bloqueio geográfico. |
| locale_prefixes | Prefixo de rota → idioma BCP47 aproximado, por exemplo /en/ → en. |
| language_routing | Política opcional de idioma da interface por país de IP confiável, independente de SEO. Ver [contrato e adaptadores](LANGUAGE_ROUTING.md). Omitir para manter o comportamento anterior. |
| content_localization | Opt-in para preservar conteúdo original ou usar overlay incremental de texto. [Contrato, atualização e adaptadores](CONTENT_LOCALIZATION.md). Omitir para preservar o comportamento existente. |
| excluded_path_prefixes | Rotas privadas, de compra ou outras que nunca devem ser rastreadas. |
| gsc_profile | early_site para sinais iniciais; a escolha pertence ao consumidor. |
| gsc_property | Propriedade esperada, quando a omissão baseada no domínio não é adequada. |
| editorial_sections / ignored_title_terms | Orientação editorial opcional e termos a excluir na comparação de títulos. |
| commercial_cards | Opt-in para path_prefixes, currency, purchase_path_template com {id}, price_review_path_prefixes. |
| pagination | Opt-in para evidência de ligações em páginas numeradas: `paths` (rotas exatas presentes no sitemap), `query_parameter` (nome de um único parâmetro numérico) e `max_pages` (1–100 páginas adicionais). Só segue ligações HTML descobertas; respeita exclusões e robots, recusa redirects e não altera a contagem do sitemap. |
| live_qa | robots_exclusions, googlebot_samples, hreflang_groups; todas opcionais. |

O contrato de cartões reconhece os atributos semânticos `data-catalog-explorer`, `data-offer-card`, `data-offer-id`, `data-price`, `data-currency`, `data-product-image` e a ligação patrocinada configurada; formatos diferentes não recebem métricas inventadas. Um aviso de antiguidade de preço é apenas sinal de revisão, não prova de preço incorreto. A configuração pode ser adaptada em futuras extensões neutras.

As regras de robots são avaliadas por agente e maior especificidade; não se presume autorização quando a política não é legível. O crawler trabalha em origens HTTPS, com limites de respostas, páginas e expansão de até oito ficheiros XML. Alternates externos não são rastreados pelo auditor de reciprocidade. As exclusões são verificadas sem abrir as rotas privadas.

O ficheiro de exemplo utiliza domínios fictícios reservados. Substituir no consumidor, nunca adicionar destinos reais ao motor. Não fornecer segredos, URLs assinados, dados de visitantes ou credenciais na configuração pública.

A configuração de desempenho, horários e acesso ao Search Console permanece no consumidor. Lighthouse é laboratório; comparar com dados reais de campo quando disponíveis.

## Exemplos privados de indexação

O argumento opcional `--indexing-examples-json` exige `--private-out`, um único site na configuração e uma auditoria pública completa com o mesmo identificador. O ficheiro é preparado pelo proprietário a partir do Search Console e fica fora do repositório. Exemplo fictício:

```json
{
  "schema_version": 1,
  "site": "example-site",
  "property": "sc-domain:example.invalid",
  "source": "owner_search_console_indexing_examples",
  "captured_on": "2026-12-11",
  "updated_on": "2026-12-07",
  "site_changed_on": "2026-12-10",
  "groups": [
    {
      "reason": "Discovered, currently not indexed",
      "reported_count": 154,
      "example_urls": ["https://example.invalid/products/retired"]
    }
  ]
}
```

`site_changed_on` é opcional e deve ser fornecido apenas quando houver uma alteração importante confirmada. `updated_on` é a data mostrada no relatório de indexação, que pode ser anterior a `captured_on`. `reported_count` é a contagem daquele motivo no relatório; `example_urls` é apenas a amostra visível, nunca um inventário completo. O Core devolve as URLs que coincidem exatamente com o sitemap auditado e as que estão fora dele, sem classificar automaticamente estas últimas como erro. Não visita essas URLs, não pede indexação e não publica o relatório privado.

## Comparação privada de desempenho da propriedade

`--property-performance-json` aceita um ficheiro local preparado pelo proprietário e exige um único site e `--private-out`. Usa janelas consecutivas completas de 7 ou 28 dias, com o mesmo tipo de pesquisa, país (ISO alfa-3 em minúsculas ou `all`) e dispositivo (`all`, `desktop`, `mobile`, `tablet`). O proprietário confirma a data até à qual os dados estão finalizados. Exemplo fictício:

```json
{
  "schema_version": 1,
  "site": "example-site",
  "property": "sc-domain:example.invalid",
  "source": "owner_search_console_property_performance",
  "captured_on": "2026-01-17",
  "finalized_through": "2026-01-14",
  "scope": {
    "search_type": "web",
    "country": "all",
    "device": "all"
  },
  "current": {
    "window": "2026-01-08:2026-01-14",
    "aggregation": "byProperty",
    "scope": {
      "search_type": "web",
      "country": "all",
      "device": "all"
    },
    "metrics": {
      "clicks": 2,
      "impressions": 70,
      "position": 11.5
    },
    "page_rows_sum": {
      "window": "2026-01-08:2026-01-14",
      "aggregation": "byPage",
      "scope": {
        "search_type": "web",
        "country": "all",
        "device": "all"
      },
      "clicks": 6,
      "impressions": 81
    }
  },
  "previous": {
    "window": "2026-01-01:2026-01-07",
    "aggregation": "byProperty",
    "scope": {
      "search_type": "web",
      "country": "all",
      "device": "all"
    },
    "metrics": {
      "clicks": 0,
      "impressions": 40,
      "position": 15
    }
  }
}
```

O total da propriedade mantém-se separado de `page_rows_sum` (soma fornecida da tabela por página) e de `daily_property_sum` (soma diária da propriedade, opcional, mesmo formato com `aggregation: byProperty`). A diferença da tabela por página é informativa, não prova um erro no Google. Uma divergência da soma diária da propriedade requer rever cobertura e filtros. O Core recalcula CTR a partir dos totais e não calcula variação percentual quando o denominador anterior é zero. Posição é `null` quando não há impressões. As observações opcionais ausentes não são zero. O resultado detalhado não entra em relatórios públicos nem é aceite em GitHub Actions. Não inferir consultas, visitas, vendas ou cobertura de indexação a partir destes totais. Ver [agregação na API Search Console](https://developers.google.com/webmaster-tools/v1/how-tos/all-your-data).

## Expansão geográfica por etapas

O consumidor pode combinar `gsc_country`, `editorial_path_prefixes` e `preferred_path_prefixes` para investir num mercado de cada vez sem retirar do índice as versões já preparadas. Manter as verificações técnicas e hreflang completas; mudar o país e os prefixos apenas por decisão explícita do proprietário. Comparar janelas equivalentes de 7/28 dias no mesmo país; relatórios por página sem dimensão país não comprovam a localização. Não inferir procura ou vendas de impressões noutros países. Nenhum destes campos altera resultados de pesquisa, IP, robots ou páginas publicadas automaticamente.

### Bounded multilingual crawl capacity

The default page budget is unchanged. An individual site can explicitly opt in to a sitemap audit of up to 2,500 URLs, up to 80 configured pagination roots and up to 250 linked pagination pages. Fetches remain same-origin, robots-aware and sequential by default. Allow an appropriately bounded workflow timeout. A truncated audit must not be reported as complete. Identical metadata is grouped only across complete, self-canonical, indexable, reciprocal language annotations whose declared language matches the explicit variant; any invalid, incomplete or unrelated group retains duplicate findings. Actual search indexing and ranking remain separate evidence.

### Evidência operacional opcional

`live_qa.response_header_audit: true` inclui observações de presença de HSTS, CSP (distinguindo report-only), Permissions-Policy, X-Content-Type-Options, X-Frame-Options e Referrer-Policy na mesma resposta HTTP pública, sem novos pedidos e sem copiar valores dos cabeçalhos. São avisos de segurança, não erros de indexação ou prova da robustez da política. Não aplicar CSP restritiva sem inventário de recursos e testes de navegador. Por omissão, a auditoria de cabeçalhos está desativada.

`growth_engine.operational_checks.report_freshness` classifica a data da última recolha como fresh, delayed, stale, unavailable ou invalid, com limites externos explícitos. `observed_schedule` compara timestamps de sucessos observados, sem inventar execuções em histórico parcial. O consumidor mantém métricas, calendário, recolha e relatórios privados fora do Core. Não confundir dados ausentes/desatualizados com zero nem pedidos identificados por Referer com cliques Google ou vendas. Para cadências essenciais, validar a execução local e os atrasos reais; uma agenda CI não demonstra regularidade.

Quando o consumidor declara `live_qa.hreflang_groups`, o relatório `live-seo` compara os URLs canónicos distintos desses grupos com o sitemap integral já obtido. O bloco opcional `configured_hreflang_sitemap` conta URLs presentes e em falta, grupos parcialmente presentes e grupos inteiramente ausentes. Um mesmo URL partilhado com `x-default` conta uma vez. Uma ausência gera apenas um aviso: não implica erro de indexação, falta de tradução ou página inacessível, e não provoca pedidos HTTP adicionais. Remover dos grupos as variantes retiradas intencionalmente. Sem grupos não existe denominador de cobertura; o relatório não inventa um. Para distinguir traduções pendentes de variantes já aprovadas mas não publicadas, cabe ao consumidor relacionar o seu inventário aprovado e atual com as rotas que efetivamente pretende publicar; os grupos públicos por si só não provam essa aprovação.

### Auditoria de caminhos retirados

`live_qa.retired_aliases` é um mapa opcional de até 40 caminhos públicos exatos, sem parâmetros, para os destinos canónicos finais. Exemplo fictício: `{"/old-catalog/": "/en/catalog/"}`. Aceita caminhos simples em ASCII (letras, números, barras, _, ~ e -); não aceita origem externa, exclusões privadas, ciclos, cadeias de aliases ou padrões. A opção serve para migrações em que o consumidor decidiu retirar esses URLs, não para páginas de seleção de idioma que devam permanecer acessíveis.

A auditoria verifica que cada alias está fora do sitemap, que o destino consta do sitemap e foi auditado como indexável, e que o alias permite rastreio e devolve uma única localização direta para o destino com HTTP 301 ou 308. Um HTTP 200 com uma canónica para outro URL não cumpre o contrato. Um 302/307 pode ser deliberado noutros cenários, mas não representa a migração permanente aqui declarada. O teste lê apenas o estado e a localização do primeiro salto, nunca segue o redirecionamento. Respeita robots e exclusões, permanece limitado ao mesmo domínio e não ativa alterações nos sites. Sem configuração não faz pedidos adicionais. Isto comprova a política HTTP observada, não a canónica selecionada pelo Google nem a recuperação do ranking.
