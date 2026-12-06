# 08 — Amazon API Gateway: conceitos e arquitetura

## 1. Título

**Amazon API Gateway: conceitos e arquitetura** — capítulo independente para projetar, configurar, publicar, proteger e testar uma API REST Serverless AWS usando Cognito User Pool, API Gateway REST API, Lambda Python, DynamoDB e Postman.

Convenções deste capítulo: região ilustrativa `us-east-1`; tabela `Records`, com partition key string `userId` e sort key string `itemId`; GSI opcional `status-index`; função `RecordsApiFunction`; User Pool do Amazon Cognito; rotas `/records` e `/records/{id}`. Todo ID e URL entre colchetes angulares é placeholder conspícuo. Não copie valores fictícios como se fossem reais.

## 2. Objetivos

Ao final, você poderá explicar a diferença entre REST API e HTTP API no API Gateway, mapear recursos e métodos para operações de negócio, entender integração Lambda proxy, reconhecer o papel de deployment e stage, habilitar autorização Cognito, configurar CORS, aplicar validação e limites, observar métricas/logs e testar chamadas autenticadas no Postman.

O capítulo descreve a arquitetura e instruções de configuração. Não cria automaticamente todos os recursos associados (User Pool, tabela, Lambda, domínio ou cliente Cognito); esses componentes devem existir ou ser criados conforme os capítulos correspondentes do manual.

## 3. Pré-requisitos

Tenha uma conta AWS autorizada, AWS CLI configurada com perfil adequado, acesso à região `us-east-1`, User Pool Cognito existente, Lambda `RecordsApiFunction` existente, tabela `Records` existente, e permissão administrativa apropriada para configurar API Gateway, Lambda permissions, Cognito e CloudWatch Logs. O runtime Python 3.12 é usado somente como exemplo: confirme na documentação da AWS que o runtime ainda é suportado na região e no momento da implantação.

Para testar, instale Postman e obtenha um token emitido pelo User Pool. Configure no Postman apenas placeholders como `<COGNITO_ID_TOKEN>` ou `<COGNITO_ACCESS_TOKEN>`; nunca registre token real em repositório, documentação compartilhada ou captura de tela.

## 4. Introdução

Amazon API Gateway é a borda HTTP gerenciada que recebe requisições, aplica controles configurados e encaminha chamadas à integração. Nesta arquitetura, a REST API autentica o token Cognito no autorizador, encaminha o evento ao Lambda e retorna a resposta produzida pelo backend. A função aplica autorização de negócio por proprietário e acessa DynamoDB com suas permissões IAM.

A API Gateway não substitui a lógica da aplicação. Um token aceito prova que o token é válido segundo o autorizador e as regras do método; não prova que o usuário pode ler ou alterar qualquer registro. A função deve usar a claim validada `sub` como identidade do proprietário e jamais confiar em `userId` fornecido no caminho, query string ou corpo.

## 5. Conceitos

**REST API e HTTP API.** Ambas expõem APIs HTTP gerenciadas. REST API oferece recursos adicionais úteis neste projeto, incluindo request validation, API keys/usage plans com limites por cliente, endpoint privado, integração com AWS WAF, cache, execução de testes e opções de logging mais amplas. HTTP API é produto separado, com conjunto de recursos mais enxuto e menor preço em muitos cenários; pode suportar JWT authorizer, mas esse não é o autorizador Cognito User Pools tradicional de REST API. Escolha REST API quando precisar das capacidades específicas, não por presumir equivalência entre os dois produtos. Consulte a comparação oficial antes de decidir, pois recursos e preços podem mudar. [1]

**Recurso e método.** Recurso é um caminho, como `/records` ou `/records/{id}`. Método é uma operação HTTP configurada nesse recurso, como `GET`, `POST`, `PATCH` ou `DELETE`. `{id}` é um parâmetro de caminho, não uma variável automaticamente autorizada.

**Endpoint, integração e resposta.** O endpoint é a URL pública ou privada na qual clientes chamam a API. A integração encaminha um método a Lambda ou outro backend. Em integração Lambda proxy, API Gateway repassa detalhes da requisição no evento e espera da função um objeto de resposta no formato proxy.

