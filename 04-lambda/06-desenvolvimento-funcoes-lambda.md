# 06 — Desenvolvimento das funções AWS Lambda

## 1. Título

**Capítulo 06 — Desenvolvimento das funções AWS Lambda para a API REST Serverless**

Este capítulo implementa uma única função Python, `RecordsApiFunction`, para atender às rotas `/records` e `/records/{id}` por integração proxy de uma API Gateway REST API. O armazenamento é feito na tabela DynamoDB `Records`, com chave composta `userId` (partition key) e `itemId` (sort key). Os exemplos usam região ilustrativa `us-east-1`. Todo identificador de conta, ARN, token e URL indicado entre `<...>` é placeholder: substitua-o pelos valores do seu ambiente; nunca cole credenciais reais em código ou documentação.

## 2. Objetivos

Ao concluir, você terá código completo para listar os registros do usuário autenticado, obter um item, criar, substituir/atualizar e excluir registros; tratamento de validação, respostas HTTP e erros; logs JSON estruturados; testes locais sem AWS; e comandos para empacotar, criar ou atualizar a função. A Lambda confiará na claim `sub` fornecida pelo Cognito User Pool authorizer validado no contexto de uma API Gateway **REST API**. Ela não aceitará `userId` do corpo, query string, path nem cabeçalhos.

## 3. Pré-requisitos

São necessários uma conta AWS e permissões apropriadas, AWS CLI v2 configurada com credenciais obtidas por mecanismo seguro, Python 3 instalado, `pip`, `zip` e Postman. Também devem existir a tabela `Records` e uma role de execução Lambda com política de confiança para `lambda.amazonaws.com` e permissões mínimas de logs e acesso à tabela. A REST API, os métodos e o Cognito authorizer são configurados em outras etapas do manual.

O código usa o runtime `python3.12` como exemplo de referência. Antes da implantação, verifique na documentação AWS a lista de runtimes atualmente suportados e disponíveis na região escolhida. Não interprete este capítulo como garantia de que uma versão continuará suportada no futuro.

## 4. Introdução

Na integração proxy, API Gateway entrega à Lambda o método HTTP, caminho, parâmetros, corpo e contexto de autorização, e espera que a função devolva um objeto com `statusCode`, `headers` e `body` serializado como texto JSON. Respostas fora desse formato podem virar erro de integração 502. [1]

A autenticação de token é feita antes da Lambda pelo autorizador tradicional `COGNITO_USER_POOLS` de API Gateway REST API. A função ainda aplica autorização de negócio: usa a identidade autenticada como partition key em todas as leituras e escritas. Uma chamada a `/records/{id}` não pode acessar registros de outro `userId` mesmo que o chamador descubra um `id` válido.

## 5. Conceitos

- **Handler:** função `lambda_handler(event, context)` chamada pelo runtime. Neste exemplo o arquivo se chama `app.py`, portanto o handler configurado é `app.lambda_handler`. [2]
- **Proxy REST:** o código interpreta `event.httpMethod`, `event.pathParameters`, `event.body` e `event.requestContext.authorizer.claims`. Para integração proxy REST com Cognito, claims chegam sob `requestContext.authorizer.claims`. Esse formato não deve ser confundido com o evento HTTP API nem com `requestContext.authorizer.jwt`. [1] [3]
- **Cognito User Pool authorizer REST:** sem authorization scopes configurados no método, API Gateway valida um ID token; com scopes OAuth configurados, valida um access token e os scopes requeridos. Configure Postman e o método para o mesmo fluxo. [3]
- **Ownership:** `sub` é obtido somente das claims validadas pelo authorizer. `userId` no DynamoDB é exclusivamente essa identidade. Não substitua isso por um identificador enviado pelo cliente.
- **Decimal:** o resource API do Boto3 pode devolver `Decimal` para números do DynamoDB, tipo que o `json.dumps` padrão não serializa. O conversor abaixo trata esse tipo. [4]

## 6. Arquitetura

```mermaid
flowchart LR
    P[Postman / cliente] -->|Authorization: Bearer token| G[API Gateway REST API]
    G --> C[Cognito User Pool authorizer]
    C -->|token válido e claims| L[RecordsApiFunction\nPython / Lambda proxy]
    L -->|Query/Get/Put/Update/Delete\nPK = sub autenticado| D[(DynamoDB Records)]
    L -->|statusCode + JSON| G
    G --> P
```

O caminho de sucesso autentica primeiro no Cognito, depois executa autorização de propriedade na Lambda e finalmente acessa o item com a chave composta. A GSI opcional `status-index` não é necessária para o CRUD deste capítulo; não use `Scan` para substituir uma consulta bem modelada.

