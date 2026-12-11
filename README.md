# Core-sites — núcleo independente de crescimento SEO

Core reutilizável para acompanhar e melhorar os sites de afiliação, sem processos residentes e sem dependências na VPS.

## Estado e objetivos

**v3.1:** motor de auditoria técnica e de oportunidades comerciais com prioridades P0/P1/P2, até dois briefings editoriais por site, análise de links internos e entrada opcional de dados reais do Search Console (CSV privado). O perfil `early_site` é exclusivo do piloto Low Cost Europa: distingue sinais iniciais de sinais com maior suporte, sem autorizar edições automáticas. Execução via GitHub Actions; apenas relatórios e propostas, sem alterar sites ou gerar visitas artificiais.

**Piloto ativo: apenas Low Cost Europa** (`https://www.lowcost-europa.eu/`).

O Sevelora está **em espera** e não faz parte da configuração `sites.json` durante o piloto. Só volta a entrar após avaliação explícita dos resultados. O motor continua preparado para vários sites.

O catálogo do Low Cost e os seus links manuais não são modificados.

O catálogo do Sevelora, os links manuais do Low Cost, credenciais privadas, backups, GitHub de cada aplicação e a respetiva VPS permanecem intactos.

## O que faz

1. Descobre páginas através do sitemap XML público, sempre no domínio canónico. Valida aliases XML explicitamente configurados, igualdade de URLs com TXT e a rota anunciada em robots.txt, sem confundir entrega HTTP com indexação.
2. Respeita robots.txt e impõe limites rígidos de páginas, respostas e tempo.
3. Deteta problemas em títulos, canonicals, meta descriptions, headings, noindex, alt e ligações internas.
4. Prioriza oportunidades de conteúdo original orientado para compradores, sem inventar dados de pesquisa.
5. Publica relatórios JSON e Markdown como artefactos do GitHub Actions e mantém **uma issue de backlog por site**, sem duplicados.

## Ficheiros

- `seo_growth_core.py`: motor somente leitura em Python, sem bibliotecas externas.
- `growth_engine/`: importação opcional de CSV Search Console, prioridades por evidência e briefings comerciais.
- `sites.json`: registo dos sites e respetivas configurações públicas.
- `tests/`: testes offline do rastreio, oportunidades e segurança dos dados.
- `.github/workflows/seo-growth-core.yml`: testes, execução diária e relatórios.
- `docs/ROADMAP.md`: próximos passos para passar de auditoria a crescimento mensurável.
- `docs/OPEN_SOURCE_INTEGRATION.md`: funcionalidades aproveitadas como ideias, licenças e limites.
- `.github/workflows/seo-performance-sample.yml`: auditoria Lighthouse mobile manual e limitada.

## Executar

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 seo_growth_core.py --config sites.json --out reports --max-pages 20
python3 -m growth_engine.cli --config sites.json --audit-dir reports --out reports
```

O workflow automático do GitHub Actions para este piloto analisa só o Low Cost Europa e não instala nada na VPS e usa o runner temporário do próprio GitHub.
A cadência inicial é diária, 07:21 UTC. É possível iniciar uma auditoria manual em **Actions → SEO Growth Core → Run workflow**.

## Análise privada opcional do Search Console

O modo público continua diário e sem credenciais. A análise privada usa CSVs conjuntos de página + consulta (e país para detetar sobreposição por mercado), exportados com autorização, guardados fora do checkout. Não usar Windsor.ai, OAuth permanente ou dados privados no GitHub Actions.

Em ambiente local, depois da auditoria pública:

```bash
python3 -m growth_engine.cli --config sites.json --audit-dir reports --out reports \
  --gsc-dir /caminho/privado/atual --private-out /caminho/privado/nova-revisao
