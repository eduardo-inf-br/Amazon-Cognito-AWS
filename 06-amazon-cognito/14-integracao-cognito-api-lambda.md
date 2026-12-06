# 14. Integração completa Cognito, API Gateway e Lambda

## 1. Título

**Integração completa Amazon Cognito, API Gateway REST e AWS Lambda** — fluxo de autenticação OAuth 2.0 Authorization Code com PKCE, validação de Bearer token, autorização de propriedade dos registros e testes com Postman.

## 2. Objetivos

Ao final, você poderá configurar um User Pool e um app client público, obter tokens por Authorization Code + PKCE, proteger rotas de uma API Gateway REST API com Cognito User Pools, ler claims no evento proxy de Lambda Python, impor isolamento por usuário em DynamoDB e validar cenários positivos e negativos. O exemplo usa exclusivamente `records`, tabela `Records`, partição `userId` e sort key `itemId`, rotas `/records` e `/records/{id}`, e função `RecordsApiFunction`.

## 3. Pré-requisitos

- Conta AWS autorizada a criar Cognito, IAM, Lambda, DynamoDB e API Gateway; AWS CLI v2 configurada em perfil e região apropriados. Não coloque chaves de acesso em código ou neste manual.
- Familiaridade básica com HTTP, JSON, OAuth 2.0, Python e IAM.
- Postman atualizado, usado como cliente de laboratório. O fluxo PKCE requer navegador para autenticação interativa.
- Uma tabela DynamoDB `Records` com partition key string `userId` e sort key string `itemId` (ou criada nas etapas abaixo).
- Para produção: domínio HTTPS controlado para callback/logout, política de segurança, observabilidade e processo de gestão do ciclo de vida de usuários/clientes.

Use identificadores de exemplo somente como placeholders conspícuos (`<AWS_ACCOUNT_ID>`, `<REGION>`, `<USER_POOL_ID>`, `<APP_CLIENT_ID>`, `<API_ID>`, `<CALLBACK_URL>`). A região ilustrativa é `us-east-1`; substitua se necessário. Não use segredos reais em requisições, documentos ou capturas.

## 4. Introdução

Autenticar um usuário não basta para autorizar acesso a cada objeto. Cognito confirma a identidade por token; o autorizador Cognito do API Gateway REST verifica o token apresentado; e a aplicação Lambda ainda precisa aplicar as regras de negócio e propriedade do registro. Neste capítulo, a chave de partição DynamoDB `userId` é obtida exclusivamente da claim `sub` validada no token, nunca de query string, corpo, cabeçalho ou caminho fornecido pelo chamador.

O padrão de integração aqui é **API Gateway REST API** com **Cognito User Pools authorizer** tradicional. Não é o JWT authorizer de API Gateway HTTP API: os tipos de API, configuração e formato de evento/documentação não são intercambiáveis.

## 5. Conceitos essenciais

- **User Pool**: diretório e provedor de identidade Cognito. O `sub` identifica de forma estável o usuário dentro do pool; trate-o como identificador opaco.
- **App client público**: cliente sem segredo, adequado a Postman ou aplicação instalada. PKCE protege a troca do código de autorização. Não distribua client secret em clientes públicos.
- **Authorization Code + PKCE**: cliente cria `code_verifier`, deriva `code_challenge` (`S256`), redireciona o usuário para login e troca o código por tokens usando o verifier. Evite implicit grant.
- **ID token e access token**: o autorizador REST Cognito User Pools aceita ID token quando nenhum authorization scope é configurado no método. Quando scopes OAuth são configurados, o token esperado é access token. Escolha conforme a finalidade e confirme o comportamento no teste. O token precisa pertencer ao pool/client esperado e estar válido.
- **Bearer**: token enviado em `Authorization: Bearer <TOKEN>`. O API Gateway valida o token; não implemente decodificação JWT artesanal como substituto da validação.
- **Claims**: no evento de integração proxy REST, os atributos do usuário validados pelo authorizer aparecem em `event.requestContext.authorizer.claims`. `principalId` é o principal associado à autorização; não é o mapa de claims nem deve ser presumido equivalente a `sub`. Este capítulo lê `sub` de `claims` e não usa `principalId` para montar a chave.
- **Ownership**: todas as leituras e gravações são condicionadas à chave `userId = sub` validada. O identificador `id` da rota seleciona o item dentro da partição do próprio usuário.
- **DynamoDB Decimal**: valores numéricos retornados pelo SDK podem ser `Decimal`, não serializáveis pelo `json.dumps` padrão. Converter com cuidado antes de responder JSON.