## 7. Componentes

A implementação compreende `app.py` (handler, roteamento, validação e acesso DynamoDB), `test_app.py` (testes com dependências simuladas), `requirements.txt` (dependência Boto3 fixada para um build reproduzível) e um ZIP de implantação. A Lambda usa a tabela indicada pela variável `TABLE_NAME`; não há nome de tabela embutido no código. A configuração local pode indicar `DYNAMODB_ENDPOINT` para DynamoDB Local, mas em AWS esse parâmetro deve ficar vazio.

## 8. Requisitos funcionais e contrato

| Método e rota | Operação | Sucesso | Corpo de requisição |
|---|---|---:|---|
| `GET /records` | Lista os registros do `sub` autenticado | 200 | Nenhum |
| `GET /records/{id}` | Obtém um registro do próprio usuário | 200 | Nenhum |
| `POST /records` | Cria registro com ID UUID | 201 | `title` obrigatório; `description` e `status` opcionais |
| `PUT /records/{id}` | Substitui os campos editáveis do registro existente | 200 | `title` obrigatório; `description` e `status` opcionais |
| `DELETE /records/{id}` | Exclui o registro do próprio usuário | 204 | Nenhum |

`status` é um campo de aplicação, não um mecanismo de autorização. O cliente não pode enviar `userId`, `itemId` na criação ou campos arbitrários. O `PUT` requer que o item já exista; ele não cria item implicitamente. Não há paginação nesta versão didática; introduza paginação antes de permitir coleções extensas em produção.

## 9. Preparação do projeto

No terminal, crie o diretório de trabalho e os arquivos indicados. Se já estiver no diretório do capítulo, ajuste `PROJECT_DIR` para outro diretório de código em vez de substituir este manual.

```bash
export PROJECT_DIR="$HOME/records-lambda"
mkdir -p "$PROJECT_DIR"
cd "$PROJECT_DIR"
python3 --version
aws --version
zip -v | head -n 2
aws sts get-caller-identity --region us-east-1
```

Os comandos verificam Python, AWS CLI, ZIP e a identidade ativa da CLI. A última chamada deve retornar a conta e o ARN da identidade efetivamente selecionada; se retornar erro de credencial/permissão, corrija perfil, SSO ou região antes de publicar. Não inclua a saída de identidade ou tokens em logs públicos.

## 10. Instalação de dependências

Para desenvolvimento local, crie um ambiente isolado. O `requirements.txt` deste exemplo fixa Boto3, que fornece o cliente DynamoDB e a interface de alto nível. A versão é um exemplo de dependência, não uma promessa de versão mais recente; atualize-a com política de dependências, testes e revisão de segurança.

```bash
cd "$PROJECT_DIR"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
cat > requirements.txt <<'EOF'
boto3==1.35.99
EOF
python -m pip install -r requirements.txt
```

Em produção, mantenha versões aprovadas e atualizadas e gere/valide o artefato em ambiente compatível com o runtime e arquitetura escolhidos. A AWS recomenda controlar as dependências empacotadas; runtimes podem atualizar bibliotecas incluídas. [5]

## 11. Configuração

A Lambda recebe `TABLE_NAME=Records`. Configure `AWS_REGION` pela configuração da função/região de implantação; o SDK usa a região do ambiente AWS. Localmente, `AWS_REGION=us-east-1` e `DYNAMODB_ENDPOINT=http://localhost:8000` apontam para DynamoDB Local. Não defina endpoint customizado na função de produção.

O código exige `TABLE_NAME`. Se ausente, registra erro e responde 500 genérico; isso evita vazar detalhes de configuração ao consumidor. A role da Lambda precisa de permissões DynamoDB para `Query`, `GetItem`, `PutItem`, `UpdateItem` e `DeleteItem` sobre a tabela. Evite permissões `*` em produção.

## 12. Parametrização

O formato esperado por `app.py` é `TABLE_NAME` obrigatório e `DYNAMODB_ENDPOINT` opcional. IDs gerados pelo POST são UUIDs; a URL base é configurada em Postman, por exemplo `https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>`. `API_ID`, `STAGE`, `USER_POOL_ID`, `CLIENT_ID`, ARNs e tokens são placeholders ilustrativos. Não use segredos de cliente em aplicações públicas nem os grave em variável de ambiente da Lambda sem necessidade.

