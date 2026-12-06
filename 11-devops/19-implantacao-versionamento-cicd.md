# 19. Implantação, versionamento e CI/CD

## 19.1 Título e escopo

Este capítulo descreve como separar desenvolvimento, teste e produção; empacotar e implantar a API `records` com AWS SAM/CloudFormation; versionar a função Lambda e direcionar tráfego por alias e estágio do API Gateway REST; automatizar testes e implantação em CI/CD; e reverter versões com segurança. O exemplo usa região `us-east-1`, tabela `Records`, função `RecordsApiFunction`, rotas `/records` e `/records/{id}`, e um Cognito User Pool. Todos os identificadores e endereços abaixo são placeholders, não credenciais nem recursos reais.

A infraestrutura como código (IaC) é a fonte de verdade. Faça alterações em templates e configuração versionados, revise-as e implante por pipeline. Não altere recursos de produção manualmente no console, exceto em resposta operacional controlada e documentada.

## 19.2 Objetivos

Ao concluir, você poderá: manter ambientes isolados; definir parâmetros sem duplicar o template; validar, empacotar e implantar com SAM CLI; publicar uma versão imutável da Lambda e associá-la a um alias; integrar o alias à API REST; executar testes e promover mudanças com aprovações; e restaurar uma versão conhecida sem confundir rollback de Lambda com rollback de API, banco ou configuração.

## 19.3 Pré-requisitos

- Conta AWS autorizada para criar CloudFormation stacks, Lambda, API Gateway REST, DynamoDB, IAM e, quando aplicável, recursos Cognito e logs. Use credenciais temporárias/federadas e menor privilégio; nunca as salve no repositório.
- AWS CLI v2 e AWS SAM CLI instalados; Python compatível com o projeto e dependências declaradas. Confirme a matriz atual de runtimes Lambda antes de selecionar runtime: este exemplo usa `python3.12` apenas como parâmetro sujeito a suporte vigente.
- Git, ambiente virtual Python, testes automatizados e Postman. A coleção Postman deve usar variáveis de ambiente não versionadas para URL, token e identificadores.
- Um User Pool Cognito existente (recomendado para o exemplo) e um app client adequado ao fluxo OAuth. O ID do User Pool é parâmetro; o exemplo não cria identidade nem credenciais de usuário.
- Conhecimento básico de IAM, CloudFormation, API Gateway REST e DynamoDB. Para implantar em produção, configure previamente uma função/credencial de CI com trust e permissões restritas, aprovação e proteção de branch.

## 19.4 Introdução

Uma implantação não é apenas enviar código. Ela precisa reproduzir a infraestrutura, aplicar configuração do ambiente, testar contratos e permissões, publicar uma versão e encaminhar o tráfego a ela. SAM simplifica a declaração de recursos serverless, mas gera e utiliza CloudFormation: stacks e mudanças são rastreáveis e podem ser revisadas. A mesma pilha com parâmetros diferentes pode servir a ambientes separados; para isolamento mais forte, use contas AWS separadas para produção e não produção.

A implantação de laboratório abaixo é deliberadamente mínima: cria tabela, função, REST API, Cognito authorizer e stage. Em produção, acrescente controles organizacionais como aprovação, retenção de logs, alarmes, limites, proteção de dados e política de acesso conforme a arquitetura.

## 19.5 Conceitos essenciais

- **Ambiente**: conjunto isolado de recursos e configurações. Use stacks e nomes distintos para `dev`, `test` e `prod`; evite compartilhar tabela entre ambientes.
- **SAM**: sintaxe declarativa serverless transformada pelo CloudFormation. `sam build` prepara artefatos; `sam deploy` empacota (se necessário), cria/revisa uma change set e aplica a stack conforme opções.
- **Versão Lambda**: snapshot publicado de código e configuração da função, identificado por número. Não é atualizada; mudanças subsequentes exigem nova versão. A `$LATEST` é a configuração mutável de desenvolvimento.
- **Alias Lambda**: nome estável, como `live`, que aponta para uma versão publicada. API Gateway pode invocar o ARN qualificado do alias. A promoção consiste em mover o alias para a versão aprovada, não em substituir código dentro de uma versão.
- **Stage REST API**: implantação (deployment) da configuração da API exposta em um stage, por exemplo `dev` ou `prod`. Não é sinônimo do alias Lambda. Uma API REST pode ter stages distintos apontando para integrações/URI de alias definidas pela infraestrutura. Mudança de configuração da API pode exigir novo deployment do stage; SAM administra o fluxo da API declarada pelo template.
- **Cognito REST authorizer**: para API Gateway REST, `COGNITO_USER_POOLS` valida tokens do User Pool. Sem authorization scopes, a integração recebe ID token; com scopes OAuth configurados no método, valida access token. Isso é distinto do JWT authorizer de API Gateway HTTP API.
- **Rollback**: pode significar restaurar versão/alias, reverter stack CloudFormation, implantar commit anterior, ou restaurar dados. Esses mecanismos não são equivalentes e nenhum desfaz automaticamente efeitos já realizados no DynamoDB.