**Deployment e stage.** Alterações à configuração da REST API precisam ser implantadas para que um stage as sirva. Deployment é uma fotografia da configuração publicada; stage é um nome apontando para deployment, por exemplo `dev` ou `prod`, e compõe a URL padrão. Modificar recursos sem publicar não garante que o endpoint existente use a alteração. [2]

**Modelo e validação.** Modelos descrevem estrutura de payload, frequentemente em JSON Schema. Request validator pode verificar parâmetros obrigatórios e/ou corpo conforme modelo associado. Validação de formato não substitui validação semântica e autorização na Lambda.

**Autorização Cognito User Pools em REST API.** O tipo tradicional é `COGNITO_USER_POOLS`, associado a métodos selecionados. Sem authorization scopes definidos no método, o autorizador valida token de identidade (ID token) e as claims de identidade podem chegar a `event.requestContext.authorizer.claims`. Com scopes OAuth configurados, o método exige access token com um dos scopes requeridos; implemente e teste esse modo conscientemente. Isso não é o mesmo mecanismo/configuração do JWT authorizer de HTTP API. [3]

## 6. Arquitetura

```mermaid
flowchart LR
  C[Cliente / Postman] -->|HTTPS + Authorization Bearer token| G[API Gateway REST API]
  G --> A[Cognito User Pools authorizer]
  A -->|claims validadas| M[Recurso e método]
  M -->|Lambda proxy integration| L[RecordsApiFunction]
  L -->|userId = claim sub; IAM role| D[(DynamoDB Records)]
  G -. métricas e access logs .-> CW[CloudWatch]
  L -. logs de aplicação .-> CW
```

Fluxo esperado para `GET /records/{id}`: cliente apresenta token Cognito no cabeçalho `Authorization`; autorizador verifica o token; API Gateway invoca o método implantado; Lambda lê `sub` do contexto de autorização; Lambda consulta a chave `userId = sub` e `itemId = id`; resposta proxy retorna status, cabeçalhos e corpo JSON. Para listagem, a Lambda também deve restringir a consulta à partition key do usuário. Não permita que `?userId=` determine a identidade.

## 7. Componentes

- **REST API**: configuração de recursos, métodos, autorização, integração, modelos, respostas, stages e logging.
- **Cognito User Pool authorizer**: verifica token de usuário; o método escolhe se exige ID token ou scopes OAuth de access token.
- **`RecordsApiFunction`**: roteia operações, valida regras do domínio e garante ownership.
- **`Records`**: armazena itens com `userId` (partition key string) e `itemId` (sort key string); GSI `status-index` é opcional e só deve ser usado se modelagem/consultas justificarem.
- **CloudWatch**: recebe access logs/API Gateway e logs de execução quando ativados, além de logs da função e métricas.
- **Postman**: envia requisições e tokens para testes. Não é componente de runtime.

## 8. Requisitos

Defina contrato antes de criar métodos. Uma sugestão mínima: `POST /records` cria item do usuário; `GET /records` lista apenas seus itens; `GET /records/{id}` lê item próprio; `PATCH /records/{id}` atualiza campos permitidos; `DELETE /records/{id}` remove item próprio. Um `OPTIONS` pode ser necessário para preflight CORS em clientes de navegador.

Decida códigos HTTP, formato de erro, tamanho e campos permitidos, política de CORS, token esperado, scopes (se aplicáveis), retenção de logs, limites e resposta para item de outro usuário. Para evitar enumeração de recursos, muitas APIs respondem `404` tanto para item inexistente quanto para item de outro proprietário; documente uma escolha consistente.

## 9. Preparação

Use CLI v2 e valide a identidade e a região antes de qualquer alteração. IDs existentes serão descobertos com comandos de listagem; não invente identificadores. Exemplo:

```bash
aws sts get-caller-identity --profile <AWS_PROFILE>
aws configure get region --profile <AWS_PROFILE>
aws apigateway get-rest-apis --region us-east-1 --profile <AWS_PROFILE>
aws cognito-idp list-user-pools --max-results 60 --region us-east-1 --profile <AWS_PROFILE>
aws lambda get-function --function-name RecordsApiFunction --region us-east-1 --profile <AWS_PROFILE>
aws dynamodb describe-table --table-name Records --region us-east-1 --profile <AWS_PROFILE>
```

