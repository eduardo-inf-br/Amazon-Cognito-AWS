# 05 — AWS Lambda: fundamentos e arquitetura

## 1. Título

**AWS Lambda: fundamentos e arquitetura** — capítulo independente do manual implementável de API REST serverless em AWS. O exemplo usa a função `RecordsApiFunction`, em Python, como integração proxy de uma API Gateway REST protegida por um Amazon Cognito User Pool. A função acessa a tabela DynamoDB `Records`, com `userId` (partition key) e `itemId` (sort key); `status-index` é um GSI opcional.

Os valores entre `<...>` são placeholders conspícuos: substitua-os pelos valores da sua conta e ambiente; não são credenciais nem valores literais. Região de referência: `us-east-1`.

## 2. Objetivos

Ao concluir, você poderá explicar o ciclo de uma invocação Lambda, implementar e empacotar um handler Python, configurar memória, timeout e variáveis de ambiente, decidir quando usar layers, dar à função permissões IAM mínimas e processar o evento proxy REST com claims Cognito. Também poderá testar localmente, na console e com Postman, reconhecendo erros comuns.

## 3. Pré-requisitos

Você precisa de uma conta AWS e autorização para criar/atualizar funções Lambda, roles e políticas IAM, tabela DynamoDB e API Gateway REST; AWS CLI v2 configurada com perfil autorizado; Python compatível com o runtime selecionado; `zip`; e Postman. O User Pool Cognito, a REST API, as rotas `/records` e `/records/{id}` e a tabela `Records` são convenções deste manual. A integração pressuposta é Lambda proxy para API Gateway REST.

Confira a identidade e a região do perfil. Não cole segredos em histórico de shell, arquivos versionados ou exemplos.

```bash
aws sts get-caller-identity
aws configure get region
aws lambda list-runtime-versions --region us-east-1
```

O primeiro comando deve mostrar o principal AWS esperado; o segundo pode não retornar nada se a região estiver definida por outro meio. O terceiro consulta as versões de runtime disponibilizadas ao serviço. Se um comando falhar com `AccessDenied`, solicite as permissões necessárias; se faltar AWS CLI, instale/atualize a CLI v2 antes de continuar. A disponibilidade de runtime pode variar por região e mudar ao longo do tempo.

## 4. Introdução

Lambda executa código sob demanda sem que você gerencie diretamente servidores. Para uma API REST, API Gateway autentica/roteia a chamada e entrega à Lambda um evento estruturado. A função valida a entrada, aplica regras de negócio, consulta ou grava DynamoDB com credenciais temporárias fornecidas pelo execution role e devolve a resposta no formato de integração proxy.

Lambda não substitui a lógica de negócio. O autorizador Cognito valida a credencial de usuário, mas a Lambda ainda deve conferir ownership: a identidade do usuário vem de `event.requestContext.authorizer.claims.sub`, nunca de `userId` recebido em path, query ou body.

## 5. Conceitos

- **Runtime:** ambiente gerenciado que inicia o processo da linguagem, entrega evento/contexto e encaminha a resposta. Exemplo deste capítulo: `python3.12`. Use esse identificador somente após verificar que o runtime ainda é suportado e disponível na região e conta no momento do deploy na [lista oficial de runtimes](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html). Não presuma que uma versão continuará disponível durante toda a vida do projeto.
- **Handler:** ponto de entrada configurado como `<arquivo>.<função>`. Para `app.py` e `lambda_handler`, configure `app.lambda_handler`. Em Python, a assinatura recebe `event` e `context`.
- **Event:** dados JSON recebidos do invocador. No proxy REST, contém método, caminho, parâmetros, cabeçalhos, corpo e `requestContext`.
- **Context:** metadados da invocação/runtime, como `aws_request_id`, nome/versão da função e tempo restante. Não confundir com `requestContext` do evento, que é contexto entregue pelo API Gateway.
- **Init/Invoke/Shutdown:** fases do ambiente de execução. Código global do módulo é executado na inicialização; handler é executado para invocações. Um ambiente pode ser reutilizado, mas não há garantia de reutilização nem de intervalo entre chamadas.
- **Cold start:** invocação que precisa preparar um ambiente, incluindo inicialização de runtime, módulos e código global. **Warm start** é expressão informal para invocação em ambiente já inicializado e reutilizado. Não dependa de estado em memória para correção, consistência ou sessão.
- **Execution role:** role assumida pelo serviço Lambda para executar chamadas AWS feitas pelo código. É diferente da policy resource-based que permite ao API Gateway invocar a função.
- **Layer:** arquivo ZIP versionado com bibliotecas/recursos adicionais, montado sob `/opt`; disponível para funções empacotadas como ZIP, não como imagem de container.

## 6. Arquitetura

