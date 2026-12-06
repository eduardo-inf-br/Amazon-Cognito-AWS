# 09 — Criação e configuração da API REST

## 1. Título

**Capítulo 09 — Criação e configuração da API REST**

Este capítulo implementa uma API REST regional do Amazon API Gateway, protegida por um autorizador tradicional de Amazon Cognito User Pools, integrada por Lambda proxy à função Python `RecordsApiFunction` e à tabela DynamoDB `Records`. O cliente usado nos testes será o Postman.

## 2. Objetivos

Ao final, você terá os recursos `/records` e `/records/{id}`, com `GET`, `POST`, `PUT` e `DELETE`; autenticação Cognito; passagem segura do identificador do usuário à camada de negócio; tratamento de parâmetros, headers e respostas HTTP; CORS; deployment em stage; invocações pela AWS CLI, console e Postman; e uma rotina básica de diagnóstico.

## 3. Pré-requisitos

É necessário ter uma conta AWS autorizada a criar e administrar API Gateway REST APIs, Lambda, IAM e Cognito. A tabela DynamoDB `Records` já deve existir com partition key string `userId` e sort key string `itemId`; a função `RecordsApiFunction` deve estar criada; e um Cognito User Pool deve estar disponível. A função precisa de permissão IAM para consultar, inserir, atualizar e excluir itens dessa tabela. O capítulo não cria esses três componentes-base.

Instale e configure AWS CLI v2 com credenciais de um perfil autorizado. Verifique a identidade e região antes de alterar recursos:

```bash
aws sts get-caller-identity --profile <PERFIL_AWS>
aws configure get region --profile <PERFIL_AWS>
aws apigateway get-rest-apis --region us-east-1 --profile <PERFIL_AWS>
```

Substitua todos os valores entre `<...>` por valores reais do seu ambiente, sem incluir credenciais em comandos, código ou documentação compartilhada. A região de exemplo é `us-east-1`; API, User Pool e Lambda devem estar na mesma região para esta configuração. Tenha um usuário de teste Cognito confirmado e um token válido para os testes. O Python 3.12 é usado como referência do capítulo, mas confirme na documentação de runtimes AWS se `python3.12` ainda é suportado para novas funções na região e data de implantação.

## 4. Introdução

API Gateway REST API apresenta uma interface HTTP versionada por deployment. A integração `AWS_PROXY` entrega à Lambda o evento HTTP e o contexto de autorização sem exigir mapeamentos de entrada individuais. A Lambda valida o corpo, extrai identidade autenticada e aplica as regras de propriedade do registro. Para este exemplo, o usuário só pode ler, alterar ou apagar itens cujo `userId` corresponda ao `sub` autenticado no Cognito.

O autorizador Cognito autentica o token; ele não substitui as verificações de autorização de negócio. Um campo `userId` enviado pelo cliente nunca define o proprietário do item.

## 5. Conceitos

**REST API** é o tipo de API do API Gateway com recursos, métodos, autorizadores do tipo `COGNITO_USER_POOLS`, deployments e stages. Não é uma HTTP API com JWT authorizer. **Recurso** representa um caminho; **método** define o verbo HTTP permitido; **integração proxy** transmite evento e resposta entre API Gateway e Lambda. **Stage** é um nome associado a um snapshot implantado, por exemplo `dev` ou `prod`.

O autorizador tradicional do API Gateway REST aceita token de identidade (ID token) para identidade e claims quando o método não exige authorization scopes. Quando são configurados scopes OAuth no método, o token esperado é o access token e os scopes são avaliados. Não misture os dois modos. Para este capítulo, deixe scopes vazios e envie um **ID token**. A referência Cognito/API Gateway descreve o uso de ID token para claims e de access token para scopes.[1]

Na integração proxy REST, as claims chegam à Lambda em `event.requestContext.authorizer.claims`. A resposta da Lambda deve conter `statusCode`, `headers` e `body` como string JSON, ou API Gateway pode responder com erro de formato de integração.[2]

## 6. Arquitetura

```mermaid
sequenceDiagram
    participant C as Cliente/Postman
    participant G as API Gateway REST
    participant A as Cognito User Pool Authorizer
    participant L as Lambda RecordsApiFunction
    participant D as DynamoDB Records
    C->>G: HTTPS + Authorization: Bearer <ID_TOKEN>
    G->>A: Verifica token e validade
    A-->>G: Claims autenticadas
    G->>L: Evento proxy REST + claims.sub
    L->>L: Valida método, caminho, corpo e ownership
    L->>D: Operação usando userId=claims.sub
    D-->>L: Item(s)
    L-->>C: Resposta HTTP JSON
```

