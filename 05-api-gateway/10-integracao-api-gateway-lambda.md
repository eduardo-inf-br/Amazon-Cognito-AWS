# 10. Integração API Gateway com AWS Lambda

## 1. Título

**Integração API Gateway com AWS Lambda** — capítulo independente para conectar uma API REST do Amazon API Gateway à função Lambda `RecordsApiFunction`, usando Cognito User Pool e CRUD do recurso `records`.

## 2. Objetivos

Ao concluir, você saberá escolher entre integração Lambda proxy e não proxy, configurar recursos e métodos REST, autorizar a invocação com `lambda add-permission`, implantar uma API em stage, testar com Postman e diagnosticar erros comuns. O capítulo também delimita a função do authorizer Cognito e da Lambda na autorização de negócio.

## 3. Pré-requisitos

Você precisa de uma conta AWS com permissões para API Gateway, Lambda, IAM e Cognito; AWS CLI v2 configurada com credenciais locais apropriadas; uma REST API, um Cognito User Pool e a função Lambda `RecordsApiFunction` já criados; e a tabela DynamoDB `Records`. Não cole chaves de acesso, tokens ou segredos em comandos, arquivos versionados ou capturas de tela.

A tabela usa partition key string `userId` e sort key string `itemId`. A GSI `status-index` é opcional e não é necessária para as rotas deste capítulo. A região dos exemplos é `us-east-1`; substitua IDs por seus valores reais no ambiente de execução. Os valores mostrados entre `<...>` são placeholders e devem ser substituídos, não digitados literalmente.

O exemplo de handler adiante requer Python 3.12, mas isso não é garantia de disponibilidade contínua do runtime. Antes de criar ou atualizar a função, consulte a lista de runtimes suportados na região e conta em uso. O runtime da função e a configuração da integração são coisas distintas.

## 4. Introdução

Uma REST API do API Gateway recebe HTTP, aplica autenticação/autorização configuradas no método e encaminha a solicitação à integração. Com Lambda proxy, a função recebe um evento que representa método, caminho, cabeçalhos, query string, corpo e contexto de autorização; a própria função produz o status, cabeçalhos e corpo HTTP. Com integração não proxy, API Gateway transforma o pedido e a resposta por meio de templates e configurações de integração/método.

Para este CRUD, usaremos os métodos `GET`, `POST` e `OPTIONS` em `/records`, e `GET`, `PUT`, `DELETE` e `OPTIONS` em `/records/{id}`. Para simplificar a aplicação, cada método pode apontar à mesma função `RecordsApiFunction` com proxy habilitado; o handler decide operação pelo método e caminho. Em produção, uma divisão de funções pode ser apropriada, mas não é necessária para o exemplo.

## 5. Conceitos

**Recurso e método.** O recurso REST `/records` e o recurso filho `/records/{id}` definem caminhos; métodos HTTP ligados a eles definem operações. O `{id}` é um parâmetro de caminho, não o `itemId` completo do DynamoDB por convenção de nome: a Lambda o associa a `itemId`.

**URI de integração Lambda.** A integração AWS usa URI no formato `arn:aws:apigateway:<região>:lambda:path/2015-03-31/functions/<ARN-da-função>/invocations`. O método externo é `GET`, `POST` etc.; `integration-http-method` deve ser `POST`, pois API Gateway invoca Lambda pela operação de invocação. Essa distinção é uma fonte frequente de configuração incorreta.

**Proxy.** `type=AWS_PROXY` encaminha o evento estruturado e espera resposta no formato proxy. A opção de integração não elimina a necessidade de cadastrar cada recurso e método, exceto se deliberadamente optar por recurso catch-all `{proxy+}` e método `ANY`. Neste capítulo os recursos explícitos preservam o contrato CRUD.

**Não proxy (custom).** `type=AWS` usa mapping templates e integrações/métodos para mapear a solicitação à entrada da função e a saída da função à resposta HTTP. Dá controle de transformação no gateway, porém exige manter mapeamentos e respostas de método/integração coerentes. O payload recebido pela Lambda não é automaticamente o evento REST proxy.

**Permissões diferentes.** A policy baseada em recurso da Lambda autoriza `apigateway.amazonaws.com` a invocar a função, restringida pelo `SourceArn`. Uma resource policy da REST API, por outro lado, controla quem pode chamar a API. Nenhuma dessas policies implementa ownership dos registros. A autorização por usuário e item deve ser aplicada pela Lambda.

