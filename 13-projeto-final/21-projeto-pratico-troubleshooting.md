# Capítulo 21 — Projeto prático completo e troubleshooting

## 1. Sobre

**Projeto prático completo e troubleshooting: API REST serverless de registros com Amazon Cognito, API Gateway REST, AWS Lambda, DynamoDB e Postman.** Este capítulo monta uma API `records` com autenticação de usuário, isolamento dos dados por proprietário e operações CRUD mínimas.

## 2. Objetivos

Ao concluir o laboratório, você terá uma tabela `Records` com chave composta `userId` (partition key) e `itemId` (sort key), uma função `RecordsApiFunction`, um User Pool do Cognito, uma REST API do API Gateway com autorizador Cognito User Pools e uma coleção Postman pronta para configurar. Você poderá criar, listar, consultar, atualizar e excluir registros sem permitir que o cliente escolha a identidade do proprietário.

## 3. Pré-requisitos

Use uma conta AWS de laboratório com permissões administrativas temporárias ou permissões limitadas às tarefas deste capítulo, AWS CLI v2 configurada, Python local para testes do arquivo e Postman. Configure explicitamente a região de exemplo `us-east-1`. Os nomes de conta, IDs, tokens e URLs abaixo são valores fictícios ou placeholders conspícuos; substitua-os pelos valores da sua conta e nunca publique tokens.

```bash
aws --version
aws sts get-caller-identity
aws configure get region
```

O primeiro comando deve indicar AWS CLI v2; o segundo deve retornar a identidade AWS atual. Se a região estiver vazia ou diferente, passe `--region us-east-1` em todos os comandos, como fazemos aqui. Não use usuário raiz para operação diária.

## 4. Introdução

A API recebe requisições autenticadas, valida o token no API Gateway e entrega a identidade já validada à Lambda. A função deriva `userId` exclusivamente da claim `sub` e compõe todas as leituras e escritas com essa identidade. O campo `userId` nunca é aceito do corpo, do caminho ou da query string como fonte de autorização.

O projeto serve como base de laboratório e exemplo de arquitetura. Para produção, inclua revisão de ameaça, quotas e limites, alarmes, gestão de segredos, política de retenção e recuperação, auditoria, testes de carga e processo de implantação controlado.

## 5. Conceitos

Uma REST API do API Gateway usa o autorizador `COGNITO_USER_POOLS`. Com os authorization scopes do método vazios, o token recebido é tratado como ID token. Com scopes OAuth configurados, o token é tratado como access token, e as scopes requeridas são verificadas. Isso é diferente de configurar um HTTP API com JWT authorizer; os recursos e configurações não são intercambiáveis. [1] [2]

A claim `sub` identifica o usuário no User Pool. A autorização de negócio — neste caso, acesso somente aos registros do próprio usuário — é responsabilidade da Lambda. Em proxy integration REST, as claims ficam em `event.requestContext.authorizer.claims`. [3]

DynamoDB permite chave composta: itens com o mesmo `userId` podem ter `itemId` diferentes. Assim a listagem de um usuário é uma `Query` pela partition key, não uma varredura da tabela. [4]

## 6. Arquitetura

```mermaid
sequenceDiagram
    participant C as Cliente/Postman
    participant U as Cognito User Pool
    participant A as API Gateway REST
    participant L as RecordsApiFunction
    participant D as DynamoDB Records
    C->>U: autenticar usuário
    U-->>C: ID token (laboratório)
    C->>A: Authorization: Bearer ID token
    A->>A: validar token Cognito
    A->>L: evento proxy REST + claims validadas
    L->>L: userId = claims.sub
    L->>D: operação limitada por userId + itemId
    D-->>L: resultado
    L-->>A: status + JSON
    A-->>C: resposta HTTP
```

Rotas: `GET /records`, `POST /records`, `GET /records/{id}`, `PUT /records/{id}` e `DELETE /records/{id}`. A rota individual recebe `id` no caminho e a função usa `userId` autenticado mais `itemId` para localizar o item. Respostas e erros seguem o formato proxy do API Gateway.

