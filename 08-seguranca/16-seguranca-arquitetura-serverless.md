# 16. Segurança da arquitetura Serverless

## 1. Título

**Capítulo 16 — Segurança da arquitetura Serverless**

Este capítulo estabelece controles implementáveis para uma API REST Serverless na AWS com Amazon Cognito, API Gateway REST API, AWS Lambda em Python, Amazon DynamoDB e Postman. Os exemplos usam exclusivamente o recurso `records`, a tabela `Records`, as rotas `/records` e `/records/{id}`, e a função `RecordsApiFunction`. Valores entre `<...>` são placeholders conspícuos: substitua-os pelos valores da sua conta antes de executar. Não use dados reais em comandos de exemplo.

## 2. Objetivos

Ao concluir, você será capaz de delimitar responsabilidades entre AWS e equipe, aplicar menor privilégio a IAM e DynamoDB, autenticar chamadas com Cognito e JWT, e verificar identidade e ownership na Lambda. Também poderá configurar transporte e armazenamento criptografados, escolher Secrets Manager ou Parameter Store, reduzir abuso com throttling e WAF, validar entradas, restringir CORS, registrar atividades e testar os controles com Postman.

## 3. Pré-requisitos

São necessários uma conta AWS autorizada, AWS CLI v2 configurada com credenciais de operador, permissão administrativa temporária ou funções específicas para provisionar os serviços, e um User Pool do Amazon Cognito. Tenha uma API Gateway **REST API**, uma tabela DynamoDB `Records` com `userId` string como partition key e `itemId` string como sort key, e uma função Lambda `RecordsApiFunction` integrada às rotas. A GSI `status-index` é opcional e não deve ser criada apenas para este capítulo.

Para executar os testes, use Postman e uma conta de teste no User Pool. O runtime Python 3.12 pode ser usado apenas se ainda estiver suportado para Lambda na região/conta no momento da implantação; verifique a lista de runtimes suportados antes de configurar a função. Não fixe uma versão de runtime com base apenas neste documento.

## 4. Introdução

Uma requisição autenticada não é automaticamente autorizada a ler qualquer item. O Cognito prova uma identidade por meio de um token validado pelo autorizador. A Lambda ainda precisa limitar o que essa identidade pode fazer. Para `Records`, derive `userId` da claim `sub` validada e imponha ownership em cada leitura, alteração ou exclusão. Nunca use `userId` recebido no corpo, query string ou cabeçalho como identidade.

Segurança deve abranger identidade, autorização, dados, tráfego, abuso, configuração e auditoria. Em produção, os controles devem ser acompanhados por alertas, rotação, resposta a incidentes e revisões periódicas; habilitar um serviço isoladamente não substitui essas atividades.

## 5. Conceitos

**Modelo de responsabilidade compartilhada.** A AWS protege a infraestrutura física e os serviços gerenciados conforme o serviço; o cliente continua responsável, entre outros pontos, por configuração, dados, identidades, permissões, código e uso seguro dos serviços. A divisão exata varia por serviço e deve ser consultada na documentação do modelo de responsabilidade compartilhada [1].

**Autenticação e autorização.** Autenticação responde quem é o chamador; autorização responde quais operações e registros esse chamador pode usar. O autorizador Cognito de uma REST API (`COGNITO_USER_POOLS`) valida tokens do User Pool e pode exigir scopes de método. Ele é distinto do JWT authorizer de HTTP API. Na REST API, sem authorization scopes, o token é tratado como ID token e as claims de identidade ficam disponíveis à integração. Com scopes configurados, o token é tratado como access token e o API Gateway verifica os scopes exigidos [2].

**JWT.** É um token assinado que contém claims. Não aceite JWT apenas por decodificá-lo no código cliente. Para esta arquitetura, a validação criptográfica e de emissor/expiração ocorre no autorizador Cognito do API Gateway. Em integração Lambda proxy REST, as claims estão em `event.requestContext.authorizer.claims` [3]. Uma Lambda invocada fora dessa rota não deve presumir que o evento contém claims previamente validadas.

**IAM e RBAC.** IAM controla chamadas entre serviços e operadores da AWS. A role de execução da Lambda deve conter somente permissões necessárias. RBAC (controle baseado em funções) pode ser implementado com grupos e claims/scopes apropriados, mas regras de negócio e ownership por item precisam continuar sendo aplicadas na Lambda.