Fluxo de autorização: API Gateway valida a credencial Cognito; a Lambda usa `sub` como partition key em todas as operações. O request não pode escolher a identidade usada para consultar ou gravar.

## 7. Componentes

- **Amazon API Gateway REST API**: API regional com recursos `/records` e `/records/{id}`.
- **Amazon Cognito User Pool**: emissor dos tokens; autoriza o método por meio do tipo `COGNITO_USER_POOLS`.
- **AWS Lambda `RecordsApiFunction`**: integração proxy com runtime Python selecionado após conferir suporte atual.
- **Amazon DynamoDB `Records`**: partition key string `userId`; sort key string `itemId`; `status-index` é opcional e não é utilizado pelo exemplo deste capítulo.
- **Postman**: cliente de teste que envia o token como Bearer token e permite verificar status, headers e JSON.

## 8. Requisitos

O contrato implementado é:

| Método e rota | Entrada principal | Resultado esperado |
|---|---|---|
| `GET /records` | Query opcional `limit` | Lista registros do usuário autenticado |
| `POST /records` | JSON `{"name":"...","status":"..."}` | `201 Created` e registro criado |
| `GET /records/{id}` | Path `id` | `200 OK` ou `404 Not Found` |
| `PUT /records/{id}` | JSON com `name` e/ou `status` | `200 OK` com registro alterado |
| `DELETE /records/{id}` | Path `id` | `204 No Content` ou `404 Not Found` |

O corpo não aceita `userId` como fonte de identidade. A Lambda sempre constrói `userId` a partir de `claims.sub`. Nesta implementação o `id` da rota corresponde a `itemId`. O `GET /records` consulta pela partition key do usuário; filtros avançados, paginação por `LastEvaluatedKey` e uso de `status-index` são extensões fora do contrato aqui implementado.

## 9. Preparação

Defina as variáveis de shell. `REST_API_ID`, `ROOT_RESOURCE_ID`, `USER_POOL_ID`, `FUNCTION_ARN` e `ACCOUNT_ID` são exemplos de placeholders conspícuos e devem ser substituídos ou preenchidos a partir das saídas de comandos anteriores.

```bash
export AWS_REGION=us-east-1
export AWS_PROFILE=<PERFIL_AWS>
export USER_POOL_ID=<ID_DO_USER_POOL>
export FUNCTION_NAME=RecordsApiFunction
export FUNCTION_ARN=<ARN_DA_LAMBDA_RECORDS_API_FUNCTION>
export ACCOUNT_ID=<ID_DA_CONTA_AWS>
export STAGE_NAME=dev
```

Confira região e recursos:

```bash
aws cognito-idp describe-user-pool --user-pool-id "$USER_POOL_ID" --region "$AWS_REGION" --profile "$AWS_PROFILE" --query 'UserPool.Id' --output text
aws lambda get-function --function-name "$FUNCTION_NAME" --region "$AWS_REGION" --profile "$AWS_PROFILE" --query 'Configuration.FunctionArn' --output text
aws dynamodb describe-table --table-name Records --region "$AWS_REGION" --profile "$AWS_PROFILE" --query 'Table.KeySchema' --output json
```

A saída da tabela deve indicar `userId` como `HASH` e `itemId` como `RANGE`. Caso algum comando retorne `ResourceNotFoundException`, confirme região, perfil, nome e existência do recurso antes de prosseguir.

## 10. Instalação

Não há pacote adicional obrigatório para a implementação base: `json`, `uuid`, `decimal` e `boto3` são usados na Lambda. Para o runtime selecionado, confirme se deseja empacotar uma versão própria do SDK AWS junto à função conforme recomendações de dependências do runtime. A instalação do Postman deve seguir a página oficial do Postman. A AWS CLI deve ser instalada conforme o guia oficial AWS CLI v2.

Crie o ZIP da função se for publicar o código deste capítulo. Salve o código da seção 15 como `lambda_function.py` em uma pasta de trabalho e execute:

```bash
mkdir -p build
cp lambda_function.py build/
(cd build && zip -q -r ../records-api.zip .)
```