## 7. Componentes

- Amazon Cognito User Pool: autentica usuários finais; um app client público sem client secret é adequado ao fluxo de laboratório em cliente Postman.
- API Gateway REST API: recursos e métodos protegidos pelo autorizador Cognito.
- AWS Lambda `RecordsApiFunction`: integração proxy e regra de ownership.
- DynamoDB `Records`: tabela sob demanda, PK string `userId`, SK string `itemId`.
- GSI opcional `status-index`: não é necessário para as rotas deste capítulo; só crie se houver requisito de consulta por status e desenho de partição apropriado.
- Postman: variáveis para URL base, token e ID do registro.

## 8. Requisitos funcionais e contratos

`POST /records` aceita JSON `{"title":"Exemplo","description":"Texto","status":"open"}` e devolve `201` com `itemId`, `title`, `description`, `status`, `createdAt`, `updatedAt`. `GET /records` retorna `{"items":[...]}` do usuário autenticado. `GET /records/{id}` retorna `200` ou `404`. `PUT /records/{id}` substitui os campos editáveis enviados (`title`, `description`, `status`) e atualiza `updatedAt`; aceita somente objeto JSON com pelo menos um campo editável. `DELETE /records/{id}` retorna `204`.

Campos editáveis são strings; `title` é obrigatório na criação. Limites de tamanho e enumeração de status devem ser adaptados antes de produção. `userId`, `itemId`, `createdAt` e `updatedAt` não são editáveis pelo cliente. O exemplo usa `status` string opcional com padrão `open`; não oferece busca por status e não depende do GSI opcional.

## 9. Preparação de variáveis

Substitua `111122223333` pelo ID real da conta. `API_ID`, `POOL_ID`, `ROLE_ARN` e URLs serão obtidos após a criação. Estes comandos só definem valores no shell atual.

```bash
export AWS_REGION=us-east-1
export ACCOUNT_ID="111122223333"
export TABLE_NAME=Records
export FUNCTION_NAME=RecordsApiFunction
export ROLE_NAME=RecordsApiLambdaRole
export API_NAME=RecordsApi
export STAGE_NAME=prod
```

Valide região/conta com `aws sts get-caller-identity --query Account --output text`. Um erro `AccessDenied` indica credenciais ou política insuficientes; não contorne isso ampliando permissões indiscriminadamente.

## 10. Instalação e artefatos locais

Crie o diretório de trabalho do laboratório e arquivo da Lambda mostrado na seção 14. Não coloque credenciais AWS no código. O exemplo usa apenas a biblioteca padrão e boto3 disponível no runtime Lambda. Para um pacote com dependências próprias, faça build compatível com o ambiente Linux do runtime e arquitetura escolhida.

```bash
mkdir -p records-api
cd records-api
```

Runtime `python3.12` é uma escolha explicitamente qualificada para o exemplo; verifique a lista e o ciclo de suporte vigente antes de criar ou atualizar funções, pois runtimes têm datas de descontinuação. [5]

## 11. Configuração do DynamoDB

Crie a tabela sob demanda com chaves string. `PAY_PER_REQUEST` evita configurar capacidade provisionada para o laboratório, mas não elimina custos nem limites de serviço.

```bash
aws dynamodb create-table \
  --region "$AWS_REGION" \
  --table-name "$TABLE_NAME" \
  --attribute-definitions AttributeName=userId,AttributeType=S AttributeName=itemId,AttributeType=S \
  --key-schema AttributeName=userId,KeyType=HASH AttributeName=itemId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
aws dynamodb wait table-exists --region "$AWS_REGION" --table-name "$TABLE_NAME"
aws dynamodb describe-table --region "$AWS_REGION" --table-name "$TABLE_NAME" --query 'Table.{Name:TableName,Status:TableStatus,Keys:KeySchema}'
```

Flags: `--attribute-definitions` declara tipos dos atributos de chave; `HASH` define partition key e `RANGE` sort key; `--billing-mode` seleciona cobrança sob demanda. Resultado esperado: `TableStatus` `ACTIVE` com ambas as chaves. Erro `ResourceInUseException`: tabela já existe; inspecione-a em vez de recriar. Erro de validação: confira nomes e tipos, que precisam coincidir com o esquema do código.