```mermaid
sequenceDiagram
    autonumber
    participant C as Cliente/Postman
    participant G as API Gateway REST
    participant A as Cognito User Pool Authorizer
    participant L as RecordsApiFunction (Python)
    participant D as DynamoDB Records
    C->>G: HTTP /records ou /records/{id} + Authorization: Bearer <TOKEN>
    G->>A: Validar token do User Pool
    A-->>G: Claims autorizadas
    G->>L: Evento proxy REST + requestContext.authorizer.claims
    L->>L: Validar método/body e obter sub
    L->>D: Ação permitida usando execution role
    D-->>L: Resultado
    L-->>G: {statusCode, headers, body JSON string}
    G-->>C: Resposta HTTP
```

O autorizador desta arquitetura é **Cognito User Pools tradicional do API Gateway REST**, não o JWT authorizer de HTTP API. Sem authorization scopes no método, o authorizer REST interpreta o token enviado como ID token; com scopes OAuth configurados, interpreta como access token e confere os scopes. Para o código proxy REST, as claims estão em `event.requestContext.authorizer.claims`. O formato e campos disponíveis dependem da configuração; falhe fechado se `sub` não existir.

## 7. Componentes

1. **`RecordsApiFunction`**: função Python síncrona, pequena e sem estado de negócio local persistente.
2. **API Gateway REST**: expõe `GET/POST /records` e `GET/PUT/DELETE /records/{id}` conforme métodos implementados. A integração proxy entrega o evento à função; a saída deve aderir ao contrato proxy.
3. **Cognito User Pool**: autentica usuários e emite tokens; o authorizer valida token antes da integração.
4. **DynamoDB `Records`**: tabela com chaves string `userId` e `itemId`. A chave de partição `userId` permite consultas particionadas por proprietário; a chave de ordenação `itemId` identifica o item. `status-index` é opcional e deve ser definido de acordo com padrões de consulta reais.
5. **IAM**: execution role com logs e somente ações DynamoDB necessárias em `Records`; resource policy Lambda autoriza invocação pela API Gateway.
6. **Postman**: cliente para validar respostas HTTP, token, cabeçalhos e payloads.

## 8. Requisitos

A política de execução da role deve confiar em `lambda.amazonaws.com` para `sts:AssumeRole`. A função precisa, no mínimo, das permissões de log necessárias e das ações DynamoDB estritamente necessárias ao código. Este exemplo implementa `GetItem`, `PutItem`, `Query` e `DeleteItem`; refine permissões e restringa o ARN da tabela. Se adicionar atualização ou consulta de GSI, ajuste ações e recursos de forma explícita.

A função precisa de `TABLE_NAME=Records` e `AWS_REGION=us-east-1` pode ser especificada no SDK; em Lambda, SDK usa normalmente a região do ambiente. Não crie variável reservada `AWS_REGION` na configuração. Este código lê apenas `TABLE_NAME` e usa a região padrão. Nenhum segredo é necessário para acessar DynamoDB: o SDK usa credenciais temporárias do execution role.

## 9. Preparação

Crie um diretório de build limpo. Mantenha código, dependências e artefato ZIP distinguíveis e versionados conforme política do projeto.

```bash
mkdir -p records-lambda/build
cd records-lambda
```

O resultado é o diretório de trabalho local. Se o diretório já existir, confirme que não contém artefatos que queira preservar antes de limpar/reusar. Se o shell não encontrar `zip`, instale o utilitário apropriado ao seu sistema.

## 10. Instalação

O código deste capítulo usa `boto3`, disponível no runtime Python, mas para builds reproduzíveis recomenda-se empacotar explicitamente SDK e dependências que sua aplicação usa, em versões fixadas e testadas. Aqui não se empacota dependência externa; isso mantém o ZIP simples. Para adicionar dependências, coloque-as em `requirements.txt` e instale em `build/` com ambiente/build compatível com Lambda e arquitetura selecionada. Dependências com extensões nativas devem ser compiladas para o sistema operacional/arquitetura compatíveis com o runtime Lambda, não simplesmente copiadas de qualquer máquina.

Exemplo opcional:

```text
# requirements.txt — exemplo; fixe versões aprovadas pelo projeto
boto3==<VERSAO_APROVADA>
```

Substitua `<VERSAO_APROVADA>` por uma versão real aprovada; o placeholder não pode ser usado pelo pip. Para SDK incluso no runtime, considere o tradeoff: incluir versão própria torna dependências explícitas, mas aumenta pacote/manutenção. Consulte orientação atual de empacotamento Python da AWS antes de decidir.

## 11. Configuração

Configure a função com handler `app.lambda_handler`, runtime Python validado, memória inicial de laboratório de 256 MB e timeout inicial de laboratório de 10 segundos. São pontos de partida, não recomendações universais de produção. Aumente timeout com base em medições e margens; não use o timeout como substituto para limites de serviço ou resposta rápida. API Gateway pode impor seu próprio limite de espera síncrona, portanto a função deve responder dentro do limite aplicável à API.

**Cold/warm:** reduza importações pesadas e trabalho global desnecessário. Criar `boto3.resource` fora do handler permite reutilização do cliente/resource em ambiente reutilizado. Não guarde dados de usuário em globais. Reutilize conexões de forma segura; trate timeouts/retries de chamadas remotas. A inicialização global pode contribuir para cold start. O ambiente pode ser descartado a qualquer momento.