## 19.6 Arquitetura e fluxo

```mermaid
flowchart LR
  Dev[Desenvolvedor / Git] --> CI[CI: lint, testes, build, validação]
  CI -->|artefato e change set| CFN[CloudFormation / SAM]
  CFN --> API[API Gateway REST: stage dev/test/prod]
  API -->|Cognito User Pools authorizer| Cognito[Cognito User Pool]
  API -->|invocação URI qualificada| Alias[Alias Lambda live]
  Alias --> Ver[RecordsApiFunction: versão publicada]
  Ver --> DB[(DynamoDB: Records)]
  CI -->|aprovação e promoção| Prod[Stack/stage prod]
  Postman[Postman: token + URL de ambiente] --> API
```

O cliente envia um token apropriado para o método, por exemplo `Authorization: Bearer <TOKEN_PLACEHOLDER>`. O authorizer valida o token; a Lambda recebe contexto do authorizer no evento proxy REST. A Lambda deve derivar `userId` exclusivamente de `event.requestContext.authorizer.claims.sub` validada e aplicar autorização de propriedade em cada leitura/alteração. Nunca aceite `userId` do corpo, query string ou path como identidade. O path `/records/{id}` contém o `itemId`, não o `userId`.

## 19.7 Componentes e responsabilidades

| Componente | Responsabilidade no ciclo de entrega |
|---|---|
| Repositório Git | Template, código, testes, scripts, documentação e histórico de mudanças. Segredos ficam fora dele. |
| SAM/CloudFormation | Declarar e reconciliar recursos; change sets permitem revisar alterações de stack. |
| Lambda `RecordsApiFunction` | Lógica da API. Permissão DynamoDB limitada à tabela `Records` e, se necessário, ao índice `status-index`. |
| Alias `live` | Ponto de integração estável; direciona invocações à versão publicada aprovada. |
| API Gateway REST | Rotas `/records` e `/records/{id}`, Cognito User Pools authorizer e stages. |
| DynamoDB | Tabela por ambiente, partition key string `userId`, sort key string `itemId`; GSI `status-index` é opcional e só deve ser declarado se o código e consultas realmente o utilizarem. |
| CI/CD | Valida, testa, empacota, apresenta mudanças e implanta com autorização delimitada. |
| Postman | Teste de contrato autenticado por ambiente, sem tokens pessoais em coleções compartilhadas. |

## 19.8 Requisitos de ambientes

Use pelo menos três configurações isoladas, por exemplo stacks `records-api-dev`, `records-api-test` e `records-api-prod`, e stages correspondentes. Nome de stack não é credencial; todos os nomes são exemplos. Recomenda-se produção em conta AWS separada, com pipeline assumindo função de implantação na conta de destino por mecanismo de federação autorizado.

| Ambiente | Uso | Controles mínimos |
|---|---|---|
| dev | Desenvolvimento e integração rápida | Dados sintéticos, acesso restrito, implantação frequente. |
| test | Regressão, integração e aceite | Configuração representativa, dados descartáveis, testes repetíveis. |
| prod | Tráfego real | Conta e dados isolados, aprovação, change set revisado, alarmes, plano de rollback e proteção de dados. |

Não copie dados pessoais de produção para dev/test sem processo aprovado de anonimização e base legal. Use parâmetros por ambiente para `StageName`, `UserPoolId`, retenção e capacidades; não use um mesmo User Pool ou tabela entre ambientes por conveniência sem avaliar o isolamento e a política de identidade.

## 19.9 Preparação do repositório

Estrutura sugerida:

```text
records-api/
├── template.yaml
├── samconfig.toml                 # valores não secretos por ambiente
├── src/records_api/app.py
├── tests/
├── requirements.txt
├── events/
└── postman/records.postman_collection.json
```

Garanta que `template.yaml` e código estejam em Git, e que `samconfig.toml` não contenha tokens, senhas, chaves privadas nem valores secretos. Se dados sensíveis forem necessários, injete referências a Secrets Manager/SSM Parameter Store por mecanismo apropriado; conceda apenas leitura ao recurso específico. Para este exemplo, não há segredo de aplicação a armazenar.

## 19.10 Instalação e verificação de ferramentas

Instale AWS CLI v2 e SAM CLI seguindo as instruções oficiais para seu sistema operacional, e não um comando de download não verificado copiado de terceiros. Confirme versões e identidade AWS:

```bash
aws --version
sam --version
aws sts get-caller-identity --profile <AWS_PROFILE_PLACEHOLDER>
aws configure list --profile <AWS_PROFILE_PLACEHOLDER>
```

`--profile` seleciona um perfil local já configurado; em CI prefira credenciais temporárias via OIDC/federação ou mecanismo corporativo equivalente, não credenciais estáticas. O resultado esperado de `get-caller-identity` é a conta e o principal autorizados. Se houver `Unable to locate credentials`, configure autenticação segura; se a conta/região não for a esperada, pare antes de implantar.