`--profile` escolhe credenciais nomeadas; `--region` fixa a região para evitar operar no local errado. Resultado esperado: identidade AWS autorizada e recursos encontrados. Se houver `AccessDenied`, solicite política/permissão apropriada ao administrador; se não houver recurso, crie-o no capítulo do componente, em vez de prosseguir com ID improvisado.

## 10. Instalação

Não há pacote de API Gateway para instalar no cliente. O serviço é configurado pelo Console, SDK ou AWS CLI. Instale/atualize AWS CLI conforme guia oficial e instale Postman por canal oficial. Verifique `aws --version`. Runtime da Lambda: use Python 3.12 somente se ainda suportado; confirme a lista oficial de runtimes antes da publicação. Nenhum comando desta seção instala recursos ou altera a API.

## 11. Configuração

No Console AWS, abra **API Gateway** na região escolhida e crie uma **REST API**, não HTTP API. Para laboratório, endpoint Regional é simples; em produção, selecione endpoint, domínio, exposição e controles conforme requisitos. Crie os recursos `/records` e filho `/{id}`. Associe métodos HTTP necessários, integração Lambda proxy para `RecordsApiFunction`, e o autorizador Cognito User Pools aos métodos protegidos.

A permissão para API Gateway invocar a função Lambda é separada da autorização do usuário final. Configure o resource-based policy da função permitindo `apigateway.amazonaws.com` invocar apenas a API/método/stage necessários. Não substitua a role de execução Lambda por essa permissão; a role da função deve ter acesso mínimo à tabela e índices necessários.

Crie/atualize um deployment e stage, por exemplo `dev`. Teste endpoint do stage. Para produção, mudanças devem passar por revisão, deployment controlado, validação pós-publicação e estratégia de rollback. Desabilitar a autorização apenas para “fazer o teste funcionar” não é uma correção aceitável para produção.

## 12. Parametrização

Parâmetros a registrar em configuração segura do projeto: `<AWS_ACCOUNT_ID>`, região (`us-east-1` como exemplo), `<REST_API_ID>`, `<COGNITO_USER_POOL_ID>`, `<STAGE_NAME>`, `<LAMBDA_ARN>`, URL do endpoint, origem CORS permitida e, se necessário, `<OAUTH_SCOPE>`. IDs e URLs são placeholders até serem obtidos na conta.

Configure autorizer `COGNITO_USER_POOLS` com o User Pool na mesma região compatível com a configuração escolhida; informe o token no cabeçalho esperado pelo método, tipicamente `Authorization`. Use `IdentitySource` `method.request.header.Authorization`. Não defina scopes se a intenção é fluxo baseado em ID token. Se usar scopes, configure scopes válidos no método e envie access token compatível. O cliente pode receber ambos os tokens; não os confunda.

## 13. Exemplos

Contrato ilustrativo de rotas:

```text
POST   /records       criar registro do usuário autenticado
GET    /records       listar registros do usuário autenticado
GET    /records/{id}  buscar registro próprio
PATCH  /records/{id}  atualizar registro próprio
DELETE /records/{id}  remover registro próprio
OPTIONS /records      preflight CORS, se necessário
OPTIONS /records/{id} preflight CORS, se necessário
```

Chamada Postman: `GET https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE_NAME>/records/<ITEM_ID>` com `Authorization: Bearer <COGNITO_ID_TOKEN>` quando método não exige scopes. Se o método usa scopes OAuth, envie `Bearer <COGNITO_ACCESS_TOKEN>` contendo o scope requerido. O formato Bearer é recomendado para header; confirme a configuração do método. Resposta esperada é o contrato definido pela aplicação, por exemplo `200` e JSON para leitura própria, `401/403` para token/autorização inválidos conforme contexto e `404` para não encontrado.

Cabeçalhos CORS são necessários para navegadores, não para Postman. Postman não aplica política CORS do navegador e, portanto, não demonstra que CORS está corretamente configurado.

## 14. CLI completo quando pertinente

Os comandos seguintes são uma sequência operacional parcial e explícita: criam o autorizador Cognito para uma REST API já existente, consultam recursos, e publicam um deployment. Eles não criam toda a API, recursos, métodos, integração Lambda, modelos, CORS ou stage. Preencha os placeholders com valores descobertos. Não execute até confirmar conta e região.