**Memória:** ajuste usando teste representativo de latência e consumo; recursos computacionais da Lambda variam com memória configurada. Avalie custo e duração medidos antes/depois, não escolha com base apenas em uma execução.

**Variáveis:** use strings não secretas para configuração, como `TABLE_NAME`; valide no início/invocação. Valores de env var são literais. Não use env vars para tokens, senha ou segredo permanente; prefira AWS Secrets Manager quando necessário, com IAM mínimo. Toda mudança de configuração deve ser tratada como implantação da configuração correspondente.

## 12. Parametrização

A configuração de ambiente deste exemplo:

```json
{"Variables":{"TABLE_NAME":"Records"}}
```

`TABLE_NAME` é o nome físico da tabela no ambiente-alvo. Em produção, use nomes distintos por ambiente e implantação reproduzível. Não inclua `userId` em env vars: é identidade por requisição, não configuração. Não coloque URL secreta ou credencial em arquivo de parâmetros sem mecanismo seguro.

Configurações recomendadas por ambiente: memória/timeout medidos, nome da tabela, nível de log, arquitetura de CPU e versão publicada/alias conforme o processo de release. Mantenha configuração de desenvolvimento separada da de produção.

## 13. Exemplos

Evento local reduzido para `GET /records` (o evento real de proxy inclui outros campos):

```json
{
  "resource":"/records",
  "path":"/records",
  "httpMethod":"GET",
  "headers":{},
  "queryStringParameters":null,
  "pathParameters":null,
  "body":null,
  "requestContext":{"authorizer":{"claims":{"sub":"<COGNITO_SUB_VALIDADO>"}}},
  "isBase64Encoded":false
}
```

Resposta bem-sucedida proxy:

```json
{"statusCode":200,"headers":{"Content-Type":"application/json"},"body":"[{\"itemId\":\"<ITEM_ID>\",\"title\":\"Exemplo\"}]"}
```

O `body` da resposta proxy precisa ser uma string; o runtime Lambda não converte por conta própria o objeto interno do body em resposta HTTP. `Decimal` retornado pelo DynamoDB não é serializável pelo `json.dumps` padrão. O código converte `Decimal` integral para `int` e decimal fracionário para `float`; para precisão monetária, prefira serialização decimal como string ou contrato explícito que preserve precisão em vez de `float`.

## 14. CLI completo quando pertinente

Os comandos a seguir criam role, policy, ZIP e função em laboratório. Execute a partir do diretório de projeto, com CLI autenticada e permissões IAM/Lambda. Substitua os placeholders `<ACCOUNT_ID>` e confirme que todos os recursos pertencem à região `us-east-1`. Salve os JSON abaixo em arquivos conforme indicado. Não execute comandos com placeholders sem substituí-los.

**Trust policy `trust-lambda.json`:**

```json
{
  "Version":"2012-10-17",
  "Statement":[{
    "Effect":"Allow",
    "Principal":{"Service":"lambda.amazonaws.com"},
    "Action":"sts:AssumeRole"
  }]
}
```

**Execution policy `records-execution-policy.json` — laboratório/prod inicial de menor privilégio por tabela:**

```json
{
  "Version":"2012-10-17",
  "Statement":[
    {
      "Sid":"CloudWatchLogsWrite",
      "Effect":"Allow",
      "Action":["logs:CreateLogGroup","logs:CreateLogStream","logs:PutLogEvents"],
      "Resource":"arn:aws:logs:us-east-1:<ACCOUNT_ID>:log-group:/aws/lambda/RecordsApiFunction:log-stream:*"
    },
    {
      "Sid":"RecordsTableAccess",
      "Effect":"Allow",
      "Action":["dynamodb:GetItem","dynamodb:PutItem","dynamodb:Query","dynamodb:DeleteItem"],
      "Resource":"arn:aws:dynamodb:us-east-1:<ACCOUNT_ID>:table/Records"
    }
  ]
}
```

Se a role ainda não puder criar o log group antes da função, crie o log group em implantação/infraestrutura e retire `logs:CreateLogGroup` da role; valide a adequação exata do ARN de logs na conta. A função não consulta o GSI opcional neste exemplo. Se passar a consultar `status-index`, adicione recurso ARN do índice, por exemplo `...:table/Records/index/status-index`, e valide ações/escopo.

Execute:

```bash
aws iam create-role \
  --role-name RecordsApiLambdaExecutionRole \
  --assume-role-policy-document file://trust-lambda.json

aws iam put-role-policy \
  --role-name RecordsApiLambdaExecutionRole \
  --policy-name RecordsApiLeastPrivilege \
  --policy-document file://records-execution-policy.json

aws iam get-role --role-name RecordsApiLambdaExecutionRole
```

`create-role` cria role confiável ao serviço Lambda; `put-role-policy` anexa policy inline; `get-role` confirma e fornece ARN. Uma policy inline é simples para este exemplo; em produção padronize gerenciamento por IaC e política revisada. Se `EntityAlreadyExists`, inspecione role já existente e atualize-a conscientemente, sem criar nomes aleatórios.

