# 07 — Integração AWS Lambda com Amazon DynamoDB

## 1. Título

**Integração AWS Lambda com Amazon DynamoDB — CRUD seguro, consultas e operação**

Este capítulo implementa o acesso de uma API REST Serverless ao DynamoDB usando boto3 em uma função Lambda Python. O exemplo único é `records`, com tabela `Records`, chave de partição `userId` (string) e chave de ordenação `itemId` (string), além de um índice global secundário opcional `status-index`.

## 2. Objetivos

Ao final, será possível criar e configurar a tabela, conceder à função apenas as permissões necessárias, inicializar boto3 com configuração explícita, executar CRUD por usuário autenticado, interpretar erros do serviço, tratar concorrência, paginar resultados e escolher entre `Query` e `Scan`. O capítulo também liga esses elementos às rotas REST `/records` e `/records/{id}` e fornece critérios de teste e operação.

## 3. Pré-requisitos

- Conta AWS e permissões administrativas ou delegadas suficientes para criar DynamoDB, IAM, Lambda e API Gateway. Em produção, quem implanta a infraestrutura não deve ser a role de execução da aplicação.
- AWS CLI instalado e configurado para a conta/região corretas; valide com `aws sts get-caller-identity` e `aws configure list`.
- Python 3.12 somente como runtime de referência deste exemplo. Antes de implantar, verifique se Python 3.12 continua listado como runtime suportado na região e no serviço Lambda. Ajuste o runtime do template/CLI ao runtime suportado escolhido.
- Conhecimento básico de Lambda proxy integration em API Gateway REST, Cognito User Pool e Postman.
- Tabela DynamoDB `Records` ou autorização para criá-la, e função `RecordsApiFunction` com execution role própria.
- Para invocações protegidas, Cognito User Pool, app client e autorizador Cognito User Pools tradicional de uma **REST API**. Isso não é o JWT authorizer do API Gateway HTTP API.

Todos os valores `<...>` deste capítulo são placeholders deliberados. Não use credenciais, tokens, IDs ou URLs reais em documentação ou repositórios.

## 4. Introdução

A função Lambda recebe o evento de API Gateway, valida a forma do pedido, obtém o sujeito autenticado das claims validadas pelo autorizador e chama DynamoDB através do SDK boto3. O serviço não deve aceitar `userId` enviado pelo cliente para definir propriedade: `userId` é exclusivamente a claim `sub`. Essa regra deve valer em criação, leitura, alteração, remoção e consulta.

A tabela particiona os dados por usuário; `itemId` distingue os registros desse usuário. Essa chave permite consultas eficientes por proprietário e evita uma leitura global para a operação normal da API. O DynamoDB é um banco de dados distribuído: chamadas podem falhar transitoriamente, escritas condicionais podem ser rejeitadas por concorrência e leituras eventualmente consistentes são o padrão em tabelas e GSIs.

## 5. Conceitos

- **Execution role**: role assumida pelo runtime Lambda. Suas políticas controlam o que o código pode fazer; não confundir com a identidade IAM que implanta a função.
- **Partition key / sort key**: `userId` e `itemId`, ambas do tipo DynamoDB `S` (string). Juntas formam a chave primária composta.
- **boto3 Resource**: interface de alto nível; `Table` simplifica serialização, inclusive `Decimal`. O SDK retorna números do DynamoDB como `Decimal`, que o serializador JSON padrão do Python não trata diretamente.
- **Query**: lê itens por valor de partition key, opcionalmente restringindo sort key. `Scan` percorre itens e pode consumir recursos sem limitar a leitura total; filtro aplicado depois da leitura não torna o scan uma consulta seletiva.
- **GSI**: índice global secundário, por exemplo `status-index` com partition key `status` e sort key `userId` (ou outra modelagem adequada). A consulta ao GSI não substitui o filtro de ownership, e GSIs não oferecem leitura fortemente consistente.
- **Paginação**: `LastEvaluatedKey` sinaliza continuação. A API deve devolver um cursor opaco/assinado, ou um token codificado com validação; não confiar em chaves arbitrárias do cliente.
- **Concorrência**: `ConditionExpression` permite escrita condicional; para controle de versão, armazenar atributo `version` e exigir a versão esperada no update.
- **Cognito em REST API**: sem authorization scopes, o autorizador Cognito User Pools valida um ID token; com scopes OAuth configurados, valida um access token. Em ambos os casos, ler as claims validadas em `event.requestContext.authorizer.claims` (proxy REST). A autorização de negócio continua sendo responsabilidade da Lambda.

