# 17. Testes funcionais, integração e desempenho

## 1. Título

**Testes funcionais, integração e desempenho** — capítulo independente para verificar, com segurança e evidências reproduzíveis, uma API REST Serverless AWS de `records`.

## 2. Objetivos

Ao concluir este capítulo, a equipe poderá planejar e executar testes unitários, de integração e ponta a ponta; verificar autenticação Cognito e autorização de propriedade; estimar latência e comportamento sob concorrência; definir critérios de aceite; e preservar resultados úteis para revisão. Os testes de carga aqui descritos são exclusivamente para ambientes não produtivos autorizados.

## 3. Pré-requisitos

São necessários uma API REST já implantada em ambiente isolado de laboratório ou homologação, uma tabela DynamoDB de teste `Records`, a função `RecordsApiFunction`, um Cognito User Pool de teste e credenciais temporárias válidas para o perfil AWS. As rotas usadas são `GET/POST /records` e `GET/PUT/DELETE /records/{id}`, conforme implementadas pelo projeto. Se algum método não estiver implementado, marque-o como fora do escopo, não invente um resultado esperado.

Use dois usuários de teste distintos, Usuário A e Usuário B, autenticados no mesmo User Pool e sem dados reais. O usuário A deve possuir registros e B não deve possuir esses itens. Mantenha tokens, IDs, URLs e account IDs em variáveis conspícuas como `<TOKEN_ID_A>`, `<API_ID>`, `<ACCOUNT_ID>` e `<RECORDS_API_BASE_URL>`; não cole credenciais reais em documentação, scripts versionados ou relatórios.

Para exemplos AWS CLI, instale e configure AWS CLI v2 e `jq`; execute `aws sts get-caller-identity` para confirmar a identidade e a conta de laboratório antes de qualquer chamada. Para testes locais Python, use Python 3.12 apenas se estiver suportado na região/serviço e no momento da implantação; verifique os runtimes Lambda atualmente suportados na documentação oficial antes de qualificar essa versão como runtime de produção.

## 4. Introdução

Uma resposta HTTP `200` isolada não prova que a API está correta. O plano deve cobrir contrato, persistência, identidade, isolamento entre usuários, comportamento em falhas e limites de desempenho acordados. Separe claramente verificações locais (rápidas e determinísticas), integração com AWS (dependências reais em recursos descartáveis) e E2E (cliente até resposta HTTP passando pelo Gateway, authorizer, Lambda e DynamoDB).

A API Gateway REST API com authorizer `COGNITO_USER_POOLS` é distinta de um JWT authorizer de API Gateway HTTP API. Para métodos REST sem authorization scopes, o authorizer usa o ID token; com scopes OAuth definidos no método, usa access token. Confirme no próprio método e no fluxo de obtenção de token qual tipo se aplica; não trate os tokens como intercambiáveis. [1]

## 5. Conceitos

**Teste unitário** isola uma função ou módulo e substitui DynamoDB, contexto e demais dependências por doubles/mocks. **Integração** valida a interação entre partes concretas, como Lambda com tabela de teste ou Cognito com authorizer. **E2E** percorre endpoint HTTPS real, autorização, Lambda e armazenamento.

**Teste negativo de autorização** usa um token ausente, inválido ou pertencente a outro usuário para demonstrar que a operação é recusada ou não revela dados alheios. A autenticação confirma a identidade; a autorização de negócio verifica a propriedade do registro. A Lambda deve derivar `userId` exclusivamente da claim `sub` validada, em `event.requestContext.authorizer.claims` no evento proxy REST, nunca de query string, corpo, caminho ou header enviado pelo cliente.

**Teste de carga** verifica comportamento dentro da carga planejada; **stress** aumenta carga além do nível nominal para observar o modo de degradação e recuperação. Latência deve ser expressa por percentis (p50, p95, p99), além de taxa de erro e throughput, com método de medição e janela declarados. Um teste finito não garante desempenho futuro.

## 6. Arquitetura de teste