## 12. IAM e parametrização da Lambda

A role de execução precisa confiar em `lambda.amazonaws.com`. Anexe a política gerenciada básica para gravar logs e uma política inline restrita às operações da tabela. O ARN da tabela inclui a região e a conta. A permissão `Query` cobre listagem; `GetItem`, `PutItem`, `UpdateItem`, `DeleteItem` cobrem as demais rotas.

```bash
cat > trust-policy.json <<'JSON'
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}
JSON
aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document file://trust-policy.json
aws iam attach-role-policy --role-name "$ROLE_NAME" --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
cat > records-table-policy.json <<JSON
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["dynamodb:GetItem","dynamodb:PutItem","dynamodb:UpdateItem","dynamodb:DeleteItem","dynamodb:Query"],"Resource":"arn:aws:dynamodb:${AWS_REGION}:${ACCOUNT_ID}:table/${TABLE_NAME}"}]}
JSON
aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name RecordsTableAccess --policy-document file://records-table-policy.json
export ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}"
```

A role recém-criada pode levar alguns instantes para propagar. Para produção, gerencie políticas em IaC, faça revisão de menor privilégio e não use `AdministratorAccess`. Não concedemos `Scan` nem acesso ao GSI porque o projeto não os usa.

## 13. Exemplos de requisição e resposta

Criar:

```http
POST /records
Authorization: Bearer <ID_TOKEN_DE_TESTE>
Content-Type: application/json
```

```json
{"title":"Nota de teste","description":"Conteúdo","status":"open"}
```

Resposta `201 Created`:

```json
{"itemId":"<UUID_GERADO>","title":"Nota de teste","description":"Conteúdo","status":"open","createdAt":"<ISO8601_UTC>","updatedAt":"<ISO8601_UTC>"}
```

Listagem `GET /records` devolve `{"items":[...]}`; consulta inexistente ou pertencente a outro usuário é indistinguível e devolve `404`. Isso reduz a exposição de existência de itens, embora não substitua controles adicionais contra abuso.

## 14. Código comentado da função

Salve como `lambda_function.py`. A função rejeita métodos/caminhos não implementados, valida JSON e campos, deriva sempre a chave do usuário da claim autenticada e serializa valores `Decimal` recebidos do DynamoDB. Como este contrato armazena apenas strings, a conversão numérica normalmente não é exercitada; o encoder torna a resposta resiliente a atributos numéricos. Não converta `Decimal` para `float` sem considerar perda de precisão.