```bash
export AWS_PROFILE='<AWS_PROFILE>'
export AWS_REGION='us-east-1'
export REST_API_ID='<REST_API_ID>'
export USER_POOL_ID='<COGNITO_USER_POOL_ID>'
export STAGE_NAME='dev'

# Confirme conta ativa e recursos existentes.
aws sts get-caller-identity --profile "$AWS_PROFILE"
aws apigateway get-rest-api --rest-api-id "$REST_API_ID" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
aws cognito-idp describe-user-pool --user-pool-id "$USER_POOL_ID" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"

# Cria autorizer tradicional Cognito User Pools.
AUTHORIZER_ID=$(aws apigateway create-authorizer \
  --rest-api-id "$REST_API_ID" \
  --name RecordsCognitoAuthorizer \
  --type COGNITO_USER_POOLS \
  --provider-arns "arn:aws:cognito-idp:${AWS_REGION}:<AWS_ACCOUNT_ID>:userpool/${USER_POOL_ID}" \
  --identity-source 'method.request.header.Authorization' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query id --output text)
printf 'Authorizer ID: %s\n' "$AUTHORIZER_ID"

# Inspecione árvore de recursos e localize IDs de /records e /records/{id}.
aws apigateway get-resources --rest-api-id "$REST_API_ID" --embed methods \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"

# Publique configuração existente no stage nomeado.
aws apigateway create-deployment --rest-api-id "$REST_API_ID" \
  --stage-name "$STAGE_NAME" \
  --description 'Publicação revisada da Records API' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"

# Confira stage e deployment ativos.
aws apigateway get-stage --rest-api-id "$REST_API_ID" --stage-name "$STAGE_NAME" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

`create-authorizer` retorna um ID necessário ao configurar cada método; a criação não associa automaticamente o autorizador a nenhum método. Para `get-method`/`update-method`, obtenha `resource-id` por `get-resources` e associe `authorization-type=COGNITO_USER_POOLS` e `authorizer-id`. Exemplo para método existente `/records/{id}` `GET`:

```bash
export RESOURCE_ID='<RESOURCE_ID_DE_RECORDS_ID>'
aws apigateway update-method --rest-api-id "$REST_API_ID" \
  --resource-id "$RESOURCE_ID" --http-method GET \
  --patch-operations "op=replace,path=/authorizationType,value=COGNITO_USER_POOLS" \
                     "op=replace,path=/authorizerId,value=${AUTHORIZER_ID}" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

O patch altera método existente. Se não existir, crie método e integração usando `put-method` e `put-integration` conforme a referência CLI, incluindo URI de integração Lambda e permissões Lambda apropriadas; não invente um URI ou ARN. Depois de qualquer mudança, crie novo deployment. Para exigir scopes OAuth em REST API, configure `authorizationScopes` do método com escopos definidos no User Pool; verifique suporte e sintaxe da versão CLI instalada. Não use scopes de exemplo inexistentes.

Resultado esperado: autorizador presente, método associado, deployment atualizado e stage respondendo. Valide com `get-authorizers`, `get-method` e `get-stage`. Erros `NotFoundException` geralmente indicam ID/região incorreta ou recurso/método inexistente; `ConflictException` pode indicar nome/estado duplicado; `AccessDeniedException` exige corrigir IAM. Remova ou reaproveite autorizer existente em vez de criar duplicatas.

## 15. Código comentado quando pertinente

Na integração proxy, API Gateway entrega contexto ao handler. Este trecho mostra apenas a extração segura da identidade e serialização JSON compatível com `Decimal`; conecte-o ao handler CRUD já definido no capítulo da Lambda. Não é CRUD completo.