```mermaid
flowchart LR
  P[Postman / Newman] -->|HTTPS + Authorization| G[API Gateway REST API]
  G --> C[Cognito User Pools authorizer]
  G --> L[Lambda RecordsApiFunction]
  L -->|userId de claim sub| D[(DynamoDB Records de teste)]
  P -->|assertions e evidências| R[Relatório de execução]
  CW[CloudWatch métricas e logs] --> R
```

Uma suíte isolada deve usar nomes/contas/estágios não produtivos, dados sem informação pessoal e usuários descartáveis. A tabela segue a convenção `Records`, partition key string `userId`, sort key string `itemId` e `status-index` opcional. Nunca rode limpeza ou stress contra tabela, função, pool ou stage de produção.

## 7. Componentes sob teste

- Contrato HTTP: método, rota, headers, JSON, códigos de status e formato de erro documentados pelo projeto.
- Cognito e API Gateway REST: token correto, validação do authorizer e permissões por método.
- `RecordsApiFunction`: validação de entrada, extração segura de `sub`, regras de propriedade, tratamento de erros e serialização JSON.
- DynamoDB `Records`: gravação/leitura sob a chave composta `userId` + `itemId`; consulta por `status-index` apenas se o índice opcional realmente estiver provisionado e for usado.
- Cliente Postman: variáveis de ambiente, scripts de asserção, coleta de resultados e ausência de segredos exportados.

## 8. Requisitos e critérios verificáveis

Antes de executar, escreva os requisitos observáveis da implementação. No mínimo, confirme que: respostas válidas respeitam o contrato; entradas inválidas não causam gravação; usuário sem token não acessa método protegido; token rejeitado não chega a uma resposta de sucesso; usuário B não lê, altera ou remove item de A; o `userId` do request não muda a identidade; falhas não retornam stack trace ou dados sensíveis; e objetos `Decimal` vindos do DynamoDB são convertidos em tipos JSON aceitos, normalmente number inteiro/decimal conforme o contrato. A serialização padrão de `json.dumps` não serializa `Decimal` diretamente: teste explicitamente essa fronteira e defina política de precisão/representação compatível com o contrato.

Critérios de desempenho precisam ser acordados antes do ensaio, não inferidos dos resultados. Registre, por exemplo, limite acordado de p95, erro máximo e concorrência nominal como `<P95_ALVO_MS>`, `<ERRO_MAXIMO_PCT>` e `<CONCORRENCIA_ALVO>`. Se não houver SLO definido, reporte medidas sem declarar aprovação de desempenho.

## 9. Preparação do ambiente

1. Identifique conta, região `us-east-1` (placeholder convencionado), stage e recursos não produtivos. Confirme-os com a equipe responsável.
2. Faça snapshot/exportação de configuração relevante e assegure que nenhum dado de produção foi copiado. Crie dados sintéticos com prefixo, por exemplo `test-<RUN_ID>`.
3. Crie Usuário A e B na pool de teste por fluxo autorizado; obtenha tokens de teste sem gravá-los em coleção compartilhada. Use `<TOKEN_ID_A>` e `<TOKEN_ID_B>` como placeholders neste material.
4. Escolha um único conjunto pequeno para teste funcional. Para carga, defina volume, duração, rampa, concorrência, limites de custo e condição de parada. Não use uma repetição massiva descontrolada do Runner como gerador de carga.
5. Confirme alarmes, logs, limites de concorrência e capacidade de downstream. Avise responsáveis e execute em janela acordada.

## 10. Instalação e ferramentas

Instale Postman Desktop ou use Postman CLI/Newman de acordo com política interna. Para testes de função, configure ambiente Python isolado e dependências de teste já adotadas pelo projeto (por exemplo, `pytest`); não instale pacotes diretamente no ambiente global. Para testes HTTP automatizados, a coleção Postman deve usar variáveis e não conter tokens exportados.