```

Para comparar dois períodos completos e consecutivos de 7 ou 28 dias, acrescentar
`--previous-gsc-dir /caminho/privado/anterior --current-window 2026-11-08:2026-11-14 --previous-window 2026-11-01:2026-11-07`
(datas meramente ilustrativas). Usar a mesma propriedade, tipo de pesquisa, país e dispositivo. Os CSVs têm o nome `lowcost-europa.csv`; não juntar tabelas independentes de páginas e consultas por aproximação. O relatório privado é opcional, numa pasta nova separada do checkout e dos relatórios públicos (permissões 0700/0600 em POSIX). Não publicar nem sincronizar esses dados. Não são necessários novos serviços, instalações na VPS ou tarefas agendadas.

O perfil inicial propõe revisão quando há pelo menos 5 impressões nas posições 4–30, ou 10 nas posições acima de 30 até 80, sem cliques. São limiares heurísticos, não previsões de ranking; sinais iniciais precisam de confirmação antes de editar. A regra já existente de 20 impressões, posição 2–35 e CTR abaixo de 3% tem prioridade. As comparações incluem apenas pares consulta/página/país presentes e não contraditórios nos dois períodos; ausência não significa zero. Sobreposição entre páginas no mesmo país/idioma é hipótese de revisão, não prova de canibalização.

### Ponto de partida a partir de capturas

Quando ainda não existe CSV conjunto, é possível validar um ficheiro JSON local de observações agregadas do próprio Search Console, sem as confundir com dados por consulta/página:

```bash
python3 -m growth_engine.cli --config sites.json --audit-dir reports --out reports \
  --baseline-json /caminho/privado/baseline.json --private-out /caminho/privado/nova-revisao
```

O formato `schema_version: 1` exige o site e propriedade de domínio correspondentes, origem `owner_search_console_screenshots`, data de captura, período visível, cliques/impressões agregados, termos observados sem métricas inventadas, cobertura filtrada pelo sitemap TXT com a sua data e estado das leituras TXT/XML. A cobertura e o CTR são calculados localmente. A posição média fica desconhecida; a análise conjunta continua `not_connected` até existir CSV. O ficheiro privado nunca entra no GitHub Actions, nos relatórios públicos ou no checkout. Pode acompanhar a análise conjunta com `--gsc-dir` quando disponível.

### Exportação normal de páginas e percurso comercial

O Core verifica os cartões realmente publicados nas páginas de categoria PT/ES do Low Cost: preço observado em EUR, referência de imagem HTTPS com alt, botão afiliado esperado e duplicados. Não abre os links afiliados nem conta pedidos de imagens. A auditoria HTML não comprova disponibilidade, entrega, cliques ou vendas.

A exportação normal do Search Console já é utilizável, sem construir manualmente o CSV conjunto. Guardar o ZIP ou a tabela Páginas.csv fora do checkout. Em modo local, com a auditoria existente em reports:

```bash
python3 -m growth_engine.cli --config sites.json --audit-dir reports --out reports \
  --page-export /caminho/privado/exportacao.zip \
  --page-export-scope "Web; 28 dias; todos os países e dispositivos; datas confirmadas pelo proprietário" \
  --private-out /caminho/privado/nova-revisao
```

As propostas específicas e as métricas por página ficam exclusivamente no relatório privado. O campo scope descreve os filtros e datas observados na exportação, não é uma verificação automática da origem. O módulo não junta as tabelas independentes de consultas e páginas, não atribui país com base no idioma do URL e não calcula vendas. A entrada conjunta anterior mantém-se disponível para decisões ao nível da consulta. Não há novas tarefas, dependências ou serviços.

## Limitações relevantes

- Não gera visitas, simulações humanas, proxies ou CTR artificial.
- Não consulta posições Google nem mede conversões sem dados de origem autorizados.
- Não regista visitas sintéticas nas métricas de negócio.
- Não faz publicação massiva, spam, alteração de afiliação ou reenvio repetitivo de URLs.
- O Google decide indexação e posicionamento; nenhuma ferramenta garante ranking.

Para ativar a análise comercial com dados reais, ainda é necessário fornecer uma exportação privada autorizada. Alterações específicas no site exigem PR revisto e validação; medir o efeito com dados reais, não com visitas simuladas. **Nenhum código de projetos externos foi copiado; foram estudadas as ideias e reimplementadas funcionalidades limitadas e próprias.**

## Evolução partilhada e higiene

As melhorias comprovadas no piloto Low Cost Europa devem regressar a este repositório como regras, testes e módulos reutilizáveis, sem copiar configurações, credenciais, catálogos ou código específico de Django/Next.js. As definições `sitemap_readiness.text_sitemap`, `xml_aliases` e `advertised_xml` permitem declarar a política de cada futuro site; o piloto atual continua restrito ao Low Cost. A revisão semanal confronta períodos comparáveis e métricas verificadas de pesquisa, saídas comerciais e vendas, mantendo dados privados fora do GitHub. Separar Lighthouse de laboratório, Core Web Vitals de campo e disponibilidade de imagens de fornecedor. Implementar apenas melhorias sustentadas por evidência; preservar PR, testes, histórico e versão de recuperação, retirar branches integradas e procedimentos obsoletos. Nenhum site é ativado ou publicado automaticamente pelo Core. Ver [registo de aprendizagem](docs/LEARNING-20261211.md).