**Tokens Cognito.** O authorizer tradicional `COGNITO_USER_POOLS` de REST API é distinto do JWT authorizer de HTTP API. Sem authorization scopes configurados no método, o REST Cognito authorizer valida um ID token. Se scopes OAuth forem configurados, valida um access token e os scopes exigidos. A Lambda obtém as claims do evento proxy em `event.requestContext.authorizer.claims`.[1]

## 6. Arquitetura

```mermaid
sequenceDiagram
    participant C as Cliente/Postman
    participant G as API Gateway REST
    participant U as Cognito User Pool authorizer
    participant L as RecordsApiFunction
    participant D as DynamoDB Records
    C->>G: HTTP + Authorization: Bearer <TOKEN>
    G->>U: Validar token (método protegido)
    U-->>G: Claims validadas
    G->>L: Evento proxy REST
    L->>L: Extrair sub; validar ownership e operação
    L->>D: CRUD com userId e itemId
    D-->>L: Item/resultado
    L-->>G: statusCode + headers + body JSON
    G-->>C: Resposta HTTP
```

API Gateway não consulta DynamoDB diretamente neste desenho. A role de execução da Lambda precisa das permissões mínimas DynamoDB necessárias; o permissionamento do gateway para invocar Lambda é uma permissão separada.

## 7. Componentes

- **API Gateway REST API:** API ID `<REST_API_ID>`, stage `<STAGE>` e recursos/métodos descritos aqui.
- **Authorizer:** `COGNITO_USER_POOLS` ligado ao User Pool `<USER_POOL_ID>`; métodos de dados protegidos usam esse authorizer.
- **Lambda:** `RecordsApiFunction`, função Python que valida o pedido, extrai `sub` das claims confiáveis, aplica ownership e acessa DynamoDB.
- **DynamoDB:** `Records`, com chave composta `userId` + `itemId`; atributos de registro podem incluir `status`, `title`, `createdAt` e outros definidos pela aplicação.
- **Postman:** cliente para enviar token e validar respostas HTTP. Nunca inserir tokens reais em coleções públicas ou compartilhadas.

## 8. Requisitos funcionais e contrato CRUD

| Método e caminho | Operação | Resultado esperado |
|---|---|---|
| `POST /records` | Criar registro | `201`, item criado; `userId` sempre vem de claim `sub` |
| `GET /records` | Listar registros do usuário | `200`, lista filtrada/consultada por `userId` |
| `GET /records/{id}` | Ler registro | `200`; `404` se não existir ou não pertencer ao usuário |
| `PUT /records/{id}` | Atualizar registro | `200`; aceitar apenas campos editáveis |
| `DELETE /records/{id}` | Excluir registro | `204` ou `200`, conforme contrato escolhido |

O cliente não escolhe `userId`. Se um corpo recebido contiver esse atributo, descarte-o ou rejeite a solicitação. Faça leituras e gravações com partition key `userId` extraída da claim validada e sort key `itemId`. Isso evita que adivinhar IDs permita acessar registros de outro usuário.

## 9. Preparação de variáveis

Os exemplos abaixo usam Bash. Substitua os placeholders pelas saídas do seu ambiente. Descubra e confira os IDs antes de prosseguir; não use um ID de API de outra região ou conta.

```bash
export AWS_REGION='us-east-1'
export API_ID='<REST_API_ID>'
export FUNCTION_NAME='RecordsApiFunction'
export STAGE='dev'
export USER_POOL_ID='<USER_POOL_ID>'
export ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
export FUNCTION_ARN="$(aws lambda get-function --function-name "$FUNCTION_NAME" --region "$AWS_REGION" --query Configuration.FunctionArn --output text)"
export API_ARN="arn:aws:execute-api:${AWS_REGION}:${ACCOUNT_ID}:${API_ID}"
export LAMBDA_INTEGRATION_URI="arn:aws:apigateway:${AWS_REGION}:lambda:path/2015-03-31/functions/${FUNCTION_ARN}/invocations"
printf 'Conta=%s\nFunção=%s\nAPI=%s\n' "$ACCOUNT_ID" "$FUNCTION_ARN" "$API_ARN"
```

Pré-requisitos: perfil AWS CLI selecionado e função já existente. A consulta deve mostrar conta e ARN esperados. `AccessDeniedException` indica falta de permissão/credenciais; `ResourceNotFoundException` geralmente indica nome/região incorretos. Confirme também que a REST API é do tipo REST, não HTTP API.

## 10. Instalação e ferramentas