## 6. Arquitetura

```mermaid
sequenceDiagram
    actor U as Usuário
    participant P as Postman
    participant C as Cognito User Pool
    participant G as API Gateway REST
    participant L as RecordsApiFunction (Lambda)
    participant D as DynamoDB Records
    P->>C: Authorization Code + PKCE (navegador)
    C-->>P: código de autorização
    P->>C: troca código + code_verifier
    C-->>P: ID/access token
    P->>G: HTTPS + Authorization: Bearer token
    G->>C: valida token pelo Cognito authorizer
    G->>L: evento proxy REST com claims validadas
    L->>L: sub de claims; regras de ownership
    L->>D: operação com userId=sub
    D-->>L: registros da partição do usuário
    L-->>P: resposta HTTP JSON
```

A API Gateway REST API faz a validação de autenticação no limite. Lambda aplica autorização de negócio. DynamoDB não é acessado diretamente pelo cliente.

## 7. Componentes

| Componente | Configuração usada |
|---|---|
| Cognito | User Pool, app client público, OAuth Authorization Code grant, PKCE S256 e callback/logout explícitos |
| API Gateway | REST API, recursos `/records` e `/records/{id}`, Cognito User Pools authorizer, integração Lambda proxy |
| Lambda | `RecordsApiFunction`, runtime Python 3.12 apenas se constar atualmente como suportado na região; verifique antes de criar/atualizar |
| DynamoDB | `Records`, `userId` (String, partition key), `itemId` (String, sort key); sem GSI obrigatório. `status-index` é opcional e não deve substituir a restrição de usuário |
| Postman | OAuth 2.0 Authorization Code (With PKCE), Bearer token e testes HTTP |

## 8. Requisitos funcionais e não funcionais

1. `GET /records`: retorna apenas itens cuja partição `userId` seja o `sub` autenticado.
2. `POST /records`: cria item na partição do usuário autenticado; ignora/rejeita qualquer `userId` recebido no corpo.
3. `GET /records/{id}` e `DELETE /records/{id}`: acessam somente a chave composta (`sub`, `id`). Registro de outro usuário deve ser indistinguível de inexistente (404), evitando revelar existência.
4. Requisições sem token, com token inválido/expirado, ou com autorização insuficiente não chegam à lógica de negócio (respostas típicas 401/403, conforme configuração e situação).
5. Validar tamanho/formato do corpo, método, caminho, Content-Type e limites de payload; API Gateway request validation e validação Lambda são controles complementares.
6. Não registrar token, verifier, senha ou dados pessoais desnecessários. Use TLS, menor privilégio e alarmes/logs adequados.

## 9. Preparação do ambiente

Defina placeholders localmente no terminal; não substitua por credenciais. `AWS_PROFILE` seleciona o perfil configurado e `AWS_REGION` define a região do exemplo:

```bash
export AWS_PROFILE='<AWS_PROFILE_CONFIGURADO>'
export AWS_REGION='us-east-1'
aws sts get-caller-identity --profile "$AWS_PROFILE"
aws configure get region --profile "$AWS_PROFILE"
```

Resultado esperado: conta e ARN do principal corretos; região selecionada conforme intenção. Se houver `Unable to locate credentials`, configure um perfil por mecanismo aprovado para seu ambiente; nunca cole chaves no capítulo. `AccessDenied` significa que o principal precisa das permissões administrativas adequadas ou que a política/permission boundary deve ser revista.