```python
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

TABLE_NAME = os.environ["TABLE_NAME"]
table = boto3.resource("dynamodb").Table(TABLE_NAME)
EDITABLE = {"title", "description", "status"}


def json_default(value):
    # DynamoDB boto3 representa números como Decimal. Inteiros permanecem exatos;
    # decimais fracionários viram string para não introduzir arredondamento.
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else str(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def response(status, body=None):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": "" if body is None else json.dumps(body, ensure_ascii=False, default=json_default),
        "isBase64Encoded": False,
    }


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def lambda_handler(event, context):
    # Em REST API Cognito User Pools + proxy integration, claims validadas
    # estão sob requestContext.authorizer.claims.
    claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("claims") or {})
    user_id = claims.get("sub")
    if not user_id:
        return response(401, {"message": "Usuário autenticado não identificado"})

    method = event.get("httpMethod", "")
    path_params = event.get("pathParameters") or {}
    item_id = path_params.get("id")
    body_text = event.get("body")
    try:
        body = json.loads(body_text) if body_text else {}
    except (json.JSONDecodeError, TypeError):
        return response(400, {"message": "JSON inválido"})
    if not isinstance(body, dict):
        return response(400, {"message": "O corpo deve ser um objeto JSON"})

    try:
        if method == "POST" and event.get("resource") == "/records":
            if set(body) - EDITABLE or not isinstance(body.get("title"), str) or not body["title"].strip():
                return response(400, {"message": "Informe title não vazio e apenas campos editáveis"})
            if any(k in body and not isinstance(body[k], str) for k in EDITABLE):
                return response(400, {"message": "Os campos editáveis devem ser strings"})
            now = now_iso()
            item = {"userId": user_id, "itemId": str(uuid.uuid4()), "title": body["title"].strip(),
                    "description": body.get("description", ""), "status": body.get("status", "open"),
                    "createdAt": now, "updatedAt": now}
            table.put_item(Item=item, ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)")
            item.pop("userId")
            return response(201, item)

        if method == "GET" and event.get("resource") == "/records":
            result = table.query(KeyConditionExpression=boto3.dynamodb.conditions.Key("userId").eq(user_id))
            items = result.get("Items", [])
            for item in items:
                item.pop("userId", None)
            return response(200, {"items": items})

        if method == "GET" and event.get("resource") == "/records/{id}":
            if not item_id:
                return response(400, {"message": "ID ausente"})
            result = table.get_item(Key={"userId": user_id, "itemId": item_id}, ConsistentRead=True)
            item = result.get("Item")
            if not item:
                return response(404, {"message": "Registro não encontrado"})
            item.pop("userId", None)
            return response(200, item)

        if method == "PUT" and event.get("resource") == "/records/{id}":
            if not item_id or not body or set(body) - EDITABLE:
                return response(400, {"message": "ID e pelo menos um campo editável são obrigatórios"})
            if any(not isinstance(v, str) for v in body.values()):
                return response(400, {"message": "Os campos editáveis devem ser strings"})
            names = {"#updatedAt": "updatedAt"}
            values = {":updatedAt": now_iso()}
            sets = ["#updatedAt = :updatedAt"]
            for index, (key, value) in enumerate(body.items()):
                names[f"#f{index}"] = key
                values[f":v{index}"] = value
                sets.append(f"#f{index} = :v{index}")
            result = table.update_item(
                Key={"userId": user_id, "itemId": item_id},
                UpdateExpression="SET " + ", ".join(sets),
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                ReturnValues="ALL_NEW",
            )
            item = result["Attributes"]
            item.pop("userId", None)
            return response(200, item)

        if method == "DELETE" and event.get("resource") == "/records/{id}":
            if not item_id:
                return response(400, {"message": "ID ausente"})
            table.delete_item(Key={"userId": user_id, "itemId": item_id},
                              ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)")
            return response(204)

        return response(404, {"message": "Rota não encontrada"})
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "ConditionalCheckFailedException":
            return response(404, {"message": "Registro não encontrado"})
        print(json.dumps({"level": "ERROR", "requestId": getattr(context, "aws_request_id", "unknown"),
                          "errorCode": code}))
        return response(500, {"message": "Erro interno"})
```

Nota de consistência: em `DELETE`, falha de condição é mapeada para `404` pelo handler comum. O código não retorna detalhes de exceção ao cliente. Para paginação de listagem em produção, itere `LastEvaluatedKey` e exponha cursor opaco; este exemplo retorna a primeira página e precisa ser ampliado quando o volume justificar.

## 15. CLI: pacote e criação da função

Crie o arquivo com o código anterior, compacte-o e crie a função. `--role` fornece a role de execução; `--handler` usa `arquivo.função`; `--zip-file` envia o pacote local; `--environment` injeta somente o nome da tabela.

```bash
zip function.zip lambda_function.py
aws lambda create-function --region "$AWS_REGION" \
  --function-name "$FUNCTION_NAME" --runtime python3.12 \
  --handler lambda_function.lambda_handler --role "$ROLE_ARN" \
  --zip-file fileb://function.zip --timeout 10 --memory-size 256 \
  --environment "Variables={TABLE_NAME=$TABLE_NAME}"
aws lambda wait function-active-v2 --region "$AWS_REGION" --function-name "$FUNCTION_NAME"
aws lambda get-function-configuration --region "$AWS_REGION" --function-name "$FUNCTION_NAME" \
  --query '{State:State,Runtime:Runtime,Handler:Handler,Role:Role,Environment:Environment.Variables}'
```