Não há pacote adicional obrigatório para configurar a integração. Instale AWS CLI v2 conforme a documentação oficial e confirme `aws --version`, `aws sts get-caller-identity`, e `aws configure list` (a última não revela a chave secreta em claro). Para Postman, use o aplicativo oficial ou versão web. A instalação de runtime Python 3.12 na máquina local só é necessária para empacotar/testar código localmente; confirme suporte atual do runtime Lambda antes de configurá-lo.

## 11. Configuração dos recursos e métodos

O caminho mais simples no console é criar `/records` e seu filho `/{id}`, criar os métodos descritos, escolher integração Lambda proxy e informar a função. Configure o Cognito authorizer nos métodos protegidos; `OPTIONS` para CORS pode ser aberto, mas não deve executar operações de dados. Para cada método, confira `Authorization`, `Integration type`, região e função. Salve as alterações e implante-as em um stage.

Se a configuração for feita em API já existente, verifique se métodos homônimos não serão sobrescritos. O `PUT` em `/records/{id}` trata atualização do registro com ID na URL; não confundir com o método de administração `PUT` de recursos API Gateway.

## 12. Parametrização dos métodos e CORS

Mapeie `{id}` para `pathParameters.id`. Para `GET /records`, parâmetros de consulta opcionais, como `status`, podem ser lidos em `queryStringParameters`; valide nome, comprimento, valores permitidos e paginação na Lambda. O uso da GSI `status-index` é opcional e requer planejar a chave de partição da GSI e filtrar também por identidade/ownership; não basta consultar apenas status global.

CORS é necessário quando navegador acessa outra origem; Postman não aplica a política CORS do navegador. Configure `OPTIONS` e headers de resposta coerentes, por exemplo `Access-Control-Allow-Origin` limitado às origens aprovadas, `Access-Control-Allow-Headers` incluindo `Authorization,Content-Type`, e `Access-Control-Allow-Methods` apenas aos métodos utilizados. Não use `*` com credenciais de navegador. CORS não autentica nem autoriza chamadas.

## 13. Exemplos de formatos

Evento proxy REST simplificado (o evento real contém mais campos e pode variar conforme configuração):

```json
{
  "resource": "/records/{id}",
  "path": "/records/rec-<ID>",
  "httpMethod": "GET",
  "pathParameters": {"id": "rec-<ID>"},
  "queryStringParameters": null,
  "headers": {"Authorization": "Bearer <TOKEN>"},
  "requestContext": {
    "authorizer": {
      "claims": {"sub": "<SUB_VALIDADO_PELO_COGNITO>"}
    }
  },
  "body": null,
  "isBase64Encoded": false
}
```

`<TOKEN>` e `<SUB_VALIDADO_PELO_COGNITO>` são placeholders de documentação; a Lambda não deve confiar em um `sub` enviado pelo corpo ou cabeçalho do cliente. A fonte confiável é `requestContext.authorizer.claims.sub` somente após o authorizer Cognito validar o token.

Resposta proxy válida:

```json
{
  "statusCode": 200,
  "headers": {"Content-Type": "application/json; charset=utf-8"},
  "isBase64Encoded": false,
  "body": "{\"itemId\":\"rec-<ID>\",\"title\":\"Exemplo\"}"
}
```

`body` é texto, normalmente JSON serializado, não objeto Python/JSON aninhado. Status e headers são montados pela função. Se a função lançar exceção ou devolver formato incompatível, API Gateway pode responder com erro de integração em vez do status desejado.

## 14. CLI completo: provisionar integração proxy e implantar

Este fluxo configura uma API e recursos já existentes. Ele cria (ou reutiliza) os dois recursos, cria métodos proxy com Cognito, integra-os à Lambda e implanta o stage. Execute no Bash após preencher os placeholders e revisar se os métodos ainda não existem. O script não cria a API, o User Pool, a função nem a tabela.

Primeiro obtenha o identificador do authorizer Cognito já existente na REST API:

```bash
export AUTHORIZER_ID="$(aws apigateway get-authorizers \
  --rest-api-id "$API_ID" --region "$AWS_REGION" \
  --query "items[?type=='COGNITO_USER_POOLS']|[0].id" --output text)"
if [ -z "$AUTHORIZER_ID" ] || [ "$AUTHORIZER_ID" = "None" ]; then
  echo 'Crie um authorizer COGNITO_USER_POOLS nesta REST API antes de continuar.' >&2
  exit 1
fi
export ROOT_ID="$(aws apigateway get-resources --rest-api-id "$API_ID" \
  --region "$AWS_REGION" --query "items[?path=='/'].id | [0]" --output text)"
```

Crie os recursos se ainda não existirem:

```bash
export RECORDS_ID="$(aws apigateway get-resources --rest-api-id "$API_ID" \
  --region "$AWS_REGION" --query "items[?path=='/records'].id | [0]" --output text)"
if [ -z "$RECORDS_ID" ] || [ "$RECORDS_ID" = "None" ]; then
  export RECORDS_ID="$(aws apigateway create-resource --rest-api-id "$API_ID" \
    --region "$AWS_REGION" --parent-id "$ROOT_ID" --path-part records \
    --query id --output text)"
fi
export ITEM_ID="$(aws apigateway get-resources --rest-api-id "$API_ID" \
  --region "$AWS_REGION" --query "items[?path=='/records/{id}'].id | [0]" --output text)"
if [ -z "$ITEM_ID" ] || [ "$ITEM_ID" = "None" ]; then
  export ITEM_ID="$(aws apigateway create-resource --rest-api-id "$API_ID" \
    --region "$AWS_REGION" --parent-id "$RECORDS_ID" --path-part '{id}' \
    --query id --output text)"
fi
```

Crie cada método com Cognito. O comando usa `COGNITO_USER_POOLS` e `authorization-scopes` omitido; portanto, este modo requer ID token. Se sua API adotar scopes OAuth, configure scopes válidos no método e envie access token. Métodos existentes retornam `ConflictException`; nesse caso inspecione e atualize o método conscientemente, não repita a criação cegamente.

```bash
for METHOD in GET POST; do
  aws apigateway put-method --rest-api-id "$API_ID" --region "$AWS_REGION" \
    --resource-id "$RECORDS_ID" --http-method "$METHOD" \
    --authorization-type COGNITO_USER_POOLS --authorizer-id "$AUTHORIZER_ID"
done
for METHOD in GET PUT DELETE; do
  aws apigateway put-method --rest-api-id "$API_ID" --region "$AWS_REGION" \
    --resource-id "$ITEM_ID" --http-method "$METHOD" \
    --authorization-type COGNITO_USER_POOLS --authorizer-id "$AUTHORIZER_ID"
done
```

Ligue os cinco métodos à função. `--integration-http-method POST` é obrigatório para integração Lambda; `--type AWS_PROXY` ativa o formato proxy. O URI aponta para a operação Lambda Invoke, não para uma URL HTTP da função.

```bash
for SPEC in "$RECORDS_ID:GET" "$RECORDS_ID:POST" \
            "$ITEM_ID:GET" "$ITEM_ID:PUT" "$ITEM_ID:DELETE"; do
  RESOURCE_ID="${SPEC%%:*}"
  METHOD="${SPEC##*:}"
  aws apigateway put-integration --rest-api-id "$API_ID" --region "$AWS_REGION" \
    --resource-id "$RESOURCE_ID" --http-method "$METHOD" \
    --type AWS_PROXY --integration-http-method POST \
    --uri "$LAMBDA_INTEGRATION_URI"
done
```

Permita a invocação pelo principal de serviço do API Gateway, restringindo o ARN à API e aos cinco métodos. `--statement-id` precisa ser único por policy da função; escolha outro se já existir. `/*/*` amplia o acesso a qualquer método/recurso da API e não é necessário para este CRUD.

```bash
for ROUTE in 'GET/records' 'POST/records' 'GET/records/*' 'PUT/records/*' 'DELETE/records/*'; do
  SID="apig-${ROUTE//\//-}"
  aws lambda add-permission --function-name "$FUNCTION_NAME" \
    --region "$AWS_REGION" --statement-id "$SID" \
    --action lambda:InvokeFunction --principal apigateway.amazonaws.com \
    --source-account "$ACCOUNT_ID" \
    --source-arn "${API_ARN}/*/${ROUTE}"
done
```

O padrão `*` no recurso acomoda `{id}` no ARN de execução. O nome de recurso representado no ARN pode aparecer codificado em alguns contextos; em caso de `Invalid permissions`, confira a policy e o ARN de execução real nos logs/API Gateway. Resposta esperada de `add-permission`: JSON com `Statement`. Se ocorrer `ResourceConflictException`, o `statement-id` já existe; confira com `aws lambda get-policy` e só remova/substitua uma declaração que você identificou.

Implante a snapshot REST API em um stage:

```bash
aws apigateway create-deployment --rest-api-id "$API_ID" \
  --region "$AWS_REGION" --stage-name "$STAGE" \
  --description 'CRUD records integrado à RecordsApiFunction'
```

O CLI deve devolver `id` da deployment. O invoke URL esperado tem a forma `https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>`. Mudanças de recursos, métodos, integrações e templates não são servidas pelo stage até nova implantação. Para validar:

```bash
aws apigateway get-resources --rest-api-id "$API_ID" --region "$AWS_REGION" \
  --query 'items[].{path:path,id:id,methods:resourceMethods}'
aws lambda get-policy --function-name "$FUNCTION_NAME" --region "$AWS_REGION"
aws apigateway get-stages --rest-api-id "$API_ID" --region "$AWS_REGION"
```

Não habilite logging de payloads ou tokens em produção. A role usada para executar esses comandos precisa das permissões correspondentes de API Gateway e Lambda; o operador que configura não é a mesma identidade que invoca a API.

## 15. Código Python comentado para integração proxy

O esqueleto abaixo ilustra roteamento, claim `sub`, resposta JSON e conversão de `Decimal`. Ajuste validação de esquema, limites, logs e tratamento de erros ao contrato real. A role Lambda precisa de permissões de leitura/gravação na tabela. A função usa `Query` por partition key ao listar; não faz scan global.

```python
# handler.py — configure o handler como handler.handler.
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

TABLE_NAME = os.environ.get("TABLE_NAME", "Records")
table = boto3.resource("dynamodb").Table(TABLE_NAME)


def json_default(value):
    # boto3 representa números DynamoDB como Decimal; converter explicitamente.
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def response(status, payload=None):
    # API Gateway proxy espera body como string; 204 deve ter body vazio.
    body = "" if payload is None else json.dumps(payload, default=json_default)
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "isBase64Encoded": False,
        "body": body,
    }


def handler(event, context):
    # Claims só existem quando o método passou pelo Cognito authorizer.
    claims = (event.get("requestContext", {}).get("authorizer", {})
              .get("claims") or {})
    user_id = claims.get("sub")
    if not user_id:
        return response(401, {"message": "Não autenticado"})

    method = event.get("httpMethod", "")
    path_params = event.get("pathParameters") or {}
    item_id = path_params.get("id")
    raw_body = event.get("body")
    try:
        body = json.loads(raw_body) if raw_body else {}
    except (TypeError, json.JSONDecodeError):
        return response(400, {"message": "JSON inválido"})

    # Nunca aceitar userId do request. A identidade vem exclusivamente da claim sub.
    if isinstance(body, dict):
        body.pop("userId", None)

    if method == "GET" and not item_id:
        result = table.query(KeyConditionExpression=Key("userId").eq(user_id))
        return response(200, {"items": result.get("Items", [])})

    if method == "POST" and not item_id:
        if not isinstance(body, dict) or not body:
            return response(400, {"message": "Corpo JSON requerido"})
        item = {
            **body,
            "userId": user_id,
            "itemId": f"rec-{uuid.uuid4()}",
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)")
        return response(201, item)

    if not item_id:
        return response(404, {"message": "Rota não encontrada"})

    key = {"userId": user_id, "itemId": item_id}
    if method == "GET":
        found = table.get_item(Key=key).get("Item")
        return response(200, found) if found else response(404, {"message": "Registro não encontrado"})

    if method == "PUT":
        # Exemplo simples: restringir campos editáveis; não substituir chaves.
        allowed = {k: v for k, v in body.items() if k in {"title", "status"}}
        if not allowed:
            return response(400, {"message": "Nenhum campo editável informado"})
        names, values, assignments = {}, {}, []
        for index, (name, value) in enumerate(allowed.items()):
            nk, vk = f"#n{index}", f":v{index}"
            names[nk], values[vk] = name, value
            assignments.append(f"{nk} = {vk}")
        try:
            result = table.update_item(
                Key=key, UpdateExpression="SET " + ", ".join(assignments),
                ExpressionAttributeNames=names, ExpressionAttributeValues=values,
                ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                ReturnValues="ALL_NEW",
            )
            return response(200, result["Attributes"])
        except table.meta.client.exceptions.ConditionalCheckFailedException:
            return response(404, {"message": "Registro não encontrado"})

    if method == "DELETE":
        try:
            table.delete_item(
                Key=key,
                ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
            )
            return response(204)
        except table.meta.client.exceptions.ConditionalCheckFailedException:
            return response(404, {"message": "Registro não encontrado"})

    return response(405, {"message": "Método não permitido"})
```

Este handler didático precisa de endurecimento antes de produção: validação por schema e tamanho, paginação segura, política de idempotência, mensagens de erro uniformes, tratamento de falhas AWS sem expor detalhes, métricas e limites de taxa. Configure `TABLE_NAME=Records` como variável de ambiente. A tabela indicada deve estar na região/conta esperada. A conversão Decimal para float é conveniente para JSON, mas pode perder precisão em decimais fracionários de alta precisão; para valores financeiros ou precisão exata, defina representação decimal apropriada (por exemplo string ou escala inteira) no contrato.

