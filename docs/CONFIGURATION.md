# Contrato de configuração externo

O JSON fornecido pelo consumidor contém `sites`, com 1 a 8 entradas. Cada entrada tem um identificador único (`id`), origem HTTPS canónica (`home`) e sitemap XML (`sitemap`). Apenas sites autorizados e controlados pelo proprietário devem ser configurados.

| Campo | Função |
|---|---|
| max_pages | Limite de 1 a 500 páginas (180 por omissão); cobertura parcial nunca é sucesso integral. |
| sitemap_readiness | text_sitemap opcional, até três xml_aliases, advertised_xml esperado; todos na mesma origem. Sem TXT, valida-se XML sem presumir paridade. |
| focus_path_contains | Segmentos comerciais/editoriais a rever. |
| category_path_prefixes | Prioridade opcional de categorias. |
| preferred_path_prefixes | Ordem preferida para sugestões, sem preferência geográfica implícita. |
| locale_prefixes | Prefixo de rota → idioma BCP47 aproximado, por exemplo /en/ → en. |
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