Depois de criar `app.py` na seção 15:

```bash
cd build
zip -j ../function.zip ../app.py
cd ..
```

`zip -j` guarda o arquivo na raiz do ZIP, requisito para que `app.lambda_handler` seja encontrado. Confira com `unzip -l function.zip`; `app.py` deve aparecer na raiz. O arquivo precisa existir antes do comando.

Crie a função; substitua `<ACCOUNT_ID>`:

```bash
aws lambda create-function \
  --function-name RecordsApiFunction \
  --runtime python3.12 \
  --handler app.lambda_handler \
  --role arn:aws:iam::<ACCOUNT_ID>:role/RecordsApiLambdaExecutionRole \
  --zip-file fileb://function.zip \
  --timeout 10 \
  --memory-size 256 \
  --environment 'Variables={TABLE_NAME=Records}' \
  --region us-east-1
```

`--runtime` seleciona o runtime; `--handler` informa módulo e função; `--role` é ARN do execution role; `--zip-file` envia o artefato; `--timeout` é segundos; `--memory-size` é MB; `--environment` configura strings de ambiente; `--region` fixa a região. Só use `python3.12` depois de confirmar suporte vigente, incluindo região. A saída deve exibir configuração e ARN. `InvalidParameterValueException` indica runtime inválido/não suportado, handler ou parâmetro incorreto; `InsufficientRolePermissions`/problema de trust exige rever trust/policies; `ResourceConflictException` normalmente significa função existente — inspecione antes de atualizar.

Após aguardar propagação inicial da role, valide:

```bash
aws lambda get-function-configuration \
  --function-name RecordsApiFunction --region us-east-1
aws lambda get-policy \
  --function-name RecordsApiFunction --region us-east-1
```

A segunda chamada inicialmente pode retornar erro sem policy: é esperado até conceder permissão de invocação ao API Gateway. Para integração, restrinja o `SourceArn` ao ID, stage, método e caminho reais da REST API. Exemplo após obter ID `<REST_API_ID>` e stage `<STAGE>`:

```bash
aws lambda add-permission \
  --function-name RecordsApiFunction \
  --statement-id ApiGatewayInvokeRecordsGet \
  --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com \
  --source-arn 'arn:aws:execute-api:us-east-1:<ACCOUNT_ID>:<REST_API_ID>/<STAGE>/GET/records' \
  --region us-east-1
```

Essa permissão resource-based permite que o API Gateway invoque Lambda; não concede DynamoDB à função. Para cada método/caminho integrado, conceda permissão específica ou padrão cuidadosamente limitado. `ResourceConflictException` de statement ID exige inspecionar policy e trocar/remover ID apenas se apropriado.

Atualização posterior do ZIP:

```bash
aws lambda update-function-code \
  --function-name RecordsApiFunction \
  --zip-file fileb://function.zip \
  --region us-east-1
```

Alteração de config (mantenha todas as variáveis necessárias):

```bash
aws lambda update-function-configuration \
  --function-name RecordsApiFunction \
  --timeout 10 \
  --memory-size 256 \
  --environment 'Variables={TABLE_NAME=Records}' \
  --region us-east-1
```

A opção `--environment` substitui o mapa de variáveis existente; inclua nele todas as variáveis desejadas. Atualizações de código/configuração podem ser assíncronas: consulte `get-function-configuration` e aguarde `LastUpdateStatus=Successful` antes do próximo teste. Erro de código deve ser corrigido e ZIP reconstruído; não aumente timeout como correção automática.

Teste direto da função (evento sintético, não autentica Cognito):

```bash
cat > event-get-records.json <<'JSON'
{
  "resource":"/records",
  "path":"/records",
  "httpMethod":"GET",
  "headers":{},
  "queryStringParameters":null,
  "pathParameters":null,
  "body":null,
  "requestContext":{"authorizer":{"claims":{"sub":"<COGNITO_SUB_VALIDADO>"}}},
  "isBase64Encoded":false
}
JSON
aws lambda invoke \
  --function-name RecordsApiFunction \
  --invocation-type RequestResponse \
  --payload fileb://event-get-records.json \
  --cli-binary-format raw-in-base64-out \
  --region us-east-1 response.json
cat response.json
```

`RequestResponse` é invocação síncrona. `response.json` contém o payload de retorno; a CLI também imprime metadados, inclusive status de execução. Evento direto não valida token nem replica todas as garantias do Gateway. Um `sub` sintético serve só para teste controlado; não o trate como identidade real. Se surgir `AccessDeniedException`, avalie execution role/recursos; se o retorno for erro de serialização, inspecione `Decimal`/formato proxy.

## 15. Código comentado quando pertinente

Salve como `app.py` na raiz do pacote. Este recorte implementa listar e criar (`GET/POST /records`), obter item (`GET /records/{id}`), excluir (`DELETE /records/{id}`). `PUT` e `status-index` ficam fora deste capítulo; responda 405 em vez de presumir comportamento. A tabela contém string `userId` e `itemId`. Todos os acessos de item incluem ambas as chaves, garantindo escopo por proprietário. Uma tentativa de ler item de outro usuário retorna 404, evitando revelar sua existência.