Se a role ainda não propagou, `create-function` pode falhar com `InvalidParameterValueException` ou erro de role; aguarde e repita. Para alterações futuras use `update-function-code --zip-file fileb://function.zip`. Para atualizar variáveis, use `update-function-configuration --environment`. Não inclua segredo em variável de ambiente sem avaliar armazenamento apropriado.

## 16. Console e Cognito

No console Cognito, crie um User Pool na região `us-east-1`, com cadastro/autenticação apropriados ao seu laboratório. Crie um app client público **sem client secret** para uso em Postman e habilite um fluxo de autenticação compatível com o método escolhido. Anote o User Pool ID e Client ID como placeholders locais. Não habilite cadastro público em produção sem controles de abuso, verificação e política de identidade.

No console API Gateway, crie uma **REST API** (não HTTP API). Em **Authorizers**, crie autorizador do tipo Cognito, selecione o User Pool da região correta e configure `Authorization` como token source. Em cada método, associe o autorizador. Para este laboratório, deixe Authorization Scopes vazio e envie ID token. Se configurar scopes OAuth em um método, envie access token que contenha scope permitido. Mudanças no authorizer ou método só chegam ao endpoint após deploy/redeploy da API. [1]

## 17. Integração e CLI para a REST API

É possível montar os recursos pela Console ou CLI. O trecho abaixo cria API, autorizador, recursos e métodos de integração proxy. Requer `POOL_ID` real, `FUNCTION_ARN` real e AWS CLI configurada. Criação de vários métodos diretamente por CLI é verbosa; os comandos abaixo demonstram os cinco métodos com os recursos existentes e operações `put-method`, `put-integration`. Salve o API ID e IDs de recursos.

```bash
export POOL_ID="<REGION>_<USER_POOL_ID>"
export FUNCTION_ARN="arn:aws:lambda:us-east-1:111122223333:function:RecordsApiFunction"
export API_ID=$(aws apigateway create-rest-api --region "$AWS_REGION" --name "$API_NAME" --query id --output text)
export ROOT_ID=$(aws apigateway get-resources --region "$AWS_REGION" --rest-api-id "$API_ID" --query 'items[?path==`/`].id | [0]' --output text)
export AUTH_ID=$(aws apigateway create-authorizer --region "$AWS_REGION" --rest-api-id "$API_ID" \
  --name RecordsCognitoAuthorizer --type COGNITO_USER_POOLS \
  --provider-arns "arn:aws:cognito-idp:${AWS_REGION}:${ACCOUNT_ID}:userpool/${POOL_ID}" \
  --identity-source method.request.header.Authorization --query id --output text)
export RECORDS_ID=$(aws apigateway create-resource --region "$AWS_REGION" --rest-api-id "$API_ID" \
  --parent-id "$ROOT_ID" --path-part records --query id --output text)
export ID_ID=$(aws apigateway create-resource --region "$AWS_REGION" --rest-api-id "$API_ID" \
  --parent-id "$RECORDS_ID" --path-part '{id}' --query id --output text)
```

A função abaixo configura método/integracão para cada rota. A chamada `put-method` usa autorizador Cognito e sem scopes, logo espera ID token. A AWS permite criar o método e integração com CLI. [6]

```bash
for spec in "GET:$RECORDS_ID" "POST:$RECORDS_ID" "GET:$ID_ID" "PUT:$ID_ID" "DELETE:$ID_ID"; do
  METHOD=${spec%%:*}; RID=${spec#*:}
  aws apigateway put-method --region "$AWS_REGION" --rest-api-id "$API_ID" --resource-id "$RID" \
    --http-method "$METHOD" --authorization-type COGNITO_USER_POOLS --authorizer-id "$AUTH_ID"
  aws apigateway put-integration --region "$AWS_REGION" --rest-api-id "$API_ID" --resource-id "$RID" \
    --http-method "$METHOD" --type AWS_PROXY --integration-http-method POST \
    --uri "arn:aws:apigateway:${AWS_REGION}:lambda:path/2015-03-31/functions/${FUNCTION_ARN}/invocations"
done
aws lambda add-permission --region "$AWS_REGION" --function-name "$FUNCTION_NAME" \
  --statement-id "ApiGatewayInvoke-${API_ID}" --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com --source-arn "arn:aws:execute-api:${AWS_REGION}:${ACCOUNT_ID}:${API_ID}/*/*/*"
aws apigateway create-deployment --region "$AWS_REGION" --rest-api-id "$API_ID" --stage-name "$STAGE_NAME"
export API_BASE_URL="https://${API_ID}.execute-api.${AWS_REGION}.amazonaws.com/${STAGE_NAME}"
printf 'API base: %s\n' "$API_BASE_URL"
```