**Menor privilégio.** Conceda somente ações, recursos e condições indispensáveis; evite `Action: "*"` e `Resource: "*"` em permissões de runtime. Uma permissão de execução não é concedida pelo token Cognito: a Lambda usa a role de execução AWS para acessar DynamoDB e serviços AWS.

**Criptografia.** HTTPS protege dados em trânsito. DynamoDB e outros serviços oferecem criptografia em repouso; use chaves gerenciadas pela AWS como padrão ou uma chave KMS gerenciada pelo cliente quando houver necessidade de controle, auditoria ou política específica. Criptografia não substitui controle de acesso.

## 6. Arquitetura

```mermaid
flowchart LR
  P[Postman / cliente] -->|HTTPS Authorization: Bearer JWT| W[AWS WAF opcional]
  W --> G[API Gateway REST API]
  C[Amazon Cognito User Pool] -. valida token .-> G
  G -->|proxy: claims validadas| L[Lambda RecordsApiFunction]
  L -->|role IAM restrita| D[(DynamoDB Records)]
  L -->|somente se necessário| S[Secrets Manager / Parameter Store]
  G -. logs de execução .-> CW[CloudWatch Logs]
  AWS[Ações de gerenciamento AWS] -. eventos de controle .-> CT[CloudTrail]
```

Use HTTPS em toda chamada pública. O fluxo não deve aceitar um `userId` arbitrário do chamador para decidir a propriedade. O `sub` da claim validada identifica o usuário no User Pool e deve ser a chave de partição `userId` do item. Se houver WAF, associe a Web ACL à stage/região da REST API conforme a documentação de associação.

## 7. Componentes

- **Cognito User Pool:** autentica usuários e emite tokens. Proteja configuração do app client; não exponha credenciais privadas de app client no Postman distribuído ou em clientes públicos.
- **API Gateway REST API:** termina TLS, valida o token pelo autorizador Cognito, aplica throttling e integra as rotas com Lambda. Mantenha autorização habilitada em todos os métodos protegidos; não deixe método de escrita sem autorizador por engano.
- **Lambda `RecordsApiFunction`:** aplica autorização de negócio, valida esquema e limites de entrada, trata erros sem revelar dados sensíveis, e acessa DynamoDB com role restrita.
- **DynamoDB `Records`:** mantém `userId` e `itemId` como chaves string. A aplicação deve impedir acesso entre proprietários. Use GSI apenas quando a consulta exigir, sem abrir acesso cruzado.
- **AWS WAF (opcional):** adiciona regras gerenciadas e/ou regras próprias à REST API para filtrar tráfego; não substitui Cognito nem autorização na função.
- **CloudWatch Logs e CloudTrail:** logs de execução/diagnóstico e registro de eventos de gerenciamento, respectivamente. Configure retenção, acesso e alarmes adequados.
- **Secrets Manager / Parameter Store:** armazenam valores sensíveis ou parâmetros de configuração. Não coloque segredos em código, variáveis versionadas, imagens, Postman collections compartilhadas ou logs.

## 8. Requisitos de segurança

Adote como requisitos verificáveis: todas as rotas privadas exigem autorizador; apenas HTTPS é usado; o `sub` validado é a única fonte de `userId`; cada operação DynamoDB é limitada ao proprietário; a role Lambda só acessa `Records` e índices estritamente necessários; payload, path e query são validados; erros não incluem tokens, segredos ou stack traces; throttling está configurado; CORS permite apenas origens e métodos necessários; dados sensíveis são criptografados; e logs não registram conteúdo confidencial.

Em produção, documente RTO/RPO, retenção, alertas, rotação de credenciais, procedimento de revogação e resposta a incidentes. Em laboratório, use contas e dados descartáveis, limites baixos e não habilite exposição pública desnecessária.

## 9. Preparação

Defina variáveis de ambiente de shell sem incluir credenciais:

```bash
export AWS_REGION="us-east-1"
export AWS_ACCOUNT_ID="<AWS_ACCOUNT_ID_12_DIGITOS>"
export API_ID="<REST_API_ID>"
export STAGE="<STAGE_NAME>"
export USER_POOL_ID="<USER_POOL_ID>"
export FUNCTION_NAME="RecordsApiFunction"
export TABLE_NAME="Records"
```