```python
import json
import logging
import os
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())

# Inicialização fora do handler reduz trabalho quando o ambiente for reutilizado.
# Não armazene estado de usuário aqui; o runtime pode descartar o ambiente.
TABLE_NAME = os.environ.get("TABLE_NAME", "")
_dynamodb = boto3.resource("dynamodb")
_table = _dynamodb.Table(TABLE_NAME) if TABLE_NAME else None


def _json_default(value: Any) -> Any:
    """Converte Decimal do DynamoDB em tipos JSON; decimal fracionário vira float."""
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def _response(status: int, payload: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "isBase64Encoded": False,
        "body": json.dumps(payload, default=_json_default, ensure_ascii=False),
    }


def _user_sub(event: dict[str, Any]) -> str | None:
    # Cognito User Pools authorizer tradicional em REST + proxy integration.
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("claims", {})
    )
    sub = claims.get("sub") if isinstance(claims, dict) else None
    return sub if isinstance(sub, str) and sub else None


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handler proxy REST: interpreta evento e devolve envelope HTTP."""
    request_id = getattr(context, "aws_request_id", "desconhecido")
    method = event.get("httpMethod", "")
    path = event.get("path", "")
    logger.info("request_id=%s method=%s path=%s", request_id, method, path)

    user_id = _user_sub(event)
    if not user_id:
        # API Gateway deve negar token inválido antes da integração.
        # Fail closed caso o evento esteja malformado ou invocado diretamente.
        return _response(401, {"message": "Não autenticado"})
    if _table is None:
        logger.error("TABLE_NAME não configurada; request_id=%s", request_id)
        return _response(500, {"message": "Erro interno"})

    try:
        if path == "/records" and method == "GET":
            result = _table.query(
                KeyConditionExpression=Key("userId").eq(user_id)
            )
            return _response(200, result.get("Items", []))

        if path == "/records" and method == "POST":
            raw_body = event.get("body")
            if event.get("isBase64Encoded"):
                return _response(400, {"message": "Corpo codificado não suportado"})
            try:
                body = json.loads(raw_body or "{}")
            except (json.JSONDecodeError, TypeError):
                return _response(400, {"message": "JSON inválido"})
            if not isinstance(body, dict):
                return _response(400, {"message": "O corpo deve ser um objeto JSON"})

            item_id = body.get("itemId")
            title = body.get("title")
            if not isinstance(item_id, str) or not item_id.strip():
                return _response(400, {"message": "itemId é obrigatório"})
            if not isinstance(title, str) or not title.strip():
                return _response(400, {"message": "title é obrigatório"})

            # Nunca aceitar userId do body. Sobrescrevê-lo não basta para contratos
            # ambíguos: rejeitamos explicitamente se o cliente o enviar.
            if "userId" in body:
                return _response(400, {"message": "userId não deve ser enviado"})
            item = {"userId": user_id, "itemId": item_id.strip(), "title": title.strip()}
            _table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)",
            )
            return _response(201, item)

        if path.startswith("/records/"):
            item_id = (event.get("pathParameters") or {}).get("id")
            if not isinstance(item_id, str) or not item_id:
                return _response(400, {"message": "id inválido"})

            key = {"userId": user_id, "itemId": item_id}
            if method == "GET":
                result = _table.get_item(Key=key, ConsistentRead=True)
                item = result.get("Item")
                if item is None:
                    return _response(404, {"message": "Registro não encontrado"})
                return _response(200, item)

            if method == "DELETE":
                result = _table.delete_item(
                    Key=key,
                    ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                    ReturnValues="ALL_OLD",
                )
                deleted = result.get("Attributes")
                if deleted is None:
                    return _response(404, {"message": "Registro não encontrado"})
                return _response(200, {"deleted": True, "itemId": item_id})

        return _response(405, {"message": "Método ou rota não suportados"})

    except ClientError as exc:
        # boto3 expõe erros de serviço por meio de ClientError.
        code = exc.response.get("Error", {}).get("Code")
        if code == "ConditionalCheckFailedException":
            if method == "POST":
                return _response(409, {"message": "itemId já existe"})
            if method == "DELETE":
                return _response(404, {"message": "Registro não encontrado"})
            return _response(409, {"message": "Conflito"})
        logger.exception("Erro AWS; request_id=%s", request_id)
        return _response(500, {"message": "Erro interno"})
    except Exception:
        # Log técnico interno sem retornar detalhes, claims, payload ou credenciais.
        logger.exception("Falha não tratada; request_id=%s", request_id)
        return _response(500, {"message": "Erro interno"})
```

O handler captura `ClientError` e converte falha condicional para 409 no POST ou 404 no DELETE; erros AWS inesperados são registrados sem retornar detalhes internos. Para `POST`, o cliente não envia `userId`; para `GET/DELETE`, as duas chaves vêm de `sub` validado e `id` do path. Query em partition key retorna apenas os registros daquele proprietário. Se houver paginação, este exemplo simplificado não expõe `LastEvaluatedKey`; implemente cursor/paginação antes de assumir volume ilimitado.