`--type AWS_PROXY` faz integração Lambda proxy; `--integration-http-method POST` é o método de invocação Lambda mesmo para GET/DELETE HTTP; `add-permission` permite que API Gateway invoque a função; `create-deployment` publica a configuração no estágio. Valide `get-resources` e invoque `GET /records` com token. `NotFoundException` indica ID/ região incorretos; `Invalid permissions on Lambda function` aponta falta/escopo incorreto da permissão; `Missing Authentication Token` costuma indicar URL, estágio, rota ou método errado.

## 18. Segurança

Nunca confie em `userId` enviado pelo cliente. A tabela e todas as operações devem sempre usar `sub` validado pelo Cognito. Não aceite `userId` como campo de corpo; o código rejeita campos extras. A Lambda executa com role IAM restrita à tabela. O token trafega pelo cabeçalho `Authorization` em HTTPS; não coloque-o em URL, captura de tela, logs ou coleção compartilhada.

API Gateway REST Cognito authorizer valida token; a aplicação ainda valida autorização por objeto. Em produção, escolha conscientemente ID token sem scopes ou access token com scopes e configure app client/Resource Server adequadamente. Não trate um JWT decodificado localmente como prova de autenticidade. Restrinja origens CORS se houver cliente web, proteja cadastro/login contra abuso, use limites/throttling adequados, habilite logging com cuidado para não registrar dados sensíveis e planeje rotação/revogação conforme recursos do Cognito.

## 19. Testes e Postman

No Postman, crie Environment `Records - laboratório` com variáveis `baseUrl = https://<API_ID>.execute-api.us-east-1.amazonaws.com/prod`, `idToken = <COLE_ID_TOKEN_LOCALMENTE>` e `recordId = <ID_RETORNADO>`. Configure Authorization ao nível da collection como **Bearer Token** e valor `{{idToken}}`. Postman adiciona o prefixo Bearer ao cabeçalho `Authorization`; não cole a palavra Bearer no valor da variável. [7]

Inclua requests:

1. `POST {{baseUrl}}/records` com JSON de criação; após resposta, script opcional `pm.environment.set("recordId", pm.response.json().itemId)`.
2. `GET {{baseUrl}}/records` espera status `200` e array `items`.
3. `GET {{baseUrl}}/records/{{recordId}}` espera `200` e mesmo ID.
4. `PUT {{baseUrl}}/records/{{recordId}}` com `{"status":"closed"}` espera `200`.
5. `DELETE {{baseUrl}}/records/{{recordId}}` espera `204`.
6. `GET` após delete espera `404`.
7. Sem token deve falhar autorização; token expirado/inválido deve ser recusado pelo authorizer.

Envie as mesmas requests com usuário B e ID criado por usuário A: consulta deve retornar `404`, update e delete devem também falhar sem revelar item. A coleção pode ser documentada como artefato Postman exportável; este capítulo descreve sua construção, não cria arquivo JSON de coleção. Não sincronize tokens reais em workspace compartilhado. [7]

## 20. Validação ponta a ponta

Confirme tabela `ACTIVE`, função `Active`, variável `TABLE_NAME=Records`, integração Lambda proxy, permissão de invocação, autorizador anexado aos cinco métodos e deploy no estágio correto. Obtenha token pelo fluxo de autenticação configurado no Cognito; não use token inventado. Para testar sem interface, substitua os placeholders abaixo.