`AWS_REGION` é o placeholder solicitado, não uma recomendação para ignorar requisitos de residência de dados. Confirme identidade e região antes de alterar recursos:

```bash
aws sts get-caller-identity
aws configure get region
aws cognito-idp describe-user-pool --user-pool-id "$USER_POOL_ID" --region "$AWS_REGION"
aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$AWS_REGION"
aws lambda get-function-configuration --function-name "$FUNCTION_NAME" --region "$AWS_REGION"
```

Pré-requisitos do CLI: AWS CLI v2 instalado, credenciais válidas e permissões de leitura desses recursos. O resultado esperado é o ARN da identidade ativa e descrições dos recursos. Se houver `AccessDenied`, confirme perfil/role e permissões; se houver `ResourceNotFoundException`, confira região, IDs e nome da tabela. Não prossiga se a conta ou região não for a pretendida.

## 10. Instalação

Não há pacote adicional obrigatório para os controles conceituais deste capítulo. Para consultas AWS, use AWS CLI v2; para testes HTTP, use Postman. Antes de escolher runtime, consulte os runtimes atualmente suportados para Lambda [4]. Se a aplicação Python converte itens DynamoDB para JSON, implemente conversão explícita de `Decimal` (por exemplo, converter valores inteiros para `int` e valores fracionários para `float` de forma consciente, ou serializar como string se a precisão for requisito). Não faça `json.dumps` diretamente sobre objetos DynamoDB contendo `Decimal`.

## 11. Configuração

### 11.1 Cognito authorizer para REST API

No API Gateway, crie um authorizer do tipo **Cognito** (`COGNITO_USER_POOLS`) apontando ao User Pool da região adequada. Para métodos `/records` e `/records/{id}`, associe o autorizador. Se a API usa proxy Lambda, habilite a passagem de claims padrão via `requestContext` e verifique no teste que o evento contém `requestContext.authorizer.claims.sub`.

Sem scopes de autorização configurados no método, envie ID token. Se configurar authorization scopes OAuth no método, envie access token que contenha os scopes exigidos. Não misture o comportamento com HTTP API JWT authorizer. Limite scopes por método e operação; um scope de acesso não substitui ownership de registro.

### 11.2 CORS

Configure CORS somente se clientes executados em navegadores precisarem acessar a API de outra origem. Postman não impõe o modelo CORS de navegador. Permita origens específicas, por exemplo `https://<APP_HOST_PLACEHOLDER>`, métodos usados e cabeçalhos `Authorization` e `Content-Type`. Não use `*` como origem junto de credenciais de navegador. Responda corretamente ao preflight `OPTIONS`; em REST API com proxy Lambda, a resposta da integração também precisa incluir os cabeçalhos CORS necessários nos caminhos de sucesso e erro. CORS não é autenticação e não bloqueia clientes não-browser.

### 11.3 Throttling e WAF

Configure throttling por stage e, quando adequado, por método. Os limites são controles de melhor esforço e não devem ser tratados como capacidade garantida nem como mecanismo de autorização [5]. Use respostas `429` para orientar cliente a reduzir ritmo e aplicar retry com backoff e jitter.

Para API pública de produção, avalie AWS WAF com regras gerenciadas e regras próprias, começando em modo de contagem quando apropriado para observar falsos positivos. Aplique exceções cuidadosamente e reveja métricas/logs. WAF não elimina necessidade de validar dados nem impede abuso autenticado por si só [6].

### 11.4 Logs

Ative logs de acesso do API Gateway com campos mínimos úteis, evitando token e dados de payload. Defina nível e retenção de CloudWatch Logs da Lambda compatíveis com diagnóstico e privacidade. Restrinja leitura/alteração desses logs. CloudTrail registra eventos de gerenciamento da AWS e chamadas de API de serviço suportadas; use um trail e armazenamento/alertas adequados à política. Não suponha que o CloudTrail seja um log de cada request de negócio da sua API REST: os logs de acesso/execução do API Gateway servem ao diagnóstico de tráfego [7].

## 12. Parametrização