Newman pode executar coleções em pipeline quando compatível com as políticas do projeto. O recurso de execução/performance do Postman CLI e as opções disponíveis dependem da edição e da versão; valide a documentação do produto antes de basear a aprovação em um recurso específico. Em qualquer ferramenta, limite a concorrência e proteja o endpoint de produção.

## 11. Configuração da coleção Postman

Crie ambiente `records-lab` com variáveis `baseUrl=<RECORDS_API_BASE_URL>`, `tokenA=<TOKEN_ID_A>`, `tokenB=<TOKEN_ID_B>`, `recordId=<ITEM_ID_DE_TESTE>` e `runId=<RUN_ID>`. Marque segredos como sensíveis/locais quando a ferramenta permitir; não sincronize ou exporte token. Configure autorização Bearer no nível apropriado e substitua token por requisição para testes negativos. Use HTTPS e desative opções que imprimam headers sensíveis em logs.

A API Gateway REST configurada com Cognito User Pools não é uma HTTP API com JWT authorizer. Para REST, os authorization scopes no método determinam o uso de access token; sem scopes, o authorizer usa ID token. Em Postman, envie no header `Authorization: Bearer <token>` o token correspondente ao método implantado. [1]

## 12. Parametrização das execuções

Registre em cada execução: `runId`, commit/build, data UTC, conta/ambiente/stage, região, versão da função, runtime configurado, método/rota, usuário sintético, tamanho do payload, número de amostras, concorrência e janela. A região de exemplo é `us-east-1`, não um valor fixo para toda implantação. Não grave tokens, senhas ou dados pessoais nos relatórios.

Para desempenho, registre clientes e localização do gerador, condições de rede, warm/cold start se medido, retries, timeout do cliente e se a latência inclui conexão TLS e rede. Compare ensaios equivalentes; não atribua uma diferença à Lambda sem separar latência cliente/API Gateway, erros e duração da função.

## 13. Exemplos de testes funcionais

Exemplos abaixo supõem que a resposta de criação devolve `itemId` e que o contrato adotado usa `201`; ajuste somente se o contrato formal aprovado definir outro status ou formato.

**Criar registro (usuário A):** `POST {{baseUrl}}/records`, Bearer `{{tokenA}}`, corpo JSON sintético válido. Validar status esperado, JSON, presença de ID e campos contratados. Em seguida, guardar o ID como `recordId` apenas no contexto local.

**Listar registros:** `GET {{baseUrl}}/records` com token A; validar que a resposta é uma lista conforme contrato e contém registro criado. Com token B, confirmar que não há exposição do item de A.

**Ler/alterar/remover:** executar `GET`, `PUT` e `DELETE /records/{{recordId}}` conforme métodos implementados. Verificar estado final com leitura e garantir que a chave usada no acesso inclui a identidade validada. Evite assertar formato de erro não documentado: valide o status estabelecido pelo contrato e ausência de dados do outro usuário.

**Entrada inválida:** enviar JSON malformado, campo obrigatório ausente, tipo incorreto e payload acima do limite documentado, um caso de cada vez. Confirmar rejeição consistente e ausência de side effect. Use registros descartáveis.

**Decimal:** criar/recuperar atributo numérico representado internamente como `Decimal` no DynamoDB e confirmar que serialização resulta em JSON válido e valor compatível com a precisão definida. Não converter indiscriminadamente para `float` se a precisão financeira/exata fizer parte do contrato.

## 14. CLI completo quando pertinente

Os comandos a seguir são de leitura para inspeção de identidade, logs e métricas; não criam carga nem alteram configuração. Defina placeholders explicitamente e faça inspeção prévia da conta. Pré-requisitos: AWS CLI v2, `jq` e permissões de leitura CloudWatch/Lambda. O perfil e a conta devem pertencer ao laboratório.