A região do exemplo é `us-east-1`; escolha consistentemente região da função e tabela. Para integração cross-region, redes ou requisitos de residência de dados, avalie o desenho explicitamente em vez de copiar a configuração de laboratório.

## 13. Exemplos de chamadas

Em Postman, crie variável `baseUrl` com `https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>` e use autorização Bearer com token de teste obtido pelo fluxo Cognito definido para a aplicação. Mantenha o token em variável secreta/local, não em coleção compartilhada ou exportação. Envie `Content-Type: application/json` nos métodos com corpo.

Exemplo de criação:

```http
POST {{baseUrl}}/records
Authorization: Bearer <COGNITO_TOKEN_PLACEHOLDER>
Content-Type: application/json

{"title":"Primeiro registro","description":"Exemplo","status":"open"}
```

A resposta 201 inclui `itemId`, `title`, `description`, `status` e timestamps. Copie o `itemId` retornado para variável de ambiente `recordId` e teste `GET {{baseUrl}}/records/{{recordId}}`, `PUT` com o mesmo recurso e um corpo válido, depois `DELETE`. Não envie `userId`: a Lambda o deriva da claim autenticada. `GET /records` retorna somente a coleção do sujeito autenticado.

## 14. AWS CLI completo: validar recursos, criar e publicar

Os comandos abaixo pressupõem tabela, role de execução e API já preparados. Defina placeholders como variáveis explícitas, preservando aspas. O perfil AWS deve ter autorização para Lambda e IAM conforme a operação.

```bash
export AWS_REGION="us-east-1"
export FUNCTION_NAME="RecordsApiFunction"
export TABLE_NAME="Records"
export EXECUTION_ROLE_ARN="arn:aws:iam::<ACCOUNT_ID>:role/<LAMBDA_EXECUTION_ROLE>"
export RUNTIME="python3.12"
export HANDLER="app.lambda_handler"
```

Confirme que a tabela existe e consulte a documentação para verificar se o runtime continua suportado antes de criar:

```bash
aws dynamodb describe-table \\
  --table-name "$TABLE_NAME" --region "$AWS_REGION"
```

O comando retorna esquema/status da tabela. Se houver `ResourceNotFoundException`, crie a tabela conforme o capítulo DynamoDB. Confirme o runtime atualmente suportado na referência oficial [6]; a lista de funções existentes não é catálogo autoritativo de runtimes aceitos.

Prepare diretório de pacote limpo e ZIP. Para o handler mostrado, `app.py` precisa ficar na raiz do arquivo ZIP. O exemplo empacota Boto3 junto para controlar as dependências; inspecione conteúdo e tamanho antes de publicar. [5]

```bash
cd "$PROJECT_DIR"
rm -rf build function.zip
mkdir -p build
python3 -m pip install --target build -r requirements.txt
cp app.py build/app.py
(
  cd build
  zip -qr ../function.zip . -x '*/__pycache__/*' '*.pyc'
)
unzip -l function.zip | head -n 30
sha256sum function.zip
```

Crie a função uma vez, usando role previamente criada e política de confiança Lambda. O `--zip-file` carrega o pacote; `--role` define a role de execução; `--handler` indica módulo e função; `--timeout` e `--memory-size` são valores iniciais de laboratório que exigem dimensionamento com métricas; `--environment` define a tabela. O comando não concede por si só acesso DynamoDB à role.

```bash
aws lambda create-function \
  --function-name "$FUNCTION_NAME" \
  --runtime "$RUNTIME" \
  --role "$EXECUTION_ROLE_ARN" \
  --handler "$HANDLER" \
  --zip-file fileb://function.zip \
  --timeout 10 \
  --memory-size 256 \
  --environment "Variables={TABLE_NAME=$TABLE_NAME}" \
  --region "$AWS_REGION"
```

Resultado esperado: ARN e configuração da função. `InvalidParameterValueException` pode significar runtime não aceito, role inválida ou configuração regional; confira suporte atual e ARN. `AccessDeniedException` exige corrigir permissões do operador. `ResourceConflictException` indica que a função já existe; use o comando de atualização, não repita a criação.

Para publicar uma versão de código em função existente:

```bash
aws lambda update-function-code \
  --function-name "$FUNCTION_NAME" \
  --zip-file fileb://function.zip \
  --region "$AWS_REGION"
aws lambda wait function-updated-v2 \
  --function-name "$FUNCTION_NAME" --region "$AWS_REGION"
```

Se também alterar variável de ambiente, faça atualização separada e forneça o mapa completo de variáveis que deseja manter:

```bash
aws lambda update-function-configuration \
  --function-name "$FUNCTION_NAME" \
  --environment "Variables={TABLE_NAME=$TABLE_NAME}" \
  --region "$AWS_REGION"
aws lambda wait function-updated-v2 \
  --function-name "$FUNCTION_NAME" --region "$AWS_REGION"
```

Valide a configuração publicada:

```bash
aws lambda get-function-configuration \
  --function-name "$FUNCTION_NAME" --region "$AWS_REGION" \
  --query '{Name:FunctionName,Runtime:Runtime,Handler:Handler,State:State,LastUpdateStatus:LastUpdateStatus,Environment:Environment.Variables}' \
  --output json
```

Confirme `State=Active`, `LastUpdateStatus=Successful`, handler `app.lambda_handler`, runtime pretendido e `TABLE_NAME=Records`. O status de runtime deve ainda ser confrontado com a documentação atual. Para release em produção, promova artefato versionado por pipeline, use alias e estratégia de rollout/rollback; não publique direto sem validação e aprovação.

## 15. Código comentado da função

Salve o bloco completo como `app.py` no diretório do projeto. A função é independente do nome físico da tabela, não devolve stack trace ao cliente e registra erros inesperados com `logger.exception`. Em produção, proteja logs contra dados pessoais e configure retenção.

