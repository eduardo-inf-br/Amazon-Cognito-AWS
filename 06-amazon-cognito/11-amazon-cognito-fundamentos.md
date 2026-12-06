# Capítulo 11 — Amazon Cognito: fundamentos de autenticação

## 1. Título

**Amazon Cognito: fundamentos de autenticação** — capítulo independente para implementar autenticação e autorização de acesso a uma API REST Serverless com Amazon Cognito User Pool, API Gateway REST API, AWS Lambda em Python, DynamoDB e Postman.

## 2. Objetivos

Ao final, você deverá conseguir distinguir autenticação (AuthN) de autorização (AuthZ), selecionar User Pool ou Identity Pool conforme a necessidade, compreender usuários, grupos e app clients, escolher um fluxo OAuth 2.0/OIDC, reconhecer access, ID e refresh tokens e proteger as rotas `/records` e `/records/{id}` por meio do autorizador tradicional Cognito User Pools da REST API.

O capítulo também estabelece um modelo seguro de autorização de negócio: a Lambda extrai `userId` da claim `sub` que o API Gateway recebeu após validar o token, ignora qualquer `userId` enviado pelo cliente e limita cada operação ao proprietário do registro.

## 3. Pré-requisitos

Você precisa de uma conta AWS com permissões administrativas ou, preferencialmente, permissões IAM limitadas para criar e consultar Cognito User Pools, API Gateway REST APIs, funções Lambda, roles e tabela DynamoDB. Para executar os exemplos CLI, instale e configure AWS CLI v2, selecione uma região e use credenciais temporárias ou um perfil autorizado. Consulte `aws sts get-caller-identity` para confirmar a identidade.

Tenha familiaridade básica com HTTP, JSON, Python e Postman. Os identificadores abaixo são deliberadamente placeholders; substitua-os por valores de laboratório próprios e nunca publique tokens ou segredos.

Convenções usadas neste capítulo: região `us-east-1`; pool `<USER_POOL_ID>`; app client público `<APP_CLIENT_ID>`; domínio `<COGNITO_DOMAIN>`; API `<API_ID>`; tabela `Records`; chave de partição string `userId`; chave de ordenação string `itemId`; GSI opcional `status-index`; Lambda `RecordsApiFunction`. Nenhuma credencial real é incluída.

## 4. Introdução

Amazon Cognito User Pools é um diretório de usuários e provedor OIDC que autentica pessoas e emite tokens. API Gateway REST API pode validar tokens do User Pool com um autorizador `COGNITO_USER_POOLS`. O autorizador controla a entrada na API; Lambda continua responsável por regras de domínio, como propriedade do registro. [1] [2]

O fluxo conceitual é: usuário autentica-se no Cognito; o cliente recebe tokens; envia um token no cabeçalho `Authorization`; API Gateway valida-o antes da integração; Lambda obtém claims do contexto de autorização e acessa DynamoDB com a identidade validada.

## 5. Conceitos

**AuthN e AuthZ.** AuthN determina quem é o principal que apresentou credenciais válidas. AuthZ determina o que esse principal pode fazer. Token válido permite passar a verificação de entrada, mas não autoriza automaticamente acesso a todos os registros.

**User Pool.** Diretório e provedor de identidade OIDC. Gerencia cadastro, confirmação, autenticação, federação, MFA e emissão de tokens de usuário. Em geral, é a escolha necessária para autenticar usuários que chamarão uma API. [1]

**Identity Pool.** Permite obter credenciais temporárias da AWS para chamadas a serviços AWS, com políticas IAM e provedores de identidade aceitos. Não é substituto do autorizador Cognito User Pools na API REST. Para este desenho, a Lambda acessa DynamoDB com sua execution role e o cliente não recebe credenciais AWS. [1]

**Usuário e `sub`.** Cada usuário autenticado tem uma claim `sub`, identificador estável do sujeito dentro do User Pool. Para o modelo deste manual, o valor de `sub` é a chave `userId` da tabela. Não use e-mail ou nome de usuário como chave de propriedade: podem mudar ou não ser únicos entre pools.

**Grupos.** Grupos do User Pool podem ser refletidos em claims como `cognito:groups` nos tokens e podem ser úteis para categorias amplas de usuários. Grupos não substituem a verificação de ownership de cada item. Não aceite uma alegação de grupo enviada no corpo ou cabeçalho arbitrário.