```bash
export AWS_PROFILE='<PERFIL_LAB>'
export AWS_REGION='us-east-1'                 # região placeholder deste capítulo
export FUNCTION_NAME='RecordsApiFunction'
export LOG_GROUP='/aws/lambda/RecordsApiFunction'
export RUN_START='2026-12-05T14:00:00Z'       # substitua pela janela UTC real
export RUN_END='2026-12-05T14:15:00Z'

aws sts get-caller-identity --profile "$AWS_PROFILE"
aws lambda get-function-configuration \
  --function-name "$FUNCTION_NAME" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query '{FunctionName:FunctionName,Runtime:Runtime,Timeout:Timeout,MemorySize:MemorySize,Version:Version}'

aws logs tail "$LOG_GROUP" --since 15m --format short \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"

cat > /tmp/records-metrics.json <<'JSON'
[
  {"Id":"inv","MetricStat":{"Metric":{"Namespace":"AWS/Lambda","MetricName":"Invocations","Dimensions":[{"Name":"FunctionName","Value":"RecordsApiFunction"}]},"Period":60,"Stat":"Sum"},"ReturnData":true},
  {"Id":"err","MetricStat":{"Metric":{"Namespace":"AWS/Lambda","MetricName":"Errors","Dimensions":[{"Name":"FunctionName","Value":"RecordsApiFunction"}]},"Period":60,"Stat":"Sum"},"ReturnData":true},
  {"Id":"thr","MetricStat":{"Metric":{"Namespace":"AWS/Lambda","MetricName":"Throttles","Dimensions":[{"Name":"FunctionName","Value":"RecordsApiFunction"}]},"Period":60,"Stat":"Sum"},"ReturnData":true},
  {"Id":"dur","MetricStat":{"Metric":{"Namespace":"AWS/Lambda","MetricName":"Duration","Dimensions":[{"Name":"FunctionName","Value":"RecordsApiFunction"}]},"Period":60,"Stat":"p95"},"ReturnData":true},
  {"Id":"conc","MetricStat":{"Metric":{"Namespace":"AWS/Lambda","MetricName":"ConcurrentExecutions","Dimensions":[]},"Period":60,"Stat":"Maximum"},"ReturnData":true}
]
JSON
aws cloudwatch get-metric-data \
  --metric-data-queries file:///tmp/records-metrics.json \
  --start-time "$RUN_START" --end-time "$RUN_END" \
  --scan-by TimestampAscending --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

`--profile` seleciona credenciais locais; `--region` define região; `--since` limita a janela de logs; `--metric-data-queries` recebe a especificação de métricas; `--start-time` e `--end-time` delimitam intervalo UTC; `--scan-by` ordena timestamps. Métricas Lambda são publicadas no CloudWatch em intervalos de um minuto, portanto janelas muito curtas podem não apresentar pontos completos. [2]

Esperado: identidade da conta de laboratório, configuração da função, logs sem segredos e séries de invocações/erros/throttles/duração/concurrency para a janela. `ConcurrentExecutions` sem dimensão é métrica agregada da região; não a interprete como concorrência exclusiva dessa função. Para análise específica, use dimensões suportadas e verifique a dimensão `FunctionName` nas métricas disponíveis. Erros comuns: `AccessDenied` (solicite somente leitura apropriada), `ResourceNotFound` (confira região/nome/log group) e ausência de pontos (confira janela, dimensão e tráfego). A CLI não mede p95 ponta a ponta do cliente; use resultados do cliente/Postman para isso.

## 15. Código comentado quando pertinente

Exemplo de scripts Postman para uma resposta JSON. Coloque-os em **Post-response**. O status `200` é ilustrativo para uma leitura; ajuste ao contrato documentado. `pm.test` e `pm.expect` permitem definir asserções e inspecionar resultados no Postman. [3]

```javascript
pm.test("resposta tem status esperado", function () {
  pm.response.to.have.status(200);
});

pm.test("resposta de leitura é JSON válido", function () {
  pm.response.to.be.json;
  const body = pm.response.json();
  pm.expect(body).to.be.an("object"); // ajuste se o contrato retornar array
});