O arquivo ZIP precisa conter `lambda_function.py` na raiz para handler `lambda_function.lambda_handler`. Para atualizar a função existente, confirme o ARN e o runtime antes de publicar:

```bash
aws lambda update-function-code --function-name "$FUNCTION_NAME" --zip-file fileb://records-api.zip --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

A saída contém `LastUpdateStatus`; aguarde `Successful` antes de testar. Falhas comuns incluem ZIP com arquivo dentro de subdiretório, função ou região incorreta e permissão IAM insuficiente.

## 11. Configuração

Crie a REST API e obtenha seus identificadores:

```bash
REST_API_ID=$(aws apigateway create-rest-api \
  --name RecordsApi --description 'API REST de registros autenticada por Cognito' \
  --endpoint-configuration types=REGIONAL \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query id --output text)
ROOT_RESOURCE_ID=$(aws apigateway get-resources \
  --rest-api-id "$REST_API_ID" --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query "items[?path=='/'].id | [0]" --output text)
printf 'REST_API_ID=%s\nROOT_RESOURCE_ID=%s\n' "$REST_API_ID" "$ROOT_RESOURCE_ID"
```

`create-rest-api` cria uma REST API regional; `get-resources` localiza a raiz `/`. Crie `/records` e o recurso filho `{id}`:

```bash
RECORDS_RESOURCE_ID=$(aws apigateway create-resource \
  --rest-api-id "$REST_API_ID" --parent-id "$ROOT_RESOURCE_ID" --path-part records \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --query id --output text)
RECORD_ID_RESOURCE_ID=$(aws apigateway create-resource \
  --rest-api-id "$REST_API_ID" --parent-id "$RECORDS_RESOURCE_ID" --path-part '{id}' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --query id --output text)
printf 'RECORDS_RESOURCE_ID=%s\nRECORD_ID_RESOURCE_ID=%s\n' "$RECORDS_RESOURCE_ID" "$RECORD_ID_RESOURCE_ID"
```

Crie autorizador REST Cognito. O campo `providerARNs` contém ARN do User Pool. A opção `--identity-source` indica o header do token. `TOKEN` designa o tipo de autorizador do API Gateway; não o confunda com JWT authorizer de HTTP API.

```bash
USER_POOL_ARN=$(aws cognito-idp describe-user-pool --user-pool-id "$USER_POOL_ID" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --query 'UserPool.Arn' --output text)
AUTHORIZER_ID=$(aws apigateway create-authorizer \
  --rest-api-id "$REST_API_ID" --name RecordsCognitoAuthorizer \
  --type COGNITO_USER_POOLS --provider-arns "$USER_POOL_ARN" \
  --identity-source 'method.request.header.Authorization' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --query id --output text)
echo "AUTHORIZER_ID=$AUTHORIZER_ID"
```

## 12. Parametrização

A URL implantada segue o padrão `https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE_NAME>`. Todos os segmentos entre `<...>` são placeholders, não valores publicáveis. O cabeçalho obrigatório para métodos autenticados é `Authorization: Bearer <ID_TOKEN>`; envie também `Content-Type: application/json` quando houver corpo JSON.

`GET /records` aceita `limit` opcional no query string. A função limita o valor entre 1 e 100; essa implementação faz uma única consulta e não implementa cursor de paginação. `GET`, `PUT` e `DELETE /records/{id}` usam o path parameter `id`, que é o `itemId`. `POST` não usa query ou path parameter. Nenhum método depende de `X-Api-Key`.

Ao configurar métodos, não defina authorization scopes para o cenário deste capítulo. Sem scopes, o cliente fornece ID token. Se futuramente forem adicionados scopes OAuth ao método REST, deve-se usar access token compatível e validar os scopes esperados. Essa alteração não é equivalente a trocar para HTTP API JWT authorizer.[1]

## 13. Exemplos

Exemplo de criação, sem `userId`:

```json
{
  "name": "Primeiro registro",
  "status": "open"
}
```

Resposta ilustrativa `201`:

```json
{
  "item": {
    "userId": "<SUB_COGNITO_VALIDADO>",
    "itemId": "<UUID_GERADO_PELA_LAMBDA>",
    "name": "Primeiro registro",
    "status": "open"
  }
}
```

`<SUB_COGNITO_VALIDADO>` e `<UUID_GERADO_PELA_LAMBDA>` são exemplos de formato, não claims ou IDs reais. Se o cliente enviar um `userId` no JSON, a Lambda ignora essa propriedade e não a persiste. Exemplo de atualização parcial: `{"status":"closed"}`. Valores permitidos para `status` são `open` e `closed` nesta implementação.

## 14. CLI completo quando pertinente

O bloco a seguir configura os quatro métodos em cada recurso com autenticação Cognito e integração Lambda proxy. Execute após as variáveis e IDs das seções anteriores estarem definidos. `put-method` cria o método; `put-integration` usa `AWS_PROXY`, `POST` como verbo de invocação Lambda e o URI de integração da região. A autorização para o API Gateway invocar a Lambda é concedida separadamente por `lambda add-permission`.

```bash
LAMBDA_INVOKE_URI="arn:aws:apigateway:${AWS_REGION}:lambda:path/2015-03-31/functions/${FUNCTION_ARN}/invocations"
for METHOD in GET POST; do
  aws apigateway put-method --rest-api-id "$REST_API_ID" \
    --resource-id "$RECORDS_RESOURCE_ID" --http-method "$METHOD" \
    --authorization-type COGNITO_USER_POOLS --authorizer-id "$AUTHORIZER_ID" \
    --region "$AWS_REGION" --profile "$AWS_PROFILE"
  aws apigateway put-integration --rest-api-id "$REST_API_ID" \
    --resource-id "$RECORDS_RESOURCE_ID" --http-method "$METHOD" \
    --type AWS_PROXY --integration-http-method POST --uri "$LAMBDA_INVOKE_URI" \
    --region "$AWS_REGION" --profile "$AWS_PROFILE"