Antes de configurar runtime, consulte a lista atual de runtimes Lambda suportados na documentação e confirme a disponibilidade em `<REGION>`. Python 3.12 é a versão adotada nos exemplos deste capítulo **somente se atualmente suportada** no momento da implantação; caso contrário, escolha uma versão suportada e compatível, adapte testes e dependências e registre a decisão.

## 10. Instalação

Instale AWS CLI v2 conforme a documentação oficial para seu sistema operacional e verifique `aws --version`. Instale Postman pelo canal oficial e confirme que consegue abrir a aplicação. Não é necessário instalar SDK no cliente para o fluxo OAuth do Postman.

Para a Lambda, o exemplo depende de `boto3`, incluído nos runtimes Python gerenciados, mas a AWS recomenda empacotar dependências que precisem de versão controlada. Em produção, use artefato de build reproduzível e pipeline; não dependa implicitamente de uma versão de SDK não fixada.

## 11. Configuração do User Pool e app client

No console Cognito, crie um **User Pool** na região escolhida. Configure os atributos e políticas de senha segundo o caso de uso e os requisitos atuais da organização. Crie um app client **sem client secret** para o Postman (cliente público). Em login gerenciado/Hosted UI, habilite OAuth 2.0 Authorization Code grant; registre callback e sign-out URLs exatos, por exemplo `https://oauth.pstmn.io/v1/callback` somente se esse callback estiver efetivamente selecionado/configurado no seu Postman. Habilite os escopos mínimos necessários, por exemplo `openid`; não solicite escopos não usados. Configure domínio Cognito ou domínio próprio validado conforme console/documentação vigente.

No Postman, configure OAuth 2.0: Grant Type **Authorization Code (With PKCE)**, Auth URL `https://<COGNITO_DOMAIN>/oauth2/authorize`, Access Token URL `https://<COGNITO_DOMAIN>/oauth2/token`, Client ID `<APP_CLIENT_ID>`, Client Secret em branco, Scope `openid` (e somente outros necessários), Callback URL igual à registrada no app client, Code Challenge Method `SHA-256`. Os nomes/posições dos campos podem variar entre versões do Postman; valide que ele realmente envia PKCE. Use o botão para obter novo token e autentique um usuário de teste.

**Token a usar:** configure o método REST Cognito authorizer sem authorization scopes para aceitar ID token. Para configurar OAuth scopes no método, envie um access token compatível com os scopes; não assuma que um ID token satisfará método com scopes. Na aba de token do Postman, escolha explicitamente o token apropriado e confirme que a requisição envia `Authorization: Bearer ...`. Nunca exponha token em screenshots ou logs.

## 12. Parametrização da API e armazenamento

Crie tabela `Records` com chave primária composta: partition key `userId` tipo String; sort key `itemId` tipo String. Billing mode conforme carga e orçamento. O índice `status-index` é opcional; se criado, inclua sempre a identidade do usuário na chave/consulta de forma que uma consulta não cruze usuários. Um GSI que permita varrer todos os usuários por status não deve ser usado para entregar dados sem filtro de ownership.

Crie função `RecordsApiFunction` com handler `lambda_function.lambda_handler`, arquitetura e runtime suportados. Configure variável de ambiente `TABLE_NAME=Records`. A role de execução precisa de logs CloudWatch e somente as ações DynamoDB estritamente necessárias sobre o ARN da tabela (por exemplo, `GetItem`, `PutItem`, `DeleteItem`, `Query`); adicione `UpdateItem` apenas se implementado. Restrinja a política ao recurso da tabela e, quando aplicável, ao índice usado. Não conceda `dynamodb:*` ou `Resource: *` em produção.

## 13. Exemplos de requisição e respostas

Criar registro:

```http
POST <API_BASE_URL>/records
Authorization: Bearer <ID_TOKEN_OU_ACCESS_TOKEN_CONFORME_METODO>
Content-Type: application/json

{"itemId":"<ITEM_ID>\u003e","title":"Exemplo","status":"open"}
```

`userId` não é campo aceito como autoridade, mesmo que o cliente o envie. Resposta esperada `201` com o registro criado e `userId` correspondente ao `sub` autenticado, ou omissão dessa chave na resposta se a política de exposição assim determinar.