**App client.** Representa uma aplicação que interage com o User Pool e controla configurações como fluxos, OAuth, scopes, callbacks e segredo de cliente. Aplicativos executados em navegador, celular ou Postman de laboratório são clientes públicos: não conseguem guardar um segredo com segurança. Use app client sem segredo para esses casos. Segredo cabe apenas em cliente confidencial controlado no servidor e nunca deve ser incorporado em app distribuído.

**OAuth 2.0 e OIDC.** OAuth 2.0 delega autorização por tokens e scopes. OIDC é uma camada de identidade sobre OAuth 2.0 e define, entre outros elementos, o ID token. Um token JWT é assinado; não é criptografado por padrão. Decodificar seu conteúdo não equivale a validar assinatura, emissor, audiência e validade.

**Tokens.** ID token comunica claims de identidade e é destinado ao cliente OIDC. Access token representa autorização e pode carregar scopes; deve ser usado para acessar APIs protegidas por scopes. Refresh token é credencial de longo prazo para obter novos tokens conforme a configuração e validade, não deve ser enviado à API de registros. A duração e as claims dependem da configuração do User Pool e app client. [3] [4] [5]

### Matriz de tokens na REST API

No autorizador tradicional `COGNITO_USER_POOLS` da API Gateway **REST API**, método sem authorization scopes valida um ID token. Quando o método está configurado com authorization scopes OAuth, o autorizador valida um access token com scope correspondente. Isso é diferente do JWT authorizer de API Gateway **HTTP API**; não misture as configurações ou formatos de evento. [2]

## 6. Arquitetura

```mermaid
sequenceDiagram
    actor U as Usuário
    participant C as Cliente / Postman
    participant P as Cognito User Pool
    participant G as API Gateway REST API
    participant L as RecordsApiFunction
    participant D as DynamoDB Records
    U->>C: Inicia autenticação
    C->>P: Fluxo OAuth/OIDC ou SDK
    P-->>C: ID/access token (+ refresh token conforme fluxo)
    C->>G: HTTPS + Authorization: Bearer <token>
    G->>G: Cognito User Pools authorizer valida token
    G->>L: Proxy event com authorizer.claims
    L->>L: sub validado -> userId; aplicar ownership
    L->>D: Consultar/escrever por userId e itemId
    D-->>L: Resultado
    L-->>C: Resposta HTTP JSON
```

Para chamadas de registros de usuário no laboratório, método sem scopes aceita ID token. Em um desenho OAuth com scopes, defina scopes em um resource server e configure scopes exigidos nos métodos; o cliente então apresenta access token. Escolha uma estratégia consistente por método. [2] [3]

## 7. Componentes

1. **Cognito User Pool:** diretório, política de cadastro, método de autenticação e emissão de tokens.
2. **App client:** configuração de fluxo do cliente. Um app client público não possui segredo.
3. **API Gateway REST API:** recursos `/records` e `/records/{id}`, métodos HTTP, integração Lambda proxy, autorizador User Pools e deployment em stage.
4. **RecordsApiFunction:** valida o contexto de identidade fornecido pelo API Gateway, aplica regras de ownership e converte tipos DynamoDB para JSON.
5. **DynamoDB `Records`:** chave composta `userId` (partition key, string) e `itemId` (sort key, string); opcionalmente GSI `status-index` para consultas por estado com partition key `status` e sort key apropriada ao acesso planejado.
6. **Postman:** obtém token conforme o fluxo configurado e chama a API com `Authorization: Bearer <TOKEN>`.

A Lambda deve ter execution role com permissões mínimas para as ações DynamoDB necessárias e restritas ao ARN da tabela. Não conceda acesso direto a DynamoDB ao app client só porque há Identity Pool.

## 8. Requisitos

O User Pool, API REST API, função e tabela devem operar na região prevista, ou o autorizador precisa referenciar o pool na região em que ele existe. Os endpoints são HTTPS. Configure CORS se houver navegador; CORS não é autenticação nem substitui autorização.

A tabela deve usar strings para `userId` e `itemId`. Criações sempre gravam `userId` extraído de `sub`. Leituras, atualizações e exclusões usam ambos os valores de chave, não somente `itemId`. Se existe um GSI `status-index`, suas consultas também precisam filtrar/validar a propriedade do usuário, ou o desenho do índice deve incorporar a identidade na chave para restringir a consulta. O GSI é opcional e não deve ser usado para contornar ownership.

O runtime Python 3.12 pode ser usado somente se estiver disponível e suportado no momento da criação da função. Antes do deploy, verifique runtimes atualmente suportados na documentação AWS e na região/serviço; não presuma que a disponibilidade permanece constante. [10]