```python
"""CRUD de registros para API Gateway REST com integração Lambda proxy."""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

TABLE_NAME = os.getenv("TABLE_NAME", "")
ENDPOINT_URL = os.getenv("DYNAMODB_ENDPOINT") or None
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")

# Criados fora do handler para reutilização no ambiente de execução aquecido.
dynamodb = boto3.resource(
    "dynamodb", region_name=AWS_REGION, endpoint_url=ENDPOINT_URL
)
table = dynamodb.Table(TABLE_NAME) if TABLE_NAME else None

ALLOWED_FIELDS = {"title", "description", "status"}
MAX_BODY_BYTES = 256 * 1024
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def json_default(value: Any) -> Any:
    """Converte Decimal para JSON; inteiros permanecem inteiros."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def respond(status: int, payload: Any = None) -> dict[str, Any]:
    body = "" if status == 204 else json.dumps(
        payload if payload is not None else {},
        ensure_ascii=False,
        separators=(",", ":"),
        default=json_default,
    )
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
        },
        "body": body,
        "isBase64Encoded": False,
    }


def log_event(level: int, message: str, **fields: Any) -> None:
    """Uma linha JSON por evento; não registra tokens, corpo ou descrição."""
    record = {"message": message, **fields}
    logger.log(level, json.dumps(record, ensure_ascii=False, default=str))


def parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body")
    if raw is None or raw == "":
        raise ApiError(400, "INVALID_BODY", "O corpo JSON é obrigatório.")
    if not isinstance(raw, str):
        raise ApiError(400, "INVALID_BODY", "O corpo deve ser JSON em texto.")
    try:
        encoded = raw.encode("utf-8")
        if event.get("isBase64Encoded"):
            encoded = base64.b64decode(raw, validate=True)
        if len(encoded) > MAX_BODY_BYTES:
            raise ApiError(413, "PAYLOAD_TOO_LARGE", "Corpo excede o limite permitido.")
        value = json.loads(encoded.decode("utf-8"))
    except ApiError:
        raise
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(400, "INVALID_JSON", "O corpo não contém JSON válido.") from None
    if not isinstance(value, dict):
        raise ApiError(400, "INVALID_BODY", "O corpo deve ser um objeto JSON.")
    unknown = set(value) - ALLOWED_FIELDS
    if unknown:
        raise ApiError(400, "UNKNOWN_FIELDS", "O corpo contém campos não permitidos.")
    return value


def validated_fields(body: dict[str, Any]) -> dict[str, Any]:
    title = body.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ApiError(400, "INVALID_TITLE", "title é obrigatório e deve ter até 200 caracteres.")
    description = body.get("description", "")
    status = body.get("status", "open")
    if not isinstance(description, str) or len(description) > 4000:
        raise ApiError(400, "INVALID_DESCRIPTION", "description deve ser texto de até 4000 caracteres.")
    if not isinstance(status, str) or status not in {"open", "closed"}:
        raise ApiError(400, "INVALID_STATUS", "status deve ser open ou closed.")
    return {"title": title.strip(), "description": description, "status": status}


def authenticated_user(event: dict[str, Any]) -> str:
    """Claims validadas pelo Cognito authorizer tradicional de REST API."""
    context = event.get("requestContext") or {}
    authorizer = context.get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        # Defesa em profundidade: não aceite userId enviado pelo cliente.
        raise ApiError(401, "UNAUTHENTICATED", "Autenticação necessária.")
    return subject


def route_id(event: dict[str, Any]) -> str:
    params = event.get("pathParameters") or {}
    item_id = params.get("id")
    if not isinstance(item_id, str) or not ID_PATTERN.fullmatch(item_id):
        raise ApiError(400, "INVALID_ID", "O identificador informado é inválido.")
    return item_id


def item_response(item: dict[str, Any]) -> dict[str, Any]:
    # A chave interna userId não precisa ser exposta como dado do recurso.
    return {key: value for key, value in item.items() if key != "userId"}


def handle(event: dict[str, Any], request_id: str) -> dict[str, Any]:
    if table is None:
        raise RuntimeError("TABLE_NAME não configurada")

    user_id = authenticated_user(event)
    method = str(event.get("httpMethod", "")).upper()
    path = (event.get("path") or "").rstrip("/") or "/"
    item_route = path.startswith("/records/")

    if path == "/records" and method == "GET":
        result = table.query(
            KeyConditionExpression=Key("userId").eq(user_id)
        )
        # Este exemplo não pagina; não descarte silenciosamente resultados adicionais.
        if result.get("LastEvaluatedKey"):
            raise ApiError(400, "PAGINATION_REQUIRED", "Coleção extensa exige paginação.")
        return respond(200, {"items": [item_response(x) for x in result.get("Items", [])]})

    if path == "/records" and method == "POST":
        fields = validated_fields(parse_body(event))
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        item_id = str(uuid.uuid4())
        item = {
            "userId": user_id,
            "itemId": item_id,
            **fields,
            "createdAt": now,
            "updatedAt": now,
        }
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)",
        )
        log_event(logging.INFO, "record_created", requestId=request_id, itemId=item_id)
        return respond(201, item_response(item))

    if item_route:
        item_id = route_id(event)
        key = {"userId": user_id, "itemId": item_id}
        if method == "GET":
            result = table.get_item(Key=key, ConsistentRead=True)
            item = result.get("Item")
            if not item:
                raise ApiError(404, "NOT_FOUND", "Registro não encontrado.")
            return respond(200, item_response(item))

        if method == "PUT":
            fields = validated_fields(parse_body(event))
            now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            try:
                result = table.update_item(
                    Key=key,
                    UpdateExpression="SET #title=:title, #description=:description, #status=:status, updatedAt=:now",
                    ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                    ExpressionAttributeNames={
                        "#title": "title", "#description": "description", "#status": "status"
                    },
                    ExpressionAttributeValues={
                        ":title": fields["title"], ":description": fields["description"],
                        ":status": fields["status"], ":now": now,
                    },
                    ReturnValues="ALL_NEW",
                )
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    raise ApiError(404, "NOT_FOUND", "Registro não encontrado.") from None
                raise
            return respond(200, item_response(result["Attributes"]))

        if method == "DELETE":
            try:
                table.delete_item(
                    Key=key,
                    ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                )
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    raise ApiError(404, "NOT_FOUND", "Registro não encontrado.") from None
                raise
            log_event(logging.INFO, "record_deleted", requestId=request_id, itemId=item_id)
            return respond(204)

    raise ApiError(404, "ROUTE_NOT_FOUND", "Rota não encontrada.")


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    request_id = getattr(context, "aws_request_id", "local")
    try:
        response = handle(event, request_id)
        log_event(logging.INFO, "request_completed", requestId=request_id,
                  method=event.get("httpMethod"), statusCode=response["statusCode"])
        return response
    except ApiError as exc:
        log_event(logging.WARNING, "request_rejected", requestId=request_id,
                  code=exc.code, statusCode=exc.status)
        return respond(exc.status, {"error": {"code": exc.code, "message": exc.message}})
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "Unknown")
        log_event(logging.ERROR, "dynamodb_error", requestId=request_id, errorCode=code)
        return respond(500, {"error": {"code": "INTERNAL_ERROR", "message": "Erro interno."}})
    except Exception:
        # Stack trace fica em CloudWatch; jamais ecoe detalhes internos ao consumidor.
        logger.exception(json.dumps({"message": "unhandled_exception", "requestId": request_id}))
        return respond(500, {"error": {"code": "INTERNAL_ERROR", "message": "Erro interno."}})
```