## 6. Arquitetura

```mermaid
flowchart LR
  C[Cliente / Postman] -->|Bearer token| A[API Gateway REST API]
  A -->|Cognito User Pools authorizer| U[Cognito User Pool]
  A -->|Lambda proxy event| L[RecordsApiFunction]
  L -->|userId = claim sub| B[boto3]
  B --> D[(DynamoDB Records)]
  D -. opcional .-> G[GSI status-index]
```

O API Gateway protege a entrada e valida o token conforme a configuração do autorizador. A função valida método, rota e corpo e impõe isolamento de dados por `sub`. A role da função concede acesso somente à tabela e, se aplicável, ao índice. A API não recebe acesso direto ao DynamoDB.

## 7. Componentes

| Componente | Configuração do exemplo | Responsabilidade |
|---|---|---|
| Cognito User Pool | `<USER_POOL_ID>` | Identidade e emissão de tokens |
| API Gateway | REST API, proxy integration | Rotas `/records` e `/records/{id}` e autorizador Cognito tradicional |
| Lambda | `RecordsApiFunction`, Python 3.12 como referência a verificar | Lógica HTTP, validação e ownership |
| DynamoDB | `Records`, PK `userId` string, SK `itemId` string | Armazenamento multiusuário |
| GSI opcional | `status-index` | Acesso alternativo conforme padrão de consulta definido |
| Postman | Coleção `records` | Testes autenticados e validação de respostas |

## 8. Requisitos

1. Nome de tabela configurado fora do código por `TABLE_NAME`.
2. A função não aceita `userId` do corpo, query string ou path como autoridade.
3. A chave de cada operação inclui o `sub` autenticado e `itemId` obtido da rota/registro.
4. A role concede somente ações usadas; nunca `dynamodb:*` em `Resource: *` para produção.
5. Entradas e saídas JSON são validadas; dados retornados são convertidos de `Decimal` sem perda silenciosa.
6. Listagens usam `Query` por `userId`, têm limite e paginação.
7. Erros internos não vazam stack trace, dados pessoais ou detalhes AWS ao cliente.
8. `status-index` só é criado quando houver requisito concreto que justifique seu custo e consistência eventual.

## 9. Preparação

Escolha a região `<REGION>` (placeholder; exemplo regional `us-east-1`) e confirme que todas as dependências estão na região pretendida. Não inclua chaves AWS no código, em variáveis de ambiente ou no Postman; o SDK usa as credenciais temporárias da execution role.

Confirme identidade e conta antes de executar alterações:

```bash
aws sts get-caller-identity
aws configure list
```

Resultado esperado: ARN e número da conta corretos e região definida. Se a região estiver ausente ou incorreta, passe `--region <REGION>` aos comandos ou configure o perfil apropriado. Para operações de produção, use perfil/SSO e controle de mudanças da organização.

## 10. Instalação

boto3 está incluído nos runtimes Lambda Python, mas a versão empacotada acompanha o runtime e pode mudar. Para dependência previsível, teste com a versão de boto3 empacotada pelo runtime ou empacote uma versão fixada e validada junto com suas dependências. Este exemplo usa somente biblioteca padrão e boto3.

Verifique localmente:

```bash
python3.12 -c 'import boto3; print(boto3.__version__)'
```

Se o interpretador local não existir, use um ambiente compatível com o runtime escolhido. Não instale bibliotecas no runtime em produção sem validar compatibilidade e pacote de implantação.

## 11. Configuração

Configuração funcional mínima da tabela: partition key `userId` tipo String e sort key `itemId` tipo String. O modo de capacidade (on-demand ou provisioned) é decisão operacional e depende do perfil de carga. Em provisioned, defina capacidade e monitore throttling; em on-demand, acompanhe consumo e custos.

Para criar a tabela de laboratório com capacidade sob demanda:

```bash
aws dynamodb create-table \
  --table-name Records \
  --attribute-definitions AttributeName=userId,AttributeType=S AttributeName=itemId,AttributeType=S \
  --key-schema AttributeName=userId,KeyType=HASH AttributeName=itemId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --region <REGION>
```

`--attribute-definitions` lista apenas atributos de chave da tabela e índices; `HASH` denota partition key, `RANGE` sort key; `PAY_PER_REQUEST` seleciona capacidade sob demanda; `--region` fixa o destino. Resultado esperado: descrição da tabela com estado `CREATING`. Valide até ficar ativa:

```bash
aws dynamodb describe-table --table-name Records --region <REGION> \
  --query 'Table.{Name:TableName,Status:TableStatus,Keys:KeySchema}'
```

Se aparecer `ResourceInUseException`, a tabela já existe; descreva-a e compare chaves/região. Se ocorrer `AccessDeniedException`, corrija permissões do principal de implantação. Se a tabela não ficar `ACTIVE`, aguarde e examine `describe-table`.

Criação opcional do GSI requer incluir sua chave na definição da tabela, por exemplo `status` (S), e definir `GlobalSecondaryIndexes` com nome `status-index`, partition key `status`, sort key `userId` e projeção compatível com os atributos necessários. A chamada acima não cria o GSI. Para laboratório, pode-se recriar a tabela incluindo a definição do índice; em tabela existente, use `update-table` com definições e especificação corretas e aguarde o índice ficar `ACTIVE`. Consulte a documentação oficial antes de executar a alteração, pois o esquema e a projeção devem refletir a consulta real. Não adicione um índice apenas para tornar um `Scan` mais rápido.

## 12. Parametrização

Configure na função Lambda:

| Variável | Valor de exemplo | Uso |
|---|---|---|
| `TABLE_NAME` | `Records` | Nome da tabela DynamoDB |
| `AWS_REGION` | `<REGION>` | Região; Lambda também fornece configuração regional ao SDK |
| `LOG_LEVEL` | `INFO` | Nível de log controlado pela aplicação |

`AWS_REGION` é informativa no exemplo; o SDK na Lambda normalmente obtém a região do ambiente de execução. Não configure credenciais em variáveis de ambiente. Variáveis de ambiente não são cofre de segredos; não coloque tokens ou dados sensíveis nelas.

A role precisa de `dynamodb:GetItem`, `PutItem`, `UpdateItem`, `DeleteItem`, `Query` e, se a implementação usar `BatchGetItem` ou outro recurso, apenas as ações adicionais necessárias. Exemplo de política inline mínima para o código abaixo, que usa todas as ações listadas, e para Query no índice opcional:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "RecordsTableAccess",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:DeleteItem",
        "dynamodb:Query"
      ],
      "Resource": [
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/Records",
        "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/Records/index/status-index"
      ]
    }
  ]
}
```

Se não usar GSI, remova o ARN do índice. Para apenas tabela, restrinja `Resource` ao ARN da tabela. Não inclua `Scan` se o código não usa scan. A role também precisa da permissão básica de escrita de logs, normalmente via política gerenciada `AWSLambdaBasicExecutionRole`; essa política é para CloudWatch Logs, não para DynamoDB.

## 13. Exemplos

Contrato proposto:

- `POST /records`: cria registro com campos permitidos, por exemplo `title` e `status`; ignora/rejeita `userId` fornecido pelo cliente.
- `GET /records`: lista registros do proprietário autenticado por `Query(userId = sub)`, com `limit` limitado e cursor opcional.
- `GET /records/{id}`: busca por chave composta `(sub, id)`.
- `PUT /records/{id}`: atualiza campos permitidos somente se o item pertencer ao sujeito; demonstra controle condicional de versão.
- `DELETE /records/{id}`: remove somente a chave composta do sujeito e somente se existir.

Uma leitura de item alheio, dado outro `id`, retorna `404` sem revelar se o registro existe para outro usuário. Para um `status-index` global, a Lambda deve sempre filtrar/validar `userId == sub`; preferencialmente desenhe a chave do índice para incluir a partição por usuário se consultas por status forem por usuário.

## 14. CLI completo quando pertinente

Comandos abaixo destinam-se a laboratório e pressupõem que o operador tem autorização de implantação. Substitua placeholders; não os copie literalmente.

Criar policy document localmente como `<POLICY_FILE>` com o JSON da seção 12, preenchendo `<REGION>` e `<ACCOUNT_ID>`. Criar role exige trust policy para Lambda. Salve o seguinte como `<TRUST_FILE>`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "lambda.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
```