`context.get_remaining_time_in_millis()` pode ser usado antes de trabalho opcional para observar o tempo restante, mas não transforma chamadas remotas em seguras; defina timeouts de SDK/rede compatíveis e encerre trabalho com margem antes do timeout.

## 16. Console

Para inspeção manual: abra Lambda Console, selecione `RecordsApiFunction`, confira **Code** (handler e pacote), **Configuration > General configuration** (memória e timeout), **Configuration > Environment variables** (`TABLE_NAME`), e **Configuration > Permissions** (execution role). Em **Monitor**, abra CloudWatch Logs e examine duração, erros e `request_id`.

Para adicionar layer ZIP, publique uma versão compatível com o runtime e arquitetura escolhidos, depois associe essa versão à função. Layers são snapshots versionados; atualização de layer não altera automaticamente a versão já associada. Na produção, registre ARN exato de cada versão. O console não substitui revisão de policy, teste integrado ou implantação repetível.

## 17. Integrações

**API Gateway REST proxy:** no método, selecione autorização Cognito User Pools e integração Lambda proxy para `RecordsApiFunction`; implante/reimplante a REST API no stage após alterações. O evento inclui `httpMethod`, `path`, `pathParameters`, `body` e `requestContext`. Resposta inválida (por exemplo, `body` dict em vez de string) pode resultar em erro de integração/HTTP 502.

**Claims:** no Cognito authorizer de REST, sem scopes OAuth, API Gateway espera ID token; com scopes, espera access token e verifica scopes. Não use configuração do HTTP API JWT authorizer como se fosse a mesma. Para integração proxy REST, procure claims em `event.requestContext.authorizer.claims`. Não aceite um `sub` em body/header/query como fonte de identidade.

**DynamoDB:** `boto3.resource("dynamodb")` obtém credenciais da role sem access keys configuradas no código. Tabela e chave devem coincidir exatamente com o schema. Uma consulta por `userId` usa partition key e devolve itens do mesmo dono; ownership de item é assegurado pela chave composta em Get/Delete.

**Permissão de invocação:** API Gateway necessita de permissão na resource-based policy da Lambda. Isso não é a execution role. O console ou IaC pode criar essa permissão; verifique scope do `SourceArn`.

## 18. Segurança

1. **Autorização por dono:** leia `sub` apenas de claim validada pelo Cognito authorizer. Use-o como `userId` em todas as operações DynamoDB. Nunca confie em `userId` fornecido pela requisição. Não exponha dados de outros usuários; respostas 404 para item de outro usuário ajudam a não revelar existência.
2. **Defesa em profundidade:** API Gateway verifica autenticação; handler valida método, formato, tamanho/estrutura do body e campos permitidos. Em produção imponha limites explícitos para entrada/paginação e regras de negócio.
3. **IAM de menor privilégio:** separe execution role e Lambda resource policy; limite DynamoDB a tabela/índice necessários. Evite `dynamodb:*`, `Resource: *` e policies amplas em produção.
4. **Segredos:** não grave tokens, senhas ou chaves em código, logs, Postman compartilhado ou env vars comuns. Use Secrets Manager para segredos e política de leitura mínima. Não registre `Authorization`, claims completas, body sensível ou credenciais.
5. **Dados e serialização:** validar `Decimal` explicitamente; converter para `float` pode perder precisão. Para valores financeiros, defina contrato decimal e represente como string decimal ou inteiro em unidade mínima, conforme domínio.
6. **Dependências:** fixe e atualize bibliotecas; verifique vulnerabilidades e compatibilidade do pacote. Construa extensões nativas para plataforma/arquitetura corretas.
7. **Logs:** use request ID e logs estruturados sem dados pessoais desnecessários; restrinja acesso e retenção de CloudWatch Logs.
8. **Produção:** habilite governança de deploy, revisão de permissões, criptografia adequada, monitoramento/alarme e plano de rollback. Não exponha endpoint sem authorizer por conveniência.

## 19. Testes

**Teste unitário:** cubra método/rota, claim `sub` ausente, GET sem resultados, POST válido, JSON inválido, `userId` enviado pelo cliente, item não encontrado, `Decimal` integral/fracionário e exceção AWS. Injete/marque mocks de DynamoDB; o teste deve confirmar que a chave consultada usa o `sub` e não o `userId` de entrada.

**Teste direto Lambda:** use o evento sintético e `aws lambda invoke` da seção 14. Confirma handler e permissão do execution role, mas não confirma Cognito nem API Gateway.

**Teste Postman integrado:**