## 9. Preparação

Defina variáveis locais no shell, substituindo cada placeholder pelos identificadores do seu ambiente:

```bash
export AWS_REGION='us-east-1'
export USER_POOL_ID='<USER_POOL_ID>'
export APP_CLIENT_ID='<APP_CLIENT_ID>'
export API_ID='<API_ID>'
export API_ROOT_RESOURCE_ID='<API_ROOT_RESOURCE_ID>'
export RECORDS_RESOURCE_ID='<RECORDS_RESOURCE_ID>'
export RECORD_ID_RESOURCE_ID='<RECORD_ID_RESOURCE_ID>'
export COGNITO_AUTHORIZER_ID='<COGNITO_AUTHORIZER_ID>'
export STAGE_NAME='<STAGE_NAME>'
export ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
```

`AWS_REGION` escolhe a região; IDs identificam recursos já criados. Confira os valores sem imprimir tokens/segredos:

```bash
aws sts get-caller-identity
aws cognito-idp describe-user-pool --user-pool-id "$USER_POOL_ID" --region "$AWS_REGION"
aws apigateway get-rest-api --rest-api-id "$API_ID" --region "$AWS_REGION"
```

Resultado esperado: identidade AWS autorizada e metadados do pool/API. `ResourceNotFoundException` geralmente indica ID ou região incorreta; `AccessDenied` indica falta de permissão IAM. `aws --version` deve indicar AWS CLI v2 para os comandos contemporâneos deste guia.

## 10. Instalação

Não há biblioteca Python obrigatória para ler claims do evento gerado por API Gateway Cognito authorizer. Para código local com acesso ao DynamoDB, o runtime Lambda inclui boto3, mas testes locais podem instalar a versão compatível em um ambiente virtual. Para validação independente de JWT em serviços que recebem tokens fora do API Gateway, instale e mantenha uma biblioteca JWT confiável, valide assinatura usando JWKS e confira issuer, audience/client, token_use e expiração. Não implemente validação criptográfica manual.

Postman pode ser usado no aplicativo desktop ou web. O fluxo Authorization Code com PKCE depende de callback registrado; configure a URL de callback exibida pelo Postman conforme sua interface e mantenha a mesma URL no app client.

## 11. Configuração

No User Pool, decida se usuários podem se registrar publicamente ou serão criados por administrador. Habilite cadastro público apenas se for realmente desejado. Defina atributos obrigatórios, verificação de e-mail/telefone, MFA, recuperação de conta, política de senha e proteção contra abuso conforme o risco e as necessidades do produto. Essas decisões afetam a experiência, notificações, suporte e segurança.

No app client, habilite apenas os fluxos necessários. Cliente interativo público: Authorization Code com PKCE, sem client secret. Serviço máquina-a-máquina confidencial: client credentials, segredo armazenado em cofre e scopes próprios; não representa uma pessoa nem dá automaticamente contexto `sub` de usuário.

Configure domínio Cognito para endpoints OAuth/managed login, callbacks HTTPS registrados e sign-out URLs conforme necessário. O endpoint de autorização é `https://<COGNITO_DOMAIN>/oauth2/authorize`; endpoint de token é `https://<COGNITO_DOMAIN>/oauth2/token`. `<COGNITO_DOMAIN>` é placeholder, podendo representar o domínio prefixado ou domínio customizado configurado no pool. Nunca use callback genérico não registrado em produção.

Na API REST, crie o autorizador de tipo Cognito User Pools e associe o User Pool. Configure métodos para usar esse autorizador. Sem scopes, forneça ID token; com scopes OAuth configurados no método, forneça access token e scope exigido. Após alterações, crie novo deployment para o stage.

## 12. Parametrização

Adote nomes separados por ambiente para User Pool, app client, API, tabela e stage. Mantenha segredo OAuth fora de variáveis de ambiente distribuídas ao cliente. Secretos de clientes confidenciais devem usar armazenamento apropriado, rotação e controles de acesso. Não coloque access, ID ou refresh token em logs, tickets, coleções compartilhadas ou screenshots.

No Postman, use variáveis `baseUrl`, `clientId`, `token` e, em laboratório apenas, `userPoolDomain`. Não sincronize secret ou token para workspace compartilhado. `baseUrl` terá formato `https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE_NAME>`; o host não é endereço real.

## 13. Exemplos

### Authorization Code com PKCE