A role de execução da Lambda deve conter `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents` conforme configuração do logging, e as ações DynamoDB estritamente necessárias sobre a tabela e, se necessário, seu índice. Um exemplo de política de dados somente para operações de leitura e escrita comuns é:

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
        "arn:aws:dynamodb:us-east-1:<AWS_ACCOUNT_ID_12_DIGITOS>:table/Records",
        "arn:aws:dynamodb:us-east-1:<AWS_ACCOUNT_ID_12_DIGITOS>:table/Records/index/<INDEX_NAME_IF_REQUIRED>"
      ]
    }
  ]
}
```

Remova a linha de recurso de índice se não usar índice e remova ações que a função não executa. Não inclua `Scan` por comodidade. `Query` por si só não implementa autorização por proprietário; a aplicação ainda precisa impor a chave e verificar ownership. Esse recorte é apenas política de permissões de dados, não uma política de confiança completa nem instrução para anexar diretamente sem revisão.

Para dados de negócio, valide em cada leitura que a chave `userId` da consulta é o `sub` validado. Em `GetItem`, use a chave composta `(userId, itemId)`. Assim, conhecer outro `itemId` não permite ler o item de outro usuário. Não crie consulta global que ignore propriedade salvo requisito administrativo explicitamente autorizado e isolado.

Escolha **Secrets Manager** para credenciais ou segredos que precisem de ciclo de vida/rotação gerenciada. Escolha **Systems Manager Parameter Store** para configuração e parâmetros, incluindo `SecureString` quando apropriado. Conceda `GetSecretValue` ou `ssm:GetParameter` somente para o ARN/nome específico, e `kms:Decrypt` apenas quando exigido pela chave usada. Cacheie com prazo controlado quando a aplicação puder tolerar; considere que rotação pode tornar cache antigo temporariamente obsoleto. Não armazene token JWT de usuário como segredo permanente da aplicação.

## 13. Exemplos

### Chamada protegida no Postman

Crie um request `GET https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>/records/<ITEM_ID>`. Em Authorization, selecione Bearer Token e insira o token de teste obtido pelo fluxo Cognito. Não grave token real numa collection compartilhada. Para `POST /records`, envie apenas os campos do registro permitidos, como `itemId` e `status`; não envie `userId` esperando que a API o use como identidade.

Resultados esperados: sem token ou token inválido, a resposta é não autorizada; com token válido e item próprio, o comportamento corresponde ao contrato da API; com token válido, mas item pertencente a outro `sub`, a API deve negar acesso sem revelar o conteúdo. Use códigos HTTP consistentes com o contrato publicado (por exemplo, `401` para ausência/token inválido e `403` ou `404` para item não autorizado, conforme política deliberada).

### Princípio de ownership

- Na criação, atribua `userId = claims.sub` na Lambda.
- Na leitura, consulte com `userId = claims.sub` e `itemId = path.id`.
- Na atualização/exclusão, inclua as duas chaves na operação e valide condição/ownership.
- Ignore ou rejeite `userId` fornecido no payload. Nunca o substitua pela claim de forma ambígua sem documentar o contrato.

## 14. CLI completo quando pertinente

Os comandos abaixo são exemplos de inspeção e configuração. Faça primeiro em laboratório; a criação de recursos e alteração de API pode afetar tráfego. Requerem AWS CLI v2, identidade autorizada e variáveis da seção 9.

**Inspecionar identidade, runtime e tabela:**

```bash
aws sts get-caller-identity
aws lambda get-function-configuration \
  --function-name "$FUNCTION_NAME" --region "$AWS_REGION" \
  --query '{Runtime:Runtime,Role:Role,Timeout:Timeout,MemorySize:MemorySize}'
aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$AWS_REGION" \
  --query 'Table.{Arn:TableArn,Status:TableStatus,KeySchema:KeySchema,AttributeDefinitions:AttributeDefinitions}'