```python
import json
from decimal import Decimal


def json_default(value):
    """Converte Decimal do DynamoDB sem erro de serialização.

    Decimal integral vira int. Decimal fracionário vira float para JSON.
    Para valores financeiros ou precisão exata, escolha explicitamente
    uma representação decimal em string no contrato da API.
    """
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def response(status_code, payload, extra_headers=None):
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        # Defina origem restrita em produção; exemplo aberto não é padrão seguro.
        "Access-Control-Allow-Origin": "<ORIGIN_CORS_PERMITIDA>",
    }
    if extra_headers:
        headers.update(extra_headers)
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(payload, default=json_default),
        "isBase64Encoded": False,
    }


def handler(event, context):
    # Em REST API Cognito User Pools tradicional com proxy integration:
    claims = (event.get("requestContext", {})
                  .get("authorizer", {})
                  .get("claims", {}))
    user_id = claims.get("sub")
    if not user_id:
        # Método deve estar protegido; ausência indica configuração/contexto inesperado.
        return response(401, {"message": "Não autenticado"})

    item_id = (event.get("pathParameters") or {}).get("id")
    # Todas as operações de DynamoDB devem derivar Key.userId de user_id,
    # jamais de body.userId, queryStringParameters.userId ou outro input do cliente.
    # Exemplo de chave: {"userId": user_id, "itemId": item_id}
    return response(501, {"message": "Conecte aqui a operação de negócio"})
```

O nome/capitalização das claims e sua presença devem ser conferidos no evento real de teste, sem registrar tokens. Para REST proxy, o contexto Cognito User Pools tradicional expõe claims em `event.requestContext.authorizer.claims`; formatos de outros autorizadores ou HTTP API podem diferir. Uma `Decimal` convertida para `float` pode perder precisão; prefira string decimal se o domínio exigir exatidão.

## 16. Console

No Console, verifique a árvore **Resources** e métodos sob `/records` e `/{id}`; em cada método confira **Authorization**, **Integration Request** (Lambda proxy), **Method Request** e resposta. Em **Authorizers**, confirme tipo Cognito User Pools e User Pool correto. Em **Stages**, confirme stage atual e deployment. Configure **Logs/Tracing** no stage conforme política operacional e role de CloudWatch Logs da conta.

O Console pode oferecer configuração guiada de CORS. Revise resultado em cada recurso/método e teste preflight. Para integração proxy, cabeçalhos CORS devem ser retornados pela Lambda nas respostas; método `OPTIONS` precisa responder corretamente quando necessário. Após alterações, faça deployment explícito e teste novamente o endpoint do stage.

## 17. Integrações

**Lambda proxy (recomendada aqui).** Passa método, path parameters, query strings, headers, body e contexto para Lambda. O backend constrói status, headers e body; resposta malformada pode gerar `502`. Mudanças de contrato devem ser coordenadas entre cliente e função. A Lambda recebe os dados no `event`; a autorização Cognito tradicional de REST API entrega claims em `requestContext.authorizer.claims`. [4]

**Lambda não proxy.** Usa mapeamentos de request/response configurados no API Gateway. Dá mais transformação na camada API, mas aumenta configuração e exige modelos/mappings consistentes. Não é o fluxo principal deste manual.

Para API Gateway invocar Lambda, integração usa URI de invocação Lambda específica da região e função, e a função deve permitir invocação pelo serviço/API apropriado. Para Lambda acessar DynamoDB, role de execução separada concede apenas ações/tabela/indexes necessários. Nenhuma chave AWS deve ser embutida no código ou Postman.

## 18. Segurança

- Exija HTTPS e mantenha métodos de dados protegidos pelo autorizador Cognito. Associe autorização por método, não suponha proteção global automática.
- Sem scopes: use ID token para o autorizador Cognito User Pools REST. Com scopes OAuth: método exige scopes e o cliente deve enviar access token. Configure conforme o contrato; teste token errado, expirado e scope ausente. [3]
- Na Lambda, leia `sub` exclusivamente das claims validadas. A chave DynamoDB usa `userId = sub`. Ignore/rejeite `userId` de payload/query/path. Verifique ownership para leitura, escrita e remoção.
- A role da Lambda segue privilégio mínimo. Conceda API Gateway permissão de invocar a função apenas ao necessário. Não confunda autorização de invocação da Lambda com autenticação do usuário.
- CORS não autentica nem autoriza. Em produção, permita apenas origens necessárias; `*` não deve ser usado com credenciais de navegador. Limite métodos e headers permitidos.
- API keys e usage plans identificam clientes de consumo e ajudam em throttling/quotas, mas não substituem autenticação/autorização de usuários. AWS descreve throttles e quotas como alvos best-effort, não como teto garantido. [5]
- Considere WAF, resource policy, endpoint privado, proteção de dados em logs e controles de domínio conforme risco. Não registre Authorization, tokens, dados pessoais ou corpo sensível. Criptografia, retenção e acesso a logs devem seguir política da organização.