```bash
aws iam create-role --role-name RecordsApiExecutionRole \
  --assume-role-policy-document file://<TRUST_FILE>
aws iam put-role-policy --role-name RecordsApiExecutionRole \
  --policy-name RecordsTableAccess --policy-document file://<POLICY_FILE>
aws iam attach-role-policy --role-name RecordsApiExecutionRole \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

`create-role` estabelece confiança de serviço; `put-role-policy` adiciona acesso inline limitado; `attach-role-policy` habilita logs básicos. Valide:

```bash
aws iam get-role --role-name RecordsApiExecutionRole
aws iam get-role-policy --role-name RecordsApiExecutionRole --policy-name RecordsTableAccess
```

A propagação IAM pode levar algum tempo. Nunca publique trust/policy com placeholders não resolvidos, nem amplie para `*` para contornar `AccessDenied`.

Empacote `lambda_function.py` como `<ZIP_FILE>` (ZIP deve conter o arquivo no nível superior) e crie a função, quando ainda não existir:

```bash
zip <ZIP_FILE> lambda_function.py
aws lambda create-function \
  --function-name RecordsApiFunction \
  --runtime python3.12 \
  --handler lambda_function.lambda_handler \
  --role arn:aws:iam::<ACCOUNT_ID>:role/RecordsApiExecutionRole \
  --zip-file fileb://<ZIP_FILE> \
  --timeout 10 --memory-size 256 \
  --environment 'Variables={TABLE_NAME=Records,LOG_LEVEL=INFO}' \
  --region <REGION>
```

Use `python3.12` somente se ainda suportado na região; confirme runtimes atuais na documentação Lambda. `--handler` identifica módulo e função; `--timeout` e `--memory-size` são valores iniciais de laboratório, a ajustar com medição; `--environment` define configuração, não credenciais. Resultado esperado: função criada e ARN retornado. Para uma função existente, use `update-function-code` e `update-function-configuration`, não repita `create-function`.

Valide configuração e estado:

```bash
aws lambda get-function-configuration --function-name RecordsApiFunction --region <REGION> \
  --query '{State:State,Runtime:Runtime,Role:Role,Timeout:Timeout,Environment:Environment.Variables}'
aws dynamodb describe-table --table-name Records --region <REGION> \
  --query 'Table.{Status:TableStatus,Keys:KeySchema}'
```

Invocar diretamente com payload de teste não reproduz automaticamente claims válidas; use evento simulado apenas em laboratório e nunca trate campos de evento inventados como autenticação real. Para validação ponta a ponta, use a REST API com Cognito e token válido, conforme seção 19. A integração de API Gateway deve usar Lambda proxy integration, métodos/recursos apropriados, autorização Cognito e deployment do stage. A configuração exata de API Gateway varia conforme API existente; documente e valide stage, URI de integração, permissões `lambda:InvokeFunction` para API Gateway e deployment antes de expor tráfego.

## 15. Código comentado

O exemplo abaixo é arquivo `lambda_function.py`, sem dependências externas além de boto3. Ele ilustra CRUD, ownership por `sub`, validação básica, paginação simples e tradução de erros. Em produção, endureça validação de esquema, limites e cursor (assinatura/expiração), observabilidade e política de campos permitidos. O token de paginação básico do exemplo é codificado em Base64 e não é uma fronteira de segurança; não aceite chaves arbitrárias sem validação.

```python
import base64
import json
import logging
import os
import uuid
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

TABLE_NAME = os.environ["TABLE_NAME"]
# Região padrão do ambiente Lambda/SDK; não embutir credenciais.
dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)