aws apigateway get-stages --rest-api-id "$API_ID" --region "$AWS_REGION"
```

As opções `--query` filtram a saída para facilitar revisão; não alteram recursos. Verifique que a tabela informa chaves `userId` e `itemId`, status ativo e runtime realmente escolhido. Erros de recurso inexistente normalmente indicam ID/região incorretos.

**Localizar autorizadores existentes:**

```bash
aws apigateway get-authorizers --rest-api-id "$API_ID" --region "$AWS_REGION"
```

Confirme tipo `COGNITO_USER_POOLS`, ID do User Pool e configuração dos métodos. A CLI não prova que todas as rotas/métodos estejam protegidos; verifique também `get-resources` e `get-method` para cada método publicado.

**Ver política de execução atual:**

```bash
aws iam get-role --role-name "<LAMBDA_EXECUTION_ROLE_NAME>" --query 'Role.{Arn:Arn,AssumeRolePolicyDocument:AssumeRolePolicyDocument}'
aws iam list-attached-role-policies --role-name "<LAMBDA_EXECUTION_ROLE_NAME>"
aws iam list-role-policies --role-name "<LAMBDA_EXECUTION_ROLE_NAME>"
```

Avalie políticas gerenciadas e inline e remova permissões excessivas após teste. Não substitua a política de confiança de execução por uma política de permissões de dados; são documentos diferentes. A política de confiança deve permitir que o serviço Lambda assuma a role.

**Configurar logging de acesso (esboço por stage):**

```bash
aws apigateway update-stage \
  --rest-api-id "$API_ID" --stage-name "$STAGE" --region "$AWS_REGION" \
  --patch-operations op=replace,path=/accessLogSettings/destinationArn,value='<CLOUDWATCH_LOG_GROUP_ARN>' \
                     op=replace,path=/accessLogSettings/format,value='{"requestId":"$context.requestId","status":"$context.status","httpMethod":"$context.httpMethod","resourcePath":"$context.resourcePath"}'
```

O grupo de destino precisa existir e a configuração de permissões/role de logging do API Gateway deve estar pronta. O formato evita registrar `Authorization` e payload. Valide o formato exigido pela API Gateway na sua configuração. Se receber erro de formato ou destino, crie/configure o log group e a role de CloudWatch para API Gateway, e reaplique sem incluir dados sensíveis.

**Ver atividade de gerenciamento no CloudTrail:** use o console CloudTrail para criar/selecionar trail e validar eventos de gerenciamento registrados. Não habilite logging de dados amplo sem estimar custo, volume e necessidade. Para auditar chamadas de API de negócio, use também logs do API Gateway e logs estruturados da aplicação, com minimização de dados.

Não fornecemos comando genérico que altere métodos, stage, autorizadores, WAF ou IAM em produção: esses recursos são específicos do ID de API, deployment, método e política organizacional. Faça as alterações com IaC revisada ou console e valide o deployment depois.

## 15. Código comentado quando pertinente

O trecho ilustra o limite de confiança para uma integração Lambda proxy REST. Não é uma aplicação completa. Pressupõe que o método API Gateway já esteja associado ao autorizador Cognito e que a chamada chegue por essa integração protegida.

```python
import json
from decimal import Decimal


def json_safe(value):
    """Converte tipos DynamoDB para JSON sem falhar em Decimal.

    Inteiros permanecem inteiros. Decimais fracionários são convertidos
    em float neste exemplo; se a precisão exata for requisito, serialize
    como string ou defina uma representação decimal documentada.
    """
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(json_safe(body)),
    }


def handler(event, context):
    # Claims presentes porque API Gateway REST authorizer validou o token.
    authorizer = event.get("requestContext", {}).get("authorizer", {})
    claims = authorizer.get("claims") or {}
    user_id = claims.get("sub")
    if not user_id:
        # Fail closed: não derive identidade do body, query ou header.
        return response(401, {"message": "Unauthorized"})

    method = event.get("httpMethod")
    path_parameters = event.get("pathParameters") or {}
    item_id = path_parameters.get("id")

    # Validar tamanho/formato do id e método/body conforme contrato antes
    # de qualquer operação. O repositório deve usar sempre user_id + item_id.
    if method == "GET" and item_id:
        item = repository_get(user_id=user_id, item_id=item_id)
        if item is None:
            return response(404, {"message": "Not found"})
        return response(200, item)

    # Em POST, extrair somente campos permitidos e fixar userId na claim:
    # repository_put(user_id=user_id, item_id=validated_id, ...)
    return response(405, {"message": "Method not allowed"})