Fluxo indicado para app público interativo. O cliente redireciona o usuário para o authorization endpoint com `response_type=code`, client ID, callback permitido, scopes e `code_challenge`/método; após autenticação e consentimento aplicável, recebe um código na callback e troca-o por tokens usando o `code_verifier`. Cognito documenta endpoints, parâmetros e fluxos suportados. [6]

Exemplo meramente esquemático de URL, sem valor utilizável:

```text
https://<COGNITO_DOMAIN>/oauth2/authorize?response_type=code&client_id=<APP_CLIENT_ID>&redirect_uri=<URL_CALLBACK_CODIFICADA>&scope=openid%20<RESOURCE_SCOPE>&code_challenge=<PKCE_CHALLENGE>&code_challenge_method=S256&state=<VALOR_ALEATORIO>
```

Use `state` aleatório e valide o retorno. Não copie esse exemplo sem codificar a callback e gerar challenge/verifier de forma segura. O ID token pode servir à REST API sem scopes; para scope OAuth na REST API, utilize o access token correspondente.

### Autenticação de usuário por SDK/API

Cognito também oferece fluxos de autenticação por API/SDK, como `USER_SRP_AUTH` e `USER_PASSWORD_AUTH`, conforme opções habilitadas no app client. SRP evita transmitir a senha em texto simples pelo protocolo de autenticação, enquanto `USER_PASSWORD_AUTH` envia credenciais ao serviço em TLS; a adequação depende do cliente e do modelo de ameaça. Challenge MFA/NEW_PASSWORD_REQUIRED pode exigir etapas adicionais. Ative somente os fluxos necessários. [7]

### Client credentials

Fluxo OAuth para autorização máquina-a-máquina quando o app client confidencial e os scopes de resource server estão configurados. O resultado é access token para escopos de aplicação; não use como se fosse identidade de usuário para atribuir registros a `sub`. Cognito documenta client credentials como fluxo M2M. [8]

### Rotas de registros

- `GET /records`: retornar somente registros cujo `userId` seja o `sub` autorizado.
- `POST /records`: gerar `itemId` no servidor (ou validar formato fornecido), gravar `userId` a partir de `sub`; rejeitar/ignorar `userId` do corpo de modo explícito.
- `GET /records/{id}`: chave de consulta `{userId: sub, itemId: id}`; tratar item ausente ou de outro proprietário como não encontrado.
- `PUT /records/{id}` e `DELETE /records/{id}` (se implementados): aplicar condição de chave composta/ownership; jamais atualizar por `itemId` sem `userId` validado.

## 14. CLI completo quando pertinente

A CLI é útil para verificar configuração e associar um autorizador a métodos já existentes. Criar toda a infraestrutura Cognito/OAuth/API exclusivamente por CLI exige muitos parâmetros dependentes de produto, callbacks e atributos; para o primeiro laboratório, crie o pool e app client no Console conforme a seção 16, e use os comandos abaixo para autorizar a REST API existente. A criação do autorizador não ativa automaticamente o método, nem publica alterações.

### Criar autorizador Cognito para REST API

```bash
aws apigateway create-authorizer \
  --rest-api-id "$API_ID" \
  --name 'RecordsCognitoAuthorizer' \
  --type COGNITO_USER_POOLS \
  --provider-arns "arn:aws:cognito-idp:${AWS_REGION}:${ACCOUNT_ID}:userpool/${USER_POOL_ID}" \
  --identity-source 'method.request.header.Authorization' \
  --region "$AWS_REGION"
```

`--type` escolhe o autorizador tradicional Cognito User Pools da REST API. `--provider-arns` aponta para o pool; `--identity-source` lê o token do cabeçalho Authorization. Guarde o `id` retornado como `COGNITO_AUTHORIZER_ID`. Verifique com `aws apigateway get-authorizers --rest-api-id "$API_ID" --region "$AWS_REGION"`. Se falhar por ARN inválido, confirme account, região e pool; se der AccessDenied, ajuste IAM.

### Associar aos métodos existentes

Sem scopes OAuth, configure método sem authorization scopes para uso de ID token:

```bash
aws apigateway update-method \
  --rest-api-id "$API_ID" \
  --resource-id "$RECORDS_RESOURCE_ID" \
  --http-method GET \
  --patch-operations "op=replace,path=/authorizationType,value=COGNITO_USER_POOLS" "op=replace,path=/authorizerId,value=${COGNITO_AUTHORIZER_ID}" \
  --region "$AWS_REGION"
```