pm.test("não expõe identidade de outro usuário", function () {
  const raw = pm.response.text();
  pm.expect(raw).not.to.include("<SUB_DO_USUARIO_B>");
});
```

Para teste de ownership, não alegue que comparar texto substitui validação semântica: decodificação de JWT no cliente é apenas auxiliar, e a verificação confiável deve usar tokens reais emitidos pelo pool de teste e observar respostas/estado. Nunca coloque uma asserção permissiva que aceite indiscriminadamente `200` e `403`; documente a política do endpoint e valide ausência de leitura/alteração indevida.

Para teste unitário, injete um evento REST de proxy com claim de teste `sub` e mocks de DynamoDB. O teste deve variar `event.body.userId` e query param para demonstrar que a identidade usada continua sendo a claim validada. Não use evento fabricado para provar a validação criptográfica do Cognito: isso é responsabilidade do teste integrado via authorizer.

## 16. Console AWS

No console, selecione primeiro a conta e região de laboratório. Em API Gateway, confira que o recurso é REST API, o método está associado ao authorizer Cognito User Pools esperado e scopes do método correspondem ao token escolhido. Em Lambda, confirme alias/versão e configuração sem alterar durante o ensaio. Em DynamoDB, valide tabela `Records`, chaves `userId` e `itemId` e, se aplicável, GSI `status-index`. No CloudWatch, observe métricas e logs na janela do teste.

Console de teste da API ou invocação direta da Lambda pode não cobrir o caminho E2E via HTTPS e authorizer. Não use essas chamadas como substituto para comprovar autorização real no Gateway. Evite editar método, tabela ou configuração enquanto a suíte está rodando.

## 17. Integrações e camadas de teste

**Unitários:** teste validação, transformação, regra de ownership, mapeamento de erro e conversor de `Decimal` com dados controlados. Não conecte AWS nos unitários. **Integração:** use tabela/pool/função de laboratório reais e confirme persistência, estrutura da chave composta, consultas e tratamento de erros dependentes do serviço. **E2E:** envie requests HTTPS pelo stage real, com tokens A/B emitidos pelo Cognito de teste, e observe a resposta e estado persistido. **Contrato:** compare request/response com especificação OpenAPI ou contrato aprovado do projeto.

Um teste Lambda direto com `aws lambda invoke` é útil para integração do handler, mas não executa o fluxo de autenticação do API Gateway. Se usado, forneça evento representativo e dados descartáveis e não o rotule como E2E. As claims REST proxy chegam em `event.requestContext.authorizer.claims`; a aplicação deve validar a presença de `sub` e falhar de modo seguro se ausente.

## 18. Segurança e testes negativos de AuthZ

Execute uma matriz explícita, mantendo o mesmo item de A:

| Cenário | Credencial/request | Resultado a comprovar |
|---|---|---|
| Sem token | header ausente | método protegido não retorna dados de sucesso |
| Token inválido/expirado | valor inválido ou expirado controlado | rejeição pelo Gateway/authorizer |
| Token de A | leitura do próprio item | acesso conforme contrato |
| Token de B | GET do item de A | não revela conteúdo; política pode ser 403 ou 404 conforme contrato |
| Token de B | PUT/DELETE item de A | nenhuma alteração nem remoção do item de A |
| A com `userId` adulterado no body/query | identidade do token continua sendo A; nenhuma capacidade de se fazer passar por B |
| Claim `sub` ausente no evento de unidade | evento mockado incompleto | Lambda falha de forma segura sem inferir usuário de input |

Não tente falsificar ou adulterar assinatura de token para acessar contas reais. Tokens expirados devem ser obtidos/controlados em laboratório. Verifique estado no DynamoDB de teste após tentativas negativas. Códigos de erro exatos dependem do contrato e do comportamento configurado no Gateway; não assuma que toda rejeição terá o mesmo status. O requisito essencial é ausência de acesso ou side effect não autorizado.

## 19. Plano de teste funcional e de desempenho

Organize execução por blocos: (a) smoke de saúde/rota autorizada; (b) CRUD válido e validação de schema; (c) cenários inválidos e idempotência conforme contrato; (d) matriz AuthZ acima; (e) integração com DynamoDB; (f) carga nominal; (g) stress gradual e recuperação.

Para carga, escolha poucos endpoints representativos e perfil realista, com dados sintéticos. Use rampa baixa, patamar, aumento controlado e pausa de recuperação. Defina teto de requisições por segundo, duração e concorrência, e um operador com autorização para abortar. Pare imediatamente se houver impacto em outros consumidores, custos inesperados, throttles crescentes, taxa de erro acima do limite, alarmes críticos ou backlog/latência downstream. Não rode stress em produção nem contra limites compartilhados sem aprovação formal e plano de mitigação.

Postman é apropriado para testes funcionais e pode oferecer recursos de performance conforme plano/versão. Para concorrência e teste distribuído de escala, selecione uma ferramenta aprovada para esse fim e valide seus limites; não extrapole resultados de uma execução leve no Collection Runner. AWS recomenda load test da função para determinar timeout adequado, considerando dependências e concorrência. [4]

## 20. Validação e critérios de aceite

Uma execução funcional é aprovada quando todos os casos mandatórios passam, as respostas respeitam contrato, os testes negativos não produzem leitura ou mutação indevida e não há segredos em logs/resultados. Casos não executados devem aparecer como “não executado”, não como aprovado.

A aprovação de desempenho requer SLOs aprovados previamente e comparação com eles: latência p50/p95/p99 do cliente, throughput, percentual de erro, `Duration`, `Errors`, `Throttles` e concorrência Lambda, mais sinais relevantes de API Gateway/DynamoDB. Registre carga e ambiente. Se o gerador de carga saturar, a rede variar ou faltar ponto de métrica, classifique como inconclusivo. Não confunda `Duration` Lambda com latência percebida, nem p95 de função com p95 HTTP.

Após stress, confirme que o serviço retorna ao comportamento esperado e que os registros de teste foram removidos por processo controlado. Faça limpeza apenas por seletor/tag/runId, sempre em recursos descartáveis; valide amostra antes de exclusão em lote.

## 21. Troubleshooting

- **401/Unauthorized:** confirme URL/stage, token não expirado e tipo de token adequado. Em método REST Cognito sem scopes, teste ID token; com scopes OAuth, access token e scope exigido. Não confunda authorizer REST com HTTP API JWT authorizer.
- **403/Forbidden:** verifique scope/permissão do método e distinção entre rejeição do authorizer e regra de propriedade. Consulte logs sem registrar token.
- **200 com dados de outro usuário:** interrompa ensaio; isso é falha crítica de autorização. Preserve evidências sanitizadas, suspenda a exposição do ambiente e corrija a Lambda para usar somente `sub` validado e chave composta apropriada.
- **500 ao serializar:** procure `Decimal` em objeto de resposta; implemente conversão explícita conforme precisão e contrato e cubra por teste.
- **Throttles ou picos de latência:** compare concorrência, taxa de invocação, duração e downstream. Verifique limites/quota e capacidade da tabela; não aumente limites às cegas.
- **Sem métricas/logs:** confira conta, região, período, nome exato da função/log group, permissões e atraso de publicação. As métricas padrão Lambda aparecem em intervalos de um minuto. [2]
- **Flutuação entre repetições:** controle payload, número de amostras, aquecimento, rede, cliente, retries e concorrência; repita janela comparável antes de concluir.

## 22. Boas práticas

Mantenha testes determinísticos e idempotentes; gere identificadores exclusivos por execução; limpe apenas dados pertencentes ao run; separe testes destrutivos; use token de curta duração e variáveis locais; registre versões; e mantenha evidências sanitizadas. Inclua unitários no pipeline e E2E contra ambiente isolado em estágio apropriado. Use mocks para velocidade, mas nunca conclua segurança apenas com mocks.

Analise todas as respostas não-2xx e exceções sem vazar tokens ou corpo sensível. Defina retries explicitamente; retries podem multiplicar carga e distorcer métricas. Escolha percentis e limiares antes do ensaio. Siga least privilege para papéis de teste e coleta de métricas.

## 23. Operação do ensaio

Antes: confirme autorização escrita, alvo não produtivo, janela, responsável, orçamento/teto, rollback/abort, dashboard e contato de operação. Durante: acompanhe taxa enviada, concorrência, erro, latência, throttles e custos; pause diante de qualquer condição de parada. Depois: cesse gerador, aguarde recuperação, confira saúde, valide e limpe dados sintéticos, exporte relatório sem credenciais e comunique incidentes.

Não reduza timeout ou concorrência de forma impulsiva durante ensaio ativo. Alterações de configuração invalidam comparabilidade; encerre, registre a alteração e inicie nova execução identificada.

## 24. Checklist de execução

- [x] Conta, região `us-east-1` placeholder, stage e recursos verificados como não produtivos.
- [x] Contrato e critérios de aceite registrados antes dos testes.
- [x] Usuários A/B e registros sintéticos preparados; nenhum dado real usado.
- [x] Coleção e ambiente Postman usam placeholders/segredos locais, sem tokens exportados.
- [x] Unitários, integração, E2E e matriz AuthZ executados e resultados separados.
- [x] Manipulação de `Decimal` e isolamento por `sub` cobertos.
- [x] Carga autorizada, limitada, gradual e com condição de aborto.
- [x] Latência cliente, erros, throughput, duração e concorrência medidos na janela correta.
- [x] Nenhum acesso ou side effect cruzado entre usuários.
- [x] Dados limpos por runId e relatório sanitizado arquivado.

## 25. Referências oficiais

[1] "Control access to REST APIs using Amazon Cognito user pools as an authorizer"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[2] "Using CloudWatch metrics with Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics.html
<br>

[3] "Write scripts to test API response data in Postman"
<br>https://learning.postman.com/docs/tests-and-scripts/write-scripts/test-scripts/
<br>

[4] "Best practices for working with AWS Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/best-practices.html
<br>

[5] "Monitoring concurrency for a Lambda function"
<br>https://docs.aws.amazon.com/lambda/latest/dg/monitoring-concurrency.html
<br>

[6] "Lambda quotas"
<br>https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html
<br>

[7] "Run a performance test with Postman CLI"
<br>https://learning.postman.com/docs/postman-cli/postman-cli-run-performance-test/
<br>

[8] "Lambda runtimes"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

## 26. Conclusão

Uma API só está pronta quando seus contratos, integrações, identidade e isolamento de propriedade foram verificados, além de ter evidências de desempenho interpretadas contra metas explícitas. Faça primeiro os testes unitários e funcionais, avance para E2E em ambiente isolado e só então execute carga autorizada e limitada. Preserve os resultados, corrija falhas de autorização antes de qualquer avanço e nunca use produção como laboratório de stress.

------------------------------------------------------------------------

**`Informática para Internet`**

O suporte fornecido por corporações permite-nos o desenvolvimento e implementação de programas, projetos e recursos para Eduardo.Inf.Br. Através dessas parcerias é possível que empreendedores e proprietários de pequenas empresas, recebam ampla variedade de conteúdos e ferramentas por meio de sistemas e suporte. "[Eduardo.Inf.Br](https://informatizar.netlify.app/)".

---

<img 
    align="left" 
    alt="HTML"
    title="HTML" 
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/html5/html5-original.svg" 
/>
<img 
    align="left" 
    alt="CSS" 
    title="CSS"
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/css3/css3-original.svg" 
/>
<img 
    align="left" 
    alt="JavaScript" 
    title="JavaScript"
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/javascript/javascript-original.svg" 
/>
<img 
    align="left" 
    alt="Bootstrap"
    title="Bootstrap" 
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/bootstrap/bootstrap-original.svg" 
/>
<img 
    align="left" 
    alt="Git" 
    title="Git"
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/git/git-original.svg" 
/>