```bash
export TOKEN="<ID_TOKEN_REAL_DE_TESTE_NAO_COMPARTILHAR>"
curl -i -X POST "$API_BASE_URL/records" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"title":"Validação","description":"teste","status":"open"}'
curl -i "$API_BASE_URL/records" -H "Authorization: Bearer $TOKEN"
```

Esperado: `201`, depois `200`. Se o token for ID token e o método tiver scopes definidos, a combinação está errada: método com scopes espera access token e scope correspondente. Confirme comportamento do authorizer, em vez de desabilitar autenticação para “resolver” o teste.

## 21. Troubleshooting

- **401 Unauthorized no API Gateway:** confirme token não expirado, User Pool e região do authorizer, cabeçalho `Authorization: Bearer ...` e tipo de token. Sem scopes, use ID token; com scopes, access token com scope compatível. Refaça deploy depois de alterações.
- **403 Forbidden:** confira autorização do método, scopes ou política de recurso; 403 pode também decorrer de política de acesso. Não o corrija removendo autenticação sem diagnóstico.
- **`Missing Authentication Token`:** verifique URL base, estágio, verbo HTTP e capitalização/caminho. API Gateway frequentemente retorna essa mensagem para rota inexistente ou não implantada.
- **502/erro de integração:** confira formato proxy: `statusCode` numérico, `headers` objeto e `body` string. Veja logs da Lambda e permissões de invocação.
- **Lambda não inicia:** confira handler `lambda_function.lambda_handler`, runtime configurado e nome de arquivo no ZIP. Execute `unzip -l function.zip`.
- **`AccessDeniedException` DynamoDB:** role atribuída à função e política para ARN correto; lembre-se de aguardar propagação IAM. Confirme região e nome de tabela.
- **Variável `TABLE_NAME` ausente:** consulte `get-function-configuration`; atualize com `update-function-configuration` e aguarde estado estável.
- **`Decimal is not JSON serializable`:** serialização padrão não reconhece `Decimal`; mantenha `default=json_default` ou converta conscientemente, sem perda de precisão.
- **Update dá 404:** o registro pode não existir ou não pertencer ao usuário do token. Confira se token é do mesmo usuário que criou o item.
- **Duas pessoas veem mesmo registro:** procure qualquer acesso por `itemId` sem `userId`; nunca faça lookup global pela sort key, nem aceite `userId` do cliente.
- **CORS no navegador:** Postman e curl não aplicam CORS como browser; configure CORS no API Gateway para origens e métodos realmente necessários. CORS não é mecanismo de autenticação.
- **Listagem incompleta:** `Query` pode ser paginada; o exemplo só devolve a primeira página. Implemente cursor para produção.
- **Logs sem eventos:** confirme role básica de logs, região e log group `/aws/lambda/RecordsApiFunction`; logging do API Gateway precisa ser configurado no estágio.

## 22. Monitoramento

Lambda envia logs de execução para CloudWatch Logs quando sua role permite. Observe invocações, erros, duração, throttles e concorrência; crie alarmes com limiares definidos a partir do tráfego esperado. Correlacione por request ID sem registrar bearer tokens nem conteúdo sensível. Habilite logs de execução/acesso do API Gateway com formato mínimo útil e política de retenção explícita. Consulte métricas e custos de DynamoDB e API Gateway. O código imprime apenas código de erro e request ID, mas logs de serviço e instrumentação adicional também precisam ser avaliados.

```bash
aws logs tail "/aws/lambda/${FUNCTION_NAME}" --region "$AWS_REGION" --since 1h
aws lambda get-function-configuration --region "$AWS_REGION" --function-name "$FUNCTION_NAME" \
  --query '{State:State,LastUpdateStatus:LastUpdateStatus,Timeout:Timeout,Memory:MemorySize}'
```

## 23. Boas práticas e produção versus laboratório

Laboratório: tabela sob demanda, criação manual, estágio simples e usuário de teste. Produção: provisionamento repetível por CloudFormation/CDK/SAM/Terraform, ambientes isolados, revisão de quotas/custos, alarmes, retenção e recuperação, criptografia/configuração adequada, validação de payload e tamanho, paginação, idempotência para operações que precisem, testes automatizados, rollout/rollback e política IAM revisada. Não confunda `STAGE_NAME=prod` do exemplo com prontidão para produção.