## 19. Testes

No Postman, crie variáveis de ambiente: `baseUrl = https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE_NAME>` e `token = <TOKEN_COGNITO>`. Use Authorization → Bearer Token com variável `{{token}}`, sem salvar token real em coleção exportada.

Teste, em ordem: `GET {{baseUrl}}/records` autenticado; `POST` com JSON permitido; `GET {{baseUrl}}/records/{{itemId}}`; tentativa de acesso a ID pertencente a outro usuário; token ausente; token inválido/expirado; `PATCH` de campo proibido; `DELETE`; e preflight `OPTIONS` com `Origin`, `Access-Control-Request-Method` e `Access-Control-Request-Headers` se houver cliente web. Use dois usuários de laboratório para verificar isolamento.

Confirme status, corpo, `Content-Type`, cabeçalhos CORS e logs. Não use o botão “Test” de método como substituto de teste ponta a ponta com token Cognito e endpoint implantado. Postman não valida bloqueio CORS do browser.

## 20. Validação

Critérios mínimos de aceite: stage chama versão implantada; chamadas sem token não alcançam operações protegidas; token válido passa pelo autorizador; a Lambda obtém `sub`; cada usuário só acessa itens cuja chave `userId` corresponde ao próprio `sub`; body/query `userId` não altera essa identidade; `Decimal` não quebra JSON; preflight e respostas reais têm cabeçalhos coerentes; logs e métricas aparecem sem expor segredos.

Valide estado de configuração com `get-resources`, `get-method`, `get-integration`, `get-authorizers` e `get-stage`. Valide endpoint com Postman e CloudWatch. Compare o endpoint e stage usados pelo cliente com os publicados; API Gateway pode responder comportamentos diferentes em stages distintos.

## 21. Troubleshooting

- **403 `Missing Authentication Token`**: frequentemente rota/método/URL/stage incorretos ou método não publicado; confira método, path, base URL e novo deployment.
- **401/403 com token**: confirme User Pool, validade, `Authorization` header, tipo de token e scopes. ID token não satisfaz método configurado com scopes OAuth; access token precisa conter scope requerido.
- **500/502**: consulte logs; em proxy, confira que Lambda retorna `statusCode`, `body` string e estrutura válida. Verifique timeout, exceção, permissão de invocação e URI de integração.
- **CORS falha no navegador**: habilite/preencha `OPTIONS` quando necessário, permita origem, métodos e headers reais, e devolva CORS também nas respostas Lambda. Um `OPTIONS` bem-sucedido não adiciona automaticamente cabeçalhos às respostas proxy. [6]
- **429**: revise burst/rate da conta, stage/método, usage plan e capacidade de backend. Use retry com backoff exponencial e jitter no cliente quando apropriado; quotas/throttles são best-effort. [5]
- **Mudança não aparece**: publique novo deployment no stage correto; confirme a URL e stage usados.
- **`Decimal` não serializável**: serialize valores explicitamente, com política de precisão adequada ao domínio.
- **Outro usuário consegue ler item**: interrompa a publicação; use `sub` para construir Key/condições e adicione testes de isolamento. Não use `userId` recebido do cliente.
- **Logs ausentes**: confira configuração do stage, role de logging da conta e permissões CloudWatch Logs; não habilite data tracing irrestrito em produção sem avaliação de exposição.

## 22. Boas práticas

Prefira rotas explícitas e métodos com menor privilégio a `ANY /{proxy+}` para uma API de registros. Mantenha uma fonte versionada para contrato de rotas e schemas. Use validação no API Gateway como primeira barreira e valide novamente no backend regras, tipos, limites e ownership. Retorne erros previsíveis sem stack trace.

Separe stages de laboratório e produção, use processo de promoção controlado, documentação de mudanças e monitoramento após deploy. Configure access logs JSON com request ID e metadados úteis; restrinja retenção e acesso. Métricas comuns para acompanhar incluem contagem de chamadas, latência, integração e erros 4XX/5XX, conforme namespace/dimensões documentados. Ative alarmes alinhados ao SLO. Ajuste rate/burst com teste de carga e capacidade downstream, não por valores arbitrários.