done
for METHOD in GET PUT DELETE; do
  aws apigateway put-method --rest-api-id "$REST_API_ID" \
    --resource-id "$RECORD_ID_RESOURCE_ID" --http-method "$METHOD" \
    --authorization-type COGNITO_USER_POOLS --authorizer-id "$AUTHORIZER_ID" \
    --request-parameters 'method.request.path.id=true' \
    --region "$AWS_REGION" --profile "$AWS_PROFILE"
  aws apigateway put-integration --rest-api-id "$REST_API_ID" \
    --resource-id "$RECORD_ID_RESOURCE_ID" --http-method "$METHOD" \
    --type AWS_PROXY --integration-http-method POST --uri "$LAMBDA_INVOKE_URI" \
    --region "$AWS_REGION" --profile "$AWS_PROFILE"
done
```

Conceda invocação à API. Use um `SourceArn` restrito à API, stage, método e recurso, substituindo `<ACCOUNT_ID>` pelo ID da conta da Lambda:

```bash
aws lambda add-permission --function-name "$FUNCTION_NAME" \
  --statement-id "apigw-${REST_API_ID}-invoke" --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:${AWS_REGION}:${ACCOUNT_ID}:${REST_API_ID}/*/*/*" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

O padrão `*/*/*` cobre todos os stages, métodos e paths da API criada; em produção, reduza o escopo quando a estratégia de implantação permitir. `ResourceConflictException` significa frequentemente que o `statement-id` já existe: inspecione `aws lambda get-policy`, remova a permissão antiga por `remove-permission` com o mesmo ID, ou escolha outro statement ID. Erro `Invalid permissions on Lambda function` indica que essa permissão está ausente ou não corresponde ao ARN de origem.

Valide a árvore e métodos:

```bash
aws apigateway get-resources --rest-api-id "$REST_API_ID" --embed methods \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --output table
aws apigateway get-authorizers --rest-api-id "$REST_API_ID" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --output table
```

## 15. Código comentado quando pertinente

Este exemplo usa `boto3.resource('dynamodb')`, que converte números DynamoDB em `Decimal`. O conversor `json_default` transforma `Decimal` integral em inteiro e valores fracionários em número JSON. Não converta números em string indiscriminadamente se os consumidores esperam tipos numéricos.