Não armazene dados pessoais desnecessários. Defina regras para exclusão de usuário e seus registros. Considere proteção contra flood e limite o tamanho de corpo. Use estados de status validados por allowlist se o domínio os restringir. Um GSI `status-index` deve ser criado somente quando o padrão de consulta justificar; ele não substitui a chave de ownership, e consultas globais por status precisam ainda filtrar/autorizar corretamente.

## 24. Operação, atualização e remoção

Atualize ZIP e função usando:

```bash
zip -j function.zip lambda_function.py
aws lambda update-function-code --region "$AWS_REGION" --function-name "$FUNCTION_NAME" --zip-file fileb://function.zip
aws lambda wait function-updated-v2 --region "$AWS_REGION" --function-name "$FUNCTION_NAME"
aws apigateway create-deployment --region "$AWS_REGION" --rest-api-id "$API_ID" --stage-name "$STAGE_NAME"
```

Para remover um laboratório, primeiro confirme que não há dados necessários. A remoção da tabela é destrutiva. Apague API, função, log group, role/policies e User Pool/app client conforme recursos efetivamente criados. Exemplo parcial:

```bash
aws apigateway delete-rest-api --region "$AWS_REGION" --rest-api-id "$API_ID"
aws lambda delete-function --region "$AWS_REGION" --function-name "$FUNCTION_NAME"
aws dynamodb delete-table --region "$AWS_REGION" --table-name "$TABLE_NAME"
aws iam detach-role-policy --role-name "$ROLE_NAME" --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam delete-role-policy --role-name "$ROLE_NAME" --policy-name RecordsTableAccess
aws iam delete-role --role-name "$ROLE_NAME"
```

Para o User Pool, obtenha e confirme o ID antes de usar `aws cognito-idp delete-user-pool --user-pool-id <POOL_ID> --region us-east-1`; a exclusão apaga usuários e configurações. Remova `/aws/lambda/RecordsApiFunction` com `aws logs delete-log-group` se realmente desejar apagar logs. Não execute limpeza em conta compartilhada sem identificar o proprietário e impacto.

## 25. Checklist e referências oficiais

Checklist antes de considerar concluído: tabela `Records` com duas chaves string; `TABLE_NAME` definido; role só permite operações necessárias; função ativa; integração proxy em cada método; permissão Lambda restrita à API; Cognito authorizer correto em cada método; estágio implantado; token correto para modo sem/com scopes; Postman usa `{{idToken}}` sem prefixo duplicado; testes de isolamento A/B passaram; logs não expõem token; plano de remoção revisado.

Referências oficiais consultadas:

[1] Integração de REST API com Cognito User Pool e escolha ID token/access token por scopes:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-enable-cognito-user-pool.html
<br>

[2] Controle de acesso REST API com Cognito User Pools authorizer:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[3] Lambda proxy integration e formato do evento:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

[4] Componentes e chaves primárias do DynamoDB:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html
<br>

[5] Runtime e desenvolvimento Python para Lambda:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-python.html
<br>

[6] Referência AWS CLI `create-authorizer`:
<br>https://docs.aws.amazon.com/cli/latest/reference/apigateway/create-authorizer.html
<br>

[7] Postman: tipos de autorização, Bearer Token:
<br>https://learning.postman.com/docs/sending-requests/authorization/authorization-types/
<br>

## 26. Conclusão

O projeto entrega uma API de registros coerente de ponta a ponta: Cognito valida a identidade, API Gateway REST protege métodos, Lambda aplica ownership usando exclusivamente `sub`, e DynamoDB usa chave composta para restringir cada leitura ou escrita ao usuário. Postman permite validar os fluxos positivos e negativos sem expor credenciais. Antes de produção, substitua criação manual por IaC, complete paginação, controles operacionais e testes de segurança, e verifique runtime e configurações vigentes na documentação oficial.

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