Crie ambiente Python e instale dependências declaradas pelo projeto. Exemplo:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Não fixe versão de runtime com base apenas neste texto: consulte a documentação atual de runtimes Lambda e confirme que Python 3.12 continua disponível na região/conta no momento da implantação. O template usa `python3.12` como exemplo condicionado a essa verificação.

## 19.11 Configuração declarativa SAM

O seguinte template é um exemplo autocontido para iniciar a implantação. O código de handler mostrado na seção 19.15 ilustra o contrato e deve ser adaptado e testado antes de produção. Não habilita GSI opcional, tráfego ponderado, custom domain nem criação do User Pool. Substitua placeholders conspícuos pelos valores reais do ambiente apenas no arquivo de configuração autorizado, nunca por tokens/segredos no Git.

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: API records - exemplo de implantação por ambiente

Parameters:
  StageName:
    Type: String
    AllowedPattern: '^[a-z0-9-]+$'
    Description: Nome do stage REST e identificador do ambiente
  UserPoolId:
    Type: String
    Description: ID do Cognito User Pool na mesma região da API
  LambdaRuntime:
    Type: String
    Default: python3.12
    AllowedValues: [python3.12]
    Description: Exemplo; confirme suporte atual antes de implantar

Globals:
  Function:
    Runtime: !Ref LambdaRuntime
    Timeout: 10
    MemorySize: 256
    Tracing: Active
    Environment:
      Variables:
        TABLE_NAME: !Ref RecordsTable

Resources:
  RecordsTable:
    Type: AWS::DynamoDB::Table
    Properties:
      TableName: Records
      BillingMode: PAY_PER_REQUEST
      AttributeDefinitions:
        - AttributeName: userId
          AttributeType: S
        - AttributeName: itemId
          AttributeType: S
      KeySchema:
        - AttributeName: userId
          KeyType: HASH
        - AttributeName: itemId
          KeyType: RANGE
      PointInTimeRecoverySpecification:
        PointInTimeRecoveryEnabled: true

  RecordsApiFunction:
    Type: AWS::Serverless::Function
    Properties:
      FunctionName: RecordsApiFunction
      CodeUri: src/records_api/
      Handler: app.handler
      Policies:
        - DynamoDBCrudPolicy:
            TableName: !Ref RecordsTable
      AutoPublishAlias: live
      Events:
        ListRecords:
          Type: Api
          Properties:
            RestApiId: !Ref RecordsApi
            Path: /records
            Method: GET
            Auth:
              Authorizer: CognitoAuthorizer
        CreateRecord:
          Type: Api
          Properties:
            RestApiId: !Ref RecordsApi
            Path: /records
            Method: POST
            Auth:
              Authorizer: CognitoAuthorizer
        GetRecord:
          Type: Api
          Properties:
            RestApiId: !Ref RecordsApi
            Path: /records/{id}
            Method: GET
            Auth:
              Authorizer: CognitoAuthorizer
        UpdateRecord:
          Type: Api
          Properties:
            RestApiId: !Ref RecordsApi
            Path: /records/{id}
            Method: PUT
            Auth:
              Authorizer: CognitoAuthorizer
        DeleteRecord:
          Type: Api
          Properties:
            RestApiId: !Ref RecordsApi
            Path: /records/{id}
            Method: DELETE
            Auth:
              Authorizer: CognitoAuthorizer

  RecordsApi:
    Type: AWS::Serverless::Api
    Properties:
      Name: !Sub 'records-${StageName}'
      StageName: !Ref StageName
      EndpointConfiguration: REGIONAL
      Auth:
        Authorizers:
          CognitoAuthorizer:
            UserPoolArn: !Sub 'arn:${AWS::Partition}:cognito-idp:${AWS::Region}:${AWS::AccountId}:userpool/${UserPoolId}'
            Identity:
              Header: Authorization
              ReauthorizeEvery: 300

Outputs:
  ApiBaseUrl:
    Description: API base URL para stage
    Value: !Sub 'https://${RecordsApi}.execute-api.${AWS::Region}.${AWS::URLSuffix}/${StageName}'
  FunctionName:
    Value: !Ref RecordsApiFunction
  FunctionAliasArn:
    Value: !Ref RecordsApiFunction.Alias
  TableName:
    Value: !Ref RecordsTable