## 16. Console AWS

1. Em **API Gateway**, selecione a REST API correta e abra **Resources**. Crie `/records` e `/records/{id}`.
2. Em cada recurso, crie os métodos do contrato. Para cada método protegido, selecione **Cognito User Pools** como tipo de autorização e o authorizer do User Pool. Não selecione JWT authorizer de HTTP API.
3. Em **Integration request**, selecione Lambda Function, mesma região da integração, `RecordsApiFunction` e habilite **Use Lambda Proxy integration**. Salve e autorize a adição da permissão, ou configure-a manualmente como na seção CLI.
4. Implante com **Deploy API**, criando ou atualizando o stage escolhido. Anote o invoke URL, que inclui ID, região e stage.
5. Em `Stages`, confirme a implantação ativa e em `Method execution` confira método, autorização e URI de integração.

A interface pode mudar com o tempo; os nomes de telas podem variar. O resultado que importa é a configuração REST: método protegido, integração Lambda regional correta, permissão de invocação restrita e deployment ativo no stage.

## 17. Integração não proxy e mapeamento

A integração não proxy REST usa `type=AWS`, não `AWS_PROXY`. Defina templates em **Integration Request → Mapping Templates**, normalmente pelo media type `application/json`, para transformar o corpo recebido. Por exemplo, um template pode encaminhar somente um campo de negócio, mas a Lambda então não recebe automaticamente método, caminho e claims no formato proxy. Se a operação precisa do método, ID, query ou claims, inclua deliberadamente esses dados no template a partir de parâmetros/contexto do API Gateway e valide a configuração. Não deixe o template aceitar `userId` arbitrário do corpo.

No caminho de resposta, defina **Method Response** para os códigos e headers expostos e **Integration Response** para associar resultado da Lambda ao status/headers HTTP e transformar a saída. Em integrações custom, status da Lambda e resposta de método não se comportam automaticamente como o envelope proxy. Configure também respostas de erro de forma explícita; uma exceção Lambda não mapeada pode terminar em erro 5xx.

Uma estratégia de mapeamento não proxy é:

1. Solicitação HTTP contém `pathParameters.id`, query e JSON do cliente.
2. Template cria evento de domínio contendo operação/método, `id`, corpo validado estruturalmente e identidade obtida do contexto de autorização.
3. Lambda executa a mesma regra de ownership e retorna envelope de domínio acordado.
4. Integration response mapeia envelope/status para resposta HTTP e serializa corpo.

O formato e as expressões VTL devem ser testados para conteúdo ausente, JSON inválido, caracteres especiais e claims ausentes. Para CRUD que precisa contexto HTTP e respostas variadas, proxy costuma reduzir configuração duplicada; escolha não proxy apenas quando a transformação no gateway for requisito consciente. Detalhes oficiais de integração custom e templates constam na documentação.[2]

## 18. Segurança e policies

**Lambda resource-based policy.** `add-permission` concede `lambda:InvokeFunction` ao serviço `apigateway.amazonaws.com`. Use `SourceArn` restritivo por API, stage, verbo e recurso, e `SourceAccount` quando apropriado. Não conceda a qualquer principal nem abra wildcard amplo sem necessidade. Consulte declarações com `aws lambda get-policy`; para remover uma declaração específica, `aws lambda remove-permission --function-name RecordsApiFunction --statement-id <SID> --region us-east-1`.

**API resource policy.** A resource policy da REST API é um mecanismo adicional para restringir chamadas à API, por exemplo por principal ou rede/origem compatível com a política. Ela não substitui a policy da Lambda que permite invocá-la. Uma API resource policy muito restritiva pode bloquear clientes legítimos mesmo com token Cognito válido; teste cuidadosamente. Para API pública protegida por Cognito, não adicione uma policy de rede sem decidir explicitamente a topologia de acesso.

**Autenticação versus autorização.** Cognito authorizer comprova validade do token e disponibiliza claims. A Lambda deve extrair `sub` de `event.requestContext.authorizer.claims` no evento proxy REST e usá-lo como `userId`. Nunca derive o `userId` do corpo, query, caminho ou cabeçalho controlável pelo cliente. Toda operação que usa um `itemId` deve também usar `userId` como chave/condição; não faça `GetItem` somente por um ID fornecido pelo cliente.