## 23. Operação

Em operação, acompanhe métricas e logs de API Gateway e Lambda, taxas de `4XX`/`5XX`, latência, throttling, erros e consumo DynamoDB. Diferencie erro de cliente (4XX), falha de integração/backend (5XX) e throttling (429). Investigue por request ID, sem copiar tokens ou payloads sensíveis para tickets.

Gerencie deployments imutáveis e stages explicitamente; registre descrição/versão e mantenha procedimento de reversão para deployment anterior compatível. Mudanças em métodos, authorizer, CORS, models e integrações exigem teste e publicação. Reveja periodicamente permissões IAM, retenção de logs, domínios/certificados, CORS, scopes e limites. Métricas e access logs são produtos diferentes: configurar um não implica automaticamente o outro. Consulte as dimensões CloudWatch da REST API na documentação oficial. [7]

## 24. Checklist

- [x] Produto criado é **REST API**, e escolha Regional/privada/pública foi intencional.
- [x] Recursos `/records` e `/records/{id}` e métodos correspondem ao contrato.
- [x] Lambda proxy aponta para `RecordsApiFunction` e a função permite invocação somente conforme necessário.
- [x] Cognito authorizer é `COGNITO_USER_POOLS` com User Pool correto e associado a todos os métodos privados.
- [x] ID token é usado sem scopes; access token/scopes são usados somente quando configurados conscientemente.
- [x] Lambda deriva `userId` de `event.requestContext.authorizer.claims.sub` e impõe ownership.
- [x] `userId` do cliente nunca determina acesso; dados DynamoDB usam `Records` e chaves definidas.
- [x] Serialização trata `Decimal` e política de precisão é explícita.
- [x] CORS cobre `OPTIONS` e respostas proxy, com origem restrita em produção.
- [x] Models/validators, rate/burst, quotas, logging, métricas e retenção foram revisados.
- [x] Deployment foi publicado no stage correto e URL foi validada com Postman.
- [x] Testes incluem ausência/invalidade de token e isolamento entre dois usuários.
- [x] Runtime Python 3.12 foi confirmado como atualmente suportado antes do deploy, se utilizado.

## 25. Referências oficiais

Os links abaixo são documentação primária. Consulte as páginas atuais antes de produção, pois recursos, limites e suporte de runtime podem mudar.

[1] [Comparar REST APIs e HTTP APIs]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-vs-rest.html)
<br>

[2] [Implantar REST API e gerenciar deployments]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/how-to-deploy-api.html)
<br>

[3] [Usar Cognito User Pools como autorizador para REST API]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html)
<br>

[4] [Integrações Lambda proxy e formato do evento]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html)
<br>

[5] [Throttling de requisições REST API]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-request-throttling.html)

[6] [CORS em REST APIs]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/how-to-cors.html)
<br>

[7] [Métricas e dimensões do API Gateway]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-metrics-and-dimensions.html)
<br>

[8] [Logs de acesso e execução para REST API]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-logging.html)
<br>

[9] [Modelos e validação de requisições REST API]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-method-request-validation.html)
<br>

[10] [Planos de uso e API keys para REST API]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-api-usage-plans.html)
<br>

[11] [Referência AWS CLI para API Gateway]
<br>(https://docs.aws.amazon.com/cli/latest/reference/apigateway/index.html)
<br>

[12] [Runtimes Lambda]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)
<br>

[13] [Postman: autenticação Bearer token]
<br>(https://learning.postman.com/docs/sending-requests/authorization/authorization-types/)
<br>

[14] [Postman: testar APIs]
<br>(https://learning.postman.com/docs/collections/running-collections/intro-to-collection-runs/)
<br>

## 26. Conclusão

A REST API do API Gateway organiza os endpoints e controles de entrada; Cognito valida a identidade apresentada; Lambda aplica as regras de negócio e ownership; DynamoDB persiste registros; CloudWatch permite observar o serviço; Postman valida o contrato e os fluxos. A fronteira essencial é manter autenticação no autorizador, mas derivar sempre o proprietário da claim validada `sub` na Lambda. Publique apenas após validar integração, CORS, deployment/stage, isolamento entre usuários, serialização e observabilidade.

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