```

**Observações críticas do template:** `AutoPublishAlias: live` instrui SAM a publicar versões e manter alias; valide o template transformado e o URI de integração qualificado gerado pelo SAM, especialmente após atualizações. `StageName` nomeia o stage dessa stack; para stacks isoladas, configure valor próprio por ambiente. O `CognitoAuthorizer` acima não declara OAuth scopes nos métodos; por isso o fluxo de REST Cognito authorizer usa ID token. Se a API exigir access token/scopes, declare scopes OAuth suportados e configurados no app client e método; não trate access token como ID token. O valor de `UserPoolId` deve corresponder à região da stack/API. A tabela com nome fixo `Records` impede criar stacks múltiplas com esse mesmo nome na mesma conta/região; para ambientes coexistentes, altere de forma parametrizada para `Records-${StageName}` e atualize a variável `TABLE_NAME` via referência à tabela. O padrão global pedido é tabela `Records`; escolha conscientemente entre tabela literal em laboratório isolado e nomes distintos em ambientes compartilhados.

Para habilitar o GSI opcional `status-index`, declare `status` em `AttributeDefinitions` e uma `GlobalSecondaryIndexes` com partition key correspondente, capacidade compatível com o billing mode e projeção deliberada. Não declare um índice sem necessidade: alterações de índice têm custo, tempo e impacto de operação. A política gerada `DynamoDBCrudPolicy` é conveniente para demonstração e abrange operações CRUD sobre tabela; em produção reduza ações ao conjunto usado, incluindo ARN de índice somente quando necessário.

## 19.12 Parametrização por ambiente

Exemplo `samconfig.toml` (substitua todo placeholder; valide sintaxe e não inclua segredo):

```toml
version = 0.1
[dev.deploy.parameters]
stack_name = "records-api-dev"
region = "us-east-1"
capabilities = "CAPABILITY_IAM"
parameter_overrides = "StageName=dev UserPoolId=<DEV_USER_POOL_ID_PLACEHOLDER> LambdaRuntime=python3.12"
confirm_changeset = true
resolve_s3 = true

[test.deploy.parameters]
stack_name = "records-api-test"
region = "us-east-1"
capabilities = "CAPABILITY_IAM"
parameter_overrides = "StageName=test UserPoolId=<TEST_USER_POOL_ID_PLACEHOLDER> LambdaRuntime=python3.12"
confirm_changeset = true
resolve_s3 = true

[prod.deploy.parameters]
stack_name = "records-api-prod"
region = "us-east-1"
capabilities = "CAPABILITY_IAM"
parameter_overrides = "StageName=prod UserPoolId=<PROD_USER_POOL_ID_PLACEHOLDER> LambdaRuntime=python3.12"
confirm_changeset = true
resolve_s3 = true
```

SAM aceita ambientes nomeados por `--config-env`. `resolve_s3 = true` solicita ao SAM gerenciar/resolver bucket de artefatos conforme suporte da CLI; alternativa é informar bucket controlado e autorizado com `--s3-bucket <DEPLOYMENT_BUCKET_PLACEHOLDER>`. Confira as opções na versão instalada (`sam deploy --help`). `CAPABILITY_IAM` autoriza CloudFormation a criar/alterar roles IAM declaradas; revise permissões. Não use `CAPABILITY_NAMED_IAM` salvo se o template realmente criar recursos IAM com nomes customizados e a revisão tiver aprovado isso.

O nome de tabela e configuração de ambiente devem ser consistentes. Para tabela única literal `Records`, implante apenas um ambiente por conta/região; para dev/test/prod simultâneos, parametrizar `TableName` como `Records-${StageName}` é a opção prática, embora o nome lógico do recurso e prefixo canônico permaneçam `Records`. Confirme Outputs e ambiente da Lambda antes de tráfego.

## 19.13 Exemplos de build, validação e implantação

Execute a partir da raiz do projeto:

```bash
sam validate --lint
sam build --use-container
sam deploy --config-env dev --profile <AWS_PROFILE_PLACEHOLDER>
```

- `sam validate --lint` verifica estrutura e lint do template; resultado esperado sem erros. Corrija mensagens de schema, intrinsics ou recursos incompatíveis antes de seguir.
- `sam build --use-container` constrói dependências em ambiente compatível com Lambda. Requer Docker funcional; se não disponível, instale/configure Docker ou use build apropriado ao pacote e runtime, sem assumir que uma dependência nativa local seja compatível.
- `sam deploy` usa configuração `dev`, autenticação do perfil e região definida. Com `confirm_changeset=true`, examine e confirme a change set. Resultado esperado: stack `CREATE_COMPLETE`/`UPDATE_COMPLETE` e Outputs da API.

O comando CLI completo explícito equivalente, útil para laboratório sem arquivo de config, é:

```bash
sam deploy \
  --stack-name records-api-dev \
  --region us-east-1 \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides \
    StageName=dev \
    UserPoolId=<DEV_USER_POOL_ID_PLACEHOLDER> \
    LambdaRuntime=python3.12 \
  --resolve-s3 \
  --confirm-changeset \
  --profile <AWS_PROFILE_PLACEHOLDER>