Repita para `POST /records` e os métodos no recurso `/records/{id}`, substituindo `--resource-id` e `--http-method` pelos IDs/métodos existentes. API Gateway usa resource IDs, não o caminho textual, nessa chamada. Para exigir scope OAuth, atualize `authorizationScopes` para scopes realmente definidos no resource server; esse método passa a exigir access token com scope. Consulte `get-method` antes/depois:

```bash
aws apigateway get-method --rest-api-id "$API_ID" --resource-id "$RECORDS_RESOURCE_ID" --http-method GET --region "$AWS_REGION"
```

### Publicar as alterações

```bash
aws apigateway create-deployment \
  --rest-api-id "$API_ID" \
  --stage-name "$STAGE_NAME" \
  --description 'Publicação do autorizador Cognito para laboratório' \
  --region "$AWS_REGION"
```

Deployment publica a configuração atual no stage. Em pipelines, prefira separar deployment de configuração e promover mudanças de forma controlada. Confirme em `get-stages` e faça uma requisição negativa sem token e uma positiva com token.

### Inspecionar metadados e clientes

```bash
aws cognito-idp describe-user-pool --user-pool-id "$USER_POOL_ID" --region "$AWS_REGION"
aws cognito-idp list-user-pool-clients --user-pool-id "$USER_POOL_ID" --region "$AWS_REGION"
aws cognito-idp describe-user-pool-client --user-pool-id "$USER_POOL_ID" --client-id "$APP_CLIENT_ID" --region "$AWS_REGION"
```

Esses comandos não exibem senhas. Ainda assim, trate outputs e logs como informações de configuração. Para chamadas CLI, use `--region` explicitamente e confirme conta/perfil antes de alterar recursos.

## 15. Código comentado quando pertinente

Exemplo de handler Python para integração proxy REST. Assume que API Gateway já validou o token com Cognito User Pools e que a tabela usa a chave composta descrita. O código demonstra GET collection, POST e GET por ID. Integre as rotas e métodos restantes conforme o contrato da API. A Lambda não decodifica nem valida JWT por conta própria aqui: confia somente no contexto de claims entregue pelo autorizador configurado.

```python
import base64
import json
import os
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

TABLE_NAME = os.environ.get("TABLE_NAME", "Records")
dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)


def json_default(value):
    """Converte Decimal DynamoDB de forma compatível com JSON."""
    if isinstance(value, Decimal):
        # Inteiro sem perda; decimal fracionário serializado como número float.
        # Para precisão financeira, prefira serialização explícita como string.
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "isBase64Encoded": False,
        "body": json.dumps(payload, default=json_default),
    }


def body_json(event):
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    return json.loads(raw)


def handler(event, context):
    # Cognito User Pools authorizer REST API proxy: claims em requestContext.authorizer.claims.
    claims = (event.get("requestContext", {}).get("authorizer", {}).get("claims") or {})
    user_id = claims.get("sub")
    if not user_id:
        # Defensivo: endpoint não deve alcançar Lambda sem autorizar.
        return response(401, {"message": "Identidade autenticada ausente"})

    method = event.get("httpMethod", "")
    path_parameters = event.get("pathParameters") or {}
    item_id = path_parameters.get("id")

    try:
        if method == "GET" and item_id is None:
            result = table.query(
                KeyConditionExpression=Key("userId").eq(user_id)
            )
            return response(200, {"items": result.get("Items", [])})

        if method == "POST" and item_id is None:
            data = body_json(event)
            # Nunca usar data["userId"]: a identidade vem exclusivamente de sub.
            item = {
                "userId": user_id,
                "itemId": str(uuid.uuid4()),
                "name": data.get("name"),
                "status": data.get("status", "open"),
            }
            if not item["name"]:
                return response(400, {"message": "Campo name obrigatório"})
            table.put_item(Item=item, ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)")
            return response(201, {"item": item})

        if method == "GET" and item_id is not None:
            result = table.get_item(Key={"userId": user_id, "itemId": item_id})
            item = result.get("Item")
            if item is None:
                # Mesmo retorno para inexistente e item alheio; não revela existência.
                return response(404, {"message": "Registro não encontrado"})
            return response(200, {"item": item})

        return response(405, {"message": "Método não suportado"})
    except json.JSONDecodeError:
        return response(400, {"message": "Corpo JSON inválido"})
    except Exception:
        # Produção: registrar requestId e exceção sanitizada, sem tokens, corpo sensível ou segredos.
        return response(500, {"message": "Erro interno"})
```