```python
import json
import os
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

TABLE_NAME = os.environ.get("TABLE_NAME", "Records")
table = boto3.resource("dynamodb").Table(TABLE_NAME)
CORS_ORIGIN = os.environ.get("CORS_ORIGIN", "*")  # restrinja em produção


def json_default(value):
    """Converte Decimal do DynamoDB em tipo JSON numérico."""
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def response(status_code, payload=None):
    """Formato de resposta exigido pela integração Lambda proxy REST."""
    headers = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": CORS_ORIGIN,
        "Access-Control-Allow-Headers": "Authorization,Content-Type",
        "Access-Control-Allow-Methods": "OPTIONS,GET,POST,PUT,DELETE",
    }
    body = "" if payload is None else json.dumps(payload, default=json_default)
    return {"statusCode": status_code, "headers": headers, "body": body,
            "isBase64Encoded": False}


def error(status_code, message):
    return response(status_code, {"message": message})


def read_body(event):
    raw = event.get("body")
    if not raw:
        return {}
    try:
        body = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        raise ValueError("O corpo precisa ser JSON válido.")
    if not isinstance(body, dict):
        raise ValueError("O corpo JSON deve ser um objeto.")
    return body


def lambda_handler(event, context):
    # OPTIONS é útil para CORS. O método não exige Cognito; configure-o assim.
    method = event.get("httpMethod", "").upper()
    if method == "OPTIONS":
        return response(204)

    # Claims só devem ser usadas após validação pelo autorizador Cognito.
    claims = (event.get("requestContext", {}).get("authorizer", {})
              .get("claims", {}))
    user_id = claims.get("sub")
    if not user_id:
        return error(401, "Identidade autenticada sem claim sub.")

    path_params = event.get("pathParameters") or {}
    item_id = path_params.get("id")
    try:
        if method == "GET" and not item_id:
            query = event.get("queryStringParameters") or {}
            try:
                limit = max(1, min(int(query.get("limit", "50")), 100))
            except (TypeError, ValueError):
                return error(400, "limit deve ser um inteiro entre 1 e 100.")
            result = table.query(
                KeyConditionExpression=Key("userId").eq(user_id), Limit=limit
            )
            return response(200, {"items": result.get("Items", [])})

        if method == "POST" and not item_id:
            body = read_body(event)
            name = body.get("name")
            status = body.get("status", "open")
            if not isinstance(name, str) or not name.strip():
                return error(400, "name é obrigatório e deve ser texto não vazio.")
            if status not in ("open", "closed"):
                return error(400, "status deve ser open ou closed.")
            item = {"userId": user_id, "itemId": str(uuid.uuid4()),
                    "name": name.strip(), "status": status}
            table.put_item(Item=item, ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)")
            return response(201, {"item": item})

        if method == "GET" and item_id:
            result = table.get_item(Key={"userId": user_id, "itemId": item_id})
            item = result.get("Item")
            return response(200, {"item": item}) if item else error(404, "Registro não encontrado.")

        if method == "PUT" and item_id:
            body = read_body(event)
            allowed = {"name", "status"}
            if not body or set(body) - allowed:
                return error(400, "Envie name e/ou status; propriedades não reconhecidas não são aceitas.")
            updates = {}
            if "name" in body:
                if not isinstance(body["name"], str) or not body["name"].strip():
                    return error(400, "name deve ser texto não vazio.")
                updates["name"] = body["name"].strip()
            if "status" in body:
                if body["status"] not in ("open", "closed"):
                    return error(400, "status deve ser open ou closed.")
                updates["status"] = body["status"]
            names = {f"#n{i}": key for i, key in enumerate(updates)}
            values = {f":v{i}": value for i, value in enumerate(updates.values())}
            update_expr = "SET " + ", ".join(
                f"#n{i} = :v{i}" for i in range(len(updates)))
            result = table.update_item(
                Key={"userId": user_id, "itemId": item_id},
                UpdateExpression=update_expr,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                ReturnValues="ALL_NEW")
            return response(200, {"item": result["Attributes"]})

        if method == "DELETE" and item_id:
            table.delete_item(
                Key={"userId": user_id, "itemId": item_id},
                ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)")
            return response(204)

        return error(405, "Método ou rota não implementado.")
    except ValueError as exc:
        return error(400, str(exc))
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return error(404, "Registro não encontrado.")
        print(json.dumps({"message": "Erro DynamoDB", "requestId": context.aws_request_id,
                          "code": exc.response.get("Error", {}).get("Code")}))
        return error(500, "Erro interno.")
    except Exception:
        # Não exponha mensagem interna ou dados sensíveis ao cliente.
        print(json.dumps({"message": "Erro interno", "requestId": context.aws_request_id}))
        return error(500, "Erro interno.")
```
O tratamento registra apenas o código do erro DynamoDB, sem expor detalhes da exceção ao cliente. Em produção, complemente esse padrão com métricas, logging estruturado e alertas; não registre tokens ou payloads sensíveis.