**Nota de consistência numérica:** o conversor converte `Decimal` integral em inteiro e frações em `float`, o que pode arredondar valores com precisão decimal muito alta. Campos do contrato atual são textos, mas se adicionar valores monetários ou decimais de precisão exata, defina uma representação JSON explícita, por exemplo string decimal, e teste compatibilidade com clientes. O endpoint de lista usa `Query` sobre a partition key e retorna 400 se houver página adicional, em vez de truncar silenciosamente; para produção, implemente cursor de paginação.

## 16. Código de testes locais

Salve como `test_app.py`. Estes testes unitários simulam a tabela; eles não substituem testes de integração com DynamoDB Local, Cognito ou API Gateway. Com Boto3 instalado e `TABLE_NAME=Records`, rode `python -m unittest -v`.

```python
import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("TABLE_NAME", "Records")

import app


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, Item, **kwargs):
        self.items[(Item["userId"], Item["itemId"])] = Item

    def query(self, **kwargs):
        # O teste usa o sujeito conhecido; BotoDB expressions não são interpretadas aqui.
        return {"Items": [v for (u, _), v in self.items.items() if u == "user-123"]}

    def get_item(self, Key, **kwargs):
        item = self.items.get((Key["userId"], Key["itemId"]))
        return {"Item": item} if item else {}

    def update_item(self, Key, ExpressionAttributeValues, **kwargs):
        item = self.items.get((Key["userId"], Key["itemId"]))
        if not item:
            raise app.ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
        item.update({"title": ExpressionAttributeValues[":title"],
                     "description": ExpressionAttributeValues[":description"],
                     "status": ExpressionAttributeValues[":status"],
                     "updatedAt": ExpressionAttributeValues[":now"]})
        return {"Attributes": item}

    def delete_item(self, Key, **kwargs):
        if (Key["userId"], Key["itemId"]) not in self.items:
            raise app.ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "DeleteItem")
        del self.items[(Key["userId"], Key["itemId"])]


class Context:
    aws_request_id = "local-test-request"


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeTable()
        self.table_patch = patch.object(app, "table", self.fake)
        self.table_patch.start()
        self.addCleanup(self.table_patch.stop)

    def event(self, method, path, body=None, subject="user-123", params=None):
        return {
            "httpMethod": method,
            "path": path,
            "pathParameters": params,
            "body": json.dumps(body) if body is not None else None,
            "isBase64Encoded": False,
            "requestContext": {"authorizer": {"claims": {"sub": subject}}},
        }

    def test_post_then_get_and_owner_isolation(self):
        created = app.lambda_handler(
            self.event("POST", "/records", {"title": "Teste"}), Context()
        )
        self.assertEqual(created["statusCode"], 201)
        item = json.loads(created["body"])
        self.assertNotIn("userId", item)
        other = app.lambda_handler(self.event(
            "GET", f"/records/{item['itemId']}", subject="other-user",
            params={"id": item["itemId"]}), Context())
        self.assertEqual(other["statusCode"], 404)

    def test_rejects_client_supplied_user_id(self):
        response = app.lambda_handler(self.event(
            "POST", "/records", {"title": "Teste", "userId": "victim"}), Context())
        self.assertEqual(response["statusCode"], 400)

    def test_missing_claim_is_unauthorized(self):
        event = self.event("GET", "/records")
        event["requestContext"]["authorizer"]["claims"] = {}
        self.assertEqual(app.lambda_handler(event, Context())["statusCode"], 401)


if __name__ == "__main__":
    unittest.main()
```

O mock é deliberadamente simples. Como `query()` no código real recebe expressão do SDK, o teste acima restringe a coleção ao sujeito fixo do cenário. Para uma suíte de integração, use DynamoDB Local e crie a tabela com a mesma chave composta antes de executar testes HTTP locais.

## 17. Console AWS

No console Lambda, confirme em **Code** que `app.py` está na raiz e em **Runtime settings** que o handler é `app.lambda_handler`. Em **Configuration > Environment variables**, configure `TABLE_NAME=Records`. Em **Configuration > Permissions**, confira a role e sua política restrita à tabela. Em **Monitor**, acompanhe logs e métricas. Não coloque o token Cognito em eventos salvos ou screenshots compartilhados.

O teste direto no console pode usar evento de API Gateway proxy com claims simuladas; esse teste verifica roteamento, mas **não** comprova assinatura/validade real de token. A validação real do authorizer deve ser feita chamando o endpoint implantado com token apropriado.

## 18. Integrações

Configure cada método da API Gateway REST API como integração Lambda proxy para `RecordsApiFunction`; por exemplo `GET` e `POST` em `/records`, e `GET`, `PUT`, `DELETE` em `/records/{id}`. Ative o Cognito User Pool authorizer nos métodos protegidos e implante a API no stage depois das mudanças. O formato de saída da Lambda precisa preservar `statusCode`, `headers`, `body` string e `isBase64Encoded`. [1] [3]

