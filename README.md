# Core-sites — motor universal de SEO e crescimento

**Versão 1.0.0.** Projeto independente, reutilizável e sem qualquer site de produção incorporado. O motor recebe a configuração de cada consumidor; não conhece marcas, domínios, fornecedores, catálogos, credenciais, infraestruturas ou tecnologias específicas de aplicação.

## Capacidades

- Auditoria pública de sitemaps XML, incluindo índices limitados, aliases equivalentes e TXT opcional; regras robots, canonicals, metadados, títulos, ligações internas, imagens e cobertura.
- Verificação de idiomas e hreflang, dados JSON-LD, viewport e amostras HTTP com User-Agent simulado, apenas quando configurado.
- Auditoria comercial opcional de cartões com um contrato de atributos HTML, moeda, rotas e âmbito definidos pelo consumidor; não abre os links de compra.
- Planeamento editorial e prioridades baseados em evidência, sem publicação automática ou tráfego artificial.
- Importação privada de dados Search Console; comparação de períodos consecutivos de 7/28 dias e análise de sobreposição apenas em linhas comparáveis. Ausência de dados não significa zero. A auditoria HTTP não comprova indexação, posições ou vendas.
- Política opcional de idioma por país do IP, com adaptadores Python e JavaScript, resolução local e rotas explícitas; [contrato independente](docs/LANGUAGE_ROUTING.md). Não instala bases geográficas ou traduções nem altera sites automaticamente.
- Pacote opcional de localização de conteúdos: dicionário de interface revisto, projeção de campos de texto, cache por versão, atualização incremental local, leitor Python/Node e fallback seguro. [Integração universal](docs/CONTENT_LOCALIZATION.md); não inclui modelos, catálogo, fornecedor ou instalação automática.
- Auditoria opcional de presença de cabeçalhos de segurança HTTP, separada dos erros SEO; avaliação independente da atualidade dos relatórios e dos intervalos observados de automação. Não confunde execução aprovada com periodicidade comprovada.
- Higiene do próprio Core, testes isolados com dados fictícios e manutenção de histórico de recuperação.

- [Integração opcional de catálogos externos](docs/EXTERNAL_CATALOG_INTEGRATION.md): plano de instalação seletivo, candidatos incrementais privados, promoção por revisão explícita, adaptador opcional e modelos de agendamento. Nenhuma ativação automática.

## Integração independente

O consumidor obtém uma revisão aprovada deste repositório, de preferência pelo SHA exato. Mantém o seu próprio ficheiro de configuração, relatórios, horários, APIs e decisões comerciais fora do Core. Não existe lista ativa de sites neste repositório.

O ficheiro [examples/site-config.example.json](examples/site-config.example.json) contém exclusivamente dois exemplos reservados e não deve ser rastreado na Internet. O [contrato de configuração](docs/CONFIGURATION.md) descreve todas as opções. O [workflow de consumidor](examples/consumer-audit.yml) é um modelo externo, não uma automação ativa neste projeto.

Executar a partir do checkout do Core:

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 seo_growth_core.py --config /caminho/externo/site.json --out /caminho/externo/reports
python3 -m growth_engine.seo_readiness --config /caminho/externo/site.json --audit-dir /caminho/externo/reports --out /caminho/externo/reports
python3 -m growth_engine.cli --config /caminho/externo/site.json --audit-dir /caminho/externo/reports --out /caminho/externo/reports
python3 -m growth_engine.live_seo_qa --config /caminho/externo/site.json --out /caminho/externo/reports
```

O motor usa a biblioteca padrão Python. Sem serviços residentes no Core nem dependências de execução pagas. O adaptador opcional de tradução externa só usa rede quando chamado pelo worker ativado no consumidor. O adaptador opcional de atualização de conteúdos escreve apenas o sidecar local expressamente escolhido pelo consumidor; não é ativado por auditorias. O CI deste repositório é offline e não acede a sites reais. O consumidor decide quando executar auditorias de produção e guarda os resultados no seu próprio contexto.

## Dados privados opcionais

O modo local suporta CSV conjunto de página, consulta, cliques, impressões, posição e país opcional, guardado fora do checkout e nomeado pelo identificador do consumidor. Exemplo:

```bash
python3 -m growth_engine.cli --config /externo/site.json --audit-dir /externo/reports --out /externo/reports --gsc-dir /privado/atual --previous-gsc-dir /privado/anterior --current-window 2026-11-08:2026-11-14 --previous-window 2026-11-01:2026-11-07 --private-out /privado/revisao-nova
```

Períodos e filtros devem ser confirmados pelo proprietário. Também suporta a exportação comum de páginas CSV/ZIP (`--page-export`, `--page-export-scope`) e observações agregadas verificadas (`--baseline-json`). Também suporta comparação privada de totais por propriedade em janelas finalizadas de 7/28 dias via `--property-performance-json`, separando somas por página e por dia. Não juntar tabelas independentes por aproximação. Os relatórios privados são criados em diretórios novos separados, com permissões restritas; essas entradas são rejeitadas em GitHub Actions.

Para mudanças de catálogo ou estrutura, `--indexing-examples-json` compara exemplos de motivos de não indexação observados pelo proprietário com as URLs de uma auditoria pública completa. Regista separadamente a data de atualização do relatório Google e a data da mudança do site. A lista de exemplos pode ser parcial: uma URL fora do sitemap atual não é, por si, uma falha técnica. O resultado detalhado fica apenas em `--private-out`; consultar [o formato](docs/CONFIGURATION.md).

## Evolução e higiene contínuas

Aplicar ao motor somente aprendizagens generalizáveis, comprovadas e cobertas por regressões. Regras específicas ficam nos consumidores. Testar antes de integrar, verificar a revisão exata, retirar branches já integradas e manter versões recuperáveis sem reescrever histórico. Remover documentação operacional obsoleta e nunca transportar segredos, tráfego, catálogos ou relatórios privados.

Consultar [aprendizagens reutilizáveis](docs/LEARNING.md) e [roteiro](docs/ROADMAP.md). O motor de auditoria é de leitura e proposta: não modifica sites, não envia visitas sintéticas, não publica conteúdos ou dados privados, não promete ranking nem vendas. O módulo opcional de atualização local só é chamado explicitamente pelo consumidor, fora das auditorias.