```

Flags: `--stack-name` identifica a stack; `--region` define destino; `--capabilities` reconhece criação de IAM; `--parameter-overrides` passa parâmetros do template; `--resolve-s3` resolve bucket de deployment conforme SAM CLI; `--confirm-changeset` pede confirmação antes de executar mudanças; `--profile` seleciona identidade local. Em CI, não passe `--profile` se as credenciais já forem fornecidas pelo mecanismo seguro do runner. Nunca execute com placeholders não substituídos. Erros como `No changes to deploy` podem ser normais quando nada mudou; confirme status/outputs. `InsufficientCapabilities` pede capability compatível, mas não a conceda sem revisar o template. `AccessDenied` requer corrigir papel/permissões, não usar credenciais privilegiadas indiscriminadamente.

Confira estado e outputs:

```bash
aws cloudformation describe-stacks \
  --stack-name records-api-dev \
  --region us-east-1 \
  --query 'Stacks[0].[StackStatus,Outputs]' \
  --output json \
  --profile <AWS_PROFILE_PLACEHOLDER>
```

Resultado esperado: status concluído e `ApiBaseUrl`. A URL retornada é do ambiente, não uma URL universal. Para investigar falha:

```bash
aws cloudformation describe-stack-events \
  --stack-name records-api-dev \
  --region us-east-1 \
  --max-items 30 \
  --profile <AWS_PROFILE_PLACEHOLDER>
```

Leia primeiro eventos `*_FAILED` e a causa associada; não repita deployment às cegas. Corrija template, parâmetros, permissões ou conflito de nomes e valide novamente.

## 19.14 Console AWS: inspeção e aprovação

No console, escolha explicitamente a conta e região `us-east-1` (placeholder), depois examine CloudFormation > stack > Events, Resources, Parameters e Outputs. Revise change set antes de executar em produção. Em Lambda, confira função, versão publicada, alias `live`, runtime, variáveis e role. Em API Gateway > APIs REST > stages, confirme stage e deployment. Em Cognito, confirme que o User Pool configurado corresponde à região e ambiente. Em DynamoDB, confirme tabela, chaves e recuperação pontual se habilitada.

O console serve para inspeção e resposta operacional, não como caminho paralelo permanente de configuração. Alterações manuais podem causar drift entre stack e ambiente; detecte/reconcilie drift e codifique a mudança no template. Não compartilhe capturas contendo tokens, IDs sensíveis ou dados pessoais.

## 19.15 Código de handler e versionamento

Trecho ilustrativo para demonstrar extração segura de identidade e conversão de `Decimal`; a API real deve implementar tratamento completo de erros, validação de payload, operações DynamoDB e respostas para cada rota:

```python
import json
import os
from decimal import Decimal

import boto3

TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def json_safe(value):
    """Converte Decimal do DynamoDB para JSON sem deixar Decimal no payload."""
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, Decimal):
        # Escolha de domínio: números inteiros permanecem int; demais viram float.
        # Para valores financeiros, prefira serialização decimal/string definida pelo contrato.
        return int(value) if value % 1 == 0 else float(value)
    return value


def response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(json_safe(body), separators=(",", ":")),
    }


def handler(event, context):
    # Em API Gateway REST proxy com Cognito User Pools authorizer:
    # claims validadas estão em requestContext.authorizer.claims.
    request_context = event.get("requestContext") or {}
    authorizer = request_context.get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    user_id = claims.get("sub")
    if not user_id:
        return response(401, {"message": "Não autenticado"})

    method = event.get("httpMethod")
    path_parameters = event.get("pathParameters") or {}
    item_id = path_parameters.get("id")

    # Regra de propriedade: toda chave é derivada do sub validado e do id da rota.
    # Nunca use userId recebido do corpo/query como identidade.
    if method == "GET" and item_id:
        result = TABLE.get_item(Key={"userId": user_id, "itemId": item_id})
        item = result.get("Item")
        return response(200, item) if item else response(404, {"message": "Não encontrado"})

    # Demais métodos/rotas devem validar body/path e aplicar a mesma regra de ownership.
    return response(501, {"message": "Exemplo parcial: implemente a rota solicitada"})
```

Conversão de `Decimal` para `float` pode perder precisão; não use essa estratégia para montantes financeiros ou campos cuja precisão exata importe. Defina representação JSON do domínio, por exemplo string decimal, e teste-a. `json_safe` cobre estruturas aninhadas, mas a política de tipos é decisão de contrato.

Para versionamento, o template SAM usa `AutoPublishAlias: live`: a atualização do código/configuração que aciona publicação cria uma nova versão e move alias segundo a implantação do stack. Inspecione versão e alias após deploy. Se invocar direto `$LATEST`, perde-se a garantia de integração com versão publicada; verifique que a integração de API usa o alias gerado. O API Gateway REST precisa de permissão Lambda invoke apropriada, normalmente gerenciada pelo SAM para evento API.

Não suponha que versões sejam reproduzíveis apenas pelo número: registre commit, digest do artefato, change set, parâmetros sem segredos e runtime. Mudanças em variáveis, role, timeout ou memória também podem afetar comportamento e devem ser revisadas/testadas.

## 19.16 Integração CI/CD

Pipeline mínimo recomendado: checkout de commit imutável; lint/teste unitário; verificação de dependências e segurança; `sam validate`; build; testes de integração em `dev`; implantação de `test`; testes autenticados/contrato; aprovação humana e change set para `prod`; implantação; smoke test; monitoramento pós-deploy. O artefato validado deve ser o promovido, sem rebuild não determinístico entre ambientes quando a estratégia de artefatos permitir. Separe configuração de artefato e parâmetros de ambiente.

```mermaid
flowchart LR
  PR[Pull request] --> Checks[Lint + testes + sam validate]
  Checks --> Merge[Merge protegido]
  Merge --> Build[Build e artefato identificado]
  Build --> Dev[Deploy dev + smoke]
  Dev --> Test[Deploy test + contrato/Postman]
  Test --> Gate{Aprovação produção}
  Gate -->|aprovado| Plan[Change set prod revisada]
  Plan --> Prod[Deploy prod]
  Prod --> Smoke[Smoke test + alarmes]
  Smoke -->|falha| Rollback[Reversão controlada]