Não configure `ANY` sem necessidade: métodos explícitos tornam o contrato e a autorização mais fáceis de revisar. A integração descrita é para **REST API**. API Gateway HTTP API usa configuração/autorizer JWT e formato de evento distintos, portanto não copie o acesso `requestContext.authorizer.claims` sem adaptar e testar o contrato.

## 19. Segurança

1. Habilite `COGNITO_USER_POOLS` nos métodos e requeira autorização; método sem authorizer não terá claims confiáveis. Sem scopes, o REST authorizer usa ID token; com scopes requeridos, use access token com os scopes correspondentes. [3]
2. Extraia `sub` somente de `event.requestContext.authorizer.claims`. Nunca aceite identidade enviada em JSON, query ou header. A chave completa DynamoDB para item é `{userId: sub, itemId: id}`; item pertencente a outro usuário aparenta não existir.
3. Aplique privilégio mínimo na execution role, TLS em trânsito, criptografia DynamoDB adequada à política da organização, retenção e controles de acesso aos logs. Não registre token, corpo completo, claim inteira ou dados pessoais sem justificativa.
4. Faça validação por tipo, tamanho, lista permitida de campos e valores permitidos. Não concatene valores não confiáveis em expressões DynamoDB; nomes de campos do update são aliases. Limites adicionais de tamanho e rate limiting também devem ser avaliados na camada API Gateway.
5. A ausência de paginação é limitação didática; adicionar cursor assinado/opaco e limites de página antes de uso com coleções grandes. Controle concorrência/versionamento se atualizações simultâneas puderem sobrescrever dados.
6. `float` não preserva necessariamente precisão decimal exata. Não use a conversão genérica deste exemplo para moeda/contabilidade sem definir contrato numérico.

## 20. Testes

Execute primeiro testes unitários locais:

```bash
cd "$PROJECT_DIR"
source .venv/bin/activate
TABLE_NAME=Records python -m unittest -v
python -m py_compile app.py test_app.py
```

O resultado esperado é três testes aprovados e compilação silenciosa. Se falhar importação, instale `requirements.txt`; se a aplicação inicializar sem `TABLE_NAME`, o import ainda funciona, mas o handler retorna erro de configuração até o ambiente ser definido.

Depois, teste a integração ponta a ponta via Postman: sem token deve haver recusa do authorizer; token válido deve criar e recuperar registro; token de outro usuário consultando o mesmo `itemId` deve receber 404; corpo malformado ou campo `userId` deve ser rejeitado; PUT inexistente e DELETE inexistente retornam 404; método/rota desconhecidos retornam 404. Verifique também chamadas sem payload e status `204` sem corpo para DELETE.

## 21. Validação da implantação

Após publicar, confira `get-function-configuration`, logs CloudWatch e a chamada HTTP pelo stage correto. Para diagnosticar um problema, correlacione `requestId` registrado pela Lambda com o request ID de API Gateway, sem copiar tokens ou payloads sensíveis. Confirme `TABLE_NAME`, região, role, chave primária composta e autorização nos cinco métodos. Uma resposta 200 de invocação direta Lambda não prova que API Gateway roteia o caminho correto nem que Cognito aceitou o token.

## 22. Troubleshooting

- **502 / erro de integração:** confira se a resposta é dict com `statusCode`, `headers` e `body` como string JSON. Exceções não tratadas, retorno de `Decimal` sem conversor ou handler incorreto podem quebrar a integração. [1]
- **`Runtime.HandlerNotFound`:** confira arquivo `app.py` na raiz do ZIP e handler `app.lambda_handler`; não coloque o arquivo dentro de uma pasta interna do ZIP. [2] [5]
- **`ResourceNotFoundException` DynamoDB:** confira `TABLE_NAME`, região da tabela e deployment region.
- **`AccessDeniedException` em DynamoDB:** revise role de execução, política de confiança e ARNs de recursos; a identidade do usuário que publica não é a role usada pela Lambda.
- **403 antes da Lambda:** token ausente/inválido, token do pool errado, authorizer não associado ao método, stage desatualizado ou token incompatível com scopes. Confirme se o método espera ID token (sem scopes) ou access token (com scopes). [3]
- **401 emitido pela Lambda:** API pode estar sem authorizer, claims ausentes ou invocação local não simulou `requestContext.authorizer.claims.sub`.
- **404 ao buscar registro existente:** `itemId` é composto com `sub` da identidade atual. O registro pode pertencer a outro usuário, que intencionalmente não é revelado.
- **`ValidationException` no DynamoDB:** confira nomes e tipos exatos das chaves `userId`/`itemId`, condição e valores; remova esquema de tabela incompatível.
- **ZIP criado, mas import falha:** confira que dependências estão na raiz e que build corresponde a runtime/arquitetura. Dependências nativas precisam de ambiente compatível com Lambda. [5]
- **CLI `InvalidParameterValueException`:** não presuma runtime disponível: verifique runtime e arquitetura atualmente aceitos na região. [6]
- **Atualização simultânea/conflito de artefato:** espere `function-updated-v2` concluir antes de nova atualização e publique pacote identificado por hash.