Listagem: `GET <API_BASE_URL>/records` deve responder `200` e somente itens do usuário atual. Obter: `GET <API_BASE_URL>/records/<ITEM_ID>` responde `200` para item próprio e `404` para ausente/alheio. Excluir: `DELETE <API_BASE_URL>/records/<ITEM_ID>` responde `204` para item próprio; ausente/alheio deve seguir política consistente sem revelar existência.

Exemplo de evento ilustrativo, apenas para compreender o proxy REST (não use como prova criptográfica):

```json
{
  "httpMethod": "GET",
  "path": "/records",
  "requestContext": {
    "authorizer": {
      "claims": {
        "sub": "<VALIDATED_USER_SUB>",
        "iss": "https://cognito-idp.<REGION>.amazonaws.com/<USER_POOL_ID>"
      }
    }
  }
}
```

`principalId` pode existir como atributo distinto do contexto de autorização; não substitui o mapa `claims`. O código exige `claims.sub` e falha fechado se ausente.

## 14. AWS CLI completo (quando pertinente)

CLI é útil para verificar recursos e criar a tabela; para configuração OAuth do app client/domínio, use o console ou implemente infraestrutura como código revisada. Abaixo, `REGION` é ilustrativa e nomes/IDs são placeholders. Não execute em produção sem revisar custo, políticas e estado dos recursos.

```bash
export AWS_PROFILE='<AWS_PROFILE_CONFIGURADO>'
export AWS_REGION='us-east-1'
export TABLE_NAME='Records'
aws dynamodb create-table \
  --profile "$AWS_PROFILE" --region "$AWS_REGION" \
  --table-name "$TABLE_NAME" \
  --attribute-definitions AttributeName=userId,AttributeType=S AttributeName=itemId,AttributeType=S \
  --key-schema AttributeName=userId,KeyType=HASH AttributeName=itemId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
aws dynamodb wait table-exists --profile "$AWS_PROFILE" --region "$AWS_REGION" --table-name "$TABLE_NAME"
aws dynamodb describe-table --profile "$AWS_PROFILE" --region "$AWS_REGION" --table-name "$TABLE_NAME" \
  --query 'Table.{Name:TableName,Status:TableStatus,Keys:KeySchema}'
```

`create-table` define chave composta e cobrança sob demanda; `wait` aguarda estado ativo; `describe-table` valida nome, status e chaves. Resultado esperado: `ACTIVE`, `userId` HASH e `itemId` RANGE. Se `ResourceInUseException`, tabela já existe: inspecione-a e não a apague. Se `AccessDeniedException`, revise IAM. Se configuração de billing incompatível com uma tabela já existente, não recrie sem plano de migração.

Para verificar runtime atualmente suportado, use a página oficial indicada nas referências; não trate este comando como substituto de conferência regional. Empacote o código abaixo como `lambda_function.py`, crie ZIP a partir da pasta de build e configure role/variáveis/integração por console ou IaC revisada. O comando de criação de Lambda depende do ARN da role e do ZIP e, isoladamente, não configura authorizer nem permissão de invocação do API Gateway; por isso não se apresenta como implantação completa.

## 15. Código comentado da Lambda

O código implementa GET/POST `/records`, GET/DELETE `/records/{id}` em Lambda proxy REST. Valide ainda os campos e regras de domínio específicas antes de produção. Usa `Query` com partition key, nunca `Scan` para esta listagem.