- Crie variáveis locais/secrets para `baseUrl` (`https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>`) e token; placeholders não são URLs operacionais.
- Na requisição, configure **Authorization > Bearer Token** e informe o token de teste; Postman compõe `Authorization: Bearer <TOKEN>`. Evite salvar token real em coleção compartilhada.
- `GET {{baseUrl}}/records` deve retornar 200 e apenas dados do usuário autenticado.
- `POST {{baseUrl}}/records` com `Content-Type: application/json` e body `{"itemId":"<ITEM_ID_UNICO>","title":"Registro de teste"}` deve retornar 201. Não envie `userId`.
- `GET {{baseUrl}}/records/<ITEM_ID>` deve retornar 200 para o dono e 404 quando outro usuário autenticado tentar o mesmo identificador.
- `DELETE {{baseUrl}}/records/<ITEM_ID>` deve retornar 200 para o dono e 404 depois de excluído.
- Sem token, token inválido, emissor/audience incorretos devem ser negados pelo authorizer (normalmente 401/403 conforme cenário/configuração); rota/integração não alcançada não deve ser confundida com erro do handler.

O Postman oferece Bearer Token na aba Authorization. Para Cognito REST authorizer, use o tipo de token compatível com a configuração do método: ID token sem scopes; access token quando há scopes. Não cole token de produção em capturas, logs ou exemplos.

## 20. Validação

Confira configurações efetivas e permissões:

```bash
aws lambda get-function-configuration \
  --function-name RecordsApiFunction --region us-east-1 \
  --query '{Runtime:Runtime,Handler:Handler,Timeout:Timeout,MemorySize:MemorySize,Role:Role,Environment:Environment.Variables}'
aws iam get-role-policy \
  --role-name RecordsApiLambdaExecutionRole \
  --policy-name RecordsApiLeastPrivilege
aws lambda get-policy --function-name RecordsApiFunction --region us-east-1
```

Validação mínima: runtime existe e está suportado; handler é `app.lambda_handler`; variáveis esperadas estão presentes; role tem trust Lambda; policy tem ações exatas para `Records`; policy da função permite API Gateway apenas no escopo desejado; logs não contêm token; teste Postman confirma isolamento de proprietário. Após qualquer mudança em recursos/métodos/autorização da REST API, implante novamente no stage e teste a URL do stage correto.

Para `status-index`, confirme nome/schema/ARN do índice e só então inclua consulta e permissão. Não declare índice apenas na policy sem uso, nem dependa dele para consulta global sem padrão de acesso definido.

## 21. Troubleshooting

- **`Runtime.InvalidEntrypoint` ou handler não encontrado:** verifique que `app.py` está na raiz do ZIP e a configuração é `app.lambda_handler`; execute `unzip -l function.zip`. Recrie o ZIP da raiz correta.
- **`Unable to import module 'app'`:** arquivo não empacotado, nome divergente ou dependência ausente. Verifique arquivo e `pip install -t build ...`; para nativas, reconstrua em ambiente compatível.
- **`Runtime.InvalidRuntime` / runtime indisponível:** consulte a lista oficial e disponibilidade em `us-east-1`; selecione identificador ainda suportado e teste dependências antes da migração.
- **`AccessDeniedException` DynamoDB:** confirme Role ARN efetiva, trust, policy anexada, região, nome da tabela, ARN de tabela/índice e ações. Aguarde propagação IAM após atualização.
- **API Gateway 500/502:** examine logs da Lambda e execução de integração; valide `statusCode` numérico, `headers` objeto e `body` serializado como string. A resposta do handler deve respeitar envelope proxy.
- **API retorna 401/403:** confira User Pool/region do authorizer, token correto, issuer/audience, expiração, scopes e se alteração foi deployed ao stage. ID token sem scopes; access token com scopes no authorizer REST.
- **`KeyError`/`sub` ausente:** authorizer pode não estar habilitado na rota, evento de teste não espelha proxy ou claims têm formato inesperado. Inspecione evento sem registrar segredo e falhe fechado.
- **Timeout:** compare `Duration` com `Timeout`; encontre chamada DynamoDB/rede lenta, paginação ou inicialização. Configure timeout de cliente e paginação; teste volume realista. Ajuste timeout apenas com margem compatível com Gateway.
- **POST retorna 500 para chave existente:** capture `botocore.exceptions.ClientError` e trate `ConditionalCheckFailedException` como 409. Não trate todo erro DynamoDB como conflito.
- **`Decimal` não serializável:** garanta `json.dumps(..., default=_json_default)` em todas as respostas com itens DynamoDB. Avalie perda de precisão ao converter frações em `float`.
- **Mudança de ambiente apagou configuração anterior:** `update-function-configuration --environment` substitui o mapa; reenvie todas as variáveis necessárias.
- **Postman funciona sem token mas não com:** verifique se Authorization está herdada/substituída pela coleção e se o valor é somente token, sem prefixar `Bearer` manualmente no campo Bearer Token.

## 22. Boas práticas