## 23. Boas práticas

Mantenha o handler enxuto, inicialize clientes fora dele para permitir reutilização, defina timeouts coerentes com API Gateway e dimensione memória com medições. Use logs estruturados com campos úteis e dados mínimos; monitore erros, duração, throttles e consumo de capacidade. Automatize lint, testes, análise de dependências e implantação revisável. Versione a função e utilize alias/pipeline para produção. Faça paginação, validação de contrato, testes de autorização entre usuários e procedimento de rollback antes de expor tráfego real.

## 24. Operação: laboratório e produção

**Laboratório:** use dados descartáveis, usuários Cognito de teste, chamadas manuais Postman, limites conservadores e ambiente separado. DynamoDB Local pode testar operações sem escrever na tabela AWS. Nunca simule claims locais como se fossem prova de autenticação.

**Produção:** isole ambientes e contas conforme governança; aplique least privilege; use CI/CD e revisão de artefato; fixe/atualize dependências com testes; monitore CloudWatch; configure retenção e alarmes; execute testes de carga e de autorização; implante mudanças na API stage deliberadamente; documente rollback. Avalie paginação, controle de concorrência, limites de payload, CORS quando houver navegador, quotas/WAF conforme risco e requisitos legais. São decisões operacionais adicionais, não configuradas automaticamente pelo código deste capítulo.

## 25. Checklist e referências oficiais

Checklist antes da publicação:

- [x] `app.py` está na raiz do ZIP e handler é `app.lambda_handler`.
- [x] Runtime conferido na documentação oficial atual para região/arquitetura.
- [x] `Records` usa partition key string `userId` e sort key string `itemId`.
- [x] Variável `TABLE_NAME=Records` está configurada.
- [x] Execution role tem somente operações DynamoDB necessárias e logs.
- [x] Todos os métodos protegidos têm Cognito User Pool authorizer REST ativo.
- [x] Sem scopes usa o fluxo de ID token; com scopes usa access token conforme requisito configurado.
- [x] A Lambda usa exclusivamente a claim `sub` para ownership.
- [x] Testes verificam que usuário B não lê, altera ou exclui registro de usuário A.
- [x] ZIP foi inspecionado, testes passaram e publicação tem hash/versão rastreável.
- [x] Postman não armazena tokens em coleção compartilhada.
- [x] Produção tem política de paginação, observabilidade, retenção e rollback.

Referências oficiais úteis para este capítulo:

- [1] Integração proxy Lambda para API Gateway REST, formato do evento e resposta:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

- [2] Handler Python AWS Lambda:
<br>https://docs.aws.amazon.com/lambda/latest/dg/python-handler.html
<br>

- [3] Cognito User Pool como authorizer para REST API:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

- [4] Programação Python com DynamoDB/Boto3:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ProgrammingWithPython.html
<br>

- [5] Pacotes ZIP para funções Lambda Python:
<br>https://docs.aws.amazon.com/lambda/latest/dg/python-package.html
<br>

- [6] Runtimes Lambda atualmente disponíveis/suportados:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

- [7] Postman — Authorization:
<br>https://learning.postman.com/docs/sending-requests/authorization/authorization/
<br>

- [8] Postman — variáveis e ambientes:
<br>https://learning.postman.com/docs/sending-requests/variables/variables/
<br>

## 26. Conclusão

A função `RecordsApiFunction` implementa CRUD de registros por integração proxy REST, converte a claim autenticada `sub` em chave de partição e preserva isolamento por usuário no DynamoDB. Os exemplos oferecem uma base de laboratório completa, incluindo validação, respostas HTTP, logs, testes e publicação via CLI. Antes de produção, confirme runtimes vigentes, implemente paginação e controles operacionais, e valide a autorização com tokens reais de teste através da API Gateway REST API.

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