```python
# lambda_function.py
import json
import os
from decimal import Decimal
from uuid import uuid4

import boto3
from botocore.exceptions import ClientError

TABLE_NAME = os.environ["TABLE_NAME"]
ddb = boto3.resource("dynamodb")
table = ddb.Table(TABLE_NAME)


def json_safe(value):
    """Converte Decimal retornado pelo DynamoDB sem falhar no json.dumps."""
    if isinstance(value, Decimal):
        # DynamoDB pode conter inteiros ou decimais. Evita perda silenciosa
        # convertendo inteiro exato em int e os demais em float; se a precisão
        # decimal exata for requisito, serializar como string ou definir contrato.
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    return value


def response(status, payload=None):
    body = "" if payload is None else json.dumps(json_safe(payload), ensure_ascii=False)
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
        },
        "body": body,
    }


def lambda_handler(event, context):
    # Em REST API + Cognito User Pools + Lambda proxy, claims validadas
    # ficam em requestContext.authorizer.claims. Não confie em userId do request.
    authorizer = (event.get("requestContext") or {}).get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    user_id = claims.get("sub")
    if not user_id:
        # Falha fechada; não tente derivar identidade de principalId/body/query.
        return response(401, {"message": "Unauthorized"})

    method = event.get("httpMethod", "")
    path_params = event.get("pathParameters") or {}

    try:
        if method == "GET" and not path_params.get("id"):
            result = table.query(
                KeyConditionExpression="userId = :uid",
                ExpressionAttributeValues={":uid": user_id},
            )
            return response(200, {"items": result.get("Items", [])})

        if method == "POST" and not path_params.get("id"):
            raw_body = event.get("body") or "{}"
            body = json.loads(raw_body)
            if not isinstance(body, dict):
                return response(400, {"message": "Body must be a JSON object"})
            # Rejeita userId fornecido para evitar ambiguidade; mesmo sem rejeição,
            # nunca seria usado. itemId pode ser gerado quando omitido.
            if "userId" in body:
                return response(400, {"message": "userId is assigned from the authenticated identity"})
            item_id = body.get("itemId") or str(uuid4())
            if not isinstance(item_id, str) or not item_id.strip():
                return response(400, {"message": "itemId must be a non-empty string"})
            item = {
                "userId": user_id,
                "itemId": item_id,
                "title": body.get("title", ""),
                "status": body.get("status", "open"),
            }
            # Impede sobrescrita acidental de chave já existente na partição.
            table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)",
            )
            return response(201, item)

        item_id = path_params.get("id")
        if method == "GET" and item_id:
            result = table.get_item(Key={"userId": user_id, "itemId": item_id})
            item = result.get("Item")
            return response(200, item) if item else response(404, {"message": "Not found"})

        if method == "DELETE" and item_id:
            # Condition garante ownership mesmo se lógica/entrada mudar no futuro.
            table.delete_item(
                Key={"userId": user_id, "itemId": item_id},
                ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
            )
            return response(204)

        return response(404, {"message": "Not found"})

    except json.JSONDecodeError:
        return response(400, {"message": "Invalid JSON"})
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        # Item inexistente/alheio: mesma resposta, sem revelar existência.
        return response(404, {"message": "Not found"})
    except ClientError:
        # Registre detalhes técnicos somente em log protegido; não os retorne.
        print("DynamoDB operation failed")
        return response(500, {"message": "Internal server error"})
```

Nota: `float` pode não preservar precisão decimal arbitrária. Se o domínio exige exatidão, defina contrato JSON explícito (por exemplo, string decimal) em vez de converter para float. Em produção, acrescente validação de tamanho e campos permitidos, limites de paginação (`LastEvaluatedKey`), idempotência quando necessária, logs estruturados com request ID e tratamento de throttling. Não retorne exceções internas.

Para operação DELETE condicional, o caminho usa a própria chave composta do usuário, portanto uma tentativa com ID de outro usuário não encontra sua partição. A condition é uma defesa adicional. Controle HTTP CORS, se necessário, separadamente; CORS não é autorização.

## 16. Configuração pelo console