A implementação de produção deve validar schema, tipos, tamanho do corpo e campos permitidos; não deve aceitar atributos de chave ou propriedades internas arbitrárias do cliente. Para updates/deletes, use `Key={"userId": user_id, "itemId": item_id}` e condições explícitas. Trate `ConditionalCheckFailedException` conforme o contrato. A conversão `Decimal` deve refletir a precisão do domínio; `float` pode perder precisão decimal.

Em métodos com scopes OAuth, a integração proxy REST inclui claims e pode incluir scopes sob o contexto do authorizer conforme configuração; implemente verificação de scope de negócio somente com uma política deliberada. A autorização de propriedade continua separada.

## 16. Console

No Console AWS, selecione região `us-east-1` e abra Amazon Cognito. Crie um User Pool, escolha métodos de login e políticas para laboratório, configure atributos e fluxo de cadastro conforme desejado. Crie um app client público sem segredo para Postman/app cliente. Para OAuth com browser, configure domínio, Authorization Code grant, scopes `openid` e os scopes necessários, e adicione a callback do Postman como URL permitida. Só conceda scopes que a API realmente usa.

Em API Gateway, abra uma REST API, crie um autorizador Cognito User Pools, selecione o pool e defina `Authorization` como source. Associe o autorizador aos métodos `/records` e `/records/{id}`. Deixe authorization scopes vazio se o cenário escolhido for ID token. Se configurar scopes, use access token e scope adequado. Crie deployment para o stage.

Na Lambda, configure a execution role para ações mínimas como `dynamodb:Query`, `dynamodb:GetItem` e `dynamodb:PutItem`, restritas à tabela `Records` e, se necessário, ao ARN do índice. Configure `TABLE_NAME=Records`. Não exponha chaves AWS ao cliente.

## 17. Integrações

**Postman — obter token OAuth.** Na aba Authorization da collection ou request, escolha OAuth 2.0 e Configure New Token. Para Authorization Code com PKCE, informe callback registrado, Auth URL `https://<COGNITO_DOMAIN>/oauth2/authorize`, Access Token URL `https://<COGNITO_DOMAIN>/oauth2/token`, Client ID e scopes. Deixe client secret vazio para app client público. Use PKCE S256, autentique pelo browser quando disponível, conclua login e selecione Use Token. O Postman adiciona `Authorization: Bearer <TOKEN>`. A nomenclatura exata dos controles pode variar por versão; não sincronize tokens em workspace sem autorização. [9]

**Postman — chamar endpoint.** Defina `baseUrl` como `https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE_NAME>`. Faça `GET {{baseUrl}}/records`; para criação, `POST` com JSON como `{"name":"Exemplo","status":"open"}`. Não inclua `userId` como campo confiável. Confirme que resposta de criação apresenta chave `userId` igual ao `sub` do usuário autenticado.

**API Gateway → Lambda.** Use integração Lambda proxy para que o evento traga método, path, body e `requestContext.authorizer.claims`. Na integração REST Cognito, claims são acessíveis como `event.requestContext.authorizer.claims`; esse formato não é intercambiável com evento de HTTP API JWT authorizer. [2] [11]

**Lambda → DynamoDB.** A Lambda usa role IAM. O particionamento por usuário permite `Query` de todos os itens de um usuário com `userId`; consulta individual usa a chave composta. Cuidado: `Scan` seguido de filtro não é controle de acesso eficiente e pode expor dados se o filtro for omitido.

## 18. Segurança

- Exija HTTPS e um token de curta duração compatível com a experiência e risco; defina tempos de validade deliberadamente. Proteja refresh tokens com armazenamento seguro e revogação/expiração adequadas.
- Use Authorization Code com PKCE para clientes públicos interativos. Evite implicit grant e password grant em novos desenhos públicos; não configure client secret em app distribuído. Client credentials serve para M2M, não para personificar usuários.
- Restrinja atributos retornados e scopes concedidos. Configure MFA e proteções compatíveis com o risco, e evite inscrição pública se não for necessária. Consulte controles atuais do Cognito e o plano de recursos do pool.
- API Gateway valida token conforme configuração, mas não faz ownership de domínio. A Lambda usa `sub` validado em contexto; nunca confie no `userId` do corpo, query string, path ou cabeçalho fornecido pelo usuário.
- Se token for ID token, verifique que o método foi configurado sem scopes; se usar scopes, envie access token. Não trate refresh token como bearer token de API.
- Não decodifique JWT e assuma autenticidade. Se outro componente valida JWT fora do authorizer, valide assinatura com chave pública/JWKS e claims necessárias. Proteja contra confusão de token (`token_use`), emissor incorreto, client/audience incorreto e token expirado. [3] [4] [5]
- Restrinja a role Lambda à tabela e operações necessárias. Criptografia em repouso, logs, retenção e auditoria devem seguir requisitos da organização.
- Use respostas que não revelem se item de outro usuário existe. Não registre Authorization, cookies, tokens, senha ou payload sensível. Habilite alarmes e monitoramento de erros e throttling.
- CORS só limita comportamento de navegadores; não protege API de clientes não-browser. Limite tamanho de payload, valide entradas, aplique throttling/WAF conforme desenho e monitore abuso.