```

Exemplo agnóstico de CI, não configuração executável de um fornecedor específico:

```text
on pull_request:
  install pinned toolchain
  run unit tests and static checks
  run sam validate --lint
  run sam build
on protected branch:
  authenticate to AWS using short-lived federated credentials
  deploy dev; run smoke and Postman/Newman collection with secret token injected securely
  deploy test; run integration and regression tests
on approved release:
  create/review production change set
  deploy production; verify alias/stage and run smoke tests
```

Configure trust da função CI para o repositório/branch/workflow exato, limite a ações e recursos necessários, separe role de deploy de leitura/teste e registre quem aprovou. Não inclua `AWS_ACCESS_KEY_ID`, tokens Cognito ou secrets em YAML versionado, logs, argumentos exibidos ou artefatos. Use o mecanismo de secrets protegido do CI somente quando necessário; para AWS, prefira federação e credenciais de curta duração.

Postman/Newman pode executar coleção e ambiente em CI. A coleção deve referenciar variáveis como `baseUrl`, `accessToken`, `itemId`; injete valores secretos no runner e masque logs. Configure testes para criar, ler, atualizar e remover apenas dados sintéticos. Não compartilhe token de usuário real.

## 19.17 Configuração, stages e promoção

A URL resultante do output segue padrão de endpoint regional REST: `https://<API_ID_PLACEHOLDER>.execute-api.us-east-1.amazonaws.com/<STAGE_PLACEHOLDER>`. Use o `ApiBaseUrl` real retornado pela stack. Dev/test/prod podem ser stacks isoladas e stages próprios. O alias `live` existe por função/stack; não confunda seu nome com o stage. Cada integração precisa apontar para o alias qualificado correspondente ao ambiente.

SAM gerencia API/deployment a partir do template; uma alteração manual na configuração de método/authorizer pode exigir novo deployment REST e pode ficar fora do controle do template. Verifique o stage após cada implantação. Em cenários avançados, a mudança de alias pode promover código sem criar outro stage deployment, mas deve ser implementada e auditada deliberadamente; não presuma que toda mudança de código ou template atualiza ambos de modo idêntico.

Para configuração variável, use parâmetros não secretos no template e referências seguras para segredos. Evite editar variáveis da Lambda diretamente no console. Mudanças de schema DynamoDB, índices e contratos de API devem seguir estratégia compatível de migração (expandir, migrar, contrair), permitindo versões antiga e nova coexistirem quando necessário.

## 19.18 Segurança de implantação e autorização

- A role da Lambda deve ter apenas ações DynamoDB necessárias, restritas à tabela e índice. Separe permissões de deploy das permissões de execução.
- Cognito autorizer autentica; não substitui autorização de negócio. Obtenha `sub` de `event.requestContext.authorizer.claims` em integração proxy REST e aplique ownership no acesso ao item, sempre com chave `userId` derivada desse claim.
- No authorizer REST Cognito, sem scopes configure e envie ID token; com OAuth scopes configure scopes nos métodos e use access token. API Gateway HTTP API JWT authorizer é outro tipo de API/autorizador; não misture configuração nem payloads.
- Não logue tokens, cabeçalhos de autorização, payloads sensíveis ou dados pessoais. Proteja logs, defina retenção e monitore erros sem expor conteúdo.
- Use HTTPS; não desabilite autenticação em prod para facilitar testes. Aplique limites e controles de abuso compatíveis com uso, além de validação de entrada e CORS restritivo quando aplicável.
- CloudFormation pode criar roles IAM; revise policy diff e change set. Proteja branches, artefatos, logs de pipeline e credenciais. Trate parâmetros sensíveis com mecanismos apropriados; `NoEcho` reduz exposição de parâmetros CloudFormation, mas não é substituto universal para secrets manager.

## 19.19 Testes e promoção