1. Em **Lambda**, crie `RecordsApiFunction`, selecione runtime Python atualmente suportado (Python 3.12 somente se confirmado) e role de execução restrita. Configure `TABLE_NAME=Records`, publique o código e teste com evento proxy contendo `requestContext.authorizer.claims.sub` de teste e `httpMethod`/`pathParameters` adequados. Um evento fabricado testa lógica, não valida token.
2. Em **API Gateway**, crie uma **REST API**. Crie recurso `/records` e métodos GET/POST; crie recurso filho `/{id}` e métodos GET/DELETE. Para cada método, escolha autorização Cognito User Pools e selecione o pool correto. Deixe scopes OAuth vazios se o teste será com ID token; se definir scopes, use access token e scopes compatíveis.
3. Selecione Lambda proxy integration para `RecordsApiFunction`, região correta e conceda permissão de invocação ao API Gateway. Use console para adicionar a permissão (ou IaC). A role de execução da Lambda e a permissão de invocação do serviço API Gateway são permissões distintas.
4. Configure request validator e modelos JSON para validação de parâmetros/corpo onde aplicável; mantenha validação de domínio também na Lambda. Configure respostas/CORS só quando exigido pelos clientes.
5. Faça **Deploy API** para uma stage, por exemplo `<STAGE>`. Sem deploy, alterações de método/authorizer podem não estar publicadas. Copie Invoke URL e verifique que termina com o caminho da stage antes de `/records`.
6. Se atualizar authorizer ou método, faça novo deploy à stage e repita testes.

## 17. Integrações e formato de evento

Com Lambda proxy REST, API Gateway encaminha método, caminho, cabeçalhos, query, body e `requestContext`. Para Cognito User Pools authorizer, claims validadas estão em `event.requestContext.authorizer.claims`. Os scopes, quando configurados no método, alteram o tipo de token que deve ser apresentado (access token para método com OAuth scopes; ID token quando nenhum scope está configurado). O formato difere de HTTP API JWT authorizer; não transplante código baseado em `requestContext.authorizer.jwt.claims` de HTTP API.

A integração precisa de (a) autorização do método no API Gateway para chamar a Lambda e (b) role Lambda para chamar DynamoDB. São relações IAM diferentes. Gateway request validation reduz requisições malformadas, mas não substitui checagem de negócio, autorização por item, nem validação dos campos na função.

## 18. Segurança

- Extraia `sub` somente de claims fornecidas pelo authorizer em `requestContext.authorizer.claims`; não aceite `userId` do body, URL, query, header nem `principalId` como substituto implícito.
- Para cada acesso, inclua `userId` na chave DynamoDB. Nunca faça `Scan` de toda a tabela para servir listagem de usuário. Índices globais e consultas precisam preservar isolamento.
- Use PKCE S256 e app client público sem segredo no Postman. Restringa callback URLs e scopes, use HTTPS, expiração/revogação conforme configuração Cognito e fluxo operacional. Não compartilhe tokens.
- Diferencie autenticação (token válido) de autorização de negócio (usuário pode acessar esse item). Cognito authorizer não decide ownership do item.
- IAM de Lambda com menor privilégio; logs sem tokens, senhas ou payload sensível. Habilite criptografia e retenção apropriada conforme política da organização.
- Configure throttling/quotas, alarmes, proteção contra abuso e controles de custo. Request validation e limites de entrada não substituem autorização.
- Token inválido deve ser rejeitado no gateway. Não decodifique JWT e confie nele sem verificação de assinatura/issuer/audience; neste desenho, deixe validação de entrada ao authorizer gerenciado.
- Em produção, defina gestão de usuários, recuperação, MFA/políticas e resposta a incidentes conforme risco. Laboratório deve usar usuários fictícios e recursos descartáveis, sem dados reais.

## 19. Testes com Postman

Crie Environment com variáveis `<API_BASE_URL>`, `<ITEM_ID>` e token armazenado de forma segura/local, nunca em export compartilhado. Em cada request, selecione Authorization → Bearer Token (ou OAuth 2.0 token configurado) e confirme o cabeçalho enviado.

Matriz mínima, com dois usuários distintos A e B:

| Teste | Ação | Esperado |
|---|---|---|
| Autenticação | GET `/records` sem Authorization | rejeição pelo gateway (normalmente 401) |
| Token inválido/expirado | GET `/records` com token alterado/expirado | rejeição; Lambda não deve receber chamada autenticada |
| Criação válida | A POST com title/status/itemId, sem userId | 201; DynamoDB `userId` igual a `sub` de A |
| Spoofing | A POST incluindo `userId` de B | 400 pelo exemplo; em todo caso nunca grava na partição B |
| Listagem | A GET `/records` | só A vê itens próprios |
| Isolamento | B GET `/records/<ITEM_ID_A>` | 404, sem dado de A |
| Exclusão | A DELETE próprio; depois GET próprio | 204 e em seguida 404 |
| Método/entrada | JSON malformado, ID vazio, método não configurado | 400/404 ou rejeição do gateway conforme configuração; nunca 500 por entrada previsível |
| Token correto para scopes | método sem scopes + ID token; método com scopes + access token adequado | autorização conforme configuração; testar ambos apenas se ambos os modos forem usados |

Valide CloudWatch para confirmar que chamadas sem token/ inválidas são recusadas antes da função, sem registrar token. Para propriedade, consulte a tabela com credenciais administrativas de teste e confirme chave composta. O teste local do Lambda não prova autenticação gerenciada real.

## 20. Validação ponta a ponta

1. No Cognito, confirme pool, client ID, domínio, grant Authorization Code, callback exato, PKCE e escopos.
2. No Postman, obtenha token novo por login interativo e inspecione apenas metadados não secretos; não cole token em ferramenta pública.
3. Confirme método REST configurado com Cognito User Pools authorizer e scopes coerentes com o tipo de token.
4. Confirme deploy/stage, Invoke URL HTTPS, integração proxy e permissão API Gateway → Lambda.
5. Confirme no log de teste que `claims.sub` está presente; não imprima todas as claims em produção.
6. Faça POST e confira que `userId` persistido corresponde ao `sub`; faça testes A/B de isolamento.
7. Confirme resposta JSON de item com `Decimal` convertida segundo contrato e ausência de erro de serialização.
8. Execute novamente sem token, com token inválido, ID alheio e body spoofed; todos devem falhar fechados.

## 21. Troubleshooting

| Sintoma | Causa provável | Correção |
|---|---|---|
| 401 do API Gateway | token ausente, expirado, incorreto, issuer/pool errado ou formato Bearer incorreto | obter token novo do pool configurado; verificar header e região/pool; confirmar token apropriado |
| 403 | token não satisfaz scope/autorização do método ou recurso/política | conferir OAuth scopes e usar access token com scope exigido; verificar método/stage e política |
| `claims` ausente | método sem authorizer, integração não proxy, evento de teste incompleto, configuração publicada diferente | habilitar Cognito User Pools authorizer, proxy integration, redeploy e inspecionar evento protegido |
| `sub` ausente | token/claims não compatíveis ou teste fabricado incorreto | falhar fechado; conferir User Pool e token, não recorrer a body ou `principalId` |
| 500 em chamada válida | role DynamoDB insuficiente, nome de tabela/região errados, erro de código | revisar CloudWatch sem expor dados; conferir `TABLE_NAME`, role e ARN da tabela |
| Lambda não invocada | permissão de resource policy ausente ou integração/stage errados | conceder invoke ao API Gateway para source ARN correto e redeploy |
| Tabela não encontrada | `TABLE_NAME` ou região incorretos | conferir ambiente Lambda e região/ARN da tabela |
| `Decimal is not JSON serializable` | número do SDK passado diretamente ao serializer | aplicar conversão controlada e definir precisão no contrato |
| Postman não retorna token | callback não cadastrado, domínio/grant incorretos, PKCE ausente ou redirect mismatch | conferir callback literal em Postman e Cognito, domínio e grant; usar PKCE S256 |
| A consegue ler dados de B | aplicação usa userId fornecido pelo cliente, Scan ou GSI sem isolamento | corrigir para `sub` validado e chave/consulta restrita; suspender deploy até teste A/B passar |
| alterações não aparecem | stage não redeployada | fazer deploy da REST API à stage e validar Invoke URL |

## 22. Boas práticas