## 19. Testes

Faça testes em laboratório com dois usuários confirmados, A e B. Obtenha tokens individuais sem compartilhar credenciais. Teste:

1. `GET /records` sem token: esperado 401/Unauthorized (o status/resposta exatos podem depender da configuração de API Gateway).
2. Token inválido ou expirado: rejeitado antes da Lambda.
3. A cria registro: 201; o `userId` gravado corresponde ao claim `sub` de A, ainda que o corpo tente enviar `userId` de B.
4. A lista registros: não vê dados de B.
5. B tenta acessar o `itemId` de A: 404 sem divulgação de existência.
6. Token ID em método configurado com scope: autorização negada; access token com scope exigido funciona. Em método sem scopes, teste ID token conforme comportamento da REST API.
7. JSON malformado, falta de campo, método não suportado e erro de DynamoDB: respostas apropriadas sem vazamento de stack trace.
8. Valores DynamoDB `Decimal` inteiros e fracionários serializam conforme o contrato JSON.

Colete request IDs para investigação. Nunca use tokens de produção para testes de laboratório nem compartilhe coleção Postman com credenciais.

## 20. Validação

Confirme no Console/CLI que: pool está ativo e na região correta; app client tem apenas os fluxos necessários; domínio e callback correspondem à configuração OAuth; autorizador é do tipo Cognito User Pools e referencia o pool certo; método está ligado ao autorizador; scopes estão vazios ou definidos intencionalmente; deployment do stage contém a alteração; integração é proxy para `RecordsApiFunction`; e a Lambda tem role restrita.

Na resposta de `GET /records`, verifique que todos os itens pertencem ao `sub` autenticado. No item recém-criado, verifique em DynamoDB que `userId` é a claim `sub` e `itemId` é string. A claim `sub` no evento proxy deve aparecer em `event.requestContext.authorizer.claims.sub`. Não use evento manual de teste como prova de que o authorizer real validou JWT: teste também por HTTP através da API implantada.

## 21. Troubleshooting

**401 Unauthorized:** token ausente, malformado, expirado, de outro pool ou enviado no header errado. Confira `Authorization: Bearer <TOKEN>`, região, issuer/pool e token apropriado. Em REST API, sem scopes use ID token; com scopes use access token.

**403 Forbidden:** método pode exigir scope ausente, app client não concedeu scope, ou autorização falhou. Confira authorization scopes do método e scopes efetivos do access token. Confirme que houve novo deployment após alterar método.

**Token OAuth não obtido:** verifique domínio, callback exatamente igual à registrada, grant habilitado, client ID e PKCE. Um app client público não deve exigir segredo. Confira o erro OAuth no navegador/Postman; não cole tokens ou segredos em logs públicos.

**API continua aceitando configuração antiga:** crie deployment para o stage e confirme stage/API. Confirme que o método testado é o método/resource esperado.

**`claims` ausente na Lambda:** verifique se a requisição passou pelo método correto com Cognito authorizer e se a integração é REST Lambda proxy. O evento de teste manual pode não conter contexto de authorizer. Não substitua `sub` por dados do cliente para contornar.

**Falha DynamoDB AccessDenied:** confira execution role da Lambda, ARN de tabela/região e policy. GSI queries podem exigir ARN do índice. Se chave incompleta, confirme `userId` e `itemId` string e a forma da consulta.

**Erro de serialização JSON (`Decimal`):** use conversor explicitamente; escolha política de precisão coerente com o domínio.

**Usuário de um pool rejeitado:** IDs de User Pool são regionais e o autorizador deve apontar ao pool correto. Confirme que o token foi emitido pelo pool esperado e que a API referencia o mesmo pool.

## 22. Boas práticas