1. Unitários: validação de request, extração de `sub`, ownership, códigos HTTP, serialização `Decimal`, erros DynamoDB. Injete mocks em testes unitários; não dependa de AWS real.
2. Template: `sam validate --lint`; teste de build e, conforme projeto, testes de template (por exemplo assertions de recursos e policies).
3. Integração dev/test: use User Pool e client do ambiente; obtenha token por fluxo autorizado; execute requisições Postman para `/records` e `/records/{id}`.
4. Negativos de autorização: sem token deve ser rejeitado no gateway; token inválido/expirado deve falhar; usuário B não deve ler/alterar registro de usuário A mesmo se conhecer `itemId`; enviar `userId` de terceiro no corpo não pode mudar a identidade efetiva.
5. Smoke após deploy: testar rota saudável/autenticada, latência/erros e chamada DynamoDB. Não use payload que modifique dados reais sem plano de limpeza.
6. Promoção: compare change set, commit e digest; aprove; confirme versão/alias, stage, parâmetros e outputs; mantenha observação pós-deploy.

Exemplo de chamada (placeholders conspícuos):

```bash
curl --fail-with-body \
  -H 'Authorization: Bearer <ID_TOKEN_PLACEHOLDER>' \
  -H 'Content-Type: application/json' \
  '<API_BASE_URL_PLACEHOLDER>/records'
```

Para métodos com scopes OAuth, substitua pelo access token emitido com os scopes exigidos. Não cole tokens reais em shell compartilhado, histórico ou documentação. A validação esperada é resposta autorizada conforme contrato; `401/403` requer verificar token, região/User Pool, expiração, tipo de token e scopes, sem enfraquecer a autorização.

## 19.20 Validação pós-implantação

Verifique status CloudFormation e Outputs; confirme API URL, stage e região; confira alias `live` apontando para a versão esperada; confira variáveis e role da função; confirme tabela e chaves; confira authorizer Cognito associado aos métodos e se não há rota protegida acidentalmente pública. Execute testes Postman para casos positivos e negativos. Consulte CloudWatch Logs e métricas com filtros sem expor dados sensíveis.

Comandos somente leitura úteis:

```bash
aws lambda get-alias \
  --function-name RecordsApiFunction \
  --name live \
  --region us-east-1 \
  --profile <AWS_PROFILE_PLACEHOLDER>

aws lambda list-versions-by-function \
  --function-name RecordsApiFunction \
  --region us-east-1 \
  --profile <AWS_PROFILE_PLACEHOLDER>
```

Se SAM adicionou sufixos ou nomes físicos diferentes, use o `FunctionName`/ARN em Outputs e recursos CloudFormation, não suponha nome fixo. Resultado esperado: alias aponta para versão numérica publicada (não `$LATEST`). Confirme também a integração da API para assegurar invocação do alias, e não apenas a existência dele.

## 19.21 Troubleshooting e rollback

| Sintoma | Diagnóstico e correção segura |
|---|---|
| `sam validate` falha | Leia recurso/linha; confira schema SAM, referências e identação YAML; valide novamente. |
| Build falha em dependência nativa | Use `--use-container` com Docker funcional e dependências compatíveis com arquitetura/runtime; fixe e teste dependências. |
| Stack `*_FAILED` | Examine eventos CloudFormation para primeira causa; corrija permissão, parâmetro, conflito ou quota. Não apague stack de produção como primeira tentativa. |
| Nome `Records` já existe | Nome globalmente único no escopo conta/região para a tabela; use nome por ambiente (`Records-dev`, etc.) ou conta separada, atualize referências. |
| Cognito retorna 401 | Verifique User Pool/region, token expirado/assinatura, header `Authorization`, app client e tipo de token; scopes configurados exigem access token apropriado. |
| Lambda 403/500 | Verifique authorizer, permissão invoke, logs, role DynamoDB e formato proxy. Preserve mensagens sem divulgar segredo. |
| `Decimal` não serializável | Passe itens por conversor JSON recursivo com política numérica explícita; teste precisão e contrato. |
| Código antigo continua atendendo | Confirme alias, versão de destino, URI de integração, stage/deployment e cache; não confunda `$LATEST` com alias. |
| Rollback automático da stack | Leia eventos; CloudFormation pode restaurar recursos da atualização, mas efeitos externos/de dados não são necessariamente revertidos. Corrija causa e planeje nova atualização. |

**Reversão de versão/alias:** em implantação SAM, a alteração do template/código em uma nova atualização é o caminho preferencial e auditável. Reimplante commit anterior após validar compatibilidade, ou mova alias de forma controlada para versão anteriormente publicada usando operação autorizada e registre a mudança. Uma alteração manual direta do alias pode causar drift e ser sobrescrita no próximo deploy. Antes de reverter, confirme que a versão antiga é compatível com configuração e schema atuais.

**Rollback CloudFormation:** use eventos e estado da stack; em falha de atualização, CloudFormation pode restaurar recursos gerenciados. Para rollback deliberado, reverta template/parâmetros por novo change set. Não assuma que isso restaura dados apagados/modificados nem versão da API que não pertença à stack.

**Rollback de API e dados:** restaure a configuração/stage por template e novo deployment conforme necessário. Mudanças de dados DynamoDB exigem backup/PITR e procedimento próprio aprovado; uma reversão de Lambda não desfaz escritas já executadas. Migrações devem ser compatíveis e recuperáveis.