- Mantenha handler curto: validar protocolo, delegar regras a funções testáveis e converter saída para contrato HTTP estável.
- Inicialize clientes SDK reutilizáveis fora do handler; trate ambientes como efêmeros e concorrência como possibilidade em novas instâncias.
- Defina timeout e memória com benchmark e tráfego representativo; observe latência p50/p95/p99, duração, erros e custo.
- Configure timeouts explícitos em dependências remotas e deixe margem para serialização/resposta. Não capture exceções silenciosamente.
- Valide entrada por allowlist; limite tamanho, campos e paginação. Torne operações repetíveis/idempotentes quando o contrato exigir.
- Separe ambientes; use IaC para função, role, policy, tabela, integração e permissões. Versione releases e use alias/estratégia de deploy apropriada ao risco.
- Escolha ZIP simples enquanto pacote for pequeno e administrável. Layers são adequadas a dependências comuns ou desacopladas, mas criam versionamento/compatibilidade adicionais e não são automaticamente mais rápidas. Não use layer para ocultar dependência sem processo de atualização.
- Considere empacotar SDK explicitamente para previsibilidade de dependências e atualize-o sob testes. Evite depender inadvertidamente de versão incluída no runtime.
- Prefira respostas e logs que não revelem detalhes internos; correlacione com request ID.

## 23. Operação

Monitore métricas Lambda como invocações, erros, throttles, duração e concorrência; examine `Max Memory Used` nos relatórios de execução e logs CloudWatch. Correlacione falhas com API Gateway, DynamoDB e alterações de configuração. Defina alarmes para limites operacionais do serviço e SLO da API; thresholds devem vir do tráfego esperado, não deste capítulo.

Planeje atualização de runtime e dependências antes da depreciação. Teste em stage não produtivo e confirme runtime suportado. Revisite IAM após mudanças de código: remova ações não utilizadas e amplie apenas com justificativa. Em deploy de ZIP, guarde artefato imutável e metadados de build; não altere pacote manualmente em produção.

Em laboratório, é aceitável chamada manual e log simples com dados sintéticos. Em produção, use infraestrutura como código, revisão de segurança, monitoramento/alarmes, controle de mudanças, testes de carga razoáveis, gestão de segredos e plano de rollback.

## 24. Checklist

- [x] Runtime escolhido foi confirmado como suportado/disponível em `us-east-1` no momento do deploy.
- [x] Handler `app.lambda_handler`; `app.py` na raiz do ZIP.
- [x] `RecordsApiFunction` usa timeout/memória medidos e `TABLE_NAME` correto.
- [x] Execution role confia apenas no serviço Lambda e possui permissões mínimas para logs/DynamoDB.
- [x] Lambda resource policy permite apenas invocações da API Gateway REST pretendida.
- [x] Token Cognito é validado por User Pool authorizer REST; scopes configurados correspondem ao uso de ID/access token.
- [x] `userId` é derivado exclusivamente de claim `sub`; nenhuma operação de item ignora ownership.
- [x] `Decimal` é convertido segundo contrato numérico; precisão fracionária foi considerada.
- [x] Resposta proxy usa `body` string e `Content-Type` adequado.
- [x] Testes cobrem autenticação, isolamento entre usuários, erros e Postman no stage implantado.
- [x] Logs não expõem token/segredos/dados pessoais desnecessários.
- [x] Ambiente de laboratório não é confundido com configuração aprovada de produção.

## 25. Referências oficiais

Links oficiais consultados; confirme detalhes e compatibilidade no momento da implementação.

- [AWS Lambda — Handler Python]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/python-handler.html)
<br>

- [AWS Lambda — objeto Context Python]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/python-context.html)
<br>

- [AWS Lambda — ciclo do ambiente de execução]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtime-environment.html)
<br>

- [AWS Lambda — runtimes suportados e política]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)
<br>

- [AWS Lambda — configuração de timeout]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/configuration-timeout.html)
<br>

- [AWS Lambda — configuração de memória]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/configuration-memory.html)
<br>

- [AWS Lambda — variáveis de ambiente]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/configuration-envvars.html)
<br>

- [AWS Lambda — dependências e layers]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/chapter-layers.html)
<br>

- [AWS Lambda — empacotamento Python ZIP]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/python-package.html)
<br>

- [AWS Lambda — execution role e permissões]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/lambda-intro-execution-role.html)
<br>

- [AWS Lambda — API Gateway e permissão de invocação]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/services-apigateway.html)
<br>

- [API Gateway REST — integração proxy Lambda]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html)
<br>

- [API Gateway REST — integrar Cognito User Pool]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-enable-cognito-user-pool.html)
<br>

- [Amazon Cognito — conceitos de tokens de User Pool]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens.html)
<br>

- [Postman — tipos de autorização, incluindo Bearer Token]
<br>(https://learning.postman.com/docs/sending-requests/authorization/authorization-types/)
<br>

## 26. Conclusão

A função Lambda é o backend de execução da API, não a fonte de identidade do usuário nem um local para armazenar estado durável. O contrato proxy REST conecta Gateway e handler; o Cognito authorizer valida o token; a Lambda obtém `sub` das claims validadas e aplica ownership em todas as operações sobre `Records`. Com runtime verificado, handler previsível, configuração mensurada, dependências controladas e IAM de menor privilégio, o exemplo pode evoluir do laboratório para produção por meio de testes, IaC, monitoramento e revisão de segurança — não apenas pelo aumento de memória ou timeout.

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