Sem scopes no método REST Cognito authorizer, envie ID token. Com scopes OAuth configurados, envie access token que contenha os scopes requeridos. Não confundir isso com HTTP API JWT authorizer. Envie token no header `Authorization: Bearer <TOKEN>` e evite registrar o valor em logs.

## 19. Testes no Postman

Crie uma coleção privada `Records API — <ambiente>` e variáveis `baseUrl`, `token` e `recordId`. Configure `baseUrl` como `https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>` e mantenha token como secret/local quando disponível. Para métodos com Cognito authorizer, selecione Bearer Token e use `<ID_TOKEN>` se o método não tiver scopes; use `<ACCESS_TOKEN>` com scopes OAuth configurados. Placeholders não são tokens funcionais.

Teste nesta ordem:

1. Sem `Authorization`, `GET {{baseUrl}}/records` deve falhar com não autorizado (normalmente 401/403 conforme contexto). Isso verifica a barreira, não o handler.
2. Com token válido, `POST {{baseUrl}}/records`, `Content-Type: application/json`, corpo `{"title":"Registro de teste","status":"open"}` deve retornar `201`; registre `itemId` da resposta.
3. Faça `GET /records` e confirme somente registros da identidade autenticada.
4. Faça `GET /records/{{recordId}}`, `PUT` com `{"status":"closed"}` e `DELETE`; confirme status e comportamento definido.
5. Tente acessar um ID pertencente a outro usuário com segundo usuário de laboratório. A API não deve revelar nem modificar o registro alheio; `404` uniforme é uma opção.
6. Envie JSON malformado, método não suportado e corpo contendo `userId` forjado. A resposta deve ser controlada e o registro deve continuar associado ao `sub` validado.

Evite habilitar exportação/compartilhamento da coleção com token preenchido. Use usuários e dados de laboratório; limpe dados após testes.

## 20. Validação ponta a ponta

Confirme: `get-resources` apresenta `/records` e `/records/{id}`; `get-method` mostra authorizer Cognito nos métodos de dados; `get-integration` mostra `AWS_PROXY`, método de integração `POST` e URI apontando a `RecordsApiFunction`; `get-policy` contém grants do API Gateway limitados à API; o stage tem deployment recente; e a função tem role DynamoDB correta.

Valide primeiro pelo teste de método no console, mas prefira chamada HTTP externa para confirmar invoke URL, token e stage. Inspecione status, headers e corpo. Para resposta proxy, `body` HTTP deve ser JSON válido e o status corresponder ao contrato. Se mudar configuração REST, crie nova deployment antes de repetir a chamada.

## 21. Troubleshooting

- **`403` ou `500` “Execution failed due to configuration error: Invalid permissions on Lambda function”:** confira `aws lambda get-policy`, SourceArn, região, API ID, método e recurso. Recrie grant com SID único e restrito. Garanta que a integração aponta à função/alias correto.
- **`500 Internal Server Error` após a Lambda executar:** veja CloudWatch Logs da função e execution logs do API Gateway com acesso restrito. Resposta proxy malformada, exceção ou falha DynamoDB podem causar 5xx. O formato precisa incluir `statusCode` e `body` string.
- **`401 Unauthorized`/`403 Forbidden`:** verifique header Bearer, expiração, User Pool associado, região e tipo de token. Sem scopes: ID token. Com scopes: access token com scopes autorizados. Confira se o método está ligado ao authorizer pretendido.
- **Alteração não aparece:** implante novamente a REST API no stage correto e confirme invoke URL/stage.
- **`Missing Authentication Token`:** pode indicar URL, stage, caminho ou verbo sem correspondência; não significa necessariamente que Cognito rejeitou token. Compare rota implantada e método HTTP.
- **`ConflictException` em `put-method`:** método já existe; inspecione configuração. Não recrie recurso/método sem avaliar impacto.
- **`ResourceConflictException` em `add-permission`:** SID duplicado. Inspecione policy e use SID exclusivo; remova grant apenas se identificado como obsoleto.
- **`SerializationException` ou erro ao serializar:** DynamoDB retorna `Decimal`; serialize explicitamente e escolha política de precisão. Não converter recursivamente sem cobrir estruturas aninhadas em produção.
- **Acesso cruzado entre usuários:** interrompa testes, corrija imediatamente. Revise cada `GetItem`, `UpdateItem`, `DeleteItem` e query para vincular `userId` à claim `sub`; não confie no `userId` enviado.
- **Postman funciona e navegador não:** examine preflight `OPTIONS`, headers CORS e origem. CORS é controle do navegador, não autenticação.