## 16. Console

No console AWS, selecione **API Gateway > APIs > Create API > REST API > Build**. Escolha endpoint **Regional**, nome `RecordsApi` e crie a API. Em **Resources**, crie `/records` e, como filho, `{id}`.

Para cada recurso, escolha **Create method** e configure `GET`, `POST` em `/records`, e `GET`, `PUT`, `DELETE` em `/records/{id}`. Para os métodos de negócio, selecione **Authorization: Cognito User Pool Authorizer**, escolha o User Pool e deixe **Authorization Scopes** vazio para aceitar ID token. Selecione **Lambda proxy integration**, região correta e a função `RecordsApiFunction`. Salve e autorize o API Gateway a invocar a função quando solicitado. Em `/records/{id}`, declare `id` como path parameter obrigatório se o console exigir sua declaração explícita.

Crie também `OPTIONS` em ambos os recursos sem autorizador Cognito, integrado a uma resposta MOCK ou a Lambda. Para integração proxy, é comum enviar `OPTIONS` à Lambda e devolver os headers CORS; se fizer isso, a função deve responder antes de exigir `claims.sub`, como no código. Para criar MOCK no console, configure resposta `200` com `Access-Control-Allow-Origin`, `Access-Control-Allow-Methods` e `Access-Control-Allow-Headers`. A documentação de REST CORS diferencia respostas proxy — cuja origem deve devolver os headers — das não-proxy, que exigem configuração da resposta de preflight.[3]

Depois de qualquer alteração de método, integração, autorizador ou CORS, selecione **Deploy API**, crie ou selecione o stage `dev` e confirme. Mudanças no API definition não são publicadas em um stage já implantado até novo deployment.[4]

## 17. Integrações

A API Gateway invoca a Lambda por integração `AWS_PROXY`. A função precisa de role de execução com acesso restrito à tabela `Records`, incluindo `dynamodb:Query`, `dynamodb:PutItem`, `dynamodb:GetItem`, `dynamodb:UpdateItem` e `dynamodb:DeleteItem`. O API Gateway, por sua vez, precisa da permissão baseada em recurso `lambda:InvokeFunction` criada na seção 14. Esses são papéis diferentes: role de execução da Lambda acessa DynamoDB; política de recurso da Lambda permite invocação pelo API Gateway.

Na Lambda, configure variável de ambiente `TABLE_NAME=Records` e opcionalmente `CORS_ORIGIN=<ORIGEM_WEB_PERMITIDA>`. `CORS_ORIGIN=*` serve apenas para laboratório sem cookies/credenciais de navegador. Em produção, permita somente origens conhecidas e avalie comportamento de erros gerados pelo API Gateway antes de a Lambda ser invocada (como `401` ou `403`), que também precisam apresentar headers CORS quando acessados por navegador.

## 18. Segurança

Use HTTPS e tokens de curta duração conforme a configuração do User Pool. Não coloque tokens em URL, logs, coleção Postman compartilhada ou repositórios. Armazene tokens em variáveis secretas locais do Postman e não exporte valores reais. Não registre corpos sensíveis nem habilite data tracing indiscriminadamente.

O `userId` deriva exclusivamente de `claims.sub` validada pelo autorizador. Não aceite `userId` no path, query, header ou corpo como identidade. As operações DynamoDB sempre incluem o par de chaves `{userId, itemId}`, prevenindo acesso cruzado mesmo se alguém descobrir o `itemId` de outra pessoa. A role Lambda deve limitar ações e recursos; evite `dynamodb:*` e acesso a todas as tabelas.

Em produção, substitua CORS `*` pela origem exata, avalie WAF, limites, alarmes, logging de acesso e rotação/renovação adequada de tokens. CORS é uma política do navegador, não autenticação nem controle de acesso. O autorizador Cognito não deve ser descrito como HTTP API JWT authorizer: são configurações de tipos distintos.

## 19. Testes

Implante primeiro em `dev`. Na AWS CLI, obtenha a URL base:

```bash
echo "https://${REST_API_ID}.execute-api.${AWS_REGION}.amazonaws.com/${STAGE_NAME}"
```

No Postman, crie uma variável de ambiente `baseUrl` com `https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/dev` e uma variável sensível `idToken` com ID token real de usuário de teste. Em **Authorization**, selecione **Bearer Token** e use `{{idToken}}`; Postman envia `Authorization: Bearer <token>`.[5] Para JSON, em **Headers**, use `Content-Type: application/json`.