```

`repository_get` é deliberadamente ilustrativo: sua implementação deve enviar `Key={"userId": user_id, "itemId": item_id}` ao DynamoDB, nunca buscar por `itemId` sozinho. Faça allowlist de campos, limites de tamanho e validação de tipos. Não retorne stack trace ou mensagem interna ao cliente. Se a função puder ser invocada diretamente por outras fontes, autenticação API Gateway não protege essa invocação; restrinja também sua resource policy e permissões de invocação.

## 16. Console

No console AWS, confirme a região antes de cada etapa. Em API Gateway, selecione REST API, confira autorização de cada método, CORS e throttling do stage. Em Cognito, confirme o User Pool e os app clients usados no ambiente. Em Lambda, inspecione execution role, variáveis de ambiente, runtime suportado, timeout e logs. Em DynamoDB, confira chaves e criptografia. Em WAF, associe a Web ACL correta e verifique métricas. Em CloudTrail e CloudWatch, teste a entrega e retenção de logs.

Para alterações no console, registre a mudança e reproduza-a em IaC quando a organização exigir implantação repetível. Não copie tokens de sessão ou segredos em capturas de tela e tickets.

## 17. Integrações

**Postman.** Use ambiente local com variáveis `baseUrl=https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>` e `itemId=<ITEM_ID>`. Guarde token apenas no escopo privado/local e apague-o após os testes. Postman facilita requests e headers, mas não é emissor nem validador do token Cognito.

**AWS WAF.** Associação e regras devem refletir tráfego real. Avalie falso positivo em modo de contagem antes de bloquear regras novas e acompanhe métricas. Confira compatibilidade do recurso/região e a documentação de associação à REST API [6].

**CloudWatch/CloudTrail.** CloudWatch atende logs e métricas operacionais; CloudTrail registra atividade de gerenciamento e eventos de dados configurados/suportados. Use ambos de acordo com o objetivo, sem assumir que um substitui o outro.

## 18. Segurança

**Identidade e ownership.** O autorizador valida token, mas as permissões de negócio residem na Lambda. Em integração proxy REST, use `event.requestContext.authorizer.claims.sub` como fonte exclusiva para `userId`. Não decodifique token enviado pelo corpo nem confie em um `sub` declarado pelo cliente. Em métodos com scopes, o access token serve ao escopo; confirme que a aplicação consome as claims esperadas e continue impondo ownership.

**IAM/RBAC.** Separe roles de implantação, execução e operação. A Lambda não deve criar tabelas, alterar IAM ou administrar Cognito. Prefira políticas IAM de escopo de recurso e ações mínimas; use grupos Cognito/scopes para capacidades gerais quando necessário e verificações de ownership para cada item. Faça revisão periódica de políticas e credenciais.

**HTTPS e criptografia.** Exija endpoint HTTPS para clientes; não documente nem distribua URL HTTP. Use TLS administrado pelo serviço e não desative validação de certificado no Postman. Confirme criptografia em repouso de DynamoDB e serviços de log/segredo. Se usar chave KMS própria, planeje permissões, rotação, disponibilidade e recuperação.

**Segredos.** Nunca coloque segredo em código, Git, artefato de deploy, log, collection compartilhada, query string ou resposta. Prefira role de execução em vez de chave IAM estática. Aplique rotação onde suportada e teste recuperação/atualização do valor; limite leitura ao segredo específico.

**Validação e abuso.** Faça validação server-side de método, content type, tamanho do body, campos permitidos, formatos e limites. Rejeite entradas inesperadas. Use throttling para reduzir picos e WAF contra classes de tráfego malicioso; monitore 4xx/5xx, latência e consumo. Considere custos de invocação e configure alarmes e limites de concorrência coerentes com capacidade, sem transformar limite em indisponibilidade evitável.

**CORS.** CORS é política do navegador, não controle de autenticação. Restrinja origens e métodos; evite wildcard com credenciais. Teste preflight e respostas de erro.

**Auditoria e privacidade.** Não registre bearer tokens, secrets, senhas nem payload completo por padrão. Use request ID/correlation ID, status, método e caminho. Restrinja acesso aos logs, configure retenção e monitore alterações de IAM, API, User Pool e WAF no CloudTrail.

## 19. Testes

Execute em laboratório com usuários de teste e dados fictícios:

1. Faça `GET /records/<ITEM_ID>` sem token: confirme falha de autenticação e ausência de conteúdo.
2. Repita com token expirado ou inválido: confirme recusa, sem detalhes internos.
3. Faça request com token válido: confirme sucesso conforme contrato.
4. Crie item como usuário A e tente obtê-lo como usuário B: confirme negação ou resposta indistinguível de inexistente, sem vazamento.
5. Tente enviar `userId` de B no body como usuário A: confirme que a Lambda ignora ou rejeita o campo e grava somente `sub` de A.
6. Envie JSON inválido, campo inesperado, ID excessivamente longo e tipo incorreto: confirme validação e nenhuma gravação indevida.
7. Faça uma sequência acima do limite configurado: confirme throttling apropriado, normalmente resposta `429`, e recuperação após reduzir o ritmo.
8. Do navegador, teste origem permitida e não permitida; valide preflight `OPTIONS`. Não use teste Postman como prova de CORS.
9. Confira logs para garantir que não há bearer token, secrets ou corpo sensível. Confirme logs de acesso e eventos CloudTrail esperados.
10. Verifique comportamento de serialização com valores numéricos inteiros e fracionários DynamoDB `Decimal`.

Não teste flood, exploração de terceiros ou credenciais reais. Registre método, resultado esperado/obtido, ambiente e evidência sem segredos.

## 20. Validação

Considere o capítulo aplicado quando todas as condições forem demonstradas: métodos privados ligados ao authorizer correto; chamadas sem token recusadas; claim `sub` presente e usada na Lambda; usuário A não lê/altera item de B; role de execução sem ações ou recursos desnecessários; acesso DynamoDB limitado à tabela/índice necessário; tokens e segredos ausentes de logs; API invocada por HTTPS; criptografia em repouso verificada; entradas inválidas recusadas; CORS limitado quando necessário; throttling observado; regras WAF revisadas se habilitadas; CloudTrail e logs de API conferidos; retenção e acesso a logs definidos.

A evidência deve usar IDs de teste e não incluir o JWT. Refaça os testes após qualquer mudança de autorizador, método, deployment, role, tabela ou política WAF.

## 21. Troubleshooting

- **401/403 em token aparentemente válido:** confirme User Pool, região, token não expirado e header `Authorization: Bearer <TOKEN>`. Verifique se método sem scopes recebe ID token; se scopes foram configurados, use access token com scope exigido. Confirme deployment da REST API após alteração.
- **`event.requestContext.authorizer.claims` ausente:** confirme que a integração é REST API proxy, método usa Cognito authorizer e token foi aceito. Não reutilize esse formato para HTTP API JWT authorizer ou invocation direta.
- **Usuário consegue ver item alheio:** revise todas as leituras/updates/deletes e garanta que a chave inclui `userId` derivado de `sub`; não dependa apenas de esconder ID na URL.
- **DynamoDB AccessDenied:** confira role realmente associada à função, ARN e região da tabela, ação IAM estritamente necessária, índice correto e eventual chave KMS. Não resolva com `dynamodb:*` ou `Resource: *` sem análise.
- **Erro de serialização `Decimal`:** normalize tipos antes de `json.dumps`; decida explicitamente tratamento de precisão fracionária.
- **CORS falha:** valide OPTIONS/preflight, origens, headers permitidos e respostas de sucesso/erro da Lambda. Postman não reproduz restrições CORS do navegador.
- **429 inesperado:** confira throttling de stage/método, limites compartilhados e padrão de retry; reduza taxa com backoff e ajuste capacidade após analisar métricas.
- **WAF bloqueia tráfego legítimo:** consulte métricas/logs e regra correspondente; use contagem para calibrar mudanças e exceções mínimas. Não desative toda a proteção sem plano.
- **Segredo indisponível:** confira ARN/nome, região, política da role, política de recurso, permissão KMS e conectividade. Não imprima o valor para diagnosticar.
- **Logs ausentes:** confirme configuração e role de logging do API Gateway, permissões CloudWatch da Lambda, grupo/região/retention e se o stage foi implantado.

## 22. Boas práticas

Mantenha ambientes separados e tokens de teste; automatize infraestrutura; revise permissões e recursos efetivos; imponha ownership em todas as operações; prefira condições e chaves compostas a verificações incompletas; valide tudo no servidor; não retorne mensagens internas; use TLS; configure criptografia em repouso; minimize e retenha logs pelo tempo necessário; aplique alertas para spikes de erros, throttling e mudanças administrativas; teste restauração e rotação; e documente exceções e responsáveis.

Para produção, faça threat modeling e revisão de segurança antes de expor a API. Avalie quotas, limites de payload, custos, backups/recuperação, proteção de dados pessoais e requisitos legais da organização. Em laboratório, remova recursos de teste e não reutilize credenciais.

## 23. Operação

Acompanhe métricas de API Gateway, Lambda, DynamoDB e WAF; defina limiares e responsáveis por alertas. Revise eventos CloudTrail para alterações em authorizer, métodos, deployment, policies IAM, tabela, User Pool e Web ACL. Tenha procedimento para suspender conta comprometida, revogar/suspender acesso conforme recursos Cognito disponíveis, reduzir tráfego e preservar evidências.

Atualize runtimes antes do fim do suporte conforme calendário AWS. Verifique suporte vigente para Python 3.12 no momento de cada mudança. Faça rollout controlado e teste de regressão de autorização. Avalie custos de logs, WAF, segredos, KMS e tráfego; reduza dados sensíveis registrados sem eliminar evidência operacional essencial.

## 24. Checklist

- [x] Conta, região e stage confirmados antes de mudança.
- [x] Cognito authorizer é `COGNITO_USER_POOLS` na REST API.
- [x] ID token usado sem scopes; access token com scopes, conforme configuração do método.
- [x] Todas as rotas protegidas e deployment atualizado.
- [x] `userId` vem exclusivamente de claim `sub` validada.
- [x] Ownership validado em leitura, criação, atualização e exclusão.
- [x] Role Lambda usa menor privilégio e recursos ARN específicos.
- [x] Runtime verificado como suportado; Python 3.12 não presumido.
- [x] Endpoint do cliente é HTTPS e valida certificado.
- [x] DynamoDB e logs têm criptografia/retention apropriadas.
- [x] Segredos fora de código, logs, Postman compartilhado e Git.
- [x] Payload, parâmetros e IDs validados no servidor.
- [x] Throttling e respostas 429 testados; alarmes configurados.
- [x] CORS restrito e testado em navegador quando necessário.
- [x] WAF avaliado e monitorado para API exposta.
- [x] Logs sem tokens ou dados desnecessários; CloudTrail revisado.
- [x] Conversão `Decimal` para JSON testada.
- [x] Teste cruzado entre usuários confirma isolamento.

## 25. Referências oficiais

[1] "AWS Shared Responsibility Model"
<br>https://aws.amazon.com/compliance/shared-responsibility-model/
<br>

[2] "Control access to REST APIs using Amazon Cognito user pools as an authorizer"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[3] "Set up Lambda proxy integrations in API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

[4] "Lambda runtimes"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

[5] "Throttle requests to your REST APIs"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-request-throttling.html
<br>

[6] "Use AWS WAF to protect your REST APIs in API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-control-access-aws-waf.html
<br>

[7] "Logging Amazon API Gateway API calls using AWS CloudTrail"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/cloudtrail.html
<br>

[8] "Security best practices in IAM"
<br>https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html
<br>

[9] "Best practices for working with AWS Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/best-practices.html
<br>

[10] "Encryption at rest in DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/EncryptionAtRest.html
<br>

[11] "AWS Secrets Manager best practices"
<br>https://docs.aws.amazon.com/secretsmanager/latest/userguide/best-practices.html
<br>

[12] "AWS Systems Manager Parameter Store"
<br>https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-parameter-store.html
<br>

[13] "Configuring CORS for a REST API"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/how-to-cors.html
<br>

[14] "Control and manage access to a REST API in API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/security.html
<br>

[15] "OAuth 2.0 authorization in Postman"
<br>https://learning.postman.com/docs/sending-requests/authorization/oauth-20/
<br>

[16] "Understanding the access token"
<br>https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-access-token.html
<br>

## 26. Conclusão

A segurança desta API depende de controles em camadas: Cognito autentica, API Gateway valida token e limita tráfego, e Lambda decide a autorização de negócio usando a claim `sub` validada para restringir cada item. Menor privilégio IAM, HTTPS, criptografia, validação, gestão adequada de segredos, CORS restrito, WAF quando necessário e auditoria complementam o isolamento. Em produção, teste e monitore esses controles continuamente, sem tratar qualquer serviço ou token como substituto da autorização de ownership.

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