Para diagnóstico seguro, nunca publique evento completo contendo claims, Authorization ou dados pessoais. Use request ID para correlacionar logs e aplique retenção e controle de acesso adequados.

## 22. Boas práticas

Prefira proxy para o contrato CRUD simples deste capítulo; mantenha uma única fonte de verdade para regras de autorização (Lambda). Restrinja permissões de invocação e role de execução. Use nomes de ambientes distintos (`dev`, `test`, `prod`) e stages deliberados. Versione templates e configuração de API como infraestrutura declarativa quando o processo do projeto permitir. Valide entradas no servidor, limite payload/paginação, utilize respostas de erro estáveis e monitore latência, erros e throttling.

Não use scans globais para atender usuário autenticado. Não revele se um ID existe para outro usuário se isso facilitar enumeração. Defina política para números Decimal, datas, atualização concorrente e remoção lógica/física. Não habilite data tracing ou logging de corpos sensíveis como padrão de produção.

## 23. Operação e implantação

Uma REST API exige deployment associado a stage para publicar alterações. A deployment representa snapshot da configuração. Ao alterar métodos, integrações ou templates, implante novamente; o estágio é o endpoint nomeado, não o código fonte da Lambda. Uma atualização do código Lambda pode ser publicada sem recriar método REST, mas versões/aliases devem estar alinhados com a URI configurada.

Em produção, planeje rollback por deployment conhecido, monitore logs e métricas API Gateway/Lambda, configure alarmes para 5xx e throttling, e controle alterações via pipeline/IaC revisado. Habilite logging apenas com política de dados e mascaramento apropriados. Rotacione credenciais conforme gestão de identidade AWS; clientes finais não recebem credenciais IAM para invocar uma API autenticada por Cognito.

## 24. Checklist de saída

- [x] API é REST API, em `us-east-1`, e stage/URL correspondem ao ambiente.
- [x] Recursos `/records` e `/records/{id}` e métodos necessários existem.
- [x] Métodos de dados usam o Cognito User Pool authorizer correto.
- [x] ID token é usado sem scopes; access token com scopes OAuth configurados.
- [x] Integração Lambda proxy tem URI correta, `AWS_PROXY` e integration HTTP method `POST`.
- [x] Policy Lambda limita invocação a API/stage/métodos necessários.
- [x] A Lambda obtém `userId` exclusivamente da claim `sub` validada e aplica ownership em todo CRUD.
- [x] Serialização de `Decimal`, códigos HTTP, CORS e erros foram testados.
- [x] Mudanças foram implantadas no stage e testadas com Postman.
- [x] Tokens, IDs e URLs reais não foram incluídos em documentos públicos ou repositórios.

## 25. Referências oficiais

[1] AWS, *Control access to REST APIs using Amazon Cognito user pools as an authorizer*:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

AWS, *Lambda proxy integrations in API Gateway* — evento, formato de resposta, comportamento de proxy:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

AWS, *Lambda integrations for REST APIs in API Gateway* — integração custom/não proxy:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-integrations.html
<br>

AWS, *Invoking a Lambda function using an Amazon API Gateway endpoint* — URI, permissões e integração:
<br>https://docs.aws.amazon.com/lambda/latest/dg/services-apigateway.html
<br>

AWS CLI, `lambda add-permission`:
<br>https://docs.aws.amazon.com/cli/latest/reference/lambda/add-permission.html
<br>

AWS CLI, `apigateway put-integration`:
<br>https://docs.aws.amazon.com/cli/latest/reference/apigateway/put-integration.html
<br>

AWS, *Create a deployment for a REST API in API Gateway*:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-deployments.html
<br>

AWS, *Call the API using a REST API client* — exemplo de Postman:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/api-as-s3-proxy-test-using-postman.html
<br>

Postman, *Integrate Postman with AWS API Gateway*:
<br>https://learning.postman.com/v11/docs/integrations/available-integrations/aws-api-gateway
<br>

AWS Lambda, *Supported runtimes*:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

## 26. Conclusão

Para o CRUD `records`, a integração Lambda proxy com rotas explícitas simplifica o contrato entre REST API Gateway e `RecordsApiFunction`: o gateway valida o token Cognito e encaminha o contexto; a Lambda transforma `sub` em `userId`, impõe ownership, acessa `Records` e devolve resposta proxy serializável. A integração só está pronta quando permissões, authorizer, deployment do stage e testes negativos de isolamento estão verificados. Integração não proxy permanece uma alternativa válida quando o mapeamento explícito no gateway for requisito, desde que seus templates e respostas sejam mantidos e testados.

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