Mantenha infraestrutura como código versionada e revisada; separe ambientes e pools; use app clients distintos por consumidor; evite segredo em cliente público; minimize claims e escopos; aplique schemas de validação e allowlist de campos; use paginação com limites; faça respostas de objeto alheio e inexistente indistinguíveis; configure alarmes para 4xx/5xx, throttling e erros de Lambda; atualize runtimes/dependências segundo ciclo de suporte vigente. Adote testes automatizados de autorização por usuário na pipeline. Não inclua token bruto em logs ou relatório de testes.

## 23. Operação e diferenças entre laboratório e produção

**Laboratório:** conta/ambiente isolado, tabela e usuários fictícios, callback de teste explicitamente cadastrado, recursos com limites e remoção consciente. Não deixe endpoint ou client de teste aberto sem necessidade.

**Produção:** domínio/callback sob controle, TLS e DNS apropriados, infraestrutura reproduzível, IAM mínimo, criptografia/backup e retenção adequados, alarmes e dashboards, quotas/throttling, auditoria, resposta a incidentes, rotação/revisão de configurações e processo de atualização de runtime. Defina política de pagination, idempotência, retenção e exclusão de usuário/dados. Mudanças em authorizer, método, scopes ou integração devem passar por teste e redeploy controlado.

## 24. Checklist de entrega

- [x] Região e runtime confirmados como suportados no momento; placeholders substituídos somente em ambiente local.
- [x] User Pool e app client público sem segredo, Authorization Code + PKCE S256 e callback exato.
- [x] Token compatível: ID token sem scopes no método; access token quando OAuth scopes estiverem configurados.
- [x] REST API (não HTTP API), Cognito User Pools authorizer, Lambda proxy e stage implantada.
- [x] `RecordsApiFunction` tem `TABLE_NAME=Records`, logs e role de menor privilégio.
- [x] Tabela `Records` tem `userId` String HASH e `itemId` String RANGE.
- [x] Lambda obtém `userId` exclusivamente de `requestContext.authorizer.claims.sub` e falha fechado.
- [x] GET/POST/GET por ID/DELETE usam chave composta própria; nenhum Scan para listagem.
- [x] `userId` do cliente rejeitado/ignorado, nunca confiado; teste A/B de ownership passou.
- [x] Sem token, token inválido/expirado e scopes insuficientes rejeitados.
- [x] Decimal tratado com contrato explícito; tokens e dados sensíveis ausentes dos logs.
- [x] Validação de entrada, alarmes, throttling, deploy e documentação operacional revisados.

## 25. Referências oficiais

- Cognito — OAuth 2.0 grants:
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/federation-endpoints.html
<br>

- Cognito — app clients e configuração de login:
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-settings-client-apps.html
<br>

- Cognito — authorization endpoint:
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html
<br>

- Cognito — token endpoint:
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/token-endpoint.html
<br>

- API Gateway REST — Cognito User Pools authorizer:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

- API Gateway REST — Lambda proxy integration:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

- API Gateway — evento de proxy Lambda:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

- Lambda — runtimes:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

- DynamoDB — chaves primárias:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html
<br>

- Boto3 — Query:
<br>https://docs.aws.amazon.com/boto3/latest/reference/services/dynamodb/table/query.html
<br>

- Postman — OAuth 2.0:
<br>https://learning.postman.com/docs/sending-requests/authorization/oauth-20/

- Postman — configurar authorization:
<br>https://learning.postman.com/docs/sending-requests/authorization/authorization/
<br>

Consulte as páginas vigentes antes de implantar: nomes e disponibilidade de runtimes, capacidades do console e detalhes de configuração podem mudar. Este capítulo não substitui revisão de segurança, requisitos legais ou documentação regional.

## 26. Conclusão

A integração segura separa responsabilidades: Cognito autentica, o Cognito User Pools authorizer da **REST API** valida o token, e `RecordsApiFunction` autoriza cada operação de negócio usando `sub` obtido de `requestContext.authorizer.claims`. Ao incluir esse valor como partition key em toda operação DynamoDB, a API evita confiar na identidade alegada pelo cliente e aplica ownership mesmo para IDs de registros. A validação decisiva é ponta a ponta: PKCE e token correto, método/stage publicado, integração proxy funcional e testes negativos entre dois usuários distintos.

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