Execute na ordem: `POST {{baseUrl}}/records` com `{"name":"Registro de teste","status":"open"}`; copie `item.itemId` da resposta; faça `GET {{baseUrl}}/records`; faça `GET {{baseUrl}}/records/{{itemId}}`; `PUT` no mesmo path com `{"status":"closed"}`; e `DELETE` no path. Espera-se `201`, depois `200`, `200`, `200` e `204`. Para confirmar isolamento, repita o GET de item com outro usuário autenticado e espere `404`.

Verifique ausência de token (`401`), token expirado ou de pool diferente (não autorizado), JSON malformado (`400`), `status` inválido (`400`), item não existente (`404`) e rota/método não previsto (`403` do API Gateway ou `405` da Lambda, dependendo de como o recurso/método está configurado). O método inexistente pode ser respondido pelo gateway antes da Lambda; não assuma um status único sem verificar a configuração.

Preflight CORS (teste de rede/brower, não necessário para Postman):

```bash
curl -i -X OPTIONS "https://${REST_API_ID}.execute-api.${AWS_REGION}.amazonaws.com/${STAGE_NAME}/records" \
  -H 'Origin: https://<ORIGEM_WEB_DE_TESTE>' \
  -H 'Access-Control-Request-Method: POST' \
  -H 'Access-Control-Request-Headers: authorization,content-type'
```

A resposta precisa ser bem-sucedida e incluir `Access-Control-Allow-Origin`, `Access-Control-Allow-Methods` e `Access-Control-Allow-Headers` compatíveis com a solicitação. Postman não impõe CORS como navegadores.

## 20. Validação

Confirme os recursos e métodos configurados antes do deploy:

```bash
aws apigateway get-resources --rest-api-id "$REST_API_ID" --embed methods \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --output json
aws apigateway get-method --rest-api-id "$REST_API_ID" \
  --resource-id "$RECORDS_RESOURCE_ID" --http-method GET \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
aws apigateway get-integration --rest-api-id "$REST_API_ID" \
  --resource-id "$RECORDS_RESOURCE_ID" --http-method GET \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

A resposta de `get-method` deve mostrar `COGNITO_USER_POOLS` e o ID do autorizador. `get-integration` deve mostrar `AWS_PROXY`, verbo de integração `POST` e URI da Lambda correta. Depois de deploy, teste a URL pública e veja logs de execução da Lambda no CloudWatch. Valide também que uma tentativa com token do usuário A não retorna item do usuário B.

## 21. Troubleshooting

- **`401 Unauthorized` ou `Unauthorized`**: confira se o header é `Authorization: Bearer <ID_TOKEN>`, se o token não expirou e se veio do User Pool associado. Se o método configurou scopes, use access token apropriado ou remova scopes no cenário de ID token.
- **`403`**: confira autorização do método, deployment atualizado, pool, permissão de invocação e se o método está realmente implantado. Um método não configurado também pode causar erro do gateway.
- **`500 Internal server error`**: confira formato proxy retornado pela Lambda, logs CloudWatch, `TABLE_NAME`, role DynamoDB, URI de integração e permissão de invocação Lambda. A resposta proxy precisa ser JSON com `body` serializado como string.[2]
- **`AccessDeniedException` DynamoDB**: a role de execução da Lambda não possui a ação ou recurso exigido; ajuste IAM com ARN da tabela `Records`.
- **`SerializationError` / `Decimal is not JSON serializable`**: todo item devolvido por boto3 precisa passar pelo serializador `json_default`; não faça `json.dumps` direto do `Item` DynamoDB.
- **Erro ao atualizar/excluir item inexistente**: confirme as duas chaves e a captura de `ConditionalCheckFailedException` conforme o bloco recomendado da seção 15.
- **CORS bloqueado no navegador**: configure preflight `OPTIONS` sem exigir token, permita origem/métodos/headers necessários e retorne CORS também nas respostas da Lambda. O `Authorization` personalizado faz com que o navegador normalmente necessite preflight. CORS de integração proxy é responsabilidade da resposta backend.[3]
- **Alteração não aparece**: faça novo deployment para o stage; o stage representa snapshot de deployment.[4]
- **`ResourceConflictException` em `add-permission`**: o statement ID pode já existir. Inspecione a policy e use identificador único ou remova a permissão antiga com cuidado.

## 22. Boas práticas

Mantenha contrato HTTP pequeno e consistente; valide campos e tipos na Lambda; use status semânticos; e retorne mensagens de erro sem detalhes internos. Centralize serialização Decimal. Use condition expressions para impedir atualizações acidentais de chaves inexistentes. Aplique ownership no acesso a dados, não apenas no cliente ou em filtros de interface.

Separe stages de laboratório, homologação e produção. Considere versionamento explícito, infraestrutura como código e revisão de mudanças antes de publicar. Restrinja CORS, IAM e o ARN de invocação; não inclua tokens ou payload sensível em logs. Monitore erros, latência e integração sem habilitar data tracing com dados sensíveis.

## 23. Operação

Para cada mudança de recurso, método, autorização ou integração, faça novo deployment no stage apropriado e execute testes de regressão. Um stage aponta para um deployment específico e pode ter configurações operacionais próprias, como logging, throttling e variables.[4] Em ambiente de laboratório, prefira `dev` e remova recursos temporários quando não forem mais necessários.

Em produção, estabeleça processo de promoção entre stages, alertas de `4XX`/`5XX`, verificação de logs e análise de custo. Não ative cache para respostas específicas de usuário sem garantir que a chave de cache e as políticas impeçam mistura de dados entre usuários. API Gateway throttling é controle de tráfego best-effort e não substitui controle de custo ou autorização; consulte documentação de quotas e limites antes de estabelecer metas.

## 24. Checklist

- [x] User Pool, tabela `Records` e Lambda estão na região configurada.
- [x] `Records` tem `userId` string (partition key) e `itemId` string (sort key).
- [x] A role Lambda tem somente as ações DynamoDB necessárias.
- [x] REST API tem `/records` e `/records/{id}`.
- [x] `GET`, `POST`, `PUT`, `DELETE` estão ligados aos recursos adequados.
- [x] Métodos de negócio usam autorizador Cognito User Pools tradicional.
- [x] Scopes estão vazios para fluxo com ID token, ou access token/scopes estão deliberadamente configurados.
- [x] Integrações são `AWS_PROXY` e `lambda add-permission` restringe invocação.
- [x] `userId` é extraído somente de `claims.sub`; nenhuma entrada do cliente o substitui.
- [x] CORS está configurado em `OPTIONS` e nas respostas proxy; origem restrita em produção.
- [x] O serializador converte `Decimal` corretamente.
- [x] API foi implantada em stage e testada no Postman com resultados esperados.
- [x] Teste de ownership com dois usuários retorna `404` para registro alheio.
- [x] Runtime Python foi conferido na lista atual de runtimes suportados.

## 25. Referências oficiais

[1] "Control access to REST APIs using Amazon Cognito user pools as an authorizer"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[2] "Lambda proxy integrations in API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

[3] "CORS for REST APIs in API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/how-to-cors.html
<br>

[4] "Set up a stage for a REST API in API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-stages.html
<br>

[5] "Authorization types supported by Postman"
<br>https://learning.postman.com/docs/sending-requests/authorization/authorization-types/
<br>

[6] "Lambda runtimes"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

[7] "AWS CLI create-resource"
<br>https://docs.aws.amazon.com/cli/latest/reference/apigateway/create-resource.html
<br>

[8] "Getting started with the AWS CLI"
<br>https://docs.aws.amazon.com/cli/latest/userguide/cli-chap-getting-started.html
<br>

[9] "Using tokens with Amazon Cognito user pools"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-with-identity-providers.html
<br>

[10] "Getting started with DynamoDB and the AWS SDK for Python"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GettingStarted.Python.html
<br>

## 26. Conclusão

A API construída neste capítulo expõe operações CRUD REST sob `/records` e `/records/{id}`, valida tokens no autorizador Cognito User Pools da REST API e delega à Lambda as regras de negócio e ownership. A identidade do proprietário vem de `claims.sub`, enquanto a Lambda consulta a tabela `Records` usando as duas chaves e serializa valores DynamoDB com atenção a `Decimal`.

Para laboratório, implante em `dev`, use dados fictícios e limite permissões. Antes de produção, valide runtimes e quotas atuais, restrinja CORS e IAM, promova deployments por stages, proteja tokens e habilite observabilidade compatível com a sensibilidade dos dados.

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