def json_safe(value):
    """Converte Decimal em número JSON sem converter inteiros para float."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    return value


def response(status, body=None):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": "" if body is None else json.dumps(json_safe(body), separators=(",", ":")),
    }


def subject(event):
    # API Gateway REST proxy + Cognito User Pools authorizer.
    claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("claims") or {})
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        return None
    return sub


def parse_body(event):
    raw = event.get("body")
    if raw is None:
        return {}
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("Corpo deve ser JSON válido")
    if not isinstance(value, dict):
        raise ValueError("Corpo JSON deve ser um objeto")
    return value


def route_id(event):
    params = event.get("pathParameters") or {}
    return params.get("id")


def encode_cursor(key):
    if not key:
        return None
    raw = json.dumps(key, separators=(",", ":"), default=str).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(token):
    if not token:
        return None
    try:
        padded = token + "=" * (-len(token) % 4)
        key = json.loads(base64.urlsafe_b64decode(padded.encode()))
        # Nunca permita que o cursor determine outro proprietário.
        if not isinstance(key, dict) or not isinstance(key.get("userId"), str) or not isinstance(key.get("itemId"), str):
            raise ValueError
        return key
    except Exception as exc:
        raise ValueError("Cursor inválido") from exc


def lambda_handler(event, context):
    sub = subject(event)
    if not sub:
        return response(401, {"message": "Autenticação necessária"})

    method = event.get("httpMethod", "").upper()
    path_id = route_id(event)
    try:
        if method == "POST" and not path_id:
            body = parse_body(event)
            if "userId" in body:
                return response(400, {"message": "userId não pode ser informado"})
            title = body.get("title")
            status = body.get("status", "open")
            if not isinstance(title, str) or not title.strip() or not isinstance(status, str):
                return response(400, {"message": "title e status inválidos"})
            item = {"userId": sub, "itemId": str(uuid.uuid4()), "title": title.strip(),
                    "status": status, "version": 1}
            table.put_item(Item=item, ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)")
            return response(201, item)

        if method == "GET" and not path_id:
            query = event.get("queryStringParameters") or {}
            try:
                limit = max(1, min(int(query.get("limit", "25")), 100))
                cursor = decode_cursor(query.get("nextToken"))
            except (ValueError, TypeError):
                return response(400, {"message": "limit ou cursor inválido"})
            args = {"KeyConditionExpression": "#u = :u", "ExpressionAttributeNames": {"#u": "userId"},
                    "ExpressionAttributeValues": {":u": sub}, "Limit": limit}
            if cursor:
                # Chave do cursor sempre deve pertencer ao sub atual.
                if cursor["userId"] != sub:
                    return response(400, {"message": "Cursor inválido"})
                args["ExclusiveStartKey"] = cursor
            result = table.query(**args)
            return response(200, {"items": result.get("Items", []),
                                  "nextToken": encode_cursor(result.get("LastEvaluatedKey"))})

        if method == "GET" and path_id:
            result = table.get_item(Key={"userId": sub, "itemId": path_id}, ConsistentRead=True)
            item = result.get("Item")
            return response(200, item) if item else response(404, {"message": "Registro não encontrado"})

        if method == "PUT" and path_id:
            body = parse_body(event)
            if "userId" in body or not isinstance(body.get("title"), str) or not body["title"].strip():
                return response(400, {"message": "Campos inválidos"})
            try:
                expected = int(body["version"])
            except (KeyError, TypeError, ValueError):
                return response(400, {"message": "version obrigatória"})
            result = table.update_item(
                Key={"userId": sub, "itemId": path_id},
                UpdateExpression="SET #t = :t, #v = #v + :one",
                ConditionExpression="attribute_exists(userId) AND #v = :expected",
                ExpressionAttributeNames={"#t": "title", "#v": "version"},
                ExpressionAttributeValues={":t": body["title"].strip(), ":one": 1, ":expected": expected},
                ReturnValues="ALL_NEW")
            return response(200, result["Attributes"])

        if method == "DELETE" and path_id:
            table.delete_item(Key={"userId": sub, "itemId": path_id},
                              ConditionExpression="attribute_exists(userId)")
            return response(204)

        return response(404, {"message": "Rota não encontrada"})

    except ValueError as exc:
        return response(400, {"message": str(exc)})
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "Unknown")
        if code == "ConditionalCheckFailedException":
            # Não revela existência/propriedade; pode significar versão obsoleta.
            return response(409, {"message": "Conflito: registro inexistente ou versão desatualizada"})
        if code in ("ProvisionedThroughputExceededException", "ThrottlingException", "RequestLimitExceeded"):
            logger.warning("DynamoDB throttling; request_id=%s", getattr(context, "aws_request_id", "-"))
            return response(503, {"message": "Serviço temporariamente ocupado"})
        logger.exception("Falha DynamoDB code=%s request_id=%s", code, getattr(context, "aws_request_id", "-"))
        return response(500, {"message": "Erro interno"})
    except Exception:
        logger.exception("Falha inesperada request_id=%s", getattr(context, "aws_request_id", "-"))
        return response(500, {"message": "Erro interno"})
```

Observações importantes: a API Gateway deve encaminhar os métodos esperados e o nome de path parameter `id`. `ConsistentRead=True` é usado somente no GetItem da tabela base; leituras fortes têm implicações de custo/latência e não estão disponíveis em GSI. No Update, a expressão requer um item com `version`; registros legados sem esse atributo precisam de migração ou tratamento específico. A resposta `204` não deve conter body. O cursor Base64 é legível/alterável e não é adequado como cursor público de produção: assine-o com HMAC ou use token opaco armazenado, valide tamanho/expiração e vincule-o ao usuário e parâmetros da consulta.

## 16. Console

No console AWS, crie/inspecione `Records` em DynamoDB e confirme chaves `userId`/`itemId` String. Em IAM, confira a trust relationship da role Lambda e a policy de acesso com recursos exatos. Em Lambda, selecione runtime suportado, handler `lambda_function.lambda_handler`, role, timeout/memória adequados e variável `TABLE_NAME`. Em API Gateway REST, configure recursos e métodos, Lambda proxy integration, autorizador Cognito User Pools, e faça deployment para um stage. O autorizador precisa apontar ao User Pool correto.

Não use o console como substituto de revisão IAM: confira o JSON final das policies. Para produção, prefira infraestrutura como código e mudanças reproduzíveis, além de revisão, rollback e controle de drift.

## 17. Integrações

A integração REST usa métodos `GET`, `POST`, `PUT`, `DELETE` e Lambda proxy. Mapeie `/records` e `/records/{id}` para `RecordsApiFunction`; habilite o autorizador em cada método protegido e publique novamente o stage depois de mudanças. Conceda ao principal de serviço API Gateway permissão para invocar a função restrita à API/stage/método apropriados.

O autorizador Cognito User Pools em REST API não é o JWT authorizer de HTTP API. Sem scopes em `AuthorizationScopes`, envie ID token; ao configurar scopes OAuth, envie access token compatível com os scopes. Para Lambda proxy REST, as claims ficam em `event.requestContext.authorizer.claims`. Confirme a forma do evento em teste e não misture formatos de claims de HTTP API.

A execução Lambda deve usar a role; o cliente Postman nunca acessa DynamoDB diretamente. Um GSI opcional pode habilitar consultas adicionais, mas sua consistência é eventual e a modelagem deve evitar scans e manter isolamento por usuário.

## 18. Segurança

- **Least privilege**: conceda apenas ações e ARNs usados; se possível, limite ainda mais por padrão de chave com condições IAM compatíveis com as operações adotadas, testando-as cuidadosamente. A role de execução não deve poder criar tabela ou alterar IAM.
- **Ownership**: use `sub` somente de claims validadas pelo autorizador. Rejeite `userId` de entrada. Em todas as chaves de tabela e condições, use o `sub` autenticado. O ID não é segredo; segurança depende da chave composta e da autorização.
- **Token**: TLS via endpoint HTTPS, audience/client e scopes configurados corretamente; não registre tokens. Não aceite claim enviada em header arbitrário como autenticação.
- **Entrada**: valide campos, comprimento, tipos e conteúdo permitido; controle tamanho do body, limite de página e consultas. Não construa expressões DynamoDB concatenando entrada não confiável.
- **Erros e logs**: resposta genérica, logs sem tokens/body sensível e monitoramento de erros; sanitize dados controlados pelo cliente para prevenir injeção em logs.
- **Cifrado e rede**: use recursos de criptografia em repouso disponibilizados pelo DynamoDB e controles organizacionais; TLS em trânsito. Acesso a DynamoDB por endpoint de serviço é normalmente suficiente; VPC attachment só deve ser usado quando houver necessidade de rede privada, considerando configuração de saída e endpoints.
- **Produção vs laboratório**: laboratório pode usar conta isolada e dados sintéticos; produção requer IaC revisada, segregação de ambientes, backup/recuperação conforme RPO/RTO, alarmes, análise de custos, controles de retenção e resposta a incidentes.

## 19. Testes

Teste via Postman usando `<REST_API_BASE_URL>` como placeholder conspícuo, por exemplo estrutura `https://<API_ID>.execute-api.<REGION>.amazonaws.com/<STAGE>` (não é URL real). Configure Bearer Token com token obtido pelo fluxo autorizado de Cognito; não salve token real em coleção compartilhada.

1. `POST <REST_API_BASE_URL>/records`, JSON `{"title":"Teste","status":"open"}`. Esperado `201`, `itemId` e `version: 1`.
2. Tente enviar `{"userId":"outro","title":"Teste"}`. Esperado `400`.
3. `GET /records`; esperado `200`, itens apenas do usuário e `nextToken` nulo ou cursor.
4. `GET /records/<ITEM_ID>`; esperado `200`. Repetir com usuário diferente: `404`.
5. `PUT /records/<ITEM_ID>` com `{"title":"Atualizado","version":1}`; esperado `200`, versão incrementada. Repetir com versão antiga: `409`.
6. `DELETE /records/<ITEM_ID>`; esperado `204`. Repetir: `409` (mensagem não distingue existência alheia).
7. Sem token ou token inválido: API Gateway deve rejeitar antes da Lambda conforme configuração.
8. Use Postman tests para conferir status, formato JSON, ausência de `userId` alheio e presença de cursor quando houver outra página.

Teste também limite máximo, cursor adulterado, corpo malformado, campos extras, usuário sem registros e throttling em ambiente controlado. Nunca faça teste de carga em produção sem autorização e plano de capacidade.

## 20. Validação

- `Records` está `ACTIVE`, chaves exatamente `userId`/`itemId` tipo String, região esperada.
- Execution role confiável para Lambda, policy limitada à tabela e índice necessário, CloudWatch Logs permitido.
- `RecordsApiFunction` tem runtime atualmente suportado, handler correto, variável `TABLE_NAME`, timeout/memória medidos e deployment atualizado.
- API é REST API; recursos/métodos têm proxy integration e autorizador Cognito User Pools ativo; stage publicado.
- Token e claims correspondem ao User Pool/app client e, quando aplicável, scopes; função usa somente claim `sub` para ownership.
- CRUD funciona em testes autenticados; nenhum cliente acessa item de outro sujeito; Decimal vira JSON válido; paginação não duplica nem salta itens indevidamente sob condições de teste.
- Dashboards/alarms de Lambda e DynamoDB e logs sem segredos estão configurados antes de produção.

## 21. Troubleshooting

| Sintoma | Causa provável | Correção |
|---|---|---|
| `AccessDeniedException` | Policy ausente, ARN/região errados, role errada | Verifique `get-function-configuration`, policy efetiva, ARN da tabela/índice e região; aguarde propagação IAM |
| `ResourceNotFoundException` | Tabela inexistente na região configurada ou nome errado | Compare `TABLE_NAME`, região Lambda e `describe-table` |
| `ValidationException` em Query | Partition key ausente/incorreta, expressão ou chave mal modelada | Use `KeyConditionExpression` para `userId`; confira tipos e nomes reservados via aliases |
| `ConditionalCheckFailedException` | Item já existe, ausente, ou versão obsoleta | Trate como conflito/not found sem revelar dados; recarregue e decida se o cliente pode tentar de novo |
| `Decimal is not JSON serializable` | `json.dumps` recebeu Decimal do boto3 | Converter recursivamente com política de precisão explícita, como `json_safe` do exemplo |
| `502` do API Gateway | Handler/integração retornou formato inválido ou exceção | Confira proxy response `{statusCode, headers, body}` e logs Lambda/Execution logs API Gateway |
| Claims ausentes | Authorizer não aplicado, token errado ou evento não proxy REST | Confirme método protegido, tipo de API, token conforme scopes e caminho `requestContext.authorizer.claims` |
| Timeout/throttling | Capacidade, concorrência, consulta excessiva, retry/latência | Otimize Query, ajuste capacidade/limites, instrumente; retorne erro transitório e use retries controlados com backoff |
| Cursor não funciona | Cursor não preservou chave ou parâmetros mudaram | Serializar `LastEvaluatedKey`, validar usuário e parâmetros; em produção, assinar e versionar cursor |
| GSI não encontra item logo após escrita | Consistência eventual do índice | Desenhe UX para consistência eventual; não solicite leitura forte no GSI |

Retries devem ser limitados e considerar idempotência: repetir `PutItem` ou `UpdateItem` pode alterar semântica. Use condições, chaves idempotentes ou token de idempotência quando o requisito exigir.

## 22. Boas práticas

1. Priorize `Query` por `userId`; `Scan` é para tarefas controladas de baixo volume, administração ou migração, nunca caminho de listagem de rotina.
2. Faça paginação usando `LastEvaluatedKey`, limite por chamada e cursor vinculado a usuário, filtros e ordenação. Uma página pode conter menos itens do que o limite se filtros forem aplicados; `FilterExpression` não reduz os itens lidos antes do filtro.
3. Use expressões condicionais para criação exclusiva e updates com versão. Defina política explícita para conflito (`409`) e eventual consistência.
4. Mantenha a resposta DynamoDB em JSON com conversão Decimal consciente. Para precisão financeira, não converta Decimal fracionário para float; represente valores decimais com string ou formato definido pelo contrato.
5. Prefira update parcial com allowlist de atributos e `UpdateExpression`; evite substituir item inteiro com dados do cliente.
6. Meça latência, consumo, throttles, erros e concorrência; ajuste memória/timeout Lambda com medições representativas.
7. Adicione GSI apenas para padrões de acesso conhecidos; projete chave e projeção para minimizar leituras e custos. Não use `Scan` seguido de filtro como substituto de modelagem.
8. Use logs estruturados com request ID; não logue payloads ou claims completas.
9. Considere idempotência para operações chamadas por clientes com retry e para eventos duplicados.
10. Mantenha código e IAM sob testes automatizados e implantação versionada; simule chamadas locais sem confundir evento artificial com identidade validada.

## 23. Operação

Monitore métricas e logs da função (invocações, duração, erros, throttles e concorrência) e do DynamoDB (consumo, throttling e latência disponíveis conforme modo de capacidade). Defina alarmes e runbooks para aumento de `5xx`, throttling e falhas de autorização. Correlacione logs por request ID, sem registrar token ou dados sensíveis.

Estabeleça retenção de logs, política de backup e restauração compatível com criticidade, RPO/RTO e requisitos de privacidade. Faça deploy gradual quando suportado pelo processo adotado; mantenha rollback de artefato e configuração. Revise periodicamente policy IAM, GSIs não utilizados, custos e limites. Para alterações de esquema, implante leitores compatíveis e planeje migração de dados; DynamoDB não exige schema fixo para atributos não chave, mas sua aplicação depende do contrato.

## 24. Checklist

- [x] Uma única tabela `Records`, PK String `userId`, SK String `itemId`.
- [x] Tabela e Lambda na região pretendida; runtime Python escolhido confirmado como suportado atualmente.
- [x] `TABLE_NAME` configurada; nenhuma credencial estática em código/env/Postman.
- [x] Role própria da função com confiança Lambda, permissões DynamoDB mínimas e logging necessário.
- [x] Ações e ARNs do índice só incluídos se usados; `Scan` ausente se não usado.
- [x] Cognito User Pools authorizer tradicional em REST API configurado e stage publicado.
- [x] Token adequado: ID token sem scopes ou access token com OAuth scopes configurados.
- [x] Lambda proxy lê `requestContext.authorizer.claims.sub` e nunca confia em `userId` do pedido.
- [x] CRUD usa chave composta do sujeito; respostas e erros não revelam dados de outro usuário.
- [x] Paginação limitada e cursor validado/assinado para produção.
- [x] Concorrência e idempotência têm comportamento definido.
- [x] Decimal convertido com semântica apropriada para os tipos do contrato.
- [x] Testes Postman cobrem acesso autorizado, isolamento, casos de erro e paginação.
- [x] Logs, alarmes, backup/recuperação, custos e procedimento de rollback revistos.

## 25. Referências oficiais

- AWS Lambda — runtimes suportados:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

- AWS Lambda — variáveis de ambiente:
<br>https://docs.aws.amazon.com/lambda/latest/dg/configuration-envvars.html
<br>

- AWS Lambda — execution role:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-intro-execution-role.html
<br>

- DynamoDB — criação de tabela (AWS CLI):
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GettingStarted.CreateTable.html
<br>

- DynamoDB — chaves primárias:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html
<br>

- DynamoDB — Query:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.html
<br>

- DynamoDB — Scan:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Scan.html
<br>

- DynamoDB — paginação:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.Pagination.html
<br>

- DynamoDB — expressões condicionais:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html
<br>

- DynamoDB — índices globais secundários:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html
<br>

- Boto3 — DynamoDB Table resource:
<br>https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/dynamodb/table/index.html
<br>

- Boto3 — conversões de tipos DynamoDB:
<br>https://boto3.amazonaws.com/v1/documentation/api/latest/_modules/boto3/dynamodb/types.html
<br>

- API Gateway REST — Cognito User Pools authorizer:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

- API Gateway REST — Lambda proxy integration:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

- Cognito — tokens de ID e access:
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-verifying-a-jwt.html
<br>

- Postman — Bearer token authorization:
<br>https://learning.postman.com/docs/sending-requests/authorization/authorization-types/
<br>

- Postman — testes em requests:
<br>https://learning.postman.com/docs/tests-and-scripts/write-scripts/test-scripts/
<br>

Consulte sempre a documentação oficial vigente para diferenças de runtime, comandos, console e disponibilidade regional antes de uma implantação.

## 26. Conclusão

A integração segura depende de três decisões que devem permanecer juntas: chavear os registros pelo `sub` autenticado, conceder à execution role acesso mínimo à tabela e modelar consultas para `Query` e padrões de acesso reais. O exemplo fornece um ponto de partida funcional para CRUD, controle condicional e paginação, mas o cursor, validação, observabilidade, capacidade, backup e implantação precisam ser endurecidos e verificados para produção. O GSI `status-index` é opcional e só deve ser criado quando uma consulta de negócio justifique sua modelagem e custo.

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
