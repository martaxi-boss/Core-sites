# Aprendizagens universais

- A origem HTTPS sem caminho e a mesma origem com `/` identificam a mesma página inicial. Normalizar só essa equivalência nos sitemaps e na QA; não ocultar duplicados, URLs inseguras, consultas, fragmentos ou diferenças de caminhos internos.

- Distinguir um atributo ALT ausente de um ALT explicitamente vazio; este último pode ser correto em imagens decorativas ou redundantes e exige revisão semântica quando necessário. Não inventar descrições nem tratar toda imagem decorativa como erro.
- Um sitemap não representa necessariamente toda a rede de ligações: a paginação HTML pode ligar páginas mais profundas. Rastrear opcionalmente apenas rotas públicas expressamente autorizadas, com limite e regras robots; não confundir filtros/consultas com a página base nem afirmar cobertura quando o limite ou a recolha falham.
- Um sitemap pode ter aliases equivalentes. Validar o XML anunciado, a igualdade do conjunto de URLs, duplicados, redirects e disponibilidade de cada endpoint configurado; TXT não é obrigatório em todos os sites.
- O ficheiro robots deve ser avaliado pela regra aplicável mais específica. Uma verificação parcial não é uma aprovação integral.
- Separar falhas de infraestrutura de testes, aplicações e fornecedores externos. Uma imagem só está concluída quando a transferência e renderização estão completas; dimensões ou placeholders não bastam.
- Medir Lighthouse em laboratório sem confundir a pontuação com Core Web Vitals de campo, indexação ou ranking.
- Comparar janelas temporais iguais, distinguir ausência de evidência de zero e respeitar os limites de retenção e mudança de hora. A rota de idioma não identifica o país do visitante.
- Após uma mudança de catálogo ou rotas, comparar exemplos datados de não indexação com o sitemap atual sem confundir a contagem histórica do Search Console com páginas atuais. Exemplos são amostras incompletas; uma URL ausente pode ser antiga, redirecionada ou retirada legitimamente. A inspeção individual e o novo rastreamento do motor de busca têm tempos próprios.
- As métricas Search Console agregadas por propriedade e por página podem diferir legitimamente. Preservar os totais por propriedade, verificar janelas finalizadas e filtros iguais, nunca somar tabelas marginais para obter totais ou fabricar uma associação consulta/página. Avaliar títulos e descrições com intenção humana, sem tratar comprimentos como limites rígidos do Google.
- Separar tráfego de pesquisa, encaminhamentos comerciais, vendas e comissões verificadas. Não atribuir conversões sem dados suficientes.
- Uma atualização do motor deve ser testada com perfis fictícios distintos, versionada e adotada pelo consumidor somente após validação. Nunca copiar configurações ou credenciais de um consumidor para outro.

Registos operacionais específicos foram retirados da árvore ativa. O histórico Git permanece disponível para recuperação autorizada.

## Foco geográfico progressivo (2026-12-13)

Uma preferência de ordenação de rotas não garante um mercado ativo: os sinais GSC mais fortes podiam selecionar páginas de outros idiomas. A allowlist editorial opt-in e a filtragem explícita de país evitam dispersar propostas; páginas de mercados preparados continuam auditáveis. Sem alteração automática de sites, sem exclusão geográfica no motor de pesquisa e sem promessa de melhoria de ranking. Testar com domínios e métricas sintéticos, mantendo a configuração de cada consumidor fora deste repositório.

## Idioma por país e conteúdo localizado (2026-12-13)

Separar IP→país (base local licenciada), país→idioma (configuração do consumidor), rotas explícitas (prevalecem sobre IP), tradução da interface e tradução do conteúdo dinâmico. Não confiar em cabeçalhos do visitante; autorizar apenas o peer/proxy exato que substitui o valor. Páginas adaptativas não podem partilhar cache de HTML entre países. Excluir administração, APIs privadas e redirecionamentos comerciais. Testar a passagem do idioma para pesquisa, carregamentos adicionais e detalhes, não apenas o cabeçalho HTML. A política editorial e as URLs indexadas são independentes da língua apresentada. Um catálogo pode continuar único, com textos localizados separados e invalidados por alterações da fonte; nunca copiar preços, URLs, marcas, stock ou credenciais para um sistema de tradução. Qualidade da tradução real exige revisão; um teste sintético não prova cobertura editorial.

## Localização universal incremental

Uma montra pode traduzir interface e categorias e preservar nomes comerciais originais; outra pode necessitar de texto dinâmico localizado. Não confundir estas opções. A política externa distingue `preserve_source` de `translated_overlay`. Usar apenas projeções de texto autorizadas, namespace por consumidor, hash de perfil/fonte e revisão de motor; recuperar pares válidos, retirar IDs removidos, invalidar textos alterados, continuar perante falha isolada e repetir por lotes justos. Redirecionamentos, URLs de afiliação, preços e logística pertencem ao consumidor e nunca à tradução. O adaptador de atualização só grava um sidecar autorizado; os testes de contrato Python/JS não certificam qualidade ou licença de modelos reais.

## Evidência de segurança e cadência

- Separar presença de cabeçalhos HTTP da eficácia da política e do SEO. Um CSP report-only não equivale a uma política aplicada; reforçar primeiro a base compatível e validar navegação, recursos e checkout antes de apertar outras diretivas.
- Um job de recolha aprovado comprova aquela execução, não as horas intermédias. Comparar timestamp real da última recolha com cadência e tolerância explícitas. Tarefas recorrentes essenciais podem usar um timer local supervisionado, mantendo CI para deployment e canários independentes; não presumir periodicidade exata de cron externo. Distinguir relatório atrasado de indisponível e de zero medido; preservar privacidade e comparação de janelas completas.

## Migrações e aliases históricos

Um sitemap correto e todas as suas páginas autocanónicas não demonstram que URLs históricos fora do sitemap deixaram de competir no índice. A escolha de canónica pelo motor de pesquisa pode preferir uma variante antiga. Distinguir um seletor de idioma adaptativo intencional de um alias definitivamente retirado. Usar destinos estáveis e redirecionamentos permanentes nos aliases cuja migração foi autorizada; conservar versões explícitas e alternância de idioma. Não modificar automaticamente rotas ou confundir uma canónica HTML com um redirecionamento HTTP. Validar o primeiro salto, não os redirecionamentos externos, e acompanhar a canónica efetivamente escolhida com dados do proprietário. O Core só audita o contrato opt-in e dados fictícios; o consumidor decide e implementa a migração.