Comece por uma política explícita: quais pessoas podem se cadastrar, quais claims são necessárias, que cliente autentica, qual token entra em cada método e como a aplicação decide propriedade. Mantenha pool e app client segregados entre ambientes e implemente mudanças via IaC/revisão quando possível.

Minimize claims e scopes, use IDs imutáveis, aplique autorização na Lambda a cada leitura e escrita, e represente ownership na própria chave do DynamoDB. Valide conteúdo e não confie em valores de identidade enviados pelo chamador. Trate erro de autenticação como separado de erro de autorização de negócio.

Prefira PKCE em clientes públicos e client credentials apenas em integrações M2M confidenciais. Use Secrets Manager ou mecanismo equivalente para segredos de servidor. Defina estratégia de revogação e logout que reconheça que tokens já emitidos podem permanecer utilizáveis até expiração conforme o modo de validação e configuração; não prometa revogação instantânea sem verificar o fluxo específico.

Revise suporte e configuração dos feature plans Cognito, runtime Lambda, scopes e quotas na documentação atual antes de produção. A disponibilidade e os nomes de recursos podem mudar.

## 23. Operação

Monitore métricas de invocação, duração e erros da Lambda; métricas e logs relevantes do API Gateway; erros de autenticação OAuth e eventos de gerenciamento do User Pool em CloudTrail; e uso/capacidade da tabela. Não ative logs que capturem bearer tokens. Aplique alarmes para picos de 4xx/5xx, throttling e falhas de dependência.

Procedimentos operacionais devem cobrir convite/registro, confirmação, recuperação, suspensão/desativação de conta, remoção de acesso, rotação de client secret M2M, alteração de callback/scope e resposta a tokens comprometidos. Para mudança de chave/API, faça testes negativos de ownership. Faça backup e recuperação de dados conforme política do serviço; isso não substitui controle de identidade.

## 24. Checklist

- [x] User Pool e API estão na região e ambiente corretos.
- [x] Política de cadastro, confirmação, MFA e recuperação foi deliberada.
- [x] App client público não tem segredo; app client confidencial protege seu segredo.
- [x] Fluxo OAuth/OIDC mínimo está habilitado; callback HTTPS corresponde exatamente.
- [x] API REST usa `COGNITO_USER_POOLS`, e não a configuração de HTTP API JWT authorizer.
- [x] Sem scopes: método usa ID token; com scopes: usa access token com scope exigido.
- [x] Métodos foram implantados no stage correto.
- [x] Lambda lê `event.requestContext.authorizer.claims.sub`.
- [x] `userId` vem exclusivamente de `sub` validado e nunca do request.
- [x] Todas as operações restringem acesso a `userId` e `itemId`.
- [x] Role Lambda segue privilégio mínimo; cliente não recebe credenciais AWS.
- [x] Decimal do DynamoDB é convertido com decisão explícita de precisão.
- [x] Testes com dois usuários confirmam isolamento e respostas não reveladoras.
- [x] Logs e coleções Postman não contêm tokens ou segredos.
- [x] Runtimes Lambda suportados foram verificados antes de implantar Python 3.12.

## 25. Referências oficiais

[1] "Autenticação com Amazon Cognito User Pools"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools.html
<br>

[2] "Autorizador Cognito User Pools para REST API"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[3] "ID tokens do Cognito"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-id-token.html
<br>

[4] "Access tokens do Cognito"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-access-token.html
<br>

[5] "Refresh tokens do Cognito"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-refresh-token.html
<br>

[6] "Authorization endpoint do Cognito"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html
<br>

[7] "Fluxos de autenticação de User Pools"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-authentication-flow-methods.html
<br>

[8] "Resource servers, scopes e M2M"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-define-resource-servers.html
<br>

[9] "OAuth 2.0 no Postman"
<br>https://learning.postman.com/docs/use/send-requests/authorization/oauth-20/
<br>

[10] "Runtimes do AWS Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

[11] "Integração proxy Lambda do API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

## 26. Conclusão

Cognito User Pools autentica usuários e emite tokens; o autorizador tradicional da API Gateway REST API valida esses tokens antes de invocar a Lambda. A escolha do token depende da configuração do método: ID token quando não há scopes, access token quando há scopes OAuth. A segurança dos registros, porém, exige autorização de negócio na Lambda: obter `userId` exclusivamente da claim `sub` validada e impor ownership em cada acesso ao DynamoDB. Em produção, aplique privilégio mínimo, fluxos adequados ao tipo de cliente, gestão segura de tokens, observabilidade sem segredos e validação atual das capacidades e runtimes AWS.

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