## 19.22 Boas práticas

Mantenha IaC revisável, mudanças pequenas e artefatos identificáveis; use `sam validate`, lint, testes e change sets; isole conta e dados de produção; proteja branches e exija aprovação; use roles federadas temporárias de menor privilégio; promova artefato testado; e monitore após o deploy. Nomeie parâmetros e Outputs claramente, documente donos e procedimento operacional.

Publique versão e direcione integração por alias, evitando invocação de `$LATEST` em produção. Considere implantação gradual/ponderada somente após desenhar observabilidade, alarmes, capacidade de rollback e suporte do recurso no modelo escolhido; este capítulo não presume tráfego ponderado ativado. Gerencie alterações de tabela/índices separadamente quando o risco exigir. Mantenha contratos backward-compatible durante implantação de duas versões.

Não marque exemplo de laboratório como padrão de produção sem revisão: billing, retenção, tracing, criptografia, logs, alarmes, quotas, domínio, WAF e recuperação dependem do requisito e governança do sistema.

## 19.23 Operação contínua

Acompanhe erros, throttling, latência e invocações Lambda/API, falhas de autorização e capacidade/consumo DynamoDB. Defina alarmes e responsáveis. Registre commit, stack, versão Lambda, alias, stage, região, change set e hora da promoção. Faça exercícios periódicos de rollback em ambiente não produtivo. Revise runtime e dependências antes de fim de suporte e teste atualização com antecedência.

Para incidente, priorize contenção e integridade: interrompa promoção, avalie métricas/logs, identifique versão e configuração efetivas, reverta código/configuração por processo aprovado e verifique dados separadamente. Preserve trilha de auditoria. Não edite diretamente claim ou dados para contornar autorização.

## 19.24 Checklist de liberação

- [x] Conta, região e ambiente confirmados; stacks e tabela isoladas.
- [x] Runtime `python3.12` confirmado como atualmente suportado para a implantação pretendida.
- [x] `sam validate --lint`, build, testes unitários, integração e segurança aprovados.
- [x] Cognito User Pool correto; tipo de token e scopes coerentes com authorizer REST.
- [x] `userId` derivado somente de claim `sub`; testes de ownership entre usuários aprovados.
- [x] Permissões IAM revisadas; política Lambda limitada à tabela/índices necessários.
- [x] Change set e commit/artefato revisados; aprovação de produção registrada.
- [x] Alias `live`, versão, URI de integração e stage verificados.
- [x] Outputs e endpoint corretos; Postman/Newman smoke tests aprovados sem segredo em logs.
- [x] Monitoramento, rollback de código/configuração e recuperação de dados compreendidos.
- [x] Nenhuma credencial/token real no repositório, template, coleção compartilhada ou documentação.

## 19.25 Referências oficiais

- AWS SAM CLI — implantação:
<br>https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-deploy.html
<br>

- AWS SAM — referência de template:
<br>https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-resource-function.html
<br>

- AWS SAM — API Gateway:
<br>https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-resource-api.html
<br>

- CloudFormation — change sets:
<br>https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-updating-stacks-changesets.html
<br>

- Lambda — versões:
<br>https://docs.aws.amazon.com/lambda/latest/dg/configuration-versions.html
<br>

- Lambda — aliases:
<br>https://docs.aws.amazon.com/lambda/latest/dg/configuration-aliases.html
<br>

- Lambda — runtimes:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

- API Gateway REST — Cognito User Pool authorizers:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

- API Gateway REST — deployments e stages:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-deployments.html
<br>

- API Gateway HTTP API — JWT authorizers (tipo distinto):
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html
<br>

- DynamoDB — tipos de dados e números:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.NamingRulesDataTypes.html
<br>

- AWS CLI — `cloudformation describe-stack-events`:
<br>https://docs.aws.amazon.com/cli/latest/reference/cloudformation/describe-stack-events.html
<br>

- Postman — executar collections em CLI (Newman):
<br>https://learning.postman.com/docs/collections/using-newman-cli/command-line-integration-with-newman/
<br>

- Postman — variáveis:
<br>https://learning.postman.com/docs/sending-requests/variables/variables/
<br>

Consulte sempre a documentação oficial atual, pois disponibilidade de runtime, opções da CLI e comportamento dos serviços podem mudar.

## 19.26 Conclusão

Uma entrega serverless confiável combina infraestrutura declarativa, ambientes isolados, testes autenticados e autorização de propriedade na Lambda. Use SAM/CloudFormation para tornar mudanças revisáveis; versões e alias Lambda para identificar/promover código; stages REST para expor configurações da API; e pipeline com credenciais temporárias, aprovação e smoke tests. Trate rollback de aplicação, API, configuração e dados como operações distintas. O exemplo fornece um ponto de partida executável após substituir parâmetros, confirmar suporte do runtime, alinhar nomes da tabela com o isolamento desejado e completar/testar a implementação das rotas.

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
